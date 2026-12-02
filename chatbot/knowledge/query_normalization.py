"""Small, explicit FAQ vocabulary shared by retrieval and evidence selection.

The current indexed FAQ is English. This maps only common booking terms, not
arbitrary Vietnamese text, and leaves all booking data with the Flask API.
"""

import re
import unicodedata


_VIETNAMESE = {
    "toi": "", "co": "", "the": "", "khong": "", "duoc": "",
    "cho": "", "minh": "", "ve": "", "la": "", "mot": "",
    "nhan": "therapist", "vien": "", "chuyen": "therapist",
    "chon": "choose", "huy": "cancel", "lich": "booking", "dat": "",
    "phong": "room", "rieng": "private", "cap": "couple", "doi": "",
    "nguoi": "guest", "nhom": "group", "dau": "parking", "xe": "",
    "thanh": "payment", "toan": "", "tien": "payment", "muon": "late",
    "tre": "late", "vang": "walkin", "lai": "", "chuan": "prepare",
    "bi": "", "bang": "", "chinh": "policy", "sach": "", "hoan": "refund",
    "mien": "", "phi": "", "massage": "massage",
}
_VI_MARKERS = {"toi", "khong", "chon", "huy", "lich", "phong", "rieng", "nhan", "vien", "dau", "thanh", "muon", "chuan", "chinh"}

_ENGLISH = {
    "reserve": "book", "reservation": "book", "appointment": "book",
    "booking": "book", "booked": "book", "staff": "therapist",
    "member": "therapist", "people": "guest", "person": "guest",
    "guests": "guest", "together": "group", "three": "guest",
    "change": "modify", "changed": "modify", "modify": "modify",
    "add-ons": "addon", "add-on": "addon", "addons": "addon",
    "courses": "course", "therapists": "therapist", "couples": "couple",
    "rooms": "room", "cures": "treatment", "cure": "treatment",
    "contraindications": "medical", "contraindication": "medical",
    "online": "website", "arthritis": "condition", "documented": "contain",
    "confirmed": "confirm", "confirmation": "confirm",
    "payments": "payment", "pay": "payment", "paid": "payment",
    "cards": "card", "cashless": "payment", "walk-in": "walkin",
    "walkins": "walkin", "preparation": "prepare", "arriving": "arrive",
}


def _words(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    folded = folded.replace("đ", "d")
    return re.findall(r"[a-z0-9]+", folded)


def normalized_terms(text: str) -> list[str]:
    words = _words(text)
    vietnamese = bool(_VI_MARKERS.intersection(words))
    if vietnamese:
        words = [_VIETNAMESE.get(word, word) for word in words]
    return [_ENGLISH.get(word, word) for word in words if word]


def retrieval_query(text: str) -> str:
    """Normalize common paraphrases before embedding an English FAQ query."""
    # Preserve precise clinical wording for the embedding model. Evidence
    # selection may still match an explicit FAQ disclaimer via canonical terms.
    if {"contraindications", "contraindication", "cure", "cures", "arthritis"}.intersection(_words(text)):
        return text
    return " ".join(normalized_terms(text))
