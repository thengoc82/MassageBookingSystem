"""Classify corrections to an unsubmitted booking draft, independent of its step."""

import re
from typing import Literal

from chatbot.conversation.language import unaccent

DraftField = Literal["shop", "course", "date", "start_time", "number_of_people", "duration", "therapist"]


def correction_field(message: str) -> DraftField | None:
    """Return the field named by an explicit edit request, never a read question."""
    text = unaccent(message).strip()
    if re.search(r"\b(?:my|existing|confirmed)\s+(?:booking|appointment|reservation)\b", text):
        return None
    if re.search(r"\b(?:what|which|how|where|when|bao nhieu|nhung|nao|co .* khong)\b", text) and "?" in message:
        return None
    verb = r"(?:change|switch|move|update|reschedule|different|doi|chuyen|thay doi|sua)"
    if re.search(rf"\b{verb}\b", text):
        targets = (
            ("number_of_people", r"\b(?:so khach|so nguoi|guest count|guests?|people|party size)\b"),
            ("duration", r"\b(?:thoi luong|bao lau|duration|length)\b"),
            ("date", r"\b(?:ngay|date|day)\b"),
            ("start_time", r"\b(?:gio|time|hour)\b"),
            ("shop", r"\b(?:chi nhanh|cua hang|shop|store|branch|location)\b"),
            ("course", r"\b(?:dich vu|lieu trinh|course|service|treatment|massage)\b"),
            ("therapist", r"\b(?:nhan vien|ky thuat vien|therapist|staff|gender)\b"),
        )
        for field, pattern in targets:
            if re.search(pattern, text):
                return field  # type: ignore[return-value]
        if re.search(r"\b(?:doi|chuyen|change|switch)\s+(?:sang|to)\s+[a-z]+(?:\s+[a-z]+)+$", text) and not re.search(r"\b(?:it|that|this)\b", text):
            return "shop"
    if re.search(r"\b(?:toi muon dat o|i want to book at)\b", text):
        return "shop"
    return None
