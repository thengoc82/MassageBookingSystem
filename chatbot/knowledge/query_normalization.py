"""Bilingual (Vietnamese & English) query normalization, language detection, and category hints."""

from __future__ import annotations

import re
import unicodedata

_VIETNAMESE = {
    "toi": "", "co": "", "the": "", "khong": "", "duoc": "",
    "cho": "", "minh": "", "ve": "", "la": "", "mot": "",
    "ban": "", "ben": "", "nhung": "", "nao": "", "sao": "",
    "nhan": "therapist", "vien": "", "chuyen": "therapist",
    "ky": "therapist", "thuat": "",
    "chon": "choose", "huy": "cancel", "lich": "booking", "dat": "book",
    "doi": "modify", "sua": "modify", "gio": "time",
    "phong": "room", "rieng": "private", "cap": "couple",
    "nguoi": "guest", "nhom": "group", "dau": "parking", "xe": "",
    "thanh": "payment", "toan": "", "tien": "payment",
    "muon": "late", "tre": "late", "den": "arrive",
    "vang": "walkin", "lai": "", "chuan": "prepare", "bi": "",
    "bang": "", "chinh": "policy", "sach": "", "quy": "policy", "dinh": "",
    "hoan": "refund", "mien": "", "phi": "fee",
    "massage": "massage", "chan": "foot", "than": "body",
    "vai": "shoulder", "gay": "neck", "moi": "pain",
    "goi": "package", "tuan": "weekly", "hang": "", "ngay": "daily",
    "buoi": "session", "bu": "makeup", "bao": "hold", "luu": "hold",
    "chuyen": "transfer", "nhuong": "transfer",
    "diem": "points", "thuong": "reward", "tich": "earn",
    "hang": "tier", "vien": "",
    "xac": "verify", "thuc": "verify", "ma": "code", "otp": "otp",
    "chi": "branch", "nhanh": "branch",
    "dia": "address", "mo": "open", "cua": "open",
    "dich": "service", "vu": "service", "gia": "price",
    "nu": "female", "nam": "male",
}

_VI_MARKERS = {
    "toi", "khong", "chon", "huy", "lich", "phong", "rieng", "nhan", "vien",
    "dau", "thanh", "toan", "muon", "chuan", "chinh", "sach", "goi", "tuan",
    "hang", "ngay", "buoi", "diem", "thuong", "xac", "thuc", "chi", "nhanh",
    "dich", "vu", "gia", "doi", "gio", "cap", "doi", "dat", "truoc", "minh",
    "ben", "co", "duoc", "nhu", "the", "nao", "bao", "nhieu", "hoan", "tien",
}

_VI_DIACRITIC_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)

_ENGLISH = {
    "reserve": "book", "reservation": "book", "appointment": "book",
    "booking": "book", "booked": "book", "bookings": "book",
    "staff": "therapist", "member": "therapist", "therapists": "therapist",
    "people": "guest", "person": "guest", "guests": "guest",
    "together": "group", "three": "guest", "two": "couple",
    "change": "modify", "changed": "modify", "modify": "modify",
    "reschedule": "modify", "edit": "modify",
    "add-ons": "addon", "add-on": "addon", "addons": "addon",
    "courses": "course", "couples": "couple", "rooms": "room",
    "cures": "treatment", "cure": "treatment", "guarantee": "verify",
    "contraindications": "medical", "contraindication": "medical",
    "online": "website", "arthritis": "condition", "documented": "contain",
    "confirmed": "confirm", "confirmation": "confirm", "final": "confirm",
    "payments": "payment", "pay": "payment", "paid": "payment",
    "cards": "card", "cashless": "payment",
    "walk-in": "walkin", "walkins": "walkin",
    "preparation": "prepare", "arriving": "arrive",
    "woman": "gender", "female": "gender", "male": "gender", "man": "gender",
    "pick": "choose", "select": "choose", "request": "choose",
    "named": "specific", "everyone": "group",
    "packages": "package", "sessions": "session", "tickets": "ticket",
    "points": "point", "tiers": "tier", "ranks": "rank", "rank": "tier",
    "discounts": "discount", "refunds": "refund", "policies": "policy",
    "branches": "branch", "shops": "branch", "locations": "branch",
    "hours": "hour", "facilities": "facility",
}


def fold_accents(text: str) -> str:
    """Fold Vietnamese and Unicode diacritics to ASCII lowercase."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    return folded.replace("đ", "d")


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold_accents(text))


def detect_query_language(text: str) -> str:
    """Detect whether a query is Vietnamese (with or without diacritics) or English."""
    if _VI_DIACRITIC_RE.search(text):
        return "vi"
    words = set(_words(text))
    if len(_VI_MARKERS & words) >= 2:
        return "vi"
    return "en"


def raw_folded_terms(text: str) -> list[str]:
    """Return accent-folded tokens without cross-lingual translation."""
    return _words(text)


def normalized_terms(text: str) -> list[str]:
    """Return canonicalized English/cross-lingual terms for matching."""
    words = _words(text)
    vietnamese = detect_query_language(text) == "vi" or bool(_VI_MARKERS.intersection(words))
    if vietnamese:
        words = [_VIETNAMESE.get(word, word) for word in words]
    return [_ENGLISH.get(word, word) for word in words if word]


def retrieval_query(text: str) -> str:
    """Normalize common paraphrases before embedding."""
    if {"contraindications", "contraindication", "cure", "cures", "arthritis"}.intersection(_words(text)):
        return text
    if detect_query_language(text) == "vi":
        # Keep the natural folded Vietnamese query alongside canonical English hints
        # so both Vietnamese chunks (keyword/vector) and English chunks can match.
        folded = " ".join(_words(text))
        canonical = " ".join(normalized_terms(text))
        return f"{folded} {canonical}".strip() if canonical else folded
    return " ".join(normalized_terms(text))


def infer_query_categories(text: str) -> list[str]:
    """Infer soft category hints from the customer's question."""
    words = set(_words(text))
    categories: list[str] = []
    if words & {"package", "packages", "weekly", "daily", "makeup", "hold", "goi", "tuan", "hang", "bao", "luu"}:
        categories.append("packages")
    if words & {"cancel", "cancellation", "refund", "otp", "verify", "verification", "loyalty", "point", "points", "tier", "rank", "late", "noshow", "payment", "pay", "huy", "hoan", "diem", "thanh", "toan", "muon", "tre", "chinh", "sach"}:
        categories.extend(["policies", "faq"])
    if words & {"service", "services", "addon", "addons", "course", "courses", "duration", "foot", "shoulder", "neck", "dich", "vu", "lieu", "trinh", "thoi", "luong"}:
        categories.append("services")
    if words & {"branch", "branches", "shop", "shops", "address", "hour", "hours", "facility", "facilities", "room", "chi", "nhanh", "dia", "phong"}:
        categories.append("branches")
    return categories
