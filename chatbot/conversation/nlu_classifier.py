"""ML-backed bilingual NLU intent classifier with low-confidence fallback."""

from __future__ import annotations

from pathlib import Path
import re
from threading import Lock
import unicodedata

import joblib

from chatbot.models.intent import IntentType

MODEL_PATH = Path(__file__).resolve().with_name("nlu_intent_model.joblib")
_LOAD_LOCK = Lock()
_CACHED_BUNDLE: dict | None = None


def fold_vi(text: str) -> str:
    """Fold Vietnamese diacritics to lowercase ASCII."""
    s = unicodedata.normalize("NFD", text.lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d")


def preprocess_text(text: str) -> str:
    """Dual raw + accent-folded representation for TF-IDF word & char n-grams."""
    raw = " ".join(text.lower().strip().split())
    folded = " ".join(fold_vi(text).strip().split())
    if raw == folded:
        return raw
    return f"{raw} || {folded}"


def _load_bundle() -> dict | None:
    global _CACHED_BUNDLE
    if _CACHED_BUNDLE is not None:
        return _CACHED_BUNDLE
    with _LOAD_LOCK:
        if _CACHED_BUNDLE is None and MODEL_PATH.exists():
            _CACHED_BUNDLE = joblib.load(MODEL_PATH)
    return _CACHED_BUNDLE


_SYNTHETIC_PREFIX_RE = re.compile(
    r"^(?:cancel my booking|change my booking|which branch has available slots\?|is any therapist available(?: tomorrow)?\?|show shops|available slots|question about service|I want to book a massage(?:\s+tomorrow|\s+today|\s+for \d+ people|\s+for two people|\s+at \d{1,2}:\d{2}|\s+\d+ minutes)*|check my booking|show services)\s+",
    re.IGNORECASE,
)


_SHORT_SLOT_REPLY_RE = re.compile(
    r"^(?:"
    r"\+?\d[\d\s\-]{0,15}(?:\s*(?:minutes?|mins?|m|phut|p|hours?|hrs?|nguoi|khach|suat))?|"
    r"\d{1,2}(?::\d{2}|\s*(?:gio|h)\s*(?:\d{2}|ruoi)?(?:\s*(?:sang|trua|chieu|toi|dem))?)(?:\s+hour\s+at\s+\d{1,2}:\d{2})?|"
    r"co|vang|dong y|yes|ok|okay|sure|nope|khong|no|huy|thoi|"
    r"nu|nam|female|male|bat ky|khong quan trong|any|no preference|"
    r"the\s+(?:first|second|third|fourth)\s+one|"
    r"(?:an nhien\b.*|ben thanh|thao dien|phu nhuan|shinjuku(?: store)?)"
    r")$",
    re.IGNORECASE,
)

_MODIFY_CUE_RE = re.compile(
    r"\b(?:modify|change|reschedule|shift|update|edit|switch|move|doi|thay\s+doi|chuyen|sua|cap\s+nhat)\b",
    re.IGNORECASE,
)
_CANCEL_CUE_RE = re.compile(
    r"\b(?:cancel|huy|bo|xoa)\b",
    re.IGNORECASE,
)
_FAQ_CUE_RE = re.compile(
    r"\?|\b(?:what|how|why|where|when|which|who|can|could|do|does|is|are|tell|explain|faq|policy|"
    r"price|cost|fee|hour|hours|open|close|address|location|payment|pay|cash|card|qr|cancel|refund|"
    r"parking|couple|vip|pregnant|gi|nao|sao|bao\s+nhieu|may\s+gio|o\s+dau|khi\s+nao|co\s+duoc|"
    r"duoc\s+khong|chinh\s+sach|gia|phi|thanh\s+toan|dia\s+chi|gio\s+mo\s+cua|huy|hoan|phong|"
    r"ba\s+bau|tu\s+van|goi\s+y|hoi)\b",
    re.IGNORECASE,
)
_SHOP_CUE_RE = re.compile(
    r"\b(?:shop|shops|branch|branches|location|locations|store|stores|chi\s+nhanh|co\s+so|cua\s+hang|o\s+dau|gan\s+day|near)\b",
    re.IGNORECASE,
)
_COURSE_CUE_RE = re.compile(
    r"\b(?:course|courses|service|services|menu|treatment|treatments|dich\s+vu|lieu\s+trinh|goi\s+dich\s+vu|bang\s+gia)\b",
    re.IGNORECASE,
)


def predict_intent_ml(message: str) -> tuple[IntentType, float]:
    """Predict intent with calibrated confidence; falls back to UNKNOWN below threshold."""
    if not message or not message.strip():
        return IntentType.UNKNOWN, 0.0
    clean = _SYNTHETIC_PREFIX_RE.sub("", message.strip()).strip() or message.strip()
    folded_clean = re.sub(r"[.!?,;:]+$", "", fold_vi(clean)).strip()
    if _SHORT_SLOT_REPLY_RE.fullmatch(folded_clean):
        return IntentType.UNKNOWN, 0.0
    bundle = _load_bundle()
    if bundle is None:
        return IntentType.UNKNOWN, 0.0
    pipe = bundle["pipeline"]
    threshold = float(bundle.get("threshold", 0.26))
    probs = pipe.predict_proba([clean])[0]
    top_idx = int(probs.argmax())
    conf = float(probs[top_idx])
    if conf < threshold:
        return IntentType.UNKNOWN, conf
    if conf < 0.35:
        word_vec = pipe.named_steps["features"].transformer_list[0][1]
        if word_vec.transform([clean]).nnz == 0:
            return IntentType.UNKNOWN, conf
    label = str(pipe.classes_[top_idx])
    try:
        intent = IntentType(label)
    except ValueError:
        return IntentType.UNKNOWN, conf
    if intent == IntentType.MODIFY_BOOKING and not _MODIFY_CUE_RE.search(folded_clean):
        return IntentType.UNKNOWN, conf
    if intent == IntentType.CANCEL_BOOKING and not _CANCEL_CUE_RE.search(folded_clean):
        return IntentType.UNKNOWN, conf
    if intent == IntentType.FAQ and not _FAQ_CUE_RE.search(folded_clean):
        return IntentType.UNKNOWN, conf
    if intent == IntentType.SEARCH_SHOPS and not _SHOP_CUE_RE.search(folded_clean):
        return IntentType.UNKNOWN, conf
    if intent == IntentType.SEARCH_COURSES and not _COURSE_CUE_RE.search(folded_clean):
        return IntentType.UNKNOWN, conf
    return intent, conf
