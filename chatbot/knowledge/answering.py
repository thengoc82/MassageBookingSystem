"""Conservative evidence selection for customer FAQ answers."""

import re

from chatbot.knowledge.query_normalization import fold_accents, normalized_terms
from chatbot.models import FAQItem

_COMMON = {
    "a", "about", "an", "and", "are", "at", "can", "could", "do", "does",
    "for", "from", "have", "how", "i", "in", "is", "it", "may", "me", "my",
    "of", "on", "our", "please", "that", "the", "their", "there", "these", "this",
    "to", "us", "what", "when", "where", "which", "who", "why", "will",
    "with", "would", "you", "your", "massage", "service", "services",
    "offer", "need", "tell", "know", "has", "before", "system", "viewing",
    # Vietnamese common words
    "toi", "minh", "ban", "ben", "co", "the", "khong", "duoc", "cho", "ve",
    "la", "mot", "nhung", "nao", "sao", "thi", "lam", "nhu", "vay", "va",
    "neu", "khi", "ma", "hay", "hoac", "gi", "voi", "qua", "ho", "tro",
    "cau", "yeu", "vao", "ra", "len", "xuong", "truoc", "sau", "day", "nay",
    "spa", "anh", "chi", "em", "shop", "nha", "nhe", "cac", "nhieu",
    "phut", "hen", "mat",
}

_SYNONYM_MAP = {
    "tre": "late", "muon": "late", "delay": "late", "delayed": "late",
    "advance": "walkin", "without": "walkin",
    "vang": "noshow", "noshow": "noshow", "miss": "noshow", "missed": "noshow",
    "chuyen": "therapist", "nhan": "therapist", "ktv": "therapist",
    "giuong": "bed", "beds": "bed",
    "bau": "pregnant", "pregnant": "pregnant", "pregnancy": "pregnant",
    "xe": "parking", "dau": "parking", "car": "parking",
    "release": "cancel", "released": "cancel",
    "xong": "sauna", "sauna": "sauna",
    "require": "required", "required": "required",
}


def _normalized_tokens(text: str, *, expand: bool = True) -> set[str]:
    if expand:
        words = normalized_terms(text)
    else:
        words = re.findall(r"[a-z0-9]+", fold_accents(text))
    normalized: set[str] = set()
    for word in words:
        if word in _COMMON or len(word) < 3:
            continue
        if word.startswith("cancel"):
            word = "cancel"
        elif word.startswith("book"):
            word = "book"
        elif word.startswith("therapist"):
            word = "therapist"
        elif word.startswith("couple"):
            word = "couple"
        elif word.startswith("room"):
            word = "room"
        elif word.startswith("addon"):
            word = "addon"
        elif word.startswith("packag"):
            word = "package"
        elif word.startswith("branch"):
            word = "branch"
        elif word.startswith("point"):
            word = "point"
        elif word.startswith("polic"):
            word = "policy"
        word = _SYNONYM_MAP.get(word, word)
        if word not in _COMMON:
            normalized.add(word)
    return normalized


def answerable_items(question: str, items: list[FAQItem], limit: int = 2, *, expand: bool = True) -> list[FAQItem]:
    """Keep only excerpts that share the question's specific domain terms.

    Vector/hybrid similarity finds candidates; this gate prevents a nearby but
    unrelated excerpt from being presented as an answer while still allowing
    natural paraphrases when retrieval score is strong.
    """
    terms = _normalized_tokens(question, expand=expand)
    if not terms:
        return []
    selected: list[FAQItem] = []
    for item in items:
        if item.score < 0.48:
            continue
        evidence = _normalized_tokens(f"{item.citation.heading or ''} {item.content}", expand=expand)
        matches = len(terms & evidence)
        if matches == 0:
            continue
        ratio = matches / len(terms)
        strong_paraphrase = item.score >= 0.68 and len(terms) >= 3 and matches >= 2 and ratio >= 0.35
        if matches >= min(2, len(terms)) and ratio >= 0.55:
            selected.append(item)
        elif strong_paraphrase:
            selected.append(item)
        if len(selected) == limit:
            break
    return selected
