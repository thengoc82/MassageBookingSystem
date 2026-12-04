"""Structure-aware markdown chunking.

Splits documents into logical sections and overlapping chunks sized by
configurable limits. Heading hierarchy and FAQ question-answer pairs are
preserved so a question is never separated from its answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import re

from langchain_text_splitters import RecursiveCharacterTextSplitter

from chatbot.knowledge.document_loader import LoadedDocument

_MIN_TAIL_CHARS = 60
_FAQ_ATOMIC_MAX_CHARS = 900


@dataclass
class TextChunk:
    """A single chunk of text with heading and metadata context."""

    chunk_id: str
    source_file: str
    title: str
    heading: str
    content: str
    last_updated: datetime
    document_id: str = ""
    category: str | None = None
    shop_id: int | None = None
    language: str = "en"
    source: str = "file"
    active: bool = True
    content_hash: str = ""
    section_path: str = ""


@dataclass
class ChunkingConfig:
    """Chunking configuration."""

    chunk_size: int = 500
    chunk_overlap: int = 50


def _build_splitter(config: ChunkingConfig, chunk_size: int | None = None) -> RecursiveCharacterTextSplitter:
    effective_size = chunk_size or config.chunk_size
    effective_overlap = min(config.chunk_overlap, max(0, effective_size // 2))
    return RecursiveCharacterTextSplitter(
        chunk_size=effective_size,
        chunk_overlap=effective_overlap,
        length_function=len,
        is_separator_regex=False,
    )


def _split_body(body: str, config: ChunkingConfig, *, is_qa: bool) -> list[str]:
    cleaned = body.strip()
    if not cleaned:
        return []
    # Keep FAQ Q&A pairs as a single logical unit unless genuinely oversized.
    if is_qa and config.chunk_size >= 200 and len(cleaned) <= max(config.chunk_size, _FAQ_ATOMIC_MAX_CHARS):
        return [cleaned]
    if len(cleaned) <= config.chunk_size:
        return [cleaned]
    parts = _build_splitter(config).split_text(cleaned)
    if len(parts) > 1 and len(parts[-1].strip()) < _MIN_TAIL_CHARS:
        parts[-2] = f"{parts[-2].rstrip()}\n{parts[-1].lstrip()}"
        parts.pop()
    return [part.strip() for part in parts if part.strip()]


def chunk_document(
    document: LoadedDocument,
    config: ChunkingConfig,
    *,
    source_offset: int = 0,
) -> list[TextChunk]:
    """Split a loaded document into chunks with heading and section context.

    Chunk IDs remain stable when other documents are added or removed.
    """
    lines = document.content.splitlines()
    chunks: list[TextChunk] = []

    sections: list[tuple[str, str, str]] = []
    heading_stack: dict[int, str] = {}
    current_heading = ""
    current_path = ""
    current_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        heading_match = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if heading_match:
            if current_lines:
                sections.append((current_heading, current_path, "\n".join(current_lines)))
            level = len(heading_match.group(1))
            heading_text = heading_match.group(2).strip()
            heading_stack = {k: v for k, v in heading_stack.items() if k < level}
            heading_stack[level] = heading_text
            current_heading = heading_text
            current_path = " > ".join(heading_stack[k] for k in sorted(heading_stack))
            current_lines = []
        else:
            current_lines.append(line)

    if current_lines:
        sections.append((current_heading, current_path, "\n".join(current_lines)))

    for heading, section_path, body in sections:
        if not body.strip():
            continue
        is_qa = heading.endswith("?") or document.category == "faq"
        parts = _split_body(body, config, is_qa=is_qa)
        for part in parts:
            context_heading = (
                heading
                or (document.headings[0] if document.headings else document.title)
            )
            effective_path = section_path or context_heading
            document_id = document.document_id or document.source_file
            chunk_id = f"{sha256(document_id.encode()).hexdigest()[:24]}-{len(chunks):05d}"
            content = f"{context_heading}\n\n{part}" if context_heading else part
            chunks.append(
                TextChunk(
                    chunk_id=chunk_id,
                    source_file=document.source_file,
                    title=document.title,
                    heading=context_heading,
                    content=content,
                    last_updated=document.last_updated,
                    document_id=document_id,
                    category=document.category,
                    shop_id=document.shop_id,
                    language=document.language,
                    source=document.source,
                    active=document.active,
                    section_path=effective_path,
                )
            )
    return chunks
