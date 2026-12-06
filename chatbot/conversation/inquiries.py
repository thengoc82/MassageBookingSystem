"""Read-only, catalog-backed business inquiries and structured references."""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from chatbot.conversation.booking_details import (
    ambiguous_time_expression,
    extract_booking_details,
    extract_therapist_gender,
    local_today,
)
from chatbot.conversation.catalog import valid_course_options
from chatbot.conversation.language import detect_language, unaccent
from chatbot.conversation.smalltalk import is_late_question
from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.models import (
    GetTherapistProfileRequest,
    GetTherapistsRequest,
    ListTherapistsRequest,
    SearchAvailableSlotsRequest,
    SearchCoursesRequest,
    SearchShopsRequest,
)
from chatbot.models.intent import IntentType
from chatbot.tools.registry import ToolRegistry


@dataclass
class InquiryResult:
    message: str
    data: dict | list | None = None
    success: bool = True


_ORDINALS = {
    "first": 0, "1st": 0, "second": 1, "2nd": 1,
    "third": 2, "3rd": 2, "fourth": 3, "4th": 3,
    "fifth": 4, "5th": 4, "dau tien": 0, "thu hai": 1,
    "thu ba": 2, "thu tu": 3, "thu nam": 4,
}

_SERVICE_WORDS = r"course|courses|service|services|massage|add.on|dich vu|lieu trinh|gia"
_BRANCH_WORDS = r"shops?|stores?|branch(?:es)?|locations?|chi nhanh|cua hang|co so|dia diem|spa"
_RECOMMEND_WORDS = r"recommend|suggest|suitable|looking for|de xuat|goi y|tu van|nen chon|phu hop"


def _branch_aliases(name: str) -> set[str]:
    plain = unaccent(name).strip()
    stripped = re.sub(r"^(?:chi nhanh|co so|cua hang|branch|store)\s+", "", plain)
    aliases = {
        plain,
        stripped,
        re.sub(r"\s+(?:store|shop|branch)$", "", plain),
        re.sub(r"\s+(?:store|shop|branch)$", "", stripped),
    }
    if " - " in plain:
        aliases.add(plain.rsplit(" - ", 1)[1])
    return {alias for alias in aliases if len(alias) >= 4}


def _is_branch_answer(message: str, names: list[str]) -> bool:
    answer = re.sub(r"^(?:chi nhanh|co so|cua hang|branch|store)\s+", "", unaccent(message).strip(" .!?"))
    return any(answer in _branch_aliases(name) for name in names)


def _recommendation_request(text: str) -> bool:
    if re.search(r"\b(?:gia|bao nhieu|price|cost|how much|mo ta|describe|compare|so sanh)\b", text):
        return False
    preference = re.search(r"\b(?:moi|dau|thu gian|nhe nhang|tinh dau|da nong|stress|tired|sore|pain|relax|gentle|oil|hot stone)\b", text)
    asks = re.search(rf"\b(?:{_RECOMMEND_WORDS})\b", text)
    preference_request = preference and re.search(r"\b(?:prefer|want|like|muon|thich)\b", text)
    personal_concern = preference and re.search(r"\b(?:toi|minh|my|i feel|i have)\b", text)
    return bool((asks and (preference or re.search(rf"\b(?:{_SERVICE_WORDS})\b", text)))
                or preference_request or personal_concern)


_STAFF_WORDS = r"(?:therapists?|staff|nhan vien|ky thuat vien|nv|ktv|masseur|masseuse|tho)"


def _staff_filters(text: str) -> dict:
    """Personal-ish things a customer may ask about staff: gender, languages, experience."""
    filters: dict = {}
    if re.search(rf"\b(?:{_STAFF_WORDS}\s+nu|nu\s+{_STAFF_WORDS}|female|women|woman|lady|ladies|co gai|chi gai)\b", text):
        filters["gender"] = "female"
    elif re.search(rf"\b(?:{_STAFF_WORDS}\s+nam|nam\s+{_STAFF_WORDS}|male|men|man)\b(?!\s*(?:nay|ngoai|sau|truoc))", text):
        filters["gender"] = "male"
    languages = {"english": r"tieng anh|english", "japanese": r"tieng nhat|japanese", "korean": r"tieng han|korean",
                 "chinese": r"tieng trung|tieng hoa|chinese|mandarin", "vietnamese": r"tieng viet|vietnamese"}
    for name, pattern in languages.items():
        if re.search(rf"\b(?:{pattern})\b", text):
            filters["language"] = name
    if re.search(r"\b(?:kinh nghiem|experience[d]?|lau nam|senior|gioi nhat|best|top)\b", text):
        filters["experience"] = True
    return filters


def _asks_who_does_service(text: str) -> bool:
    """"Ai làm massage chân?" / "who does foot massage" without saying the word staff."""
    has_service = bool(_concepts(text)) or bool(re.search(r"\b(?:massage|dich vu|lieu trinh|course|service)\b", text))
    return has_service and bool(re.search(
        r"\b(?:ai|nguoi nao|who)\b.{0,25}\b(?:lam|biet|chuyen|gioi|do|does|can|offers?|performs?|specializ\w*)\b", text))


def classify_information(message: str, state: ConversationState) -> IntentType | None:
    """Classify explicit read requests before the booking state consumes them."""
    text = unaccent(message)
    ctx = state.information_context
    if re.fullmatch(r"show(?: me)? shops?", text.strip()):
        return None
    if is_late_question(message):
        return IntentType.POLICY_FAQ
    if state.phase == ConversationPhase.SELECTING_THERAPIST and not re.search(
        r"\b(?:who|what|which|when|where|available|free|schedule|profile|tell me|"
        r"ai|nao|khi nao|ranh|lich lam|thong tin)\b", text
    ):
        return None
    if (ctx.pending_intent and ctx.pending_slot == "shop" and ctx.last_kind == "shop"
            and state.phase not in {ConversationPhase.SEARCHING_SHOPS, ConversationPhase.SEARCHING_COURSES}
            and _is_branch_answer(message, ctx.last_names)):
        return ctx.pending_intent
    if ctx.pending_slot == "branch_detail" and (ctx.shop_id or ctx.last_kind == "shop"):
        if re.search(rf"\b(?:{_SERVICE_WORDS}|menu|bang gia)\b", text):
            return IntentType.COURSE_INQUIRY
        if re.search(r"\b(?:dia chi|o dau|address|location|gio mo cua|gio dong cua|mo cua|dong cua|hours|opening hours|closing hours)\b", text):
            return IntentType.STORE_INQUIRY
    if re.search(r"\b(?:book|reserve|dat lich|dat cho|dat\s+(?:massage|dich vu|lieu trinh|phong)|cancel my|change my|modify my)\b", text) and not (
        re.search(
            r"\b(?:how|can i|policy|quy dinh|co the|lam sao|nhu the nao|co bi|duoc khong|thi sao|late|den muon|di tre|den tre|tre gio|muon gio|cham gio)\b",
            text,
        )
        or re.search(r"\btới\s+(?:muộn|trễ)\b", message.lower())
    ):
        return None
    if re.match(r"^(?:change|select|choose|pick|use|switch|doi|chon|thay doi)\b", text) and not re.search(
        r"\b(?:who|what|which|when|where|how|can i|co the|ai|nao)\b", text
    ):
        return None
    if (
        re.search(r"\b(?:payment|pay|refund|late arrival|walk.in|prepar|cancellation policy|cancel.*policy|"
                  r"package|weekly|daily|loyalty|reward points?|tier|rank|otp|hoat dong nhu the nao|"
                  r"(?:huy|doi)\s+lich.*(?:lam the nao|lam sao|nhu the nao)|"
                  r"thanh toan|den muon|di tre|den tre|tre gio|muon gio|cham gio|"
                  r"khach vang lai|chuan bi|chinh sach|quy dinh|"
                  r"goi|hang tuan|hang ngay|diem thuong|hang thanh vien|xac thuc|bao luu)\b", text)
        or re.search(r"\btới\s+(?:muộn|trễ)\b", message.lower())
        or re.search(r"\b(?:dat lich|dat cho|book)\b.*\b(?:luc|at)\s*\d{1,2}.*\d{1,2}.*\b(?:toi|den|arrive|come)\b", text)
    ):
        return IntentType.POLICY_FAQ
    if re.search(r"\bhow (?:can|do) i book\b", text):
        return None
    if re.search(r"\b(?:how (?:can|do) i book|booking requirements|group booking|couple booking|"
                 r"can i (?:request|choose|select) (?:a |specific |a specific )?therapist|"
                 r"co the chon (?:nhan vien|ky thuat vien)|dat lich nhom)\b", text):
        return IntentType.BOOKING_INQUIRY
    staff = bool(re.search(r"\b(?:therapist|staff|therapists|nhan vien|ky thuat vien)\b", text))
    if _asks_who_does_service(text) and state.phase != ConversationPhase.SELECTING_THERAPIST:
        return IntentType.STAFF_INQUIRY
    available = bool(re.search(r"\b(?:available|free|availability|ranh|trong|con cho)\b", text))
    if staff or (ctx.last_kind == "therapist" and re.search(r"\b(?:which ones|who|they|nhung ai)\b", text)):
        if available or re.search(r"\b(?:which ones|who)\b.*\b(?:today|tomorrow|\d{4}-\d{2}-\d{2})\b", text):
            return IntentType.STAFF_AVAILABILITY_INQUIRY
        if re.search(r"\b(?:schedule|shift|working hours|lich lam|ca lam)\b", text):
            return IntentType.SCHEDULE_INQUIRY
        if re.search(r"\b(?:who|what|which|tell me|list|show|profile|about|ai|nao|thong tin|xem|liet ke)\b", text):
            return IntentType.STAFF_INQUIRY
        if _staff_filters(text) or _concepts(text) or re.search(r"\b(?:any|co|do you have|have|con)\b", text):
            return IntentType.STAFF_INQUIRY
        return None
    if re.search(r"\bwhat time\b.*\b(?:open|close)\b", text):
        return IntentType.STORE_INQUIRY
    if re.search(r"\b(?:near me|nearest|closest|gan toi|gan nhat)\b", text):
        return IntentType.STORE_INQUIRY
    if re.search(r"\b(?:available slots?|free slots?|what times?|when can i|lich trong|gio trong)\b", text):
        return IntentType.SCHEDULE_INQUIRY
    if re.search(r"\b(?:mo cua may gio|mo cua luc nao|mo cua khi nao|gio mo cua|gio dong cua|"
                 r"opening hours|closing hours|when do (?:you|they) open|what time (?:do|does).*(?:open|close)|"
                 r"dia chi o dau|what is (?:its|the) address)\b", text):
        return IntentType.STORE_INQUIRY
    if re.search(r"\b(?:available|availability|con cho|trong)\b", text) and re.search(
        r"\b(?:course|service|massage|dich vu|lieu trinh)\b", text
    ) and _date_from_message(message):
        return IntentType.SCHEDULE_INQUIRY
    if _recommendation_request(text):
        return IntentType.COURSE_RECOMMENDATION
    if re.search(r"\b(?:compare|so sanh)\b", text) and not re.search(r"\b(?:course|service|massage|dich vu|lieu trinh)\b", text):
        return IntentType.STORE_INQUIRY
    if re.search(r"\b(?:tell me about|where is|thong tin ve|info(?:rmation)? about)\b", text) and not re.search(r"\b(?:course|service|massage|therapist|staff|dich vu|lieu trinh|nhan vien|ky thuat vien)\b", text):
        return IntentType.STORE_INQUIRY
    if re.search(rf"\b(?:{_SERVICE_WORDS})\b", text) and re.search(
        r"\b(?:what|which|how much|price|cost|compare|difference|describe|about|offer|available|"
        r"bao nhieu|gia|so sanh|khac|co nhung|co dich vu|dich vu gi|xem|liet ke|mo ta|nao|gi)\b", text
    ):
        if text.startswith("what is ") and state.phase == ConversationPhase.SEARCHING_COURSES and ctx.last_kind != "course":
            return None
        return IntentType.COURSE_INQUIRY
    if (re.search(rf"\b(?:{_SERVICE_WORDS})\b", text)
            and state.phase != ConversationPhase.SEARCHING_COURSES
            and (re.search(rf"\b(?:o|tai|cua|at|in|from|for|o do|tai day|{_BRANCH_WORDS})\b", text)
                 or text.strip(" .!?") in {"dich vu", "service", "services", "bang gia", "menu"})):
        return IntentType.COURSE_INQUIRY
    if re.search(rf"\b(?:{_BRANCH_WORDS}|dia chi)\b", text):
        if re.search(r"\b(?:where|address|hours|open|close|compare|which|what|tell me|list|show|dia chi|"
                     r"o dau|gio mo|gio dong|so sanh|nhung|xem|nao|co|con|bao nhieu|how many|are there|do you have)\b", text):
            return IntentType.STORE_INQUIRY
    if ctx.last_kind == "shop" and re.search(r"\b(?:its|their|opening hours|closing|address|where|what about|gio mo|gio dong|dia chi|co so do|chi nhanh do|cua hang do)\b", text):
        return IntentType.STORE_INQUIRY
    if (ctx.last_kind == "shop" and state.phase != ConversationPhase.SEARCHING_SHOPS
            and _is_branch_answer(message, ctx.last_names)):
        return IntentType.STORE_INQUIRY
    if re.search(r"\b(?:course|courses|service|services|massage|add.on|dich vu|lieu trinh|gia)\b", text):
        if text.startswith("what is ") and state.phase == ConversationPhase.SEARCHING_COURSES and ctx.last_kind != "course":
            return None
        if re.search(r"\b(?:what|which|how much|price|cost|compare|difference|describe|about|offer|available|"
                     r"bao nhieu|gia|so sanh|khac|co nhung|xem|liet ke|mo ta|nao|more details|chi tiet)\b", text):
            return IntentType.COURSE_INQUIRY
    if (ctx.last_kind == "course" and state.phase != ConversationPhase.SEARCHING_COURSES
            and any(text.strip(" .!?") == unaccent(name) for name in ctx.last_names)):
        return IntentType.COURSE_INQUIRY
    if ctx.last_kind == "course" and re.search(r"\b(?:second|first|third|fourth|fifth|it|that one|these two|both|"
                                               r"how much|price|difference|thu hai|thu ba|gia|bao nhieu)\b", text):
        return IntentType.COURSE_INQUIRY
    if ctx.faq_topic and re.search(r"\b(?:what about (?:that|it)|and (?:that|it)|does (?:that|it)|con .*thi sao)\b", text):
        return IntentType.GENERAL_FAQ
    if re.search(r"\b(?:opening hours|closing time|what time.*(?:open|close)|gio mo cua|gio dong cua|mo cua may gio)\b", text):
        return IntentType.STORE_INQUIRY
    return None


def _index(message: str) -> int | None:
    text = unaccent(message)
    for word, index in _ORDINALS.items():
        if re.search(rf"\b{re.escape(word)}\b", text):
            return index
    return None


def _mentioned(message: str, items: list, name_attr: str) -> list:
    text = unaccent(message)
    matches = []
    for item in items:
        name = unaccent(getattr(item, name_attr))
        aliases = _branch_aliases(name) if name_attr == "shopName" else {name}
        if any(re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", text) for alias in aliases):
            matches.append(item)
    return matches


def _reference(message: str, items: list, id_attr: str, selected_id: int | None,
               last_ids: list[int], kind_matches: bool) -> object | None:
    ordinal = _index(message)
    if ordinal is not None and kind_matches and ordinal < len(last_ids):
        return next((item for item in items if getattr(item, id_attr) == last_ids[ordinal]), None)
    if selected_id is not None:
        return next((item for item in items if getattr(item, id_attr) == selected_id), None)
    return None


def _date_from_message(message: str) -> str | None:
    parsed = extract_booking_details(message).get("date")
    if isinstance(parsed, str):
        return parsed
    month = re.search(r"\b(december|january|february|march|april|may|june|july|august|september|october|november)\s+(\d{1,2})(?:,?\s+(\d{4}))?\b", message.casefold())
    if month:
        month_number = list(("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")).index(month.group(1)) + 1
        year = int(month.group(3)) if month.group(3) else local_today().year
        try:
            day = date(year, month_number, int(month.group(2)))
            if not month.group(3) and day < local_today():
                day = date(year + 1, month_number, int(month.group(2)))
            return day.isoformat()
        except ValueError:
            return None
    return None


def _options(course):
    """Use the same published, bookable options for every inquiry view."""
    return sorted(valid_course_options(course), key=lambda option: (option.duration, option.price))


def _money(price: int) -> str:
    return f"{price:,} VND"


def _unknown_shop_reference(message: str) -> bool:
    match = re.search(r"\b(?:at|o)\s+([^?.!]+)", unaccent(message))
    if not match:
        return False
    reference = match.group(1).strip()
    return not bool(re.match(r"^(?:this|that|the|current|here|day|do|chi nhanh|co so|cua hang)\b", reference))


def _shop_detail_kind(message: str) -> str | None:
    text = unaccent(message)
    if re.search(r"\b(?:opening hours|closing hours|opening time|closing time|open|close|hours|"
                 r"mo cua|dong cua|gio mo|gio dong)\b", text):
        return "hours"
    if re.search(r"\b(?:address|location|dia chi|o dau)\b", text):
        return "address"
    return None


def _catalog_rows(courses, *, prices: bool, vi: bool) -> list[str]:
    rows = []
    for course in courses:
        options = "; ".join(f"{option.duration} {'phút' if vi else 'min'}: {_money(option.price)}"
                            for option in _options(course))
        if prices:
            rows.append(f"| {course.courseName} | {options} |")
        else:
            rows.append(f"- {course.courseName} — {options}")
    return rows


def service_concepts(value: str) -> set[str]:
    """Normalize customer preferences and authored catalog text, without service-specific rules."""
    text = " ".join(re.findall(r"\w+", unaccent(value)))
    concepts = set()
    groups = {
        "back": ("lung", "back"), "foot": ("chan", "foot", "feet"),
        "fullbody": ("toan than", "full body", "whole body"),
        "oil": ("tinh dau", "essential oil", "aromatherapy", "oil"),
        "gentle": ("nhe nhang", "gentle", "light pressure", "soft"),
        "relax": ("thu gian", "relax", "unwind", "stress"),
        "stone": ("da nong", "hot stone"),
        "neck": ("co vai gay", "neck", "shoulder"),
    }
    for concept, words in groups.items():
        if any(re.search(rf"\b{re.escape(word)}\b", text) for word in words):
            concepts.add(concept)
    return concepts


def _concepts(value: str) -> set[str]:
    """Compatibility alias for internal inquiry callers."""
    return service_concepts(value)


def _unsafe_medical_claim(value: str) -> bool:
    return bool(re.search(r"\b(?:treat\w*|cure(?:s|d)?|curing|prevent\w*|heal(?:s|ed|ing)?|diagnos\w*|dieu tri|chua benh|ngan ngua)\b", unaccent(value)))


def _serious_pain(message: str) -> bool:
    text = unaccent(message)
    pain = re.search(r"\b(?:dau|moi|pain|ache|sore|injury)\b", text)
    ongoing_or_severe = re.search(r"\b(?:keo dai|dai dang|du doi|nghiem trong|lien tuc|dau nhieu|persistent|severe|constant|intense|serious)\b", text)
    return bool(pain and ongoing_or_severe)


class InformationAssistant:
    def __init__(self, tools: ToolRegistry, locale: str = "en"):
        self.tools = tools
        self.locale = locale

    async def answer(self, intent: IntentType, message: str, state: ConversationState) -> InquiryResult:
        if intent == IntentType.BOOKING_INQUIRY:
            return InquiryResult("To book, choose a branch, bookable main course, duration, date, time, and guest count. A group needs enough available staff and beds. A specific therapist can be requested for one guest when offered for that slot. A booking is created only after you confirm and Flask accepts it.")
        if intent == IntentType.SCHEDULE_INQUIRY and not re.search(r"\b(?:therapist|staff|nhan vien|ky thuat vien)\b", unaccent(message)):
            return await self._slots(message, state)
        if intent == IntentType.STORE_INQUIRY:
            return await self._shops(message, state)
        if intent == IntentType.COURSE_INQUIRY:
            return await self._courses(message, state)
        if intent == IntentType.COURSE_RECOMMENDATION:
            return await self._recommend(message, state)
        if intent in {IntentType.STAFF_INQUIRY, IntentType.STAFF_AVAILABILITY_INQUIRY, IntentType.SCHEDULE_INQUIRY}:
            return await self._staff(message, state, availability=intent != IntentType.STAFF_INQUIRY)
        return InquiryResult("I couldn't identify that information request.", success=False)

    async def _shop_list(self):
        result = await self.tools.get("searchShops").execute(SearchShopsRequest())
        if not result.success:
            raise ValueError("shop lookup failed")
        return result.data

    async def _shops(self, message: str, state: ConversationState) -> InquiryResult:
        shops = await self._shop_list()
        vi = (detect_language(message) or self.locale) == "vi"
        if not shops:
            return InquiryResult("Hiện không có chi nhánh đang mở." if vi else "I couldn't find any currently open branches.")
        ctx = state.information_context
        branch_reply = (ctx.pending_intent == IntentType.STORE_INQUIRY and ctx.pending_slot == "shop"
                        and _is_branch_answer(message, ctx.last_names))
        detail_kind = _shop_detail_kind(ctx.pending_message if branch_reply and ctx.pending_message else message)
        mentioned = _mentioned(message, shops, "shopName")
        if not mentioned:
            referenced = _reference(message, shops, "shopId", ctx.shop_id or state.booking_context.shop_id,
                                    ctx.last_ids, ctx.last_kind == "shop")
            if referenced and (detail_kind or _index(message) is not None or re.search(r"\b(?:its|that|their|co so do|chi nhanh do|cua hang do)\b", unaccent(message))):
                mentioned = [referenced]
        if not mentioned and re.search(r"\b(?:where is|dia chi)\b", unaccent(message)) and re.search(
            r"\b(?:shop|store|branch|chi nhanh|cua hang)\b", unaccent(message)
        ) and len(shops) > 1:
            return InquiryResult("I couldn't identify that branch. Available branches: " + ", ".join(s.shopName for s in shops))
        compare = bool(re.search(r"\b(?:compare|difference|so sanh|khac nhau)\b", unaccent(message)))
        selected = mentioned if compare else mentioned[:1]
        if compare and len(selected) < 2:
            return InquiryResult("Which two branches would you like to compare? " + ", ".join(s.shopName for s in shops))
        if not selected:
            ctx.last_kind, ctx.last_ids = "shop", [s.shopId for s in shops]
            ctx.last_names = [s.shopName for s in shops]
            if detail_kind:
                ctx.pending_intent = IntentType.STORE_INQUIRY
                ctx.pending_slot = "shop"
                ctx.pending_message = message
                ctx.last_requested_information = detail_kind
                names = ", ".join(s.shopName for s in shops)
                return InquiryResult(("Bạn muốn hỏi chi nhánh nào? " if vi else "Which branch do you mean? ") + names)
            ctx.pending_intent = ctx.pending_slot = ctx.pending_message = None
            intro = (("Tôi có thể liệt kê địa chỉ, nhưng chưa biết chi nhánh nào gần bạn nhất khi chưa có vị trí của bạn.\n"
                      if vi else "I can show branch addresses, but I can't verify which is nearest without your location.\n")
                     if re.search(r"\b(?:near me|nearest|closest|gan toi|gan nhat)\b", unaccent(message)) else "")
            count = ((f"Có {len(shops)} chi nhánh đang mở.\n" if vi else f"{len(shops)} branches are open.\n")
                     if re.search(r"\b(?:bao nhieu|how many)\b", unaccent(message)) else "")
            heading = "Các chi nhánh đang mở:\n" if vi else "Our open branches:\n"
            return InquiryResult(intro + count + heading + "\n".join(
                f"{i}. {s.shopName}: {s.address}; {s.openTime:%H:%M}–{s.closeTime:%H:%M}"
                for i, s in enumerate(shops, 1)), [s.model_dump(mode="json") for s in shops])
        if ctx.shop_id != selected[0].shopId:
            ctx.course_id = None
            ctx.therapist_id = None
            ctx.awaiting_booking_course = False
        ctx.shop_id = selected[0].shopId
        ctx.shop_name = selected[0].shopName
        ctx.last_kind, ctx.last_ids = "shop", [s.shopId for s in selected]
        ctx.last_names = [s.shopName for s in selected]
        if (not compare and detail_kind is None
                and re.search(r"\b(?:thong tin ve|info(?:rmation)? about|tell me about)\b", unaccent(message))):
            ctx.pending_intent = IntentType.STORE_INQUIRY
            ctx.pending_slot = "branch_detail"
            ctx.pending_message = message
            return InquiryResult(
                f"Bạn muốn hỏi về địa chỉ, giờ mở cửa hay dịch vụ của {selected[0].shopName}?"
                if vi
                else f"Would you like the address, opening hours, or services for {selected[0].shopName}?"
            )
        ctx.pending_intent = ctx.pending_slot = ctx.pending_message = None
        ctx.last_requested_information = detail_kind
        if detail_kind == "hours":
            lines = [f"{s.shopName}: {'mở cửa' if vi else 'open'} {s.openTime:%H:%M}–{s.closeTime:%H:%M}"
                     for s in selected]
        elif detail_kind == "address":
            lines = [f"{s.shopName}: {s.address}" for s in selected]
        else:
            lines = [f"{s.shopName}: {s.address}; {'mở cửa' if vi else 'open'} {s.openTime:%H:%M}–{s.closeTime:%H:%M}"
                     + (f". {s.description}" if s.description else "") for s in selected]
        if compare:
            for index, shop in enumerate(selected):
                catalog = await self.tools.get("searchCourses").execute(SearchCoursesRequest(shopId=shop.shopId))
                if not catalog.success:
                    raise ValueError("catalog lookup failed")
                services = ", ".join(
                    c.courseName + " (" + ", ".join(
                        f"{o.duration} min {o.price:,}đ"
                        for o in (c.durations or ([c] if c.duration is not None and c.price is not None else []))
                    ) + ")" for c in catalog.data
                )
                lines[index] += f". {'Dịch vụ' if vi else 'Services'}: {services or ('chưa có' if vi else 'none listed')}"
        return InquiryResult("\n".join(lines), [s.model_dump(mode="json") for s in selected])

    async def _courses(self, message: str, state: ConversationState) -> InquiryResult:
        shops = await self._shop_list()
        vi = (detect_language(message) or self.locale) == "vi"
        if not shops:
            return InquiryResult("Hiện chưa có chi nhánh hoặc dịch vụ nào được công bố." if vi else
                                 "No open branches or services are currently listed.")
        ctx = state.information_context
        ctx.awaiting_booking_course = False
        branch_reply = (ctx.pending_intent == IntentType.COURSE_INQUIRY and ctx.pending_slot == "shop"
                        and _is_branch_answer(message, ctx.last_names))
        query_message = ctx.pending_message if branch_reply and ctx.pending_message else message
        named_shops = _mentioned(message, shops, "shopName")
        if not named_shops and _unknown_shop_reference(message):
            names = ", ".join(s.shopName for s in shops)
            return InquiryResult(("Bạn muốn hỏi chi nhánh nào? Các chi nhánh hiện có: " if vi else
                                  "Which shop do you mean? Available shops: ") + names)
        selected_shop = named_shops[0] if named_shops else next(
            (s for s in shops if s.shopId == (ctx.shop_id or state.booking_context.shop_id)), None)
        if selected_shop is None and len(shops) == 1:
            selected_shop = shops[0]
        bare_service_word = unaccent(query_message).strip(" .!?") in {"dich vu", "service", "services", "bang gia", "menu"}
        addons_only_early = bool(re.search(r"\b(?:add.on|bo sung|kem theo)\b", unaccent(query_message)))
        if (selected_shop is None and len(shops) > 1 and not bare_service_word
                and not re.search(r"\b(?:chi nhanh|cua hang|co so|branch|shop|store|gia|bao nhieu|price|cost|how much)\b", unaccent(query_message))):
            lines = []
            groups = (("addon", "Dịch vụ bổ sung" if vi else "Add-ons"),) if addons_only_early else (
                ("main", "Dịch vụ chính" if vi else "Main services"),
                ("addon", "Dịch vụ bổ sung" if vi else "Add-ons"),
            )
            for shop in shops:
                result = await self.tools.get("searchCourses").execute(SearchCoursesRequest(shopId=shop.shopId))
                if not result.success:
                    raise ValueError("catalog lookup failed")
                courses = [course for course in result.data if _options(course)]
                if not courses:
                    continue
                shop_lines = []
                for kind, heading in groups:
                    group = [course for course in courses if course.courseType == kind]
                    if group:
                        shop_lines.append(f"{heading}:")
                        shop_lines.extend(_catalog_rows(group, prices=True if addons_only_early else False, vi=vi))
                if shop_lines:
                    lines.append(f"**{shop.shopName}**")
                    lines.extend(shop_lines)
                    lines.append("")
            ctx.pending_intent = ctx.pending_slot = ctx.pending_message = None
            return InquiryResult("\n".join(lines).strip() if lines else
                                 ("Hiện chưa có dịch vụ nào có thể đặt." if vi else "No bookable services are listed."))
        if not selected_shop and len(shops) > 1:
            names = ", ".join(s.shopName for s in shops)
            ctx.pending_intent = IntentType.COURSE_INQUIRY
            ctx.pending_slot = "shop"
            ctx.pending_message = query_message
            ctx.last_kind, ctx.last_ids = "shop", [s.shopId for s in shops]
            ctx.last_names = [s.shopName for s in shops]
            return InquiryResult((f"Bạn muốn xem dịch vụ tại chi nhánh nào? {names}"
                                  if vi else f"Which branch's services would you like? {names}"))
        if selected_shop and ctx.shop_id != selected_shop.shopId:
            ctx.course_id = None
        target_shops = [selected_shop] if selected_shop else shops
        catalog = []
        for shop in target_shops:
            result = await self.tools.get("searchCourses").execute(SearchCoursesRequest(shopId=shop.shopId))
            if not result.success:
                raise ValueError("catalog lookup failed")
            catalog.extend((shop, c) for c in result.data)
        ctx.pending_intent = ctx.pending_slot = ctx.pending_message = None
        if not catalog:
            return InquiryResult("Hiện chi nhánh này chưa có dịch vụ nào được mở đặt." if vi
                                 else "No bookable courses are currently listed for that branch.")
        courses = [c for _, c in catalog]
        named = _mentioned(query_message, courses, "courseName")
        ordinal = _index(query_message)
        if not named and ordinal is not None and ctx.last_kind == "course" and ordinal < len(ctx.last_ids):
            named = [c for c in courses if c.courseId == ctx.last_ids[ordinal]]
        if not named and ctx.course_id and re.search(r"\b(?:it|that one|its|how much|price|gia|bao nhieu)\b", unaccent(message)):
            named = [c for c in courses if c.courseId == ctx.course_id]
        if not named and ctx.course_name and re.search(r"\b(?:this service|that service|dich vu nay|dich vu do)\b", unaccent(message)):
            named = [c for c in courses if unaccent(c.courseName) == unaccent(ctx.course_name)]
        text = unaccent(query_message)
        wants_price = bool(re.search(r"\b(?:gia|bao nhieu|price|cost|how much|rates?)\b", text))
        wants_description = bool(re.search(r"\b(?:mo ta|description|describe|tell me about|thong tin|la gi|more details|chi tiet|xem them)\b", text))
        wants_compare = bool(re.search(r"\b(?:compare|difference|these two|so sanh|khac nhau)\b", text))
        bare_selection = bool(ctx.last_kind == "course" and any(text.strip(" .!?") == unaccent(name) for name in ctx.last_names))
        wants_price = wants_price or bare_selection
        addons_only = bool(re.search(r"\b(?:add.on|bo sung|kem theo)\b", text))
        if not named and (wants_description or re.search(r"\b(?:how much is|price of|cost of|does .+ offer)\b", text)):
            return InquiryResult("I couldn't verify that course in the current branch catalog.")
        if wants_compare and len(named) < 2:
            if ctx.last_kind == "course" and len(ctx.last_ids) == 2:
                named = [c for c in courses if c.courseId in ctx.last_ids]
            else:
                return InquiryResult("Which two courses would you like to compare?")
        chosen = [(s, c) for s, c in catalog if c in named] if named else catalog
        if addons_only and not named:
            chosen = [(s, c) for s, c in chosen if c.courseType == "addon"]
        if named and not chosen:
            return InquiryResult("I couldn't verify that course in the current branch catalog.")
        requested_duration = extract_booking_details(query_message).get("duration")
        ctx.last_requested_information = "prices" if wants_price else "services"
        if not chosen:
            return InquiryResult("Hiện chi nhánh này không có dịch vụ bổ sung có thể đặt." if vi else "No bookable add-ons are listed for this branch.")
        shop_name = selected_shop.shopName if selected_shop else chosen[0][0].shopName
        main = [c for _, c in chosen if c.courseType != "addon"]
        addons = [c for _, c in chosen if c.courseType == "addon"]
        if wants_compare:
            heading = "| Dịch vụ | Giá từ | Thời lượng |" if vi else "| Service | From | Durations |"
            lines = [heading, "| --- | --- | --- |"]
            for _, course in chosen:
                options = _options(course)
                price = _money(min(o.price for o in options)) if options else ("Chưa có giá" if vi else "Price unavailable")
                durations = ", ".join(f"{o.duration} {'phút' if vi else 'min'}" for o in options) or "—"
                lines.append(f"| {course.courseName} | {price} | {durations} |")
        elif named and requested_duration is not None:
            lines = []
            for _, course in chosen:
                options = [o for o in _options(course) if o.duration == requested_duration]
                if options:
                    lines.append(f"{course.courseName}, {requested_duration} {'phút' if vi else 'min'}: " + ", ".join(_money(o.price) for o in options))
                else:
                    lines.append(f"{course.courseName}: {requested_duration} {'phút chưa có trong bảng giá.' if vi else 'min is not listed.'}")
        elif named and wants_description:
            lines = [f"**{c.courseName}**: " +
                     (c.description if c.description and not _unsafe_medical_claim(c.description) else
                      ("Chưa có mô tả phù hợp để cung cấp." if vi else "No suitable description is available."))
                     for _, c in chosen]
        elif named and wants_price:
            lines = []
            for _, course in chosen:
                options = _options(course)
                lines.append(f"**{course.courseName}**" + (f" tại {shop_name}" if vi else f" at {shop_name}"))
                lines.extend(f"- {o.duration} {'phút' if vi else 'min'}: {_money(o.price)}" for o in options)
                if not options:
                    lines.append("Chưa có giá được công bố." if vi else "No current price is published.")
                if course.courseType == "addon":
                    lines.append("Dịch vụ bổ sung đặt kèm dịch vụ chính." if vi else "Add-ons accompany a main service.")
        else:
            heading = ("Bảng giá dịch vụ" if wants_price else "Dịch vụ") if vi else ("Service prices" if wants_price else "Services")
            lines = [f"**{heading} {'tại' if vi else 'at'} {shop_name}**"]
            if main:
                if wants_price:
                    lines += ["", "| Dịch vụ | Thời lượng và giá |" if vi else "| Service | Durations and prices |", "| --- | --- |"]
                lines += _catalog_rows(main, prices=wants_price, vi=vi)
            if addons:
                lines += ["", "**Dịch vụ bổ sung (đặt kèm dịch vụ chính)**" if vi else "**Add-ons (with a main service)**"]
                if wants_price:
                    lines += ["", "| Dịch vụ | Thời lượng và giá |" if vi else "| Service | Durations and prices |", "| --- | --- |"]
                else:
                    lines.append("")
                lines += _catalog_rows(addons, prices=wants_price, vi=vi)
            if wants_price:
                lines += ["", "Bạn muốn xem chi tiết giá của dịch vụ nào?" if vi else "Which service's full prices would you like to see?"]
        ctx.last_kind, ctx.last_ids = "course", [c.courseId for _, c in chosen]
        ctx.last_names = [c.courseName for _, c in chosen]
        if selected_shop:
            ctx.shop_id = selected_shop.shopId
            ctx.shop_name = selected_shop.shopName
        if len(chosen) == 1:
            ctx.course_id = chosen[0][1].courseId
            ctx.course_name = chosen[0][1].courseName
        else:
            ctx.course_id = None
            ctx.course_name = None
        return InquiryResult("\n".join(lines), [
            {"shopId": s.shopId, **c.model_dump(mode="json")} for s, c in chosen
        ])

    async def _recommend(self, message: str, state: ConversationState) -> InquiryResult:
        shops = await self._shop_list()
        ctx = state.information_context
        original_request = ctx.recommendation_request
        branch_reply = bool(ctx.pending_intent == IntentType.COURSE_RECOMMENDATION
                            and ctx.pending_slot == "shop" and original_request
                            and _is_branch_answer(message, ctx.last_names))
        preference_message = (original_request if (branch_reply or
                              (original_request and not _concepts(message))) else message)
        vi = (detect_language(message) or self.locale) == "vi"
        if _serious_pain(preference_message):
            ctx.recommendation_request = None
            ctx.pending_intent = ctx.pending_slot = ctx.pending_message = None
            return InquiryResult(
                "Nếu tình trạng đau hoặc mỏi kéo dài hay nghiêm trọng, bạn nên trao đổi với chuyên gia y tế có chuyên môn trước khi cân nhắc massage." if vi else
                "For persistent or severe pain, please consult a qualified healthcare professional before considering massage."
            )
        if not shops:
            return InquiryResult("Hiện chưa có chi nhánh hoặc dịch vụ nào để gợi ý." if vi else
                                 "No open branches or services are available to recommend.")
        ctx.awaiting_booking_course = False
        named_shops = _mentioned(message, shops, "shopName")
        if not named_shops and _unknown_shop_reference(message):
            ctx.recommendation_request = preference_message
            ctx.pending_intent = IntentType.COURSE_RECOMMENDATION
            ctx.pending_slot = "shop"
            ctx.pending_message = preference_message
            ctx.last_kind, ctx.last_ids = "shop", [s.shopId for s in shops]
            ctx.last_names = [s.shopName for s in shops]
            return InquiryResult("Bạn muốn hỏi chi nhánh nào? " + ", ".join(s.shopName for s in shops)
                                 if vi else "Which branch do you mean? " + ", ".join(s.shopName for s in shops))
        shop = named_shops[0] if named_shops else next(
            (s for s in shops if s.shopId == (ctx.shop_id or state.booking_context.shop_id)), None)
        if shop is None and len(shops) == 1:
            shop = shops[0]
        if not shop:
            names = ", ".join(s.shopName for s in shops)
            ctx.recommendation_request = preference_message
            ctx.pending_intent = IntentType.COURSE_RECOMMENDATION
            ctx.pending_slot = "shop"
            ctx.pending_message = preference_message
            ctx.last_kind, ctx.last_ids = "shop", [s.shopId for s in shops]
            ctx.last_names = [s.shopName for s in shops]
            return InquiryResult((f"Bạn muốn được gợi ý dịch vụ tại chi nhánh nào? {names}"
                                  if vi else f"Which branch should I check for recommendations? {names}"))
        result = await self.tools.get("searchCourses").execute(SearchCoursesRequest(shopId=shop.shopId))
        if not result.success:
            raise ValueError("catalog lookup failed")
        ctx.recommendation_request = preference_message
        ctx.pending_intent = ctx.pending_slot = ctx.pending_message = None
        ctx.last_requested_information = "services"
        courses = [c for c in result.data if c.courseType == "main" and _options(c)]
        ctx.shop_id = shop.shopId
        ctx.shop_name = shop.shopName
        if not courses:
            return InquiryResult("Hiện chưa có dịch vụ chính để gợi ý tại chi nhánh này." if vi else "No main services are listed for this branch.")
        wanted = _concepts(preference_message)
        named = _mentioned(preference_message, courses, "courseName")
        if re.search(r"\bmassage\b", unaccent(preference_message)) and not named:
            massage_courses = [c for c in courses if "massage" in unaccent(c.courseName)]
            if massage_courses:
                courses = massage_courses
        scored = []
        for course in courses:
            if _unsafe_medical_claim(course.courseName) or _unsafe_medical_claim(course.description or ""):
                continue
            name_hits = wanted & _concepts(course.courseName)
            description_hits = wanted & _concepts(course.description or "")
            if course in named or description_hits or name_hits:
                score = len(description_hits) * 2 + len(name_hits) + (3 if course in named else 0)
                if wanted == {"relax"} and "fullbody" in _concepts(course.courseName):
                    score += 2
                scored.append((score, course))
        scored.sort(key=lambda pair: (-pair[0], pair[1].courseName))
        if not scored:
            missing = all(not c.description for c in courses)
            if vi:
                msg = ("Chưa có mô tả dịch vụ được công bố tại chi nhánh này. " if missing else
                       "Tôi chưa tìm thấy dịch vụ có mô tả phù hợp với sở thích bạn nêu. ")
                return InquiryResult(msg + "Bạn thích kiểu massage nào, ví dụ nhẹ nhàng, chân, tinh dầu hay đá nóng?")
            msg = ("Service descriptions are not published for this branch. " if missing else
                   "I couldn't match that preference to the published service details. ")
            return InquiryResult(msg + "What style do you prefer, such as gentle, foot, oil, or hot stone massage?")
        recommended = [course for score, course in scored[:2] if score == scored[0][0]]
        ctx.last_kind, ctx.last_ids = "course", [c.courseId for c in recommended]
        ctx.last_names = [c.courseName for c in recommended]
        if len(recommended) == 1:
            ctx.course_id, ctx.course_name = recommended[0].courseId, recommended[0].courseName
        else:
            ctx.course_id = ctx.course_name = None
        lines = [f"**{'Gợi ý tại' if vi else 'Suggestions at'} {shop.shopName}**"]
        for course in recommended:
            reason = (course.description if course.description else
                      ("Tên dịch vụ phù hợp với sở thích bạn nêu; chưa có mô tả được công bố." if vi else
                       "The service name matches your preference; no description is published."))
            lines.append(f"- **{course.courseName}**: {'Phù hợp với mong muốn bạn nêu vì ' if vi else 'This matches your preference because '}{reason}")
            lines.append("  " + ", ".join(f"{o.duration} {'phút' if vi else 'min'}: {_money(o.price)}" for o in _options(course)))
        if re.search(r"\b(?:moi|dau|pain|sore|injury)\b", unaccent(preference_message)):
            lines.append("Đây là gợi ý thư giãn, không phải tư vấn y tế." if vi else
                         "These are relaxation suggestions, not medical advice.")
        lines.append("Bạn muốn xem thêm chi tiết hay đặt lịch dịch vụ nào?" if vi else
                     "Would you like more details or to book one of these services?")
        return InquiryResult("\n".join(lines), [c.model_dump(mode="json") for c in recommended])

    @staticmethod
    def _is_qualified_for(profile, matched_courses: list) -> bool:
        """Check actual service qualifications from courseIds or stored specialties."""
        if not matched_courses:
            return True
        if profile.courseIds:
            return any(c.courseId in profile.courseIds for c in matched_courses)
        specialties = unaccent(profile.specialties or "")
        if not specialties:
            return False
        for course in matched_courses:
            cname = unaccent(course.courseName)
            if cname and cname in specialties:
                return True
            c_concepts = service_concepts(course.courseName)
            s_concepts = service_concepts(profile.specialties or "")
            if c_concepts and (c_concepts & s_concepts):
                return True
        return False

    async def _staff_search(self, message: str, state: ConversationState, shops: list,
                            named_shops: list, filters: dict) -> InquiryResult | None:
        """Who does a service / which staff are female, speak English, or most experienced.

        Answers from live therapist profiles (course ids, gender, languages, experience), so it
        stays correct when the roster changes. Returns None to let the single-therapist flow run.
        """
        ctx = state.information_context
        text = unaccent(message)
        vi = (detect_language(message) or self.locale) == "vi"
        current = next((s for s in shops if s.shopId == (ctx.shop_id or state.booking_context.shop_id)), None)
        targets = named_shops or ([current] if current else shops)
        wanted = _concepts(text)
        name_query = re.sub(r"\b(?:ngay mai|sang mai|chieu mai)\b", "", text)
        gender_words = {"female": ("female", "f", "nu", "woman"), "male": ("male", "m", "nam", "man")}
        language_words = {"english": ("english", "anh"), "japanese": ("japan", "nhat"), "korean": ("korea", "han"),
                          "chinese": ("chin", "trung", "hoa", "mandarin"), "vietnamese": ("viet",)}
        sections: list[str] = []
        shown_ids: list[int] = []
        asked_course = ""
        for shop in targets:
            listed = await self.tools.get("listTherapists").execute(ListTherapistsRequest(shopId=shop.shopId))
            if not listed.success:
                raise ValueError("staff lookup failed")
            staff = list(listed.data)
            if _mentioned(name_query, staff, "name"):
                return None
            course_ids: set[int] | None = None
            if wanted or re.search(r"\b(?:massage|dich vu|lieu trinh|course|service)\b", text):
                catalog = await self.tools.get("searchCourses").execute(SearchCoursesRequest(shopId=shop.shopId))
                if not catalog.success:
                    raise ValueError("catalog lookup failed")
                matched = _mentioned(message, catalog.data, "courseName")
                if not matched and wanted:
                    matched = [c for c in catalog.data if wanted & _concepts(c.courseName)]
                if matched:
                    course_ids = {c.courseId for c in matched}
                    asked_course = asked_course or matched[0].courseName
                elif wanted:
                    continue  # this branch has no such service
            if course_ids is not None:
                staff = [p for p in staff if course_ids & set(p.courseIds)
                         or (wanted and wanted & _concepts(p.specialties or ""))]
            if "gender" in filters:
                keys = gender_words[filters["gender"]]
                staff = [p for p in staff if (p.gender or "").strip().casefold() in keys]
            if "language" in filters:
                keys = language_words[filters["language"]]
                staff = [p for p in staff if any(k in unaccent(p.languages or "") for k in keys)]
            if filters.get("experience"):
                staff = sorted((p for p in staff if p.experienceYears is not None),
                               key=lambda p: -(p.experienceYears or 0))[:3]
            if not staff:
                continue
            lines = []
            for p in staff:
                traits = []
                if p.gender:
                    traits.append(("nữ" if p.gender.casefold() in gender_words["female"] else "nam") if vi
                                  else p.gender.casefold())
                if p.experienceYears is not None:
                    traits.append(f"{p.experienceYears} năm kinh nghiệm" if vi else f"{p.experienceYears} years' experience")
                if p.languages:
                    traits.append(p.languages)
                lines.append(f"- {p.name}" + (f" ({', '.join(traits)})" if traits else "")
                             + (f" — {p.specialties}" if p.specialties else ""))
                shown_ids.append(p.therapistId)
            sections.append((f"Tại {shop.shopName}:" if vi else f"At {shop.shopName}:") + "\n" + "\n".join(lines))
        criteria = []
        if asked_course:
            criteria.append(asked_course)
        if "gender" in filters:
            criteria.append(("nhân viên nữ" if filters["gender"] == "female" else "nhân viên nam") if vi
                            else f"{filters['gender']} therapists")
        if "language" in filters:
            criteria.append(filters["language"])
        label = ", ".join(criteria)
        if not sections:
            if vi:
                msg = (f"Hiện mình không thấy nhân viên nào phù hợp với yêu cầu{(' (' + label + ')') if label else ''} "
                       "trong danh sách công khai. Bạn có thể bỏ bớt điều kiện (ví dụ không chọn giới tính), "
                       "hoặc chọn “không ưu tiên” để hệ thống xếp nhân viên còn trống khi đặt lịch.")
            else:
                msg = (f"I can't see any public therapist matching{(' (' + label + ')') if label else ''}. "
                       "You can relax a condition (e.g. any gender) or choose “no preference” when booking so the "
                       "system assigns whoever is free.")
            return InquiryResult(msg, success=True)
        ctx.last_kind, ctx.last_ids = "therapist", shown_ids
        if len(targets) == 1:
            ctx.shop_id = targets[0].shopId
        intro = ((f"Nhân viên phù hợp{(' với ' + label) if label else ''}:\n") if vi
                 else f"Matching therapists{(' for ' + label) if label else ''}:\n")
        outro = ("\nBạn muốn mình kiểm tra giờ trống của ai đó, hoặc đặt lịch với nhân viên này không? (Lịch chỉ được giữ chỗ khi bạn xác nhận.)"
                 if vi else "\nWant me to check someone's free times or book with a specific therapist? (Nothing is booked until you confirm.)")
        return InquiryResult(intro + "\n\n".join(sections) + outro)

    async def _staff(self, message: str, state: ConversationState, availability: bool) -> InquiryResult:
        vi = (detect_language(message) or self.locale) == "vi"
        shops = await self._shop_list()
        ctx = state.information_context
        named_shops = _mentioned(message, shops, "shopName")
        text_plain = unaccent(message)
        filters = _staff_filters(text_plain)
        if not availability and (filters or _concepts(text_plain)
                                 or re.search(r"\b(?:massage|dich vu|lieu trinh)\b", text_plain)):
            found = await self._staff_search(message, state, shops, named_shops, filters)
            if found is not None:
                return found
        shop = named_shops[0] if named_shops else next(
            (s for s in shops if s.shopId == (ctx.shop_id or state.booking_context.shop_id)), None)
        if not shop and len(shops) == 1:
            shop = shops[0]
        if not shop:
            return InquiryResult("Which branch do you mean? " + ", ".join(s.shopName for s in shops))
        if ctx.shop_id != shop.shopId:
            ctx.therapist_id = None
        ctx.shop_id = shop.shopId
        listed = await self.tools.get("listTherapists").execute(ListTherapistsRequest(shopId=shop.shopId))
        if not listed.success:
            raise ValueError("staff lookup failed")
        staff = listed.data
        if not staff:
            return InquiryResult(f"No public therapist profiles are listed for {shop.shopName}.")
        # "ngày mai" means tomorrow; it must not select a therapist named Mai.
        name_query = re.sub(r"\b(?:ngay mai|sang mai|chieu mai|trua mai|toi mai)\b", "", unaccent(message))
        named = _mentioned(name_query, staff, "name")
        ordinal = _index(message)
        if not named and ordinal is not None and ctx.last_kind == "therapist" and ordinal < len(ctx.last_ids):
            named = [p for p in staff if p.therapistId == ctx.last_ids[ordinal]]
        if not named and ctx.therapist_id and re.search(r"\b(?:this|that|their|his|her|about)\b", unaccent(message)):
            named = [p for p in staff if p.therapistId == ctx.therapist_id]
        shown = named or staff

        requested_gender = extract_therapist_gender(message)
        if requested_gender:
            shown = [p for p in shown if p.gender == requested_gender]
            if not shown:
                gender_label = ("nữ" if requested_gender == "Female" else "nam") if vi else requested_gender.lower()
                return InquiryResult(
                    f"Hiện không có nhân viên {gender_label} nào tại {shop.shopName}."
                    if vi else f"No {gender_label} therapists are listed at {shop.shopName}."
                )

        matched_courses: list = []
        if not named and self.tools.has("searchCourses") and re.search(
            r"\b(?:chuyen|massage|dich vu|lieu trinh|foot|body|thai|swedish|facial|scrub|qualified|speciali)\b",
            unaccent(message),
        ):
            catalog = await self.tools.get("searchCourses").execute(SearchCoursesRequest(shopId=shop.shopId))
            if catalog.success and catalog.data:
                matched_courses = _mentioned(message, catalog.data, "courseName")
                if not matched_courses:
                    msg_concepts = service_concepts(message)
                    if msg_concepts:
                        matched_courses = [
                            c for c in catalog.data
                            if msg_concepts & service_concepts(c.courseName)
                        ]
                if matched_courses:
                    shown = [p for p in shown if self._is_qualified_for(p, matched_courses)]
                    if not shown:
                        course_names = ", ".join(c.courseName for c in matched_courses)
                        return InquiryResult(
                            f"Hiện không có nhân viên nào tại {shop.shopName} được ghi nhận đủ điều kiện cho dịch vụ {course_names}."
                            if vi else f"No therapists at {shop.shopName} are listed as qualified for {course_names}."
                        )

        if availability:
            details = extract_booking_details(message)
            ambiguous_time = ambiguous_time_expression(message)
            if ambiguous_time and "start_time" not in details:
                return InquiryResult(
                    f"Bạn vui lòng nói rõ '{ambiguous_time}' là sáng hay chiều/tối (ví dụ: 1 giờ chiều hay 13:00)?"
                    if vi else f"Could you clarify whether '{ambiguous_time}' is AM or PM (for example, 1:00 PM)?"
                )
            day = _date_from_message(message) or ctx.date
            if not day:
                return InquiryResult("What date should I check? You can say tomorrow or give YYYY-MM-DD.")
            ctx.date = day
            duration = details.get("duration")
            if duration is None and matched_courses:
                opts = _options(matched_courses[0])
                if len(opts) == 1:
                    duration = opts[0].duration
                elif len(opts) > 1:
                    dur_list = ", ".join(str(o.duration) for o in opts)
                    return InquiryResult(
                        f"Bạn muốn kiểm tra thời lượng nào cho {matched_courses[0].courseName} ({dur_list} phút)?"
                        if vi else f"Which duration would you like to check for {matched_courses[0].courseName} ({dur_list} minutes)?"
                    )
            duration = int(duration or 60)
            start = details.get("start_time")
            if isinstance(start, str):
                result = await self.tools.get("getTherapists").execute(GetTherapistsRequest(
                    shopId=shop.shopId, date=date.fromisoformat(day),
                    startTime=datetime.strptime(start, "%H:%M").time(), duration=duration,
                    gender=requested_gender,
                ))
                if not result.success:
                    raise ValueError("staff availability lookup failed")
                available_ids = {p.therapistId for p in result.data if p.isAvailable}
                if requested_gender:
                    available_shown = [p for p in shown if p.therapistId in available_ids]
                    if not available_shown:
                        gender_label = ("nữ" if requested_gender == "Female" else "nam") if vi else requested_gender.lower()
                        return InquiryResult(
                            f"Không có nhân viên {gender_label} nào rảnh tại {shop.shopName} vào ngày {day} lúc {start} ({duration} phút)."
                            if vi else f"No {gender_label} therapists are available at {shop.shopName} on {day} at {start} ({duration} minutes)."
                        )
                    shown = available_shown
                    lines = [
                        f"{p.name}: rảnh" if vi else f"{p.name}: available"
                        for p in shown
                    ]
                else:
                    lines = [f"{p.name}: {'available' if p.therapistId in available_ids else 'unavailable'}"
                             for p in shown]
                prefix = f"For {duration} minutes at {shop.shopName} on {day} at {start}:"
            else:
                course_ids_str = ",".join(str(c.courseId) for c in matched_courses) if matched_courses else None
                slots = await self.tools.get("searchAvailableSlots").execute(SearchAvailableSlotsRequest(
                    shopId=shop.shopId, date=date.fromisoformat(day), duration=duration,
                    numberOfPeople=1, showTherapists=True,
                    gender=requested_gender, courseIds=course_ids_str,
                ))
                if not slots.success:
                    raise ValueError("staff availability lookup failed")
                times = {p.therapistId: [] for p in shown}
                for slot in slots.data:
                    for staff_id in slot.availableTherapistIds or []:
                        if staff_id in times:
                            times[staff_id].append(slot.startTime.strftime("%H:%M"))
                if requested_gender:
                    shown_with_slots = [p for p in shown if times[p.therapistId]]
                    if not shown_with_slots:
                        gender_label = ("nữ" if requested_gender == "Female" else "nam") if vi else requested_gender.lower()
                        return InquiryResult(
                            f"Không có nhân viên {gender_label} nào có lịch trống tại {shop.shopName} vào ngày {day} ({duration} phút)."
                            if vi else f"No {gender_label} therapists have available slots at {shop.shopName} on {day} ({duration} minutes)."
                        )
                    shown = shown_with_slots
                lines = [f"{p.name}: {', '.join(times[p.therapistId]) if times[p.therapistId] else 'no available slots shown'}"
                         for p in shown]
                prefix = f"Available {duration}-minute starts at {shop.shopName} on {day} (subject to change):"
            ctx.last_kind, ctx.last_ids = "therapist", [p.therapistId for p in shown]
            return InquiryResult(prefix + "\n" + "\n".join(lines))
        if matched_courses:
            course_names = ", ".join(c.courseName for c in matched_courses)
            ctx.last_kind, ctx.last_ids = "therapist", [p.therapistId for p in shown]
            header = (
                f"Nhân viên đủ điều kiện thực hiện {course_names} tại {shop.shopName} (lưu ý: chưa kiểm tra lịch trống theo giờ):"
                if vi else
                f"Staff qualified for {course_names} at {shop.shopName} (note: appointment availability not checked):"
            )
            return InquiryResult(
                header + "\n" + "\n".join(
                    f"{i}. {p.name}" + (f" — {p.specialties}" if p.specialties else "")
                    for i, p in enumerate(shown, 1)
                ),
                [p.model_dump(mode="json") for p in shown],
            )
        if len(shown) == 1:
            profile_result = await self.tools.get("getTherapistProfile").execute(
                GetTherapistProfileRequest(therapistId=shown[0].therapistId))
            if not profile_result.success:
                raise ValueError("profile lookup failed")
            p = profile_result.data
            ctx.therapist_id = p.therapistId
            ctx.last_kind, ctx.last_ids = "therapist", [p.therapistId]
            details = "; ".join(filter(None, [p.specialties, p.bio,
                        f"{p.experienceYears} years of experience" if p.experienceYears is not None else None]))
            return InquiryResult(f"{p.name} at {shop.shopName}" + (f": {details}" if details else ". No further public profile details are listed."), p.model_dump(mode="json"))
        ctx.last_kind, ctx.last_ids = "therapist", [p.therapistId for p in shown]
        return InquiryResult(f"Public therapist profiles at {shop.shopName}:\n" + "\n".join(
            f"{i}. {p.name}" + (f" — {p.specialties}" if p.specialties else "")
            for i, p in enumerate(shown, 1)), [p.model_dump(mode="json") for p in shown])

    async def _slots(self, message: str, state: ConversationState) -> InquiryResult:
        shops = await self._shop_list()
        ctx = state.information_context
        named_shops = _mentioned(message, shops, "shopName")
        shop = named_shops[0] if named_shops else next(
            (s for s in shops if s.shopId == (ctx.shop_id or state.booking_context.shop_id)), None)
        if not shop:
            return InquiryResult("Which branch should I check? " + ", ".join(s.shopName for s in shops))
        day = _date_from_message(message) or ctx.date
        if not day:
            return InquiryResult("What date should I check? You can say tomorrow or give YYYY-MM-DD.")
        details = extract_booking_details(message)
        duration = int(details.get("duration") or 60)
        people = int(details.get("number_of_people") or 1)
        course_ids = None
        if re.search(r"\b(?:course|service|massage|dich vu|lieu trinh)\b", unaccent(message)):
            catalog = await self.tools.get("searchCourses").execute(SearchCoursesRequest(shopId=shop.shopId))
            if not catalog.success:
                raise ValueError("catalog lookup failed")
            named = _mentioned(message, catalog.data, "courseName")
            if not named:
                return InquiryResult("Which course should I check? " + ", ".join(c.courseName for c in catalog.data))
            if len(named) != 1:
                return InquiryResult("Which one course should I check?")
            options = named[0].durations or ([named[0]] if named[0].duration is not None and named[0].price is not None else [])
            if "duration" not in details:
                if len(options) != 1:
                    return InquiryResult("Which duration should I check for " + named[0].courseName + "? "
                                         + ", ".join(str(o.duration) for o in options) + " minutes.")
                duration = options[0].duration
            if duration not in [o.duration for o in options]:
                return InquiryResult(f"{duration} minutes is not listed for {named[0].courseName} at {shop.shopName}.")
            course_ids = str(named[0].courseId)
        result = await self.tools.get("searchAvailableSlots").execute(SearchAvailableSlotsRequest(
            shopId=shop.shopId, date=date.fromisoformat(day), duration=duration,
            numberOfPeople=people, courseIds=course_ids,
        ))
        if not result.success:
            raise ValueError("availability lookup failed")
        ctx.shop_id, ctx.date = shop.shopId, day
        times = ", ".join(s.startTime.strftime("%H:%M") for s in result.data)
        return InquiryResult(
            f"Available {duration}-minute starts for {people} guest(s) at {shop.shopName} on {day}: "
            + (times if times else "none shown") + ". Availability may change before booking.",
            [s.model_dump(mode="json") for s in result.data],
        )
