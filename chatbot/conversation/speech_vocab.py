"""Fix near-miss speech transcripts using words this chatbot actually knows."""

import re
from difflib import SequenceMatcher

from chatbot.conversation.language import unaccent

# Phrases the dialogue understands, which speech recognition tends to garble.
COMMAND_PHRASES = [
    "xác nhận dịch vụ", "xác nhận", "đổi chi nhánh", "đổi dịch vụ", "đổi nhân viên",
    "đổi ngày", "hủy lịch", "bắt đầu lại", "quay lại", "không ưu tiên",
    "tra cứu lịch", "số điện thoại",
]
_MIN_RATIO = 0.85


def build_hint(names: list[str], limit: int = 600) -> str:
    """Prompt text that primes the recogniser with real branch and service names."""
    hint = "Đặt lịch massage. " + ". ".join(names) + ". Xác nhận dịch vụ."
    return hint[:limit]


def correct_transcript(text: str, terms: list[str]) -> str:
    """Replace a run of words that is a close, accent-insensitive match of a known term.

    "an viên thảo điện" -> "An Viên Thảo Điền", "xét nhận dịch vụ" -> "xác nhận dịch vụ".
    Single short words are never fuzzy-matched, to avoid rewriting ordinary speech.
    """
    prepared = sorted(
        {term.strip() for term in terms if term.strip()},
        key=lambda term: -len(term.split()),
    )
    entries = [(term, " ".join(re.findall(r"\w+", unaccent(term)))) for term in prepared]
    entries = [(term, plain) for term, plain in entries
               if len(plain.split()) > 1 or len(plain) >= 6]
    words = [(m.start(), m.end(), unaccent(m.group())) for m in re.finditer(r"\w+", text)]
    pieces: list[str] = []
    cursor = 0
    i = 0
    while i < len(words):
        match: tuple[int, str] | None = None
        for term, plain in entries:
            size = len(plain.split())
            if i + size > len(words):
                continue
            window = " ".join(word[2] for word in words[i:i + size])
            if SequenceMatcher(None, window, plain).ratio() >= _MIN_RATIO:
                match = (size, term)
                break
        if match is None:
            i += 1
            continue
        size, term = match
        pieces.append(text[cursor:words[i][0]])
        pieces.append(term)
        cursor = words[i + size - 1][1]
        i += size
    pieces.append(text[cursor:])
    return "".join(pieces)
