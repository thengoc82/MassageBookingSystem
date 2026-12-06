import asyncio
import hashlib
import re
import time as time_module
from uuid import UUID, uuid4
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any, Literal
from weakref import WeakValueDictionary

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from chatbot.app.chat_choices import (
    BookingChoice, BranchChoice, ChatChoiceOption, ChatChoiceRequest, ConfirmationChoice,
    AddonChoice, AddonContinueChoice, DateChoice, GuestsChoice, PackageChoice, PaymentMethodChoice, ServiceChoice,
    ServiceConfirmationChoice, StaffChoice, TimeChoice, TreatmentChoice, choices_for_state,
)

from chatbot.app.config import Settings
from chatbot.app.llm import LLMService, OpenAILLMService
from chatbot.app.local_stt import LocalWhisper, local_stt_installed
from chatbot.conversation.calculator import calculate
from chatbot.conversation.smalltalk import is_late_question, late_arrival_reply, no_answer_reply, small_talk_reply
from chatbot.conversation.booking_details import (
    LOCAL_ZONE,
    ambiguous_booking_fields,
    ambiguous_time_expression,
    contextual_number,
    extract_booking_details,
    extract_therapist_gender,
    local_today,
    matches_preference,
    parse_date_expression,
    preference_rank,
    validated_llm_details,
)
from chatbot.conversation.alternatives import find_alternatives
from chatbot.conversation.catalog import valid_course_options as _valid_course_options
from chatbot.conversation.draft_changes import DraftField, bare_change_field, correction_field
from chatbot.conversation.intent_extractor import IntentExtractor
from chatbot.conversation.self_service import SelfServiceHandler, classify_self_service_intent
from chatbot.conversation.inquiries import InformationAssistant, classify_information, service_concepts
from chatbot.conversation.speech_vocab import COMMAND_PHRASES, build_hint, correct_transcript
from chatbot.conversation.language import (
    canonicalize_vietnamese, detect_language, localize_reply, looks_like_phone_attempt,
    normalize_phone_numbers, spoken_numbers_to_digits, unaccent,
)
from chatbot.conversation.planner import Planner
from chatbot.conversation.response_generator import ResponseGenerator
from chatbot.conversation.state import (
    BookingContext,
    ConversationManager,
    ConversationPhase,
    ConversationState,
    PendingAction,
)
from chatbot.conversation.tool_orchestrator import ToolOrchestrator
from chatbot.gateway.client import HTTPClient, create_client
from chatbot.gateway.errors import ChatbotError, ChatbotErrorCode
from chatbot.knowledge import (
    KnowledgeService,
    PgVectorStore,
    SentenceTransformerEmbeddingService,
)
from chatbot.knowledge.answering import answerable_items
from chatbot.models import (
    BookingInfo,
    CancelBookingRequest,
    CheckEligibilityRequest,
    CourseInfo,
    CreateBookingRequest,
    FAQSearchRequest,
    ListPackagePlansRequest,
    ListTherapistsRequest,
    LookupBookingRequest,
    ModifyBookingRequest,
    SearchAvailableSlotsRequest,
    SearchAvailableSlotsResponse,
    SearchBookingSlotsRequest,
    SearchCoursesRequest,
    SearchCoursesResponse,
    SearchShopsRequest,
    SearchShopsResponse,
    ShopInfo,
    SlotInfo,
    SuggestedSlot,
    SuggestSlotsRequest,
    SuggestSlotsResponse,
)
from chatbot.models.conversation import Conversation
from chatbot.models.intent import Intent, IntentType
from chatbot.observability.logging import configure_logging, get_logger
from chatbot.observability.metrics import get_metrics, tracing_middleware
from chatbot.observability.events import record, summary
from chatbot.observability.tracing import set_operation_id
from chatbot.observability.rate_limit import RateLimitExceeded, TokenBucketRateLimiter
from chatbot.recovery.handler import RecoveryHandler
from chatbot.session.store import RedisSessionStore, SessionData
from chatbot.tools.registry import ToolRegistry
from chatbot.tools.search_tools import (
    CheckEligibilityTool,
    CheckPackageHoldEligibilityTool,
    FAQSearchTool,
    GetInvoiceTool,
    GetLoyaltyTool,
    GetPackageDetailTool,
    GetTherapistsTool,
    GetTherapistProfileTool,
    ListCustomerPackagesTool,
    ListInvoicesTool,
    ListPackagePlansTool,
    ListTherapistsTool,
    LookupBookingTool,
    PreviewPackageScheduleTool,
    SearchAvailableSlotsTool,
    SearchBookingSlotsTool,
    SearchCoursesTool,
    SearchShopsTool,
    SuggestSlotsTool,
)
from chatbot.tools.write_tools import (
    CancelBookingTool,
    CreateBookingTool,
    HoldPackageTool,
    ModifyBookingTool,
    PurchasePackageTool,
)

MAX_AUDIO_BYTES = 5 * 1024 * 1024

BOOKING_PHONE_RE = re.compile(r"(?<![\d+])(?:0\d{9,10}|\+84\d{9,10}|84\d{9,10}|\+[1-9]\d{8,14})(?!\d)")


class WriteCheckpointError(Exception):
    """The write was never sent because its durable checkpoint failed."""


class SessionRecoveryRequired(Exception):
    """A damaged write checkpoint cannot safely be replayed or discarded."""


class ChatRequest(BaseModel):
    """Chat request model."""

    model_config = ConfigDict(extra="forbid")

    message: str | None = None
    choice: ChatChoiceRequest | None = None
    session_id: str
    user_id: str | None = None
    locale: Literal["vi", "en"] | None = None

    @model_validator(mode="after")
    def exactly_one_answer(self):
        if (self.message is None) == (self.choice is None):
            raise ValueError("Provide exactly one of message or choice")
        if self.message is not None and not self.message.strip():
            raise ValueError("message must not be blank")
        return self


class ChatResponse(BaseModel):
    """Chat response model."""

    success: bool
    message: str
    session_id: str
    phase: ConversationPhase
    data: Any = None
    error: str | None = None
    booking_progress: dict[str, Any] | None = None
    choices: list[ChatChoiceOption] = Field(default_factory=list)


@dataclass
class IntentResponse:
    """Internal response from intent handler."""

    success: bool
    message: str
    state: ConversationState
    conversation: Conversation
    data: Any = None
    error: str | None = None


def _is_greeting(message: str) -> bool:
    """Detect greeting words."""
    msg = message.lower().strip()
    return msg in {
        "hello",
        "hi",
        "hey",
        "good morning",
        "good afternoon",
        "good evening",
        "morning",
        "afternoon",
        "evening",
    } or msg.startswith(("hello", "hi ", "hey ", "good morning", "good afternoon", "good evening"))


def _is_goodbye(message: str) -> bool:
    """Detect goodbye words."""
    msg = message.lower().strip()
    return msg in {"bye", "goodbye", "see you", "see ya", "cya", "exit", "quit"} or msg.startswith(
        ("bye", "goodbye")
    )


def _is_help(message: str) -> bool:
    """Detect help requests, but not 'help me book' style booking intents."""
    msg = message.lower().strip()
    if msg in {"help", "what can you do", "options", "menu", "?"}:
        return True
    return msg.startswith("help me") and "book" not in msg and "find" not in msg


def _is_booking_intent(message: str) -> bool:
    """Detect booking intent in natural language."""
    msg = message.lower()
    plain = unaccent(message)
    booking_keywords = ["book", "booking", "reserve", "reservation", "appointment", "schedule"]
    massage_keywords = ["massage", "service", "course", "treatment", "session", "dich vu", "lieu trinh"]
    has_booking = any(k in msg for k in booking_keywords) or bool(re.search(r"\bdat(?:\s+(?:lich|cho))?\b", plain))
    has_massage = any(k in plain for k in massage_keywords)
    if has_booking and has_massage:
        return True
    if has_booking and re.search(r"\b(?:\d+|one|two|three|four)\s+(?:people|persons?|guests?)\b", msg):
        return True
    if has_massage and any(t in plain for t in ["tomorrow", "today", "tonight", "next week", "this weekend", "ngay mai", "hom nay"]):
        return True
    return False


def _is_price_question(message: str) -> bool:
    plain = unaccent(message)
    if re.search(r"\b(?:cancel|cancellation|refund|huy|hoan tien)\b", plain):
        return False
    return bool(re.search(
        r"\b(?:price|prices|cost|costs|rate|rates)\b|\bhow much\b"
        r"|\b(?:gia bao nhieu|bao nhieu tien|bang gia|chi phi|gia ca)\b",
        plain,
    ))


def _is_hours_question(message: str) -> bool:
    plain = unaccent(message)
    return bool(re.search(
        r"\b(?:opening hours|business hours|shop hours|opening time|closing time)\b"
        r"|\b(?:what time|when|how late|how early)\b.{0,50}\b(?:open|close)\b"
        r"|\b(?:gio mo cua|gio dong cua|may gio mo|may gio dong|mo cua luc nao|dong cua luc nao)\b",
        plain,
    ))


def _is_catalog_question(message: str) -> bool:
    plain = unaccent(message)
    return bool(re.search(
        r"\b(?:do you offer|which|what)\b.{0,50}\b(?:services|courses|massages)\b"
        r"|\b(?:services|courses|massage)\s+(?:available|options|offered)\b"
        r"|\bdo you offer\b.{0,50}\bmassage\b"
        r"|\b(?:ben minh co|co dich vu|dich vu nao|nhung dich vu)\b"
        r"|\bco\s+massage\b.{0,30}\bkhong\b",
        plain,
    ))


def _contains_live_booking_claim(message: str) -> bool:
    """Reject generated live facts from the FAQ path; Flask owns these values."""
    lower = message.casefold()
    return bool(
        re.search(r"\bBK\d{8}\d{4}\b", message)
        or re.search(r"\b\d[\d,.]*\s*(?:vnd|đ)\b", lower)
        or re.search(r"\b(?:your|the) booking (?:is|was|has been) (?:confirmed|booked)\b", lower)
        or ("available" in lower and re.search(
            r"\b(?:today|tomorrow|\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2})\b", lower
        ))
    )


def _is_health_question(message: str) -> bool:
    plain = unaccent(message)
    return bool(re.search(
        r"\b(?:cure|treat|treatment|medical|health|pregnant|pregnancy|injury|"
        r"contraindication|pain|arthritis|disease|"
        r"chua benh|dieu tri|benh ly|mang thai|ba bau|chong chi dinh|dau nhuc)\b",
        plain,
    ))


def _slots_from_message(message: str) -> dict:
    """Compatibility wrapper around the shared booking detail parser."""
    return extract_booking_details(message)


def _looks_like_date(message: str) -> bool:
    return bool(re.search(
        r"\b\d{4}-\d{2}-\d{2}\b|\b(?:next week|this weekend|next month|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        message.casefold(),
    ))


def _looks_like_time(message: str) -> bool:
    return bool(re.search(
        r"\b\d{1,2}\s*(?:am|pm|gio|h)\b|\b\d{1,2}[:;]\d{2}\b|\b\d{1,2}\s*(?:gio|h)\s*\d{1,2}\b|\b(?:at|luc)\s+\d{1,2}\b",
        unaccent(message),
    ))


def _is_affirmative_reply(message: str) -> bool:
    reply = message.casefold().strip().strip(".!?")
    return reply in {
        "yes", "y", "yes please", "yes, please", "confirm", "sure",
        "okay", "ok", "sounds good", "that's fine", "that works",
        "that time works", "go ahead", "book it", "please book it",
    }


def _shop_label(shop: Any) -> str:
    """Format a shop for display."""
    return shop.shopName


def _service_fallback(courses: list[CourseInfo]) -> str:
    """Text alternatives when bookable service cards cannot be offered."""
    sections = []
    for kind, heading in (("main", "Main services:"), ("addon", "Additional services (after a main service):")):
        group = [course for course in courses if course.courseType == kind]
        if group:
            sections.append("\n".join([heading] + [
                f"- {course.courseName}: " + ", ".join(
                    f"{option.duration} min — {option.price:,}đ" for option in _valid_course_options(course)
                ) for course in group
            ]))
    return "\n".join(sections)


def _shop_selection(message: str, shops: list[ShopInfo]) -> tuple[ShopInfo | None, str]:
    """Resolve a reply against the shops actually shown to this session."""
    words = re.findall(r"\w+", unaccent(message))
    reply = " ".join(words)
    if not reply or not shops:
        return None, "unrelated"

    # Explicit IDs refer to shop IDs; ordinals refer to the displayed order.
    id_match = re.fullmatch(r"(?:shop|shop id|id) (\d+)", reply)
    if id_match or re.fullmatch(r"\d+", reply):
        shop_id = int(id_match.group(1) if id_match else reply)
        matches = [shop for shop in shops if shop.shopId == shop_id]
        return (matches[0], "selected") if len(matches) == 1 else (None, "invalid")

    ordinal = (re.search(
        r"\b(?:the )?(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)(?: one| shop| branch)\b",
        reply,
    ) or re.fullmatch(r"(?:the )?(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)", reply))
    ordinal_choice = None
    if ordinal:
        position = {
            "first": 1, "1st": 1, "second": 2, "2nd": 2,
            "third": 3, "3rd": 3, "fourth": 4, "4th": 4,
            "fifth": 5, "5th": 5,
        }[ordinal.group(1)]
        ordinal_choice = shops[position - 1] if position <= len(shops) else None

    # Match whole name prefixes so a short place name remains useful, while a
    # longer explicit name wins over a shorter prefix in the same reply.
    suffix_matches = []
    for shop in shops:
        name_words = re.findall(r"\w+", unaccent(shop.shopName))
        for length in range(min(3, len(name_words)), 1, -1):
            suffix = " ".join(name_words[-length:])
            if re.search(rf"(?<!\w){re.escape(suffix)}(?!\w)", reply):
                suffix_matches.append(shop)
                break
    if suffix_matches:
        if ordinal and (len(suffix_matches) != 1 or ordinal_choice is None
                        or suffix_matches[0].shopId != ordinal_choice.shopId):
            return None, "ambiguous"
        return (suffix_matches[0], "selected") if len(suffix_matches) == 1 else (None, "ambiguous")

    scored: list[tuple[int, ShopInfo]] = []
    for shop in shops:
        full_name = " ".join(re.findall(r"\w+", unaccent(shop.shopName)))
        name_words = full_name.split()
        if full_name and re.search(rf"(?<!\w){re.escape(full_name)}(?!\w)", reply):
            scored.append((len(name_words) + 1, shop))
            continue
        if name_words and name_words[-1] == "store":
            name_words = name_words[:-1]
        for length in range(len(name_words), 0, -1):
            phrase = " ".join(name_words[:length])
            if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", reply):
                scored.append((length, shop))
                break
    if scored:
        best = max(score for score, _ in scored)
        matches = [shop for score, shop in scored if score == best]
        if ordinal and (len(matches) != 1 or ordinal_choice is None or matches[0].shopId != ordinal_choice.shopId):
            return None, "ambiguous"
        return (matches[0], "selected") if len(matches) == 1 else (None, "ambiguous")

    if ordinal:
        return (ordinal_choice, "selected") if ordinal_choice else (None, "invalid")

    if re.search(r"\b(?:that one|that branch|same branch|same shop)\b", reply):
        return (shops[0], "selected") if len(shops) == 1 else (None, "ambiguous")

    if re.search(r"\b(?:shop|store|branch)\b", reply):
        return None, "invalid"
    return None, "unrelated"


def _course_selection(message: str, courses: list[CourseInfo]) -> tuple[CourseInfo | None, str]:
    """Resolve a course reply against the options shown after shop selection."""
    reply = " ".join(re.findall(r"\w+", unaccent(message)))
    if not reply or not courses:
        return None, "unrelated"

    course_id_match = re.search(r"\b(?:course|service|id) (\d+)\b", reply)
    if course_id_match or re.fullmatch(r"\d+", reply):
        course_id = int(course_id_match.group(1) if course_id_match else reply)
        matches = [course for course in courses if course.courseId == course_id]
        return (matches[0], "selected") if len(matches) == 1 else (None, "invalid")

    ordinal = (re.search(
        r"\b(?:the )?(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)(?: one| service)\b",
        reply,
    ) or re.fullmatch(r"(?:the )?(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)", reply))
    ordinal_choice = None
    if ordinal:
        position = {
            "first": 1, "1st": 1, "second": 2, "2nd": 2,
            "third": 3, "3rd": 3, "fourth": 4, "4th": 4,
            "fifth": 5, "5th": 5,
        }[ordinal.group(1)]
        ordinal_choice = courses[position - 1] if position <= len(courses) else None

    scored: list[tuple[int, CourseInfo]] = []
    for course in courses:
        name = " ".join(re.findall(r"\w+", unaccent(course.courseName)))
        words = name.split()
        for length in range(len(words), 0, -1):
            phrase = " ".join(words[:length])
            if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", reply):
                scored.append((length, course))
                break
    if scored:
        best = max(score for score, _ in scored)
        matches = [course for score, course in scored if score == best]
        if len(matches) == 1:
            if ordinal and (ordinal_choice is None or matches[0].courseId != ordinal_choice.courseId):
                return None, "ambiguous"
            return matches[0], "selected"
        if best > 1:
            return None, "ambiguous"
    wanted_concepts = service_concepts(reply)
    if wanted_concepts:
        concept_matches = [
            course for course in courses
            if wanted_concepts.issubset(service_concepts(course.courseName))
        ]
        if len(concept_matches) == 1:
            if ordinal and (ordinal_choice is None or concept_matches[0].courseId != ordinal_choice.courseId):
                return None, "ambiguous"
            return concept_matches[0], "selected"
        if len(concept_matches) > 1:
            return None, "ambiguous"
    if scored:
        return None, "ambiguous"
    if ordinal:
        return (ordinal_choice, "selected") if ordinal_choice else (None, "invalid")
    if re.search(r"\b(?:that one|that service|same service)\b", reply):
        return (courses[0], "selected") if len(courses) == 1 else (None, "ambiguous")
    return None, "unrelated"


def _is_course_change_request(message: str, state: ConversationState) -> bool:
    normalized = unaccent(message).casefold()
    if not state.booking_context.course_id or not re.match(
        r"^\s*(?:add|include|remove|them|bo)\b", normalized
    ):
        return False
    if re.search(r"\b(?:booking|appointment|reservation)\b", normalized):
        return False
    return bool(re.search(r"\b(?:service|course|treatment|massage|addon|add.?on|dich vu|lieu trinh)\b", normalized)
                or any(unaccent(item.get("courseName", "")).casefold() in normalized
                       for item in state.booking_context.catalog_courses if item.get("courseName")))


def _welcome_message() -> str:
    return (
        "Welcome! I'm your AI massage booking assistant. I can help you book a massage, "
        "check your booking, or answer questions. What would you like to do today?"
    )


def _help_message() -> str:
    return (
        "Here's what I can do:\n"
        "- Book a massage (just tell me when and how many people)\n"
        "- Look up a booking by phone number (include the booking code if you have it)\n"
        "- Answer questions about our services\n"
        "What would you like to do?"
    )


def _goodbye_message() -> str:
    return "Goodbye! Have a relaxing day." + ("" if True else "")


def _unknown_message() -> str:
    return (
        "I'm not sure I understand. You can ask me things like:\n"
        "- 'Book a massage for 2 people tomorrow at 3pm'\n"
        "- 'Show me shops'\n"
        "- 'Help'\n"
        "- 'Goodbye'\n"
        "What would you like to do?"
    )


class ChatEndpoint:
    """Web chat endpoint handler."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: HTTPClient | None = None,
        session_store: RedisSessionStore | None = None,
        conversation_manager: ConversationManager | None = None,
        tool_registry: ToolRegistry | None = None,
        knowledge_service: KnowledgeService | None = None,
        rate_limiter: TokenBucketRateLimiter | None = None,
        recovery_handler: RecoveryHandler | None = None,
        llm_service: LLMService | None = None,
    ) -> None:
        self._settings = settings or Settings()
        self._http_client = http_client
        self._session_store = session_store
        self._conversation_manager = conversation_manager or ConversationManager()
        self._tool_registry = tool_registry
        self._self_service: SelfServiceHandler | None = None
        self._knowledge_service = knowledge_service
        self._rate_limiter = rate_limiter or TokenBucketRateLimiter()
        self._recovery_handler = recovery_handler or RecoveryHandler(self._conversation_manager)
        self._logger = get_logger("chatbot.app.chat_endpoint")
        self._llm_service = llm_service or OpenAILLMService(
            self._settings.openai_api_key or "no-key", self._settings.openai_model
        )
        self._intent_extractor = IntentExtractor(self._llm_service)
        self._planner = Planner(self._llm_service, self._tool_registry or ToolRegistry())
        self._response_generator = ResponseGenerator(self._llm_service)
        self._tool_orchestrator: ToolOrchestrator | None = None
        self._initialized = False
        self._local_stt: LocalWhisper | None = None
        self._session_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    async def initialize(self) -> None:
        """Initialize all components."""
        if self._initialized:
            return

        self._http_client = await create_client()
        self._session_store = RedisSessionStore(self._settings)
        self._tool_registry = ToolRegistry()

        self._tool_registry.register("searchShops", SearchShopsTool(self._http_client))
        self._tool_registry.register("searchCourses", SearchCoursesTool(self._http_client))
        self._tool_registry.register(
            "searchAvailableSlots", SearchAvailableSlotsTool(self._http_client)
        )
        self._tool_registry.register("searchBookingSlots", SearchBookingSlotsTool(self._http_client))
        self._tool_registry.register("suggestSlots", SuggestSlotsTool(self._http_client))
        self._tool_registry.register("getTherapists", GetTherapistsTool(self._http_client))
        self._tool_registry.register("listTherapists", ListTherapistsTool(self._http_client))
        self._tool_registry.register("getTherapistProfile", GetTherapistProfileTool(self._http_client))
        self._tool_registry.register("lookupBooking", LookupBookingTool(self._http_client))
        self._tool_registry.register("checkEligibility", CheckEligibilityTool(self._http_client))

        if self._knowledge_service is None:
            if not self._settings.pg_dsn:
                self._logger.warning(
                    "CHATBOT_PG_DSN is not set. FAQ search is disabled. "
                    "Set CHATBOT_PG_DSN to enable knowledge base features."
                )
            else:
                embedding_service = await asyncio.to_thread(
                    SentenceTransformerEmbeddingService,
                    model_name=self._settings.embedding_model,
                    embedding_dim=self._settings.embedding_dim,
                )
                vector_store = PgVectorStore(
                    dsn=self._settings.pg_dsn,
                    embedding_dim=self._settings.embedding_dim,
                    embedding_service=embedding_service,
                    ensure_schema=False,
                )
                self._knowledge_service = KnowledgeService(
                    vector_store, embedding_service,
                    min_score=self._settings.vector_store_min_score,
                )

        if self._knowledge_service is not None:
            self._tool_registry.register("faqSearch", FAQSearchTool(self._knowledge_service))
        self._tool_registry.register("createBooking", CreateBookingTool(self._http_client))
        self._tool_registry.register("modifyBooking", ModifyBookingTool(self._http_client))
        self._tool_registry.register("cancelBooking", CancelBookingTool(self._http_client))
        self._tool_registry.register("listPackagePlans", ListPackagePlansTool(self._http_client))
        self._tool_registry.register("previewPackageSchedule", PreviewPackageScheduleTool(self._http_client))
        self._tool_registry.register("listCustomerPackages", ListCustomerPackagesTool(self._http_client))
        self._tool_registry.register("getPackageDetail", GetPackageDetailTool(self._http_client))
        self._tool_registry.register(
            "checkPackageHoldEligibility", CheckPackageHoldEligibilityTool(self._http_client)
        )
        self._tool_registry.register("listInvoices", ListInvoicesTool(self._http_client))
        self._tool_registry.register("getInvoice", GetInvoiceTool(self._http_client))
        self._tool_registry.register("getLoyalty", GetLoyaltyTool(self._http_client))
        self._tool_registry.register("purchasePackage", PurchasePackageTool(self._http_client))
        self._tool_registry.register("holdPackage", HoldPackageTool(self._http_client))

        self._self_service = SelfServiceHandler(self._tool_registry, self._http_client)
        self._tool_orchestrator = ToolOrchestrator(self._tool_registry)
        self._planner = Planner(self._llm_service, self._tool_registry)
        self._initialized = True

    @property
    def transcription_available(self) -> bool:
        has_openai = bool(self._settings.openai_api_key) and getattr(self._llm_service, "client", None) is not None
        return has_openai or (self._settings.local_stt_enabled and local_stt_installed())

    @property
    def transcription_engine(self) -> str:
        if self._settings.openai_api_key and getattr(self._llm_service, "client", None) is not None:
            return f"openai:{self._settings.stt_model}"
        if self._settings.local_stt_enabled and local_stt_installed():
            return f"local:{self._settings.local_stt_model}"
        return "none"

    async def _speech_names(self) -> list[str]:
        """Branch and service names, cached, used to prime and correct speech recognition."""
        cached = getattr(self, "_speech_names_cache", None)
        if cached and time_module.time() - cached[0] < 600:
            return cached[1]
        names: list[str] = []
        try:
            assert self._tool_registry is not None
            shops = await self._tool_registry.get("searchShops").execute(SearchShopsRequest())
            if shops.success:
                for shop in shops.data:
                    names.append(shop.shopName)
                    courses = await self._tool_registry.get("searchCourses").execute(
                        SearchCoursesRequest(shopId=shop.shopId))
                    if courses.success:
                        names.extend(course.courseName for course in courses.data)
        except Exception:
            self._logger.warning("Could not load names for speech recognition", exc_info=True)
            return cached[1] if cached else []
        names = list(dict.fromkeys(names))
        self._speech_names_cache = (time_module.time(), names)
        return names

    def _get_local_stt(self) -> LocalWhisper:
        if self._local_stt is None:
            self._local_stt = LocalWhisper(
                self._settings.local_stt_model, self._settings.local_stt_device,
                self._settings.local_stt_compute_type)
        return self._local_stt

    def start_stt_warmup(self) -> None:
        """Load the offline speech model in the background so the first voice message is not slow."""
        if self._settings.openai_api_key or not (self._settings.local_stt_enabled and local_stt_installed()):
            return

        async def run() -> None:
            try:
                await self._get_local_stt().warm_up()
                self._logger.info("Local speech model ready")
            except Exception:
                self._logger.warning("Speech model warm-up failed", exc_info=True)

        self._stt_warmup_task = asyncio.create_task(run())

    async def transcribe_audio(self, audio: bytes, content_type: str, session_id: str,
                               locale: str | None) -> str:
        """Speech-to-text for a recorded voice message; the text then goes through /chat."""
        if not self.transcription_available:
            raise HTTPException(status_code=503, detail="Speech recognition is not configured")
        self._rate_limiter.check(session_id)
        mime = (content_type or "audio/webm").split(";")[0].strip().lower()
        extension = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4",
                     "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav"}.get(mime)
        if extension is None:
            raise HTTPException(status_code=415, detail="Unsupported audio format")
        names = await self._speech_names()
        hint = build_hint(names)
        terms = [*names, *COMMAND_PHRASES]
        client = getattr(self._llm_service, "client", None) if self._settings.openai_api_key else None
        if client is None:
            # No OpenAI key: transcribe on this machine with faster-whisper.
            started = time_module.time()
            try:
                text = await self._get_local_stt().transcribe(audio, extension, locale, hint)
                self._logger.info("Local transcript", extra={
                    "engine": self.transcription_engine, "raw_text": text,
                    "seconds": round(time_module.time() - started, 2)})
            except Exception as exc:
                self._logger.exception("Local speech transcription failed", extra={"error": str(exc)})
                raise HTTPException(status_code=502, detail="Speech recognition failed") from exc
            return normalize_phone_numbers(
                spoken_numbers_to_digits(correct_transcript(text, terms) if locale == "vi" else text))
        options: dict[str, str] = {}
        if locale == "vi":
            # Pin Vietnamese (short clips are often misdetected). An English UI leaves
            # detection on so a Vietnamese speaker is still understood.
            options = {"language": "vi", "prompt": hint}
        try:
            result = await client.audio.transcriptions.create(
                model=self._settings.stt_model,
                file=(f"voice.{extension}", audio, mime),
                **options,
            )
        except Exception as exc:
            self._logger.exception("Speech transcription failed", extra={"error": str(exc)})
            raise HTTPException(status_code=502, detail="Speech recognition failed") from exc
        # Whisper writes "mười ba giờ" in words; the booking parsers read digits.
        text = (result.text or "").strip()
        return normalize_phone_numbers(
            spoken_numbers_to_digits(correct_transcript(text, terms) if locale == "vi" else text))

    async def close(self) -> None:
        """Clean up resources."""
        if self._http_client:
            await self._http_client.close()
        if self._session_store:
            await self._session_store.close()
        if self._knowledge_service:
            self._knowledge_service.vector_store.close()
        self._initialized = False

    def _restore_saved_state(self, session: SessionData) -> ConversationState:
        """Repair old read state; never discard an uncertain write checkpoint."""
        raw = session.conversation_state or {}
        if not isinstance(raw, dict):
            raise SessionRecoveryRequired("Saved conversation is not a mapping")
        pending = raw.get("pending_action")
        write_in_progress = (isinstance(pending, dict) and pending.get("status") == "in_progress"
                             or raw.get("last_write_status") == "in_progress"
                             or session.context.get("write_in_progress"))
        if write_in_progress and not (isinstance(pending, dict) and pending.get("status") == "in_progress"):
            raise SessionRecoveryRequired("In-progress write has no replayable action")
        try:
            state = ConversationState.model_validate(raw)
        except ValidationError as e:
            if write_in_progress:
                raise SessionRecoveryRequired("Invalid in-progress write checkpoint") from e
            self._logger.error("Invalid saved conversation state", exc_info=e,
                               extra={"session_ref": hashlib.sha256(session.session_id.encode()).hexdigest()[:12]})
            safe_context = BookingContext()
            if isinstance(raw.get("booking_context"), dict):
                try:
                    safe_context = BookingContext.model_validate(raw["booking_context"])
                except ValidationError:
                    for field in ("shop_name", "course_name", "date", "start_time",
                                  "time_preference", "duration", "number_of_people", "phone_number"):
                        if field in raw["booking_context"]:
                            try:
                                value = BookingContext.model_validate({field: raw["booking_context"][field]})
                            except ValidationError:
                                continue
                            setattr(safe_context, field, getattr(value, field))
            state = ConversationState(phase=ConversationPhase.ERROR, booking_context=safe_context)
        if state.phase == ConversationPhase.ERROR:
            self._logger.error("Recovering saved error phase", extra={
                "session_ref": hashlib.sha256(session.session_id.encode()).hexdigest()[:12],
                "original_error": state.error_message,
            })
            return self._conversation_manager.recover_error_state(state)
        if (state.phase == ConversationPhase.BOOKING_COMPLETE
                and state.booking_context.booking_code and not write_in_progress):
            # Existing Redis sessions stored the confirmed booking in the draft.
            state.finish_booking(state.booking_context.booking_code)
        try:
            state.assert_invariants()
            ctx = state.booking_context
            if (state.phase in {ConversationPhase.SEARCHING_COURSES, ConversationPhase.COLLECTING_INFO,
                                ConversationPhase.SEARCHING_SLOTS, ConversationPhase.COLLECTING_PHONE,
                                ConversationPhase.SELECTING_THERAPIST}
                    and ctx.shop_id is None):
                raise ValueError("Booking phase requires selected shop")
            if state.last_write_status == "in_progress" and not (state.pending_action and state.pending_action.status == "in_progress"):
                raise ValueError("Missing in-progress write checkpoint")
        except ValueError as e:
            if write_in_progress:
                raise SessionRecoveryRequired("Inconsistent in-progress write checkpoint") from e
            self._logger.error("Inconsistent saved conversation state", exc_info=e,
                               extra={"session_ref": hashlib.sha256(session.session_id.encode()).hexdigest()[:12]})
            return self._conversation_manager.recover_error_state(state)
        return state

    def _transition_failed(self, state: ConversationState, conversation: Conversation) -> IntentResponse:
        """Expose a retry path while retaining the internal failure in logs."""
        self._logger.error("Conversation transition rejected", extra={
            "phase": state.phase.value, "original_error": state.error_message,
        })
        state = self._conversation_manager.recover_error_state(state)
        msg = "I couldn't continue that step. I saved your booking details. Say 'retry' to check the shop and service again, or 'start over' to begin again."
        conversation.add_message("assistant", msg)
        return IntentResponse(False, msg, state, conversation)

    async def _response_choices(self, state: ConversationState) -> list[ChatChoiceOption]:
        choices = choices_for_state(state)
        info = state.information_context
        ctx = state.booking_context
        if (info.pending_slot != "shop" and state.phase == ConversationPhase.COLLECTING_INFO
                and not state.is_selecting_services() and ctx.shop_id and ctx.course_id
                and ctx.date and ctx.duration and ctx.number_of_people
                and not ctx.start_time and not ctx.time_preference):
            try:
                available = await self._fetch_available_slots(state)
                if available.success:
                    choices.extend(ChatChoiceOption(
                        type="time", label=slot.startTime.strftime("%H:%M"),
                        date=date.fromisoformat(ctx.date), startTime=slot.startTime,
                    ) for slot in available.data if slot.availableCapacity >= ctx.number_of_people)
                    choices = choices[:24]
            except (ChatbotError, ValueError):
                pass
        if info.pending_slot == "shop" and info.last_ids:
            choices = []
            assert self._tool_registry is not None
            try:
                shops = await self._tool_registry.get("searchShops").execute(SearchShopsRequest())
                if shops.success:
                    choices.extend(ChatChoiceOption(
                        type="branch", label=shop.shopName, branchId=shop.shopId,
                        address=shop.address, openTime=shop.openTime.strftime("%H:%M"),
                        closeTime=shop.closeTime.strftime("%H:%M"),
                    ) for shop in shops.data if shop.shopId in info.last_ids)
            except (ChatbotError, ValueError):
                pass
        return choices

    async def _resolve_choice(self, choice: ChatChoiceRequest, state: ConversationState) -> tuple[str, str]:
        """Check an offered answer against Flask, then hand it to the normal dialogue path."""
        offered = await self._response_choices(state)
        package_flow = state.self_service_action == "purchase_package"
        if package_flow and isinstance(choice, DateChoice) and any(o.type == "date_picker" for o in offered):
            # Free date from the picker. Plan rules and branch hours are re-validated by the package handler.
            if choice.date < local_today():
                raise ValueError("That date has passed. Please choose another date.")
            return choice.date.isoformat(), choice.date.isoformat()
        if not any(option.type == choice.type and all(
            getattr(option, key) == value for key, value in choice.model_dump().items()
            if key != "type" and value is not None
        ) for option in offered):
            raise ValueError("That choice is no longer offered for this step. Please choose a current option.")
        assert self._tool_registry is not None
        if package_flow and isinstance(choice, AddonChoice):
            return f"add-on {choice.action} {choice.courseId}", f"{choice.action} add-on {choice.courseId}"
        if package_flow and isinstance(choice, AddonContinueChoice):
            return "add-on done", "Tiếp tục"
        if isinstance(choice, ServiceConfirmationChoice):
            return "confirm services", "Confirm services"
        if isinstance(choice, BranchChoice):
            fresh = await self._tool_registry.get("searchShops").execute(SearchShopsRequest())
            shop = next((item for item in fresh.data if item.shopId == choice.branchId
                         and item.status.casefold() not in {"closed", "inactive"}), None) if fresh.success else None
            if shop is None:
                raise ValueError("That branch is no longer available. Please choose another branch.")
            if state.information_context.pending_slot == "shop":
                # The pending information intent needs the real name to resume its read-only path.
                return shop.shopName, shop.shopName
            state.last_tool_result = fresh.model_dump(mode="json")
            return f"shop id {shop.shopId}", shop.shopName
        if isinstance(choice, (ServiceChoice, AddonChoice)):
            shop_id = state.booking_context.shop_id
            if shop_id is None:
                raise ValueError("Please choose a branch first.")
            if isinstance(choice, AddonChoice) and not state.booking_context.course_id:
                raise ValueError("Choose a primary service before adding an add-on.")
            if isinstance(choice, AddonChoice) and choice.action == "remove":
                selected = next((item for item in state.booking_context.selected_course_options
                                 if item.get("courseType") == "addon" and item.get("courseId") == choice.courseId
                                 and item.get("duration") == choice.duration and item.get("price") == choice.price), None)
                if selected is None:
                    raise ValueError("That add-on is no longer selected.")
                return f"remove service {choice.courseId}", f"remove {selected['courseName']}"
            fresh = await self._tool_registry.get("searchCourses").execute(SearchCoursesRequest(shopId=shop_id))
            kind = "addon" if isinstance(choice, AddonChoice) else "main"
            course = next((item for item in fresh.data if item.courseId == choice.courseId
                           and item.courseType == kind and (item.status or "").casefold() != "inactive"), None) if fresh.success else None
            matching = [item for item in _valid_course_options(course) if item.duration == choice.duration
                        and (choice.price is None or item.price == choice.price)] if course else []
            option = matching[0] if len(matching) == 1 else None
            if option is None:
                raise ValueError("That service or duration is no longer available at this branch.")
            displayed = next((item for item in offered if item.type == ("addon" if kind == "addon" else "service")
                              and item.courseId == choice.courseId and item.duration == choice.duration
                              and item.price == option.price), None)
            if displayed is None or displayed.price != option.price:
                raise ValueError("That service price changed. Please choose the updated option.")
            state.last_tool_result = fresh.model_dump(mode="json")
            if isinstance(choice, AddonChoice):
                verb = "add" if choice.action == "add" else "remove"
                return f"{verb} service {choice.courseId} {choice.duration} min {option.price:,} VND", f"{verb} {course.courseName} · {choice.duration} min"
            words = (f"service {choice.courseId} " if state.phase == ConversationPhase.SEARCHING_COURSES else "")
            return f"{words}{choice.duration} min {option.price:,} VND", f"{course.courseName} · {choice.duration} min"
        if isinstance(choice, StaffChoice):
            if state.phase != ConversationPhase.SELECTING_THERAPIST or state.booking_context.number_of_people != 1:
                raise ValueError("That staff choice is no longer available for this booking.")
            fresh = await self._fetch_available_slots(state)
            ctx = state.booking_context
            slot = next((item for item in fresh.data if item.startTime.strftime("%H:%M") == ctx.start_time
                         and item.availableCapacity >= 1), None) if fresh.success else None
            ids = set(slot.availableTherapistIds or []) if slot else set()
            available = [item for item in fresh.therapists or [] if item.therapistId in ids]
            if not available or (choice.preferenceType == "specific" and not any(
                item.therapistId == choice.preferenceValue for item in available
            )) or (
                choice.preferenceType == "gender" and not any(item.gender == choice.preferenceValue for item in available)
            ):
                raise ValueError("That staff choice is no longer available. Please choose a current option.")
            state.last_tool_result = fresh.model_dump(mode="json")
            words = ("any" if choice.preferenceType == "no_preference" else
                     str(choice.preferenceValue).casefold() if choice.preferenceType == "gender" else
                     f"staff {choice.preferenceValue}")
            label = next(item.label for item in offered if item.type == "staff"
                         and item.preferenceType == choice.preferenceType and item.preferenceValue == choice.preferenceValue)
            return words, label
        if isinstance(choice, DateChoice):
            if choice.date < local_today():
                raise ValueError("That date has passed. Please choose another date.")
            candidate = state.model_copy(deep=True)
            candidate.booking_context.date = choice.date.isoformat()
            try:
                fresh = await self._fetch_available_slots(candidate)
            except ChatbotError as exc:
                raise ValueError("I couldn't recheck that date. Please try again.") from exc
            candidate.last_tool_result = fresh.model_dump(mode="json")
            if not fresh.success or not self._available_slots(candidate):
                raise ValueError("That date no longer has an available time. Please choose another date.")
            return choice.date.isoformat(), choice.date.isoformat()
        if isinstance(choice, GuestsChoice):
            return f"{choice.numberOfPeople} people", f"{choice.numberOfPeople} guests"
        if isinstance(choice, TimeChoice):
            if state.self_service_action == "purchase_package":
                value = choice.startTime.strftime("%H:%M")
                day_str = choice.date.isoformat()
                return f"{value} on {day_str}", f"{value} on {day_str}"
            candidate = state.model_copy(deep=True)
            candidate.booking_context.date = choice.date.isoformat()
            try:
                fresh = await self._fetch_available_slots(candidate)
            except ChatbotError as exc:
                raise ValueError("I couldn't recheck that time. Please try again.") from exc
            candidate.last_tool_result = fresh.model_dump(mode="json")
            value = choice.startTime.strftime("%H:%M")
            if not fresh.success or value not in {
                slot.startTime.strftime("%H:%M") for slot in self._available_slots(candidate)
            }:
                raise ValueError("That time is no longer available. Please ask me to check times again.")
            if state.offered_slot_time == value and state.booking_context.date == choice.date.isoformat():
                state.last_tool_result = fresh.model_dump(mode="json")
                return "yes", f"Confirm {value} on {choice.date.isoformat()}"
            return f"{value} on {choice.date.isoformat()}", f"{value} on {choice.date.isoformat()}"
        if isinstance(choice, PackageChoice):
            fresh = await self._tool_registry.get("listPackagePlans").execute(ListPackagePlansRequest())
            plan = next((item for item in fresh.data if item.planId == choice.packageId), None) if fresh.success else None
            if plan is None:
                raise ValueError("That package is no longer available. Please choose another package.")
            return f"package id {plan.planId}", plan.name
        if isinstance(choice, TreatmentChoice):
            shop_id = state.package_purchase_draft.get("shopId")
            if not shop_id:
                raise ValueError("Please choose a branch first.")
            fresh = await self._tool_registry.get("searchCourses").execute(SearchCoursesRequest(shopId=shop_id, type="main"))
            course = next((item for item in fresh.data if item.courseId == choice.courseId), None) if fresh.success else None
            if course is None:
                raise ValueError("That treatment is no longer available at this branch.")
            return f"course id {course.courseId}", course.courseName
        if isinstance(choice, PaymentMethodChoice):
            label = "Chuyển khoản QR" if choice.method == "qr" else "Tiền mặt tại quầy"
            return f"payment method {choice.method}", label
        if isinstance(choice, ConfirmationChoice):
            if state.pending_action and state.pending_action.tool_name in {"cancelBooking", "modifyBooking", "purchasePackage", "holdPackage"}:
                words = {"confirm": "yes", "change": "go back", "cancel": "no"}
            else:
                words = {"confirm": "yes", "change": "go back", "cancel": "start over"}
            labels = {"confirm": "Confirm booking", "change": "Change details", "cancel": "Cancel booking"}
            return words[choice.action], labels[choice.action]
        if isinstance(choice, BookingChoice):
            if state.phase != ConversationPhase.LOOKING_UP_BOOKING or not state.management_bookings:
                raise ValueError("Please ask me to look up your bookings first.")
            matched = next(
                (item for item in state.management_bookings if item.get("bookingId") == choice.bookingId),
                None,
            )
            if matched is None:
                raise ValueError("That booking is not in the current list. Please choose one of the listed bookings.")
            label = f"{matched.get('shopName', 'Branch')} on {matched.get('bookingDate')} at {matched.get('startTime')}"
            return f"__booking_choice__:{choice.bookingId}", label
        raise ValueError("Unknown choice")

    async def process_message(self, request: ChatRequest) -> ChatResponse:
        """Process a chat message."""
        await self.initialize()
        lock = self._session_locks.get(request.session_id)
        if lock is None:
            lock = asyncio.Lock()
            self._session_locks[request.session_id] = lock
        async with lock:
            try:
                if isinstance(self._session_store, RedisSessionStore):
                    async with self._session_store.session_lock(request.session_id):
                        return await self._process_message_unlocked(request)
                return await self._process_message_unlocked(request)
            except TimeoutError:
                record("result", "chat", "error")
                return ChatResponse(
                    success=False,
                    message=localize_reply("Your previous message is still being processed. Please try again.", request.locale or "en"),
                    session_id=request.session_id,
                    phase=ConversationPhase.GREETING,
                    error="SESSION_BUSY",
                )

    async def _process_message_unlocked(self, request: ChatRequest) -> ChatResponse:
        """Run one turn after its session lock has been acquired."""

        metrics = get_metrics()
        metrics.incr("chat_requests_total")

        state: ConversationState | None = None
        session: SessionData | None = None
        write_checkpointed = False
        reply_locale = detect_language(request.message or "") or request.locale or "en"
        try:
            assert self._rate_limiter is not None
            # user_id is supplied by the browser, so it is not an authenticated
            # rate-limit identity. The opaque session ID is the bearer key.
            self._rate_limiter.check(request.session_id)

            session_store = self._session_store
            assert session_store is not None
            session = await session_store.get_session(request.session_id)
            if session is None:
                session = await session_store.create_session(request.session_id, request.user_id)
                metrics.incr("sessions_created_total")

            locale = detect_language(request.message or "") or session.context.get("locale") or request.locale or "en"
            reply_locale = locale
            session.context["locale"] = locale
            state = self._restore_saved_state(session)
            user_text = request.message or ""
            if request.choice is not None:
                try:
                    user_text, displayed_choice = await self._resolve_choice(request.choice, state)
                except (ValueError, ChatbotError) as exc:
                    refreshed_choices: list[ChatChoiceOption] | None = None
                    if (isinstance(request.choice, TimeChoice)
                            and state.phase == ConversationPhase.SEARCHING_SLOTS
                            and state.booking_context.date == request.choice.date.isoformat()):
                        try:
                            fresh = await self._fetch_available_slots(state)
                            if fresh.success:
                                state.last_tool_result = fresh.model_dump(mode="json")
                                state.suggested_slots = []
                                state.offered_slot_time = None
                                state.suggested_slot_times = sorted({
                                    item.startTime.strftime("%H:%M") for item in fresh.data
                                    if item.availableCapacity >= (state.booking_context.number_of_people or 1)
                                })[:12]
                                session.conversation_state = state.model_dump()
                                await session_store.save_session(session)
                                refreshed_choices = choices_for_state(state)
                        except (ChatbotError, ValueError):
                            pass
                    elif (isinstance(request.choice, ServiceChoice)
                          and state.phase in {ConversationPhase.SEARCHING_COURSES, ConversationPhase.COLLECTING_INFO}
                          and state.booking_context.shop_id):
                        try:
                            fresh = await self._tool_registry.get("searchCourses").execute(
                                SearchCoursesRequest(shopId=state.booking_context.shop_id)
                            )
                            if fresh.success:
                                state.last_tool_result = fresh.model_dump(mode="json")
                                state.booking_context.catalog_courses = [item.model_dump(mode="json") for item in fresh.data]
                                session.conversation_state = state.model_dump()
                                await session_store.save_session(session)
                                refreshed_choices = choices_for_state(state)
                        except (ChatbotError, ValueError):
                            pass
                    elif isinstance(request.choice, StaffChoice) and state.phase == ConversationPhase.SELECTING_THERAPIST:
                        try:
                            fresh = await self._fetch_available_slots(state)
                            if fresh.success:
                                state.last_tool_result = fresh.model_dump(mode="json")
                                session.conversation_state = state.model_dump()
                                await session_store.save_session(session)
                                refreshed_choices = choices_for_state(state)
                        except (ChatbotError, ValueError):
                            pass
                    elif isinstance(request.choice, DateChoice) and state.phase == ConversationPhase.SEARCHING_SLOTS:
                        state.suggested_slots = [item for item in state.suggested_slots
                                                 if item.get("date") != request.choice.date.isoformat()]
                        session.conversation_state = state.model_dump()
                        await session_store.save_session(session)
                        refreshed_choices = choices_for_state(state)
                    return ChatResponse(
                        success=False, message=localize_reply(str(exc), locale),
                        session_id=session.session_id, phase=state.phase,
                        error="INVALID_CHOICE", booking_progress=state.booking_progress(),
                        choices=refreshed_choices if refreshed_choices is not None else
                                ([] if isinstance(request.choice, TimeChoice) else await self._response_choices(state)),
                    )
            else:
                displayed_choice = user_text
            draft_text = spoken_numbers_to_digits(user_text) if detect_language(user_text) == "vi" else user_text
            message = normalize_phone_numbers(
                canonicalize_vietnamese(draft_text)
                if detect_language(user_text) == "vi" else user_text)
            prior_write_status = state.last_write_status
            if state.pending_action and state.pending_action.status == "in_progress":
                set_operation_id(str(state.pending_action.arguments.get("idempotencyKey") or ""))
            if (state.lookup_access_verified_at is not None
                    and time_module.time() - state.lookup_access_verified_at >= 1800):
                state.lookup_access_token = None
                state.lookup_access_phone = None
                state.lookup_access_verified_at = None
                if state.pending_action and state.pending_action.tool_name in {"modifyBooking", "cancelBooking"}:
                    state.pending_action = None
                    state.phase = ConversationPhase.LOOKING_UP_BOOKING
            history = session.conversation_history or []
            conversation = Conversation(history=list(history))

            verification_reply = bool(state.lookup_pending_phone and re.fullmatch(r"\s*\d{6}\s*", message))
            conversation.add_message("user", "[verification code]" if verification_reply else displayed_choice)
            response_data = None
            response_success = True

            if state.pending_action and state.pending_action.status == "in_progress":
                response = await self._reconcile_in_progress(state, conversation, message)
                state = response.state
                response_message = response.message
                response_data = response.data
                response_success = response.success
            elif self._is_start_over(message):
                state = self._conversation_manager.reset(state)
                conversation = Conversation()
                conversation.add_message("user", message)
                conversation.add_message(
                    "assistant",
                    "Sure, let's start over. " + _welcome_message(),
                )
                metrics.incr("conversation_resets_total")
                response_message = "Sure, let's start over. " + _welcome_message()
            elif self._is_go_back(message):
                response = await self._go_back(state, conversation, metrics)
                state = response.state
                response_message = response.message
                response_data = response.data
                response_success = response.success
                metrics.incr("go_back_total")
            elif (request.choice is None
                  and state.phase in {ConversationPhase.GREETING, ConversationPhase.BOOKING_COMPLETE}
                  and not state.lookup_awaiting_phone and not is_late_question(message)
                  and (calc := calculate(message, state.information_context.pending_calc,
                                         detect_language(message) != "en")) is not None):
                calc_reply, state.information_context.pending_calc = calc
                conversation.add_message("assistant", calc_reply)
                response = IntentResponse(True, calc_reply, state, conversation)
                state, response_message, response_data, response_success = (
                    response.state, response.message, response.data, response.success)
            elif isinstance(request.choice, ServiceConfirmationChoice):
                response = await self._confirm_service_selection(state, conversation)
                state, response_message, response_data, response_success = (
                    response.state, response.message, response.data, response.success)
            elif isinstance(request.choice, ServiceChoice) and (
                state.phase != ConversationPhase.SEARCHING_COURSES or state.booking_context.course_id is not None
            ):
                response = await self._select_primary_from_choice(request.choice, state, conversation)
                state, response_message, response_data, response_success = (
                    response.state, response.message, response.data, response.success)
            elif (isinstance(request.choice, AddonChoice) and state.self_service_action != "purchase_package") \
                    or _is_course_change_request(message, state):
                response = await self._handle_extra_course_reply(message, state, conversation)
                assert response is not None
                state, response_message, response_data, response_success = (
                    response.state, response.message, response.data, response.success)
            else:
                classified = self._classify_intent(message)
                info_intent = classify_information(message, state) or classify_information(user_text, state)
                info_ctx = state.information_context
                if (classified.intent == IntentType.BOOK_MASSAGE
                        or (info_intent and info_ctx.pending_intent and info_intent != info_ctx.pending_intent)):
                    info_ctx.pending_intent = info_ctx.pending_slot = info_ctx.pending_message = None
                    if classified.intent == IntentType.BOOK_MASSAGE:
                        info_ctx.recommendation_request = None
                selected_inquiry_course = next(
                    (name for name in info_ctx.last_names if info_ctx.awaiting_booking_course
                     and unaccent(user_text).strip(" .!?") == unaccent(name)), None,
                )
                booking_from_inquiry = (state.phase == ConversationPhase.GREETING
                                        and info_ctx.last_kind == "course" and info_ctx.last_names
                                        and (selected_inquiry_course or re.search(
                                            r"\b(?:book|reserve|dat lich|dat cho)\b", unaccent(message))))
                if (info_intent is None and classified.intent == IntentType.UNKNOWN
                        and self._settings.openai_api_key
                        and state.phase in {ConversationPhase.GREETING, ConversationPhase.BOOKING_COMPLETE}):
                    try:
                        semantic_intent = await self._intent_extractor.extract_inquiry(conversation)
                        if semantic_intent != IntentType.UNKNOWN:
                            info_intent = semantic_intent
                    except Exception:
                        self._logger.exception("Read-only inquiry classification failed")
                if classified.intent == IntentType.BOOK_MASSAGE and state.phase == ConversationPhase.BOOKING_COMPLETE:
                    completed_booking = state.completed_booking
                    access_token = state.lookup_access_token
                    access_phone = state.lookup_access_phone
                    access_verified_at = state.lookup_access_verified_at
                    lookup_phone = state.lookup_phone
                    state = self._conversation_manager.reset(state)
                    state.completed_booking = completed_booking
                    state.lookup_access_token = access_token
                    state.lookup_access_phone = access_phone
                    state.lookup_access_verified_at = access_verified_at
                    state.lookup_phone = lookup_phone
                informational = classified.intent == IntentType.FAQ or info_intent in {IntentType.POLICY_FAQ, IntentType.GENERAL_FAQ}
                lookup_reply = bool(state.lookup_awaiting_phone and re.search(r"(?<!\d)\d{9,11}(?!\d)", message))
                if state.lookup_pending_phone and re.fullmatch(r"\s*\d{6}\s*", message):
                    response = await self._verify_lookup_code(message.strip(), state, conversation, metrics)
                elif (
                    state.awaiting_booking_verification
                    and state.lookup_pending_phone
                    and re.fullmatch(r"\s*(?:resend(?:\s+(?:code|otp))?|gui\s+lai\s+ma)\s*", unaccent(message))
                ):
                    response = await self._send_booking_otp_challenge(state.lookup_pending_phone, state, conversation)
                elif getattr(self, "_self_service", None) is not None and (
                    classified.intent in {
                        IntentType.PURCHASE_PACKAGE,
                        IntentType.VIEW_PACKAGES,
                        IntentType.PAUSE_PACKAGE,
                        IntentType.VIEW_INVOICES,
                        IntentType.VIEW_LOYALTY,
                    }
                    or (
                        state.self_service_action == "purchase_package"
                        and (
                            isinstance(request.choice, (
                                PackageChoice, BranchChoice, TreatmentChoice, AddonChoice,
                                AddonContinueChoice, DateChoice, TimeChoice, PaymentMethodChoice,
                            ))
                            or not re.search(
                                r"\b(?:bk\d+|lich dat|lich hen|booking|appointment|reservation|dat lich|dat cho)\b",
                                unaccent(message),
                            )
                        )
                    )
                    or (
                        state.self_service_action not in {None, "purchase_package"}
                        and classified.intent not in {
                                IntentType.BOOK_MASSAGE,
                                IntentType.LOOKUP_BOOKING,
                                IntentType.CANCEL_BOOKING,
                                IntentType.MODIFY_BOOKING,
                                IntentType.GREETING,
                                IntentType.GOODBYE,
                                IntentType.HELP,
                        }
                    )
                ):
                    ss_res = await self._self_service.handle(classified.intent, message, state, conversation)
                    assert ss_res is not None
                    ss_success, ss_msg, ss_data = ss_res
                    response = IntentResponse(ss_success, ss_msg, state, conversation, data=ss_data)
                elif (isinstance(request.choice, BranchChoice)
                      and info_ctx.pending_slot == "shop" and info_ctx.pending_intent is not None):
                    assert self._tool_registry is not None
                    inquiry = await InformationAssistant(self._tool_registry, locale=locale).answer(
                        info_ctx.pending_intent, message, state
                    )
                    msg = inquiry.message + self._booking_resume_prompt(state)
                    conversation.add_message("assistant", msg)
                    response = IntentResponse(inquiry.success, msg, state, conversation, data=inquiry.data)
                elif (classified.intent in {IntentType.CANCEL_BOOKING, IntentType.MODIFY_BOOKING}
                      and not informational
                      and not (state.management_action == "modify"
                               and classified.intent == IntentType.MODIFY_BOOKING)
                      and state.phase != ConversationPhase.CONFIRMING_ACTION
                      and not (classified.intent == IntentType.MODIFY_BOOKING
                               and state.phase in {
                                   ConversationPhase.SEARCHING_SHOPS, ConversationPhase.SEARCHING_COURSES,
                                   ConversationPhase.COLLECTING_INFO, ConversationPhase.SEARCHING_SLOTS,
                                   ConversationPhase.COLLECTING_PHONE,
                               }
                               and not re.search(
                                   r"\b(?:my|existing|confirmed)\s+(?:booking|appointment|reservation)\b|"
                                   r"\b(?:lich\s+da\s+dat|lich\s+hen\s+cu|lich\s+cua\s+toi|don\s+da\s+dat)\b",
                                   unaccent(user_text),
                               ))):
                    response = await self._start_booking_management(classified.intent, message, state, conversation, metrics)
                elif (not (info_intent and not (correction_field(draft_text) or (state.editing_draft and bare_change_field(draft_text))) and not state.awaiting_draft_change)
                      and (response := await self._handle_draft_change(draft_text, state, conversation)) is not None):
                    if (not response.success and response.state.pending_action
                            and response.state.pending_action.tool_name == "createBooking"):
                        response.state.invalidate_availability()
                        response.state.phase = ConversationPhase.COLLECTING_INFO
                elif booking_from_inquiry:
                    selected_name = selected_inquiry_course or info_ctx.course_name
                    if selected_name and info_ctx.shop_name:
                        info_ctx.awaiting_booking_course = False
                        booking_intent = Intent(intent=IntentType.BOOK_MASSAGE, slots=_slots_from_message(message))
                        response = await self._handle_booking_intent(
                            booking_intent, f"{info_ctx.shop_name} {selected_name} {message}",
                            state, conversation, metrics,
                        )
                    else:
                        info_ctx.awaiting_booking_course = True
                        msg = ("Bạn muốn đặt dịch vụ nào? " if locale == "vi" else
                               "Which service would you like to book? ") + ", ".join(info_ctx.last_names)
                        conversation.add_message("assistant", msg)
                        response = IntentResponse(True, msg, state, conversation)
                elif info_intent and info_intent not in {IntentType.POLICY_FAQ, IntentType.GENERAL_FAQ}:
                    try:
                        assert self._tool_registry is not None
                        inquiry = await InformationAssistant(self._tool_registry, locale=locale).answer(info_intent, message, state)
                        msg = inquiry.message + self._booking_resume_prompt(state)
                        conversation.add_message("assistant", msg)
                        response = IntentResponse(inquiry.success, msg, state, conversation, data=inquiry.data)
                        metrics.incr("intents_handled_total", labels={"intent": info_intent.value})
                    except ChatbotError as exc:
                        self._logger.exception(
                            "Business information API failure",
                            extra={"intent": info_intent.value, "error": str(exc)},
                        )
                        msg = (
                            "Hiện không thể tải thông tin dịch vụ từ hệ thống. Vui lòng thử lại sau."
                            if locale == "vi"
                            else "I couldn't verify that business information right now. Please try again shortly."
                        )
                        conversation.add_message("assistant", msg)
                        response = IntentResponse(False, msg, state, conversation)
                    except Exception as exc:
                        self._logger.exception(
                            "Unexpected error during business information inquiry",
                            extra={"intent": info_intent.value, "error": str(exc)},
                        )
                        msg = (
                            "Hiện không thể kiểm tra thông tin này lúc này. Vui lòng thử lại sau."
                            if locale == "vi"
                            else "I couldn't verify that business information right now. Please try again shortly."
                        )
                        conversation.add_message("assistant", msg)
                        response = IntentResponse(False, msg, state, conversation)
                elif informational:
                    response = await self._run_faq(
                        message, state, conversation, metrics
                    )
                elif classified.intent == IntentType.LOOKUP_BOOKING or lookup_reply:
                    if classified.intent == IntentType.LOOKUP_BOOKING and not lookup_reply and not state.lookup_awaiting_phone:
                        self._clear_management_selection(state, keep_action=False)
                        if state.pending_action and state.pending_action.tool_name in {"modifyBooking", "cancelBooking"}:
                            state.pending_action = None
                            state.phase = ConversationPhase.LOOKING_UP_BOOKING
                    response = await self._run_lookup_booking(
                        message, state, conversation, metrics,
                    )
                elif state.phase == ConversationPhase.BOOKING_UNCERTAIN:
                    msg = (
                        "Please check whether that booking was created before starting another. "
                        "You can ask me to check your booking by phone."
                    )
                    conversation.add_message("assistant", msg)
                    response = IntentResponse(False, msg, state, conversation)
                else:
                    response = await self._handle_management_reply(message, state, conversation, session)
                    if response is None:
                        response = await self._handle_alternative_reply(message, state, conversation)
                    if response is None:
                        response = await self._handle_extra_course_reply(message, state, conversation)
                    if response is None:
                        ambiguous = ambiguous_booking_fields(user_text)
                        booking_turn = classified.intent == IntentType.BOOK_MASSAGE or state.phase in {
                            ConversationPhase.SEARCHING_SHOPS, ConversationPhase.SEARCHING_COURSES,
                            ConversationPhase.COLLECTING_INFO, ConversationPhase.SEARCHING_SLOTS,
                            ConversationPhase.COLLECTING_PHONE, ConversationPhase.CONFIRMING_ACTION,
                        }
                        if ambiguous and booking_turn:
                            msg = f"I heard more than one {', '.join(sorted(ambiguous))} value. Which should I use?"
                            conversation.add_message("assistant", msg)
                            response = IntentResponse(False, msg, state, conversation)
                        else:
                            details = await self._extract_turn_details(message, state, classified)
                            response = await self._apply_booking_revision(
                                message, details, state, conversation
                            )
                            if response is None:
                                response = await self._handle_booking_confirmation_reply(
                                    message, state, conversation, session
                                )
                if response is None:
                    response = await self._handle_service_confirmation_reply(message, state, conversation)
                if response is None:
                    response = await self._handle_therapist_reply(message, state, conversation)
                if response is None:
                    response = await self._handle_phone_reply(message, state, conversation)
                if response is None:
                    response = await self._handle_slot_reply(message, state, conversation)
                if response is None:
                    response = await self._handle_shop_reply(message, state, conversation)
                if response is None:
                    response = await self._handle_course_reply(message, state, conversation)
                if response is None:
                    response = await self._handle_booking_detail_reply(
                        message, state, conversation
                    )
                if response is None:
                    intent = classified
                    if intent.intent == IntentType.BOOK_MASSAGE:
                        intent.slots = details
                    response = await self._handle_intent(
                        intent, message, state, session.session_id, conversation
                    )
                if (isinstance(request.choice, TimeChoice) and response.success
                        and response.state.phase == ConversationPhase.SEARCHING_SLOTS
                        and response.state.offered_slot_time == request.choice.startTime.strftime("%H:%M")
                        and response.state.booking_context.date == request.choice.date.isoformat()):
                    # A verified click answers the slot question in one interaction.
                    # The normal slot handler still checks the offered result and
                    # final creation retains its separate explicit confirmation.
                    response = await self._handle_slot_reply("yes", response.state, response.conversation) or response
                state = response.state
                response_message = response.message
                response_data = response.data
                response_success = response.success

            state.assert_invariants()
            session.conversation_state = state.model_dump()
            session.conversation_history = conversation.history
            if not state.pending_action or state.pending_action.status != "in_progress":
                write_checkpointed = bool(session.context.pop("write_in_progress", None))
            await session_store.save_session(session)
            if state.last_write_status != prior_write_status and state.last_write_status in {"committed", "rejected"}:
                record("write", "booking", state.last_write_status,
                       operation_id=state.last_write_operation_id)
            if prior_write_status == "in_progress":
                recovery_outcome = (state.last_write_status if state.last_write_status in {"committed", "rejected"}
                                    else "uncertain")
                record("recovery", "reconcile", recovery_outcome,
                       operation_id=state.last_write_operation_id)
                if recovery_outcome == "uncertain":
                    record("write", "booking", "uncertain",
                           operation_id=state.last_write_operation_id)
            elif state.phase == ConversationPhase.BOOKING_UNCERTAIN:
                record("write", "booking", "uncertain",
                       operation_id=state.last_write_operation_id)
            record("result", "chat", "ok" if response_success else "error")

            return ChatResponse(
                success=response_success,
                message=localize_reply(response_message, locale),
                session_id=session.session_id,
                phase=state.phase,
                data=response_data,
                error=None,
                booking_progress=state.booking_progress(),
                choices=await self._response_choices(state) if response_success else choices_for_state(state),
            )
        except WriteCheckpointError:
            record("result", "chat", "error")
            msg = "The change was not submitted because I couldn't save its operation ID. Please confirm again."
            return ChatResponse(
                success=False, message=localize_reply(msg, reply_locale),
                session_id=request.session_id,
                phase=state.phase if state else ConversationPhase.ERROR,
                error="WRITE_NOT_STARTED",
                booking_progress=state.booking_progress() if state else None,
            )
        except SessionRecoveryRequired as e:
            self._logger.error("Unsafe saved booking state", exc_info=e,
                               extra={"session_ref": hashlib.sha256(request.session_id.encode()).hexdigest()[:12]})
            return ChatResponse(
                success=False,
                message=localize_reply("I couldn't verify a previous booking attempt. Please check your booking by phone before trying again.", reply_locale),
                session_id=request.session_id,
                phase=ConversationPhase.BOOKING_UNCERTAIN,
                error="SESSION_RECOVERY_REQUIRED",
            )
        except RateLimitExceeded as e:
            record("result", "chat", "error")
            metrics.incr("rate_limit_exceeded_total")
            self._logger.warning("Rate limit exceeded", extra={"session_ref": hashlib.sha256(request.session_id.encode()).hexdigest()[:12]})
            return ChatResponse(
                success=False,
                message=localize_reply(str(e), reply_locale),
                session_id=request.session_id,
                phase=state.phase if state else ConversationPhase.GREETING,
                error="RATE_LIMIT_EXCEEDED",
                booking_progress=state.booking_progress() if state else None,
            )
        except Exception as e:
            record("result", "chat", "error")
            metrics.incr("chat_errors_total", labels={"error_type": type(e).__name__})
            if session and (write_checkpointed or session.context.get("write_in_progress")):
                msg = "I couldn't save the write result. Please ask me to check it before another change."
                recovery_state = state.model_copy(deep=True) if state else None
                if recovery_state:
                    recovery_state.phase = ConversationPhase.BOOKING_UNCERTAIN
                return ChatResponse(
                    success=False, message=localize_reply(msg, reply_locale),
                    session_id=session.session_id,
                    phase=ConversationPhase.BOOKING_UNCERTAIN,
                    error="WRITE_RECONCILIATION_REQUIRED",
                    booking_progress=recovery_state.booking_progress() if recovery_state else None,
                )
            if self._recovery_handler and state and session:
                new_state, user_message = self._recovery_handler.handle_failure(e, state, session)
                session.conversation_state = new_state.model_dump()
                assert self._session_store is not None
                await self._session_store.save_session(session)
                record("recovery", "handler", "activated")
                return ChatResponse(
                    success=False,
                    message=localize_reply(user_message, reply_locale),
                    session_id=session.session_id,
                    phase=new_state.phase,
                    error="RECOVERY_ACTIVATED",
                    booking_progress=new_state.booking_progress(),
                )
            self._logger.error("Unhandled exception in chat processing", exc_info=e)
            return ChatResponse(
                success=False,
                message=localize_reply("An unexpected error occurred. Please try again later.", reply_locale),
                session_id=request.session_id,
                phase=ConversationPhase.ERROR,
                error="UNHANDLED_EXCEPTION",
            )

    def _is_start_over(self, message: str) -> bool:
        """Check for 'start over' keywords in English or Vietnamese."""
        plain = unaccent(message).strip(" .!?")
        return plain in {
            "start over", "restart", "reset",
            "bat dau lai", "lam lai", "lam lai tu dau", "bat dau moi",
        }

    def _is_go_back(self, message: str) -> bool:
        """Check for 'go back' keywords."""
        return message.lower().strip() in ("go back", "back")

    async def _go_back(
        self, state: ConversationState, conversation: Conversation, metrics: Any
    ) -> IntentResponse:
        """Return to the preceding booking choice without discarding other details."""
        ctx = state.booking_context
        if state.phase in {
            ConversationPhase.CONFIRMING_ACTION, ConversationPhase.COLLECTING_PHONE,
            ConversationPhase.SEARCHING_SLOTS,
        }:
            if state.phase == ConversationPhase.CONFIRMING_ACTION:
                state.editing_draft = True
            state.pending_action = None
            state.offered_slot_time = None
            state.suggested_slot_times = []
            if state.phase == ConversationPhase.SEARCHING_SLOTS:
                state.slot_confirmed = False
            state.phase = ConversationPhase.COLLECTING_INFO
            msg = "Sure. What would you like to change?"
        elif state.phase == ConversationPhase.COLLECTING_INFO:
            ctx.course_id = ctx.course_name = None
            ctx.course_duration_options = []
            ctx.catalog_courses = []
            ctx.selected_course_options = []
            ctx.primary_price = None
            ctx.therapist_preference_type = None
            ctx.therapist_preference_value = None
            ctx.duration = None
            state.phase = ConversationPhase.SEARCHING_COURSES
            return await self._run_search_courses(state, conversation, metrics)
        elif state.phase == ConversationPhase.SEARCHING_COURSES:
            ctx.shop_id = ctx.shop_name = None
            ctx.course_id = ctx.course_name = None
            ctx.course_duration_options = []
            ctx.catalog_courses = []
            ctx.selected_course_options = []
            ctx.primary_price = None
            ctx.duration = None
            state.phase = ConversationPhase.SEARCHING_SHOPS
            return await self._run_search_shops(state, conversation, metrics)
        elif state.phase == ConversationPhase.BOOKING_COMPLETE:
            msg = "That booking is already confirmed. Tell me if you'd like to book another visit."
        else:
            state = self._conversation_manager.reset(state)
            msg = _welcome_message()
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _extract_therapist_preference_from_message(
        self, message: str, state: ConversationState
    ) -> None:
        """Extract therapist gender or preferred therapist name without claiming availability."""
        ctx = state.booking_context
        if ctx.shop_id is None or ctx.therapist_preference_type is not None:
            return
        gender = extract_therapist_gender(message)
        if gender:
            ctx.therapist_preference_type = "gender"
            ctx.therapist_preference_value = gender
            ctx.therapist_availability_verified = False
            return
        plain = unaccent(message)
        if not re.search(r"\b(?:nhan vien|ky thuat vien|ktv|therapist|staff)\b", plain):
            return
        if self._tool_registry is None or not self._tool_registry.has("listTherapists"):
            return
        try:
            listed = await self._tool_registry.get("listTherapists").execute(
                ListTherapistsRequest(shopId=ctx.shop_id)
            )
        except Exception:
            return
        if not getattr(listed, "success", False) or not isinstance(getattr(listed, "data", None), list):
            return
        name_query = re.sub(r"\b(?:ngay mai|sang mai|chieu mai|trua mai|toi mai)\b", "", plain)
        matches = [
            p for p in listed.data
            if getattr(p, "name", None) and len(unaccent(p.name)) >= 2 and unaccent(p.name) in name_query
        ]
        if len(matches) == 1:
            ctx.therapist_preference_type = "specific"
            ctx.therapist_preference_value = matches[0].therapistId
            ctx.preferred_therapist_name = matches[0].name
            ctx.therapist_availability_verified = False

    async def _extract_turn_details(
        self, message: str, state: ConversationState, intent: Intent
    ) -> dict[str, str | int]:
        details = _slots_from_message(message)
        booking_phases = {
            ConversationPhase.SEARCHING_SHOPS, ConversationPhase.SEARCHING_COURSES,
            ConversationPhase.COLLECTING_INFO, ConversationPhase.SEARCHING_SLOTS,
            ConversationPhase.COLLECTING_PHONE, ConversationPhase.CONFIRMING_ACTION,
        }
        if not self._settings.openai_api_key or (
            state.phase not in booking_phases and intent.intent != IntentType.BOOK_MASSAGE
        ):
            return details
        try:
            candidate = await self._intent_extractor.extract_details(message, {
                "local_date": local_today().isoformat(),
                "booking_phase": state.phase.value,
                "known_shop": state.booking_context.shop_name,
                "known_service": state.booking_context.course_name,
            })
            for key, value in validated_llm_details(message, candidate).items():
                details.setdefault(key, value)
        except Exception:
            self._logger.exception("Booking detail extraction failed")
        return details

    async def _checkpoint_write(
        self, state: ConversationState, conversation: Conversation, session: SessionData,
    ) -> None:
        """Save the exact keyed request before any Flask write can start."""
        assert state.pending_action is not None and self._session_store is not None
        if not state.pending_action.arguments.get("idempotencyKey"):
            state.pending_action.arguments["idempotencyKey"] = str(uuid4())
        state.pending_action.status = "in_progress"
        state.set_write_status("in_progress")
        session.context["write_in_progress"] = True
        session.conversation_state = state.model_dump()
        session.conversation_history = conversation.history
        try:
            await self._session_store.save_session(session)
            set_operation_id(state.pending_action.arguments["idempotencyKey"])
            record("write", state.pending_action.tool_name, "in_progress")
        except Exception as error:
            state.pending_action.status = "pending"
            state.set_write_status("not_started")
            session.context.pop("write_in_progress", None)
            raise WriteCheckpointError() from error

    async def _reconcile_in_progress(
        self, state: ConversationState, conversation: Conversation, message: str,
    ) -> IntentResponse:
        """Replay a keyed write to learn whether Flask committed it."""
        pending = state.pending_action
        assert pending is not None and self._tool_registry is not None
        if not pending.arguments.get("idempotencyKey"):
            msg = "This earlier change has no replay ID. Contact the shop before another change."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        if pending.tool_name in {"modifyBooking", "cancelBooking"} and not pending.arguments.get("accessToken"):
            if not state.lookup_phone or self._http_client is None:
                msg = "I need the original verified phone before checking this change. Contact the shop if it is unavailable."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            if state.lookup_pending_phone and re.fullmatch(r"\s*\d{6}\s*", message):
                try:
                    verified = await self._http_client.post('/booking-access/verifications', json={
                        'phoneNumber': state.lookup_phone, 'code': message.strip(),
                    })
                except ChatbotError:
                    msg = "That verification code was invalid or expired. Please ask me to send another."
                    conversation.add_message("assistant", msg)
                    return IntentResponse(False, msg, state, conversation)
                state.lookup_access_token = verified['data']['accessToken']
                state.lookup_access_verified_at = time_module.time()
                pending.arguments['accessToken'] = state.lookup_access_token
                state.lookup_pending_phone = None
            else:
                try:
                    await self._http_client.post('/booking-access/challenges', json={
                        'phoneNumber': state.lookup_phone,
                    })
                except ChatbotError:
                    msg = "I couldn't send a verification code right now. Please ask me to try again."
                    conversation.add_message("assistant", msg)
                    return IntentResponse(False, msg, state, conversation)
                state.lookup_pending_phone = state.lookup_phone
                msg = "Phone verification expired. Please enter the new six-digit code so I can check the change."
                conversation.add_message("assistant", msg)
                return IntentResponse(True, msg, state, conversation)
        tool = self._tool_registry.get(pending.tool_name)
        try:
            result = await tool.execute(tool.RequestModel(**pending.arguments))
        except ChatbotError as error:
            if error.retryable or error.code in {
                ChatbotErrorCode.GATEWAY_TIMEOUT, ChatbotErrorCode.GATEWAY_CONNECTION_ERROR,
                ChatbotErrorCode.INTERNAL_SERVER_ERROR,
            }:
                state.phase = ConversationPhase.BOOKING_UNCERTAIN
                msg = "Flask has not returned a conclusive result yet. Please ask me to check again."
            else:
                state.pending_action = None
                state.set_write_status("rejected")
                state.phase = (ConversationPhase.COLLECTING_INFO if pending.tool_name == "createBooking"
                               else ConversationPhase.LOOKING_UP_BOOKING)
                msg = f"Flask rejected the pending change: {error.message}"
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        except Exception:
            state.phase = ConversationPhase.BOOKING_UNCERTAIN
            msg = "Flask has not returned a conclusive result yet. Please ask me to check again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        expected_statuses = {"Cancelled", "CANCELLED"} if pending.tool_name == "cancelBooking" else {"Booked", "CONFIRMED"}
        if (not result.success or not result.bookingId
                or (pending.tool_name in {"modifyBooking", "cancelBooking"}
                    and result.status not in expected_statuses)):
            state.phase = ConversationPhase.BOOKING_UNCERTAIN
            msg = "I couldn't verify the write result yet. Please ask me to check again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.pending_action = None
        if pending.tool_name == "createBooking":
            if not result.bookingCode or (result.status and result.status not in {"Booked", "PENDING_PAYMENT", "CONFIRMED"}):
                state.pending_action = pending
                state.phase = ConversationPhase.BOOKING_UNCERTAIN
                msg = "Flask returned an incomplete booking result. Please ask me to check again."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            state.set_write_status("committed")
            state.finish_booking(result.bookingCode, result.bookingId)
            if result.status == "PENDING_PAYMENT":
                payment_data = self._build_pending_payment_data(
                    booking_id=result.bookingId,
                    booking_code=result.bookingCode,
                    status=result.status,
                    total_amount=result.totalAmount,
                    currency=result.currency,
                    hold=result.hold,
                    payment=result.payment,
                    payment_token=result.paymentToken,
                    invoice_url=result.invoiceUrl,
                )
                msg = self._format_pending_payment_message(
                    booking_code=result.bookingCode,
                    status_text=" Status: PENDING_PAYMENT.",
                    booking_id_text=f" Booking ID: {result.bookingId}.",
                    price_text="",
                    assigned="",
                    payment=result.payment,
                    invoice_url=payment_data["invoiceUrl"],
                )
                conversation.add_message("assistant", msg)
                return IntentResponse(True, msg, state, conversation, data=payment_data)
            else:
                msg = f"Flask confirmed your booking. Code: {result.bookingCode}. Status: {result.status or 'Booked'}. Booking ID: {result.bookingId}."
        else:
            state.phase = ConversationPhase.ACTION_COMPLETE
            self._clear_management_selection(state)
            state.set_write_status("committed")
            verb = "cancelled" if pending.tool_name == "cancelBooking" else "updated"
            msg = f"Flask confirmed booking {result.bookingId} was {verb}. Status: {result.status}."
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _handle_draft_change(
        self, message: str, state: ConversationState, conversation: Conversation,
    ) -> IntentResponse | None:
        """Apply an explicit draft edit before the current step can consume it."""
        active = state.phase in {
            ConversationPhase.SEARCHING_SHOPS, ConversationPhase.SEARCHING_COURSES,
            ConversationPhase.COLLECTING_INFO, ConversationPhase.SEARCHING_SLOTS,
            ConversationPhase.SELECTING_THERAPIST, ConversationPhase.COLLECTING_PHONE,
            ConversationPhase.CONFIRMING_ACTION,
        }
        if not active:
            return None
        requested = correction_field(message) or (bare_change_field(message) if state.editing_draft else None)
        if (state.awaiting_draft_change and requested is None and "?" in message
                and re.match(r"^(?:what|which|how|where|when|can|do|does|is|are|show|list|co|bao nhieu|chi nhanh|cua hang|dich vu)\b",
                             unaccent(message).strip())
                and classify_information(message, state)):
            return None
        field: DraftField | None = requested or state.awaiting_draft_change
        if field is None and state.booking_context.shop_id and state.phase not in {
            ConversationPhase.SEARCHING_SHOPS, ConversationPhase.SELECTING_THERAPIST,
        }:
            # A bare branch name can replace the current branch at any step.
            words = message.strip().split()
            if 1 <= len(words) <= 5 and all(word[0].isupper() and word.isalpha() for word in words):
                field = "shop"
        if field is None:
            return None

        if state.awaiting_draft_change == "therapist" and requested is None:
            return await self._handle_therapist_reply(message, state, conversation)

        state.editing_draft = True
        if requested and requested != state.awaiting_draft_change:
            state.awaiting_draft_change = None

        ctx = state.booking_context
        details = extract_booking_details(message)
        if field == "phone_number":
            phone = BOOKING_PHONE_RE.search(message)
            if phone is None:
                state.awaiting_draft_change = "phone_number"
                state.record_draft_change("phone_number", None, "awaiting_value")
                state.pending_action = None
                state.phase = ConversationPhase.COLLECTING_PHONE
                msg = ("That phone number looks incomplete or invalid. Please enter 10-11 digits, for example 0901234567."
                       if looks_like_phone_attempt(message)
                       else "What phone number should we use for the booking?")
                conversation.add_message("assistant", msg)
                return IntentResponse(True, msg, state, conversation)
            ctx.phone_number = phone.group(0)
            state.awaiting_draft_change = None
            state.record_draft_change("phone_number", ctx.phone_number, "applied")
            state.pending_action = None
            return await self._prepare_booking_confirmation(state, conversation)
        if field == "shop":
            assert self._tool_registry is not None
            try:
                shops_tool = self._tool_registry.get("searchShops")
                if shops_tool is None:
                    return None
                shops_result = await shops_tool.execute(SearchShopsRequest())
                if not shops_result.success:
                    raise ValueError("shop lookup failed")
            except (ChatbotError, ValueError):
                state.record_draft_change("shop", message, "failed")
                msg = "I couldn't verify the branch change. Your previous booking details remain unchanged."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            available_shops = [shop for shop in shops_result.data or []
                               if shop.status.casefold() not in {"closed", "inactive"}]
            selected, status = _shop_selection(message, available_shops)
            if selected is not None and correction_field(message) is None and state.awaiting_draft_change is None:
                if unaccent(message).strip() not in unaccent(selected.shopName):
                    return None
            if selected is None:
                if field != state.awaiting_draft_change and correction_field(message) is None:
                    return None
                state.awaiting_draft_change = "shop"
                state.record_draft_change("shop", message, "awaiting_value")
                if state.pending_action and state.pending_action.tool_name == "createBooking":
                    state.invalidate_availability()
                state.phase = ConversationPhase.SEARCHING_SHOPS
                state.last_tool_result = shops_result.model_dump(mode="json")
                msg = ("That branch is ambiguous. " if status == "ambiguous" else "") + "Which branch would you like to book at?"
                if not any(choice.type == "branch" for choice in choices_for_state(state)):
                    msg += "\n" + "\n".join(f"- {shop.shopName}" for shop in available_shops)
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            if selected.shopId == ctx.shop_id:
                state.awaiting_draft_change = None
                state.record_draft_change("shop", selected.shopName, "applied")
                if ctx.course_id:
                    state.phase = ConversationPhase.COLLECTING_INFO
                    response = await self._advance_booking_details(state, conversation)
                else:
                    state.phase = ConversationPhase.SEARCHING_COURSES
                    response = await self._run_search_courses(state, conversation, get_metrics())
                response.message = f"The booking is already at {selected.shopName}. " + response.message
                response.conversation.history[-1][1] = response.message
                return response
            try:
                courses_result = await self._tool_registry.get("searchCourses").execute(SearchCoursesRequest(shopId=selected.shopId))
                if not courses_result.success:
                    raise ValueError("course lookup failed")
            except (ChatbotError, ValueError):
                state.record_draft_change("shop", selected.shopName, "failed")
                msg = "I couldn't verify that branch's services. Your previous booking details remain unchanged."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            previous = state.model_copy(deep=True)
            old_name, old_duration = ctx.course_name, ctx.duration
            state.select_shop(selected.shopId, selected.shopName)
            catalog = [course for course in courses_result.data or [] if course.courseType in {"main", "addon"}
                       and course.status not in {"inactive", "Inactive"} and _valid_course_options(course)]
            ctx.catalog_courses = [course.model_dump(mode="json") for course in catalog]
            compatible = next((course for course in catalog if course.courseType == "main"
                               and old_name and unaccent(course.courseName) == unaccent(old_name)), None)
            if compatible:
                self._set_primary_course(state, compatible, catalog)
                if old_duration in ctx.course_duration_options:
                    ctx.duration = old_duration
                else:
                    ctx.duration = None
                state.phase = ConversationPhase.COLLECTING_INFO
                state.awaiting_draft_change = None
                response = await self._advance_booking_details(state, conversation)
                if not response.success:
                    previous.invalidate_availability()
                    previous.phase = ConversationPhase.COLLECTING_INFO
                    previous.record_draft_change("shop", selected.shopName, "failed")
                    msg = "I couldn't verify that branch change. Your previous booking details remain unchanged."
                    conversation.add_message("assistant", msg)
                    return IntentResponse(False, msg, previous, conversation)
                response.message = f"Branch changed to {selected.shopName}. " + response.message
                response.conversation.history[-1][1] = response.message
                state.record_draft_change("shop", selected.shopName, "applied")
                return response
            state.phase = ConversationPhase.SEARCHING_COURSES
            state.last_tool_result = SearchCoursesResponse(success=True, data=catalog, message="Success").model_dump(mode="json")
            state.awaiting_draft_change = None
            state.record_draft_change("shop", selected.shopName, "applied")
            msg = f"Branch changed to {selected.shopName}. Which service would you like? Please choose a main service below!"
            if not any(choice.type == "service" for choice in choices_for_state(state)):
                msg += "\n" + (_service_fallback(catalog) or "No main services are currently available.")
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)

        if field == "course":
            if not ctx.shop_id:
                state.record_draft_change("course", message, "failed")
                msg = "Please choose a branch first."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            assert self._tool_registry is not None
            try:
                result = await self._tool_registry.get("searchCourses").execute(SearchCoursesRequest(shopId=ctx.shop_id))
                if not result.success:
                    raise ValueError("catalog lookup failed")
            except (ChatbotError, ValueError):
                state.record_draft_change("course", message, "failed")
                msg = "I couldn't verify the service change. Your previous booking details remain unchanged."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            catalog = [item for item in result.data or [] if item.courseType == "main"
                       and (item.status or "").casefold() != "inactive" and _valid_course_options(item)]
            course, status = _course_selection(message, catalog)
            if course is None:
                state.awaiting_draft_change = "course"
                state.record_draft_change("course", message, "awaiting_value")
                ctx.service_selection_confirmed = False
                ctx.catalog_courses = [item.model_dump(mode="json") for item in result.data or []]
                if state.pending_action and state.pending_action.tool_name == "createBooking":
                    state.invalidate_availability()
                state.phase = ConversationPhase.SEARCHING_COURSES
                state.last_tool_result = SearchCoursesResponse(success=True, data=result.data, message=result.message).model_dump(mode="json")
                msg = ("That service is ambiguous. " if status == "ambiguous" else "") + "Which service would you like? Please choose a main service below!"
                if not any(choice.type == "service" for choice in choices_for_state(state)):
                    msg += "\n" + _service_fallback(catalog)
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            previous = state.model_copy(deep=True)
            old_duration = ctx.duration
            state.invalidate_availability()
            self._set_primary_course(state, course, catalog)
            ctx.duration = details.get("duration") if "duration" in details else old_duration
            if ctx.duration not in ctx.course_duration_options:
                ctx.duration = None
            state.phase = ConversationPhase.COLLECTING_INFO
            state.awaiting_draft_change = None
            response = await self._advance_booking_details(state, conversation)
            if not response.success:
                previous.invalidate_availability()
                previous.phase = ConversationPhase.COLLECTING_INFO
                previous.record_draft_change("course", course.courseName, "failed")
                msg = "I couldn't verify that service change. Your previous booking details remain unchanged."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, previous, conversation)
            response.message = f"Service changed to {course.courseName}. " + response.message
            response.conversation.history[-1][1] = response.message
            state.record_draft_change("course", course.courseName, "applied")
            return response

        key = field
        if field == "therapist":
            if ctx.number_of_people != 1:
                state.record_draft_change("therapist", message, "failed")
                msg = "A specific staff preference is available only for one guest. Your previous booking details remain unchanged."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            if not all((ctx.shop_id, ctx.course_id, ctx.duration, ctx.date, ctx.start_time)):
                state.record_draft_change("therapist", message, "awaiting_value")
                msg = "Please choose a branch, service, duration, date and available time before choosing staff."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            try:
                fresh = await self._fetch_available_slots(state)
                if not fresh.success:
                    raise ValueError("availability lookup failed")
            except (ChatbotError, ValueError):
                state.record_draft_change("therapist", message, "failed")
                msg = "I couldn't verify staff availability. Your previous booking details remain unchanged."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            matches = [item for item in fresh.data if item.startTime.strftime("%H:%M") == ctx.start_time]
            if not matches:
                state.invalidate_availability()
                ctx.therapist_preference_type = None
                ctx.therapist_preference_value = None
                state.last_tool_result = fresh.model_dump(mode="json")
                state.phase = ConversationPhase.SEARCHING_SLOTS
                state.awaiting_draft_change = None
                state.record_draft_change("therapist", message, "awaiting_value")
                return await self._recover_alternatives(
                    state, conversation, "That time is no longer available."
                )
            state.invalidate_availability()
            state.last_tool_result = fresh.model_dump(mode="json")
            state.phase = ConversationPhase.SELECTING_THERAPIST
            state.awaiting_draft_change = "therapist"
            target = re.sub(r"^.*?\b(?:therapist|staff|nhan vien|ky thuat vien)\b\s*(?:to|sang|la)?\s*", "", unaccent(message))
            if target and target != unaccent(message):
                reply = await self._handle_therapist_reply(target, state, conversation)
                if reply:
                    return reply
            state.record_draft_change("therapist", message, "awaiting_value")
            return await self._offer_therapist_choice(state, conversation)
        value = details.get(key)
        if value is None and field in {"number_of_people", "duration", "start_time"}:
            value, _ = contextual_number(message, "time" if field == "start_time" else field)
        if value is None:
            state.awaiting_draft_change = field
            state.record_draft_change(field, None, "awaiting_value")
            if state.pending_action and state.pending_action.tool_name == "createBooking":
                state.invalidate_availability()
                state.phase = ConversationPhase.COLLECTING_INFO
            questions = {
                "date": "What date would you like instead?",
                "start_time": "What time would you like instead?",
                "number_of_people": "For how many people?",
                "duration": "What duration would you like?",
            }
            msg = questions[field]
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)
        if field == "duration" and ctx.course_id and value not in self._selected_course_durations(state):
            state.record_draft_change(field, value, "failed")
            msg = "That duration is not offered for the selected service. Your previous booking details remain unchanged."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        previous = state.model_copy(deep=True)
        state.awaiting_draft_change = None
        setattr(ctx, key, value)
        if field == "start_time":
            ctx.time_preference = None
        if field == "duration":
            ctx.selected_course_options = []
            ctx.primary_price = None
        if field == "number_of_people":
            ctx.therapist_id = None
            ctx.therapist_preference_type = None
            ctx.therapist_preference_value = None
        state.invalidate_availability()
        if not ctx.shop_id:
            state.phase = ConversationPhase.SEARCHING_SHOPS
            response = await self._run_search_shops(state, conversation, get_metrics())
        elif not ctx.course_id:
            state.phase = ConversationPhase.SEARCHING_COURSES
            response = await self._run_search_courses(state, conversation, get_metrics())
        else:
            state.phase = ConversationPhase.COLLECTING_INFO
            response = await self._advance_booking_details(state, conversation)
        if not response.success:
            previous.invalidate_availability()
            previous.phase = ConversationPhase.COLLECTING_INFO
            previous.record_draft_change(field, value, "failed")
            msg = "I couldn't verify that change. Your previous booking details remain unchanged."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, previous, conversation)
        state.record_draft_change(field, value, "applied")
        return response

    async def _apply_booking_revision(
        self, message: str, details: dict[str, str | int],
        state: ConversationState, conversation: Conversation,
    ) -> IntentResponse | None:
        """Merge stated fields and recheck anything dependent on a correction."""
        ctx = state.booking_context
        active = state.phase in {
            ConversationPhase.SEARCHING_SHOPS, ConversationPhase.SEARCHING_COURSES,
            ConversationPhase.COLLECTING_INFO, ConversationPhase.SEARCHING_SLOTS,
            ConversationPhase.COLLECTING_PHONE, ConversationPhase.CONFIRMING_ACTION,
        }
        if not active and self._classify_intent(message).intent != IntentType.BOOK_MASSAGE:
            return None
        lower = message.casefold()
        if active and ctx.shop_id is not None and re.search(
            r"\b(?:change|switch|different|another|show|list)\b.*\b(?:shops?|stores?|branches?|locations?)\b",
            lower,
        ):
            state.previous_shop_id = ctx.shop_id
            ctx.shop_id = ctx.shop_name = None
            ctx.course_id = ctx.course_name = None
            ctx.course_duration_options = []
            ctx.duration = None
            ctx.addon_ids = []
            ctx.catalog_courses = []
            ctx.selected_course_options = []
            ctx.primary_price = None
            ctx.therapist_preference_type = None
            ctx.therapist_preference_value = None
            state.invalidate_availability()
            state.phase = ConversationPhase.SEARCHING_SHOPS
            return await self._run_search_shops(
                state, conversation, get_metrics(), selection_message=message,
            )
        if active and ctx.course_id is not None and re.search(
            r"\b(?:change|switch|different|another|show|list)\b.*\b(?:courses?|services?|treatments?)\b",
            lower,
        ):
            ctx.course_id = ctx.course_name = None
            ctx.course_duration_options = []
            ctx.duration = None
            ctx.addon_ids = []
            ctx.selected_course_options = []
            ctx.primary_price = None
            state.invalidate_availability()
            state.phase = ConversationPhase.SEARCHING_COURSES
            return await self._run_search_courses(
                state, conversation, get_metrics(), selection_message=message,
            )

        if active and ctx.number_of_people == 1 and ctx.start_time and re.search(
            r"\b(?:change|switch|different|another)\b.*\b(?:therapist|gender)\b",
            lower,
        ):
            state.pending_action = None
            ctx.therapist_preference_type = None
            ctx.therapist_preference_value = None
            try:
                fresh = await self._fetch_available_slots(state)
            except ChatbotError:
                msg = "I couldn't refresh staff choices. Please try again."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            state.last_tool_result = fresh.model_dump(mode="json")
            state.phase = ConversationPhase.SEARCHING_SLOTS
            if ctx.start_time not in {
                item.startTime.strftime("%H:%M") for item in self._available_slots(state)
            }:
                state.slot_confirmed = False
                return await self._recover_alternatives(state, conversation, "That time is no longer available.")
            state.phase = ConversationPhase.SELECTING_THERAPIST
            return await self._offer_therapist_choice(state, conversation)

        if (
            "duration" in details
            and ctx.duration is not None
            and details["duration"] != ctx.duration
            and len(ctx.selected_course_options) > 1
        ):
            state.pending_action = None
            state.phase = ConversationPhase.COLLECTING_INFO
            state.slot_confirmed = False
            msg = (
                f"Your selected courses total {ctx.duration} minutes. "
                "Please change the course selection before choosing a different duration."
            )
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)

        changed_existing: set[str] = set()
        for key in ("date", "start_time", "time_preference", "duration", "number_of_people", "phone_number"):
            if key not in details:
                continue
            if key == "phone_number" and not BOOKING_PHONE_RE.fullmatch(str(details[key])):
                continue
            old = getattr(ctx, key)
            value = details[key]
            if old is not None and old != value:
                changed_existing.add(key)
            setattr(ctx, key, value)
        if "start_time" in details:
            if ctx.time_preference is not None:
                changed_existing.add("time_preference")
            ctx.time_preference = None
        elif "time_preference" in details:
            if ctx.start_time is not None:
                changed_existing.add("start_time")
            ctx.start_time = None
        if not changed_existing:
            return None

        if changed_existing == {"phone_number"} and state.phase == ConversationPhase.CONFIRMING_ACTION:
            state.pending_action = None
            state.phase = ConversationPhase.COLLECTING_PHONE
            return await self._prepare_booking_confirmation(state, conversation)

        if changed_existing & {"date", "duration", "number_of_people", "start_time", "time_preference"}:
            if "duration" in changed_existing:
                ctx.selected_course_options = [
                    item for item in ctx.selected_course_options if item.get("courseType") == "addon"
                ]
                ctx.primary_price = None
            state.invalidate_availability()
            if "number_of_people" in changed_existing:
                ctx.therapist_preference_type = None
                ctx.therapist_preference_value = None
            if state.phase in {
                ConversationPhase.SEARCHING_SLOTS, ConversationPhase.COLLECTING_PHONE,
                ConversationPhase.CONFIRMING_ACTION,
            }:
                state.phase = ConversationPhase.COLLECTING_INFO
                return await self._advance_booking_details(state, conversation)
        return None

    async def _handle_shop_reply(
        self, message: str, state: ConversationState, conversation: Conversation
    ) -> IntentResponse | None:
        """Interpret a short answer while the previous shop question is pending."""
        if state.phase != ConversationPhase.SEARCHING_SHOPS or not state.last_tool_result:
            return None
        try:
            result = SearchShopsResponse.model_validate(state.last_tool_result)
        except ValueError:
            return None
        if not result.success or not result.data:
            return None

        shop, status = _shop_selection(message, result.data)
        previous_shop_id = state.booking_context.shop_id or state.previous_shop_id
        if re.search(r"\b(?:same branch|same shop)\b", message.casefold()) and previous_shop_id:
            shop = next((item for item in result.data if item.shopId == previous_shop_id), None)
            status = "selected" if shop else "invalid"
        if status == "unrelated":
            # A different explicit intent can interrupt the question. Otherwise
            # a short unmatched answer is still an answer to that question.
            if self._classify_intent(message).intent != IntentType.UNKNOWN:
                return None
            status = "invalid"
        if shop is None:
            hint = (
                "That could match more than one shop."
                if status == "ambiguous"
                else "I couldn't find that shop."
            )
            msg = f"{hint} Please choose a branch by name: " + ", ".join(s.shopName for s in result.data) + "."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)

        # Recheck the selected name before it changes the saved draft.
        try:
            assert self._tool_registry is not None
            fresh = await self._tool_registry.get("searchShops").execute(SearchShopsRequest())
            if not fresh.success:
                raise ValueError("branch lookup failed")
        except (ChatbotError, ValueError):
            msg = "I couldn't verify that branch right now. Please try again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        current = next((item for item in fresh.data if item.shopId == shop.shopId
                        and item.status.casefold() not in {"closed", "inactive"}), None)
        if current is None:
            state.last_tool_result = fresh.model_dump(mode="json")
            msg = "That branch is no longer available. Please choose another branch."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.select_shop(current.shopId, current.shopName)
        pending_course = state.booking_context.requested_course_query
        state.booking_context.requested_course_query = None
        return await self._run_search_courses(
            state, conversation, get_metrics(), selection_message=pending_course
        )

    def _set_primary_course(self, state: ConversationState, course: CourseInfo, catalog: list[CourseInfo], message: str = "") -> None:
        ctx = state.booking_context
        ctx.course_id = course.courseId
        ctx.course_name = course.courseName
        ctx.course_duration_options = sorted({option.duration for option in _valid_course_options(course)})
        ctx.catalog_courses = [item.model_dump(mode="json") for item in catalog]
        ctx.selected_course_options = []
        ctx.service_selection_confirmed = False
        ctx.primary_price = None
        price_match = re.search(r"\b([\d,]+)\s*(?:vnd|đ)\b", message.casefold())
        if price_match:
            ctx.primary_price = int(price_match.group(1).replace(",", ""))

    async def _select_primary_from_choice(
        self, choice: ServiceChoice, state: ConversationState, conversation: Conversation
    ) -> IntentResponse:
        ctx = state.booking_context
        catalog = SearchCoursesResponse.model_validate(state.last_tool_result).data
        course = next(item for item in catalog if item.courseId == choice.courseId and item.courseType == "main")
        option = next(item for item in _valid_course_options(course)
                      if item.duration == choice.duration and (choice.price is None or item.price == choice.price))
        retained = [item for item in ctx.selected_course_options if item.get("courseType") == "addon"
                    and any(candidate.courseId == item["courseId"] and candidate.courseType == "addon"
                            and any(opt.duration == item["duration"] and opt.price == item["price"]
                                    for opt in _valid_course_options(candidate)) for candidate in catalog)]
        self._set_primary_course(state, course, catalog)
        ctx.selected_course_options = [{"courseId": course.courseId, "courseName": course.courseName,
                                         "courseType": "main", "duration": option.duration,
                                         "price": option.price}, *retained]
        ctx.addon_ids = [item["courseId"] for item in retained]
        ctx.primary_price = option.price
        ctx.duration = sum(item["duration"] for item in ctx.selected_course_options)
        state.invalidate_availability()
        if state.awaiting_draft_change == "course":
            state.awaiting_draft_change = None
        state.phase = ConversationPhase.COLLECTING_INFO
        return await self._advance_booking_details(state, conversation)

    async def _handle_extra_course_reply(
        self, message: str, state: ConversationState, conversation: Conversation
    ) -> IntentResponse | None:
        normalized = unaccent(message).casefold()
        action = re.match(r"^\s*(add|include|them|remove|bo)\b", normalized)
        if not action or not _is_course_change_request(message, state):
            return None
        if state.phase not in {
            ConversationPhase.SEARCHING_COURSES, ConversationPhase.COLLECTING_INFO, ConversationPhase.SEARCHING_SLOTS,
            ConversationPhase.SELECTING_THERAPIST, ConversationPhase.COLLECTING_PHONE,
            ConversationPhase.CONFIRMING_ACTION,
        } or not state.booking_context.course_id:
            return None
        ctx = state.booking_context
        removing = action.group(1) in {"remove", "bo"}
        if removing:
            catalog = [CourseInfo.model_validate(item) for item in ctx.catalog_courses]
        else:
            try:
                fresh = await self._tool_registry.get("searchCourses").execute(SearchCoursesRequest(shopId=ctx.shop_id))
                if not fresh.success:
                    raise ValueError("Catalog lookup failed")
                catalog = [item for item in fresh.data if item.courseType in {"main", "addon"}
                           and (item.status or "").casefold() != "inactive" and _valid_course_options(item)]
            except (ChatbotError, ValueError):
                msg = "I couldn't verify the current add-ons. Please try again."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            ctx.catalog_courses = [item.model_dump(mode="json") for item in catalog]
        course, _ = _course_selection(message, [item for item in catalog if item.courseType == "addon"]
                                       if removing else catalog)
        selected_addons = [item for item in ctx.selected_course_options if item.get("courseType") == "addon"]
        if removing:
            generic = re.fullmatch(r"\s*(?:remove|bo)\s+(?:all\s+)?(?:add.?ons?|additional services?|dich vu bo sung)\s*[.!?]*", normalized)
            id_match = re.search(r"\bservice\s+(\d+)\b", normalized)
            ids = ({item["courseId"] for item in selected_addons} if generic else
                   {course.courseId} if course else
                   {int(id_match.group(1))} if id_match else set())
            if not ids or not any(item["courseId"] in ids for item in selected_addons):
                msg = "Please name a selected add-on to remove." if selected_addons else "No add-ons are selected."
            else:
                ctx.selected_course_options = [item for item in ctx.selected_course_options
                                               if item.get("courseType") != "addon" or item["courseId"] not in ids]
                ctx.addon_ids = [item["courseId"] for item in ctx.selected_course_options if item.get("courseType") == "addon"]
                return await self._after_course_selection_change(state, conversation)
        elif course is None:
            msg = "Please name a listed add-on to add."
        elif not ctx.selected_course_options:
            msg = "Choose the main service duration first, then add an add-on."
        else:
            options = _valid_course_options(course)
            duration_match = re.search(r"\b(\d+)\s*(?:m|min|minutes|phut)\b", normalized)
            price_match = re.search(r"\b([\d,]+)\s*(?:vnd|đ)\b", message.casefold())
            duration = int(duration_match.group(1)) if duration_match else None
            price = int(price_match.group(1).replace(",", "")) if price_match else None
            choices = [option for option in options if (duration is None or option.duration == duration)
                       and (price is None or option.price == price)]
            if len(choices) != 1:
                labels = ", ".join(f"{item.duration} min at {item.price:,} VND" for item in options)
                msg = f"Choose one option for {course.courseName}: {labels}."
            else:
                option = choices[0]
                ctx.selected_course_options = [item for item in ctx.selected_course_options
                                               if item.get("courseId") != course.courseId]
                ctx.selected_course_options.append({
                    'courseId': course.courseId, 'courseName': course.courseName,
                    'courseType': course.courseType, 'duration': option.duration, 'price': option.price,
                })
                ctx.addon_ids = [item["courseId"] for item in ctx.selected_course_options if item.get("courseType") == "addon"]
                return await self._after_course_selection_change(state, conversation)
        conversation.add_message("assistant", msg)
        return IntentResponse(False, msg, state, conversation)

    async def _after_course_selection_change(self, state: ConversationState, conversation: Conversation) -> IntentResponse:
        ctx = state.booking_context
        if state.awaiting_draft_change == "course":
            state.awaiting_draft_change = None
        ctx.service_selection_confirmed = False
        ctx.duration = sum(item["duration"] for item in ctx.selected_course_options)
        state.invalidate_availability()
        state.phase = ConversationPhase.COLLECTING_INFO
        return await self._advance_booking_details(state, conversation)

    async def _handle_service_confirmation_reply(
        self, message: str, state: ConversationState, conversation: Conversation
    ) -> IntentResponse | None:
        ctx = state.booking_context
        if (state.phase not in {ConversationPhase.SEARCHING_COURSES, ConversationPhase.COLLECTING_INFO}
                or ctx.service_selection_confirmed is not False
                or not ctx.course_id or not ctx.selected_course_options):
            return None
        if unaccent(message).strip(" .!?").casefold() not in {
            "confirm services", "confirm service", "xac nhan dich vu",
            "xac nhan", "dong y", "tiep tuc", "bo qua", "khong",
            "khong them", "khong can", "skip", "continue", "done",
            "no", "no extras", "no add-ons", "ok", "okay", "yes",
        }:
            return None
        return await self._confirm_service_selection(state, conversation)

    async def _confirm_service_selection(
        self, state: ConversationState, conversation: Conversation
    ) -> IntentResponse:
        ctx = state.booking_context
        if not ctx.course_id or not ctx.selected_course_options:
            msg = "Choose a primary service before confirming services."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        try:
            fresh = await self._tool_registry.get("searchCourses").execute(SearchCoursesRequest(shopId=ctx.shop_id))
            if not fresh.success:
                raise ValueError("Catalog lookup failed")
            catalog = [item for item in fresh.data if item.courseType in {"main", "addon"}
                       and (item.status or "").casefold() != "inactive" and _valid_course_options(item)]
        except (ChatbotError, ValueError):
            msg = "I couldn't verify the current services. Please try again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        ctx.catalog_courses = [item.model_dump(mode="json") for item in catalog]
        valid = all(any(course.courseId == item.get("courseId")
                            and course.courseType == item.get("courseType")
                            and any(option.duration == item.get("duration") and option.price == item.get("price")
                                    for option in _valid_course_options(course)) for course in catalog)
                    for item in ctx.selected_course_options)
        if not valid:
            msg = "A selected service changed. Please choose its current duration and price."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        ctx.service_selection_confirmed = True
        state.awaiting_draft_change = None
        state.phase = ConversationPhase.COLLECTING_INFO
        state.last_tool_result = fresh.model_dump(mode="json")
        return await self._advance_booking_details(state, conversation)

    async def _handle_course_reply(
        self, message: str, state: ConversationState, conversation: Conversation
    ) -> IntentResponse | None:
        """Interpret the next reply using the displayed courses and their durations."""
        selecting_in_collecting = (
            state.phase == ConversationPhase.COLLECTING_INFO and state.is_selecting_services()
        )
        if state.phase != ConversationPhase.SEARCHING_COURSES and not selecting_in_collecting:
            return None
        if not state.last_tool_result and not state.booking_context.catalog_courses:
            return None
        if state.phase == ConversationPhase.SEARCHING_COURSES and message.casefold().strip() in {"retry", "try again"}:
            return await self._run_search_courses(state, conversation, get_metrics())
        catalog: list[CourseInfo] = []
        if state.last_tool_result:
            try:
                result = SearchCoursesResponse.model_validate(state.last_tool_result)
                if result.success and result.data:
                    catalog = [item for item in result.data if item.courseType in {'main', 'addon'}
                               and item.status not in {'inactive', 'Inactive'} and _valid_course_options(item)]
            except ValueError:
                pass
        if not catalog and state.booking_context.catalog_courses:
            catalog = [
                CourseInfo.model_validate(item) for item in state.booking_context.catalog_courses
                if item.get("courseType") in {"main", "addon"}
                and (item.get("status") or "").casefold() != "inactive"
            ]
            catalog = [item for item in catalog if _valid_course_options(item)]
        if not catalog:
            return None

        intent = self._classify_intent(message).intent
        if intent in {
            IntentType.GREETING, IntentType.GOODBYE, IntentType.HELP,
            IntentType.LOOKUP_BOOKING, IntentType.CANCEL_BOOKING,
            IntentType.MODIFY_BOOKING, IntentType.SEARCH_SHOPS,
        }:
            return None

        course, status = _course_selection(message, catalog)
        if selecting_in_collecting and (course is None or course.courseType != "main"):
            return None
        if course is None:
            if status == "unrelated" and intent != IntentType.UNKNOWN:
                return None
            hint = (
                "That could match more than one service."
                if status == "ambiguous" else "I couldn't find that service."
            )
            msg = f"{hint} Please choose a listed service by name."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)

        if course.courseType != "main":
            msg = "That is an add-on. Choose a main course first; you can add it afterward."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)

        # A typed name may be based on an older card. Use Flask's current
        # catalog for the saved option and the next booking steps.
        try:
            assert self._tool_registry is not None
            fresh = await self._tool_registry.get("searchCourses").execute(
                SearchCoursesRequest(shopId=state.booking_context.shop_id)
            )
            if not fresh.success:
                raise ValueError("catalog lookup failed")
        except (ChatbotError, ValueError):
            msg = "I couldn't verify that service right now. Please try again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        current = next((item for item in fresh.data if item.courseId == course.courseId
                        and item.courseType == "main" and (item.status or "").casefold() != "inactive"
                        and _valid_course_options(item)), None)
        if current is None:
            state.last_tool_result = fresh.model_dump(mode="json")
            msg = "That service is no longer available at this branch. Please choose another service."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        catalog = [item for item in fresh.data if item.courseType in {"main", "addon"}
                   and (item.status or "").casefold() != "inactive" and _valid_course_options(item)]
        state.last_tool_result = fresh.model_dump(mode="json")
        course = current

        ctx = state.booking_context
        retained = [
            item for item in ctx.selected_course_options
            if item.get("courseType") == "addon"
            and any(
                candidate.courseId == item.get("courseId")
                and candidate.courseType == "addon"
                and any(
                    opt.duration == item.get("duration") and opt.price == item.get("price")
                    for opt in _valid_course_options(candidate)
                )
                for candidate in catalog
            )
        ]
        self._set_primary_course(state, course, catalog, message)
        if retained:
            ctx.selected_course_options = list(retained)
            ctx.addon_ids = [item["courseId"] for item in retained]
        slots = _slots_from_message(message)
        for key in ("date", "start_time", "duration", "number_of_people"):
            if key in slots:
                setattr(ctx, key, slots[key])

        options = [item.duration for item in course.durations]
        if not options and course.duration is not None:
            options = [course.duration]
        invalid_duration = (
            ctx.duration is not None and bool(options) and ctx.duration not in options
        )
        if invalid_duration:
            ctx.duration = None

        if state.phase != ConversationPhase.COLLECTING_INFO:
            state, ok = self._conversation_manager.transition(state, "choose_course")
            if not ok:
                return self._transition_failed(state, conversation)
        return await self._advance_booking_details(
            state, conversation, invalid_duration=invalid_duration
        )

    async def _handle_booking_detail_reply(
        self, message: str, state: ConversationState, conversation: Conversation
    ) -> IntentResponse | None:
        if state.phase != ConversationPhase.COLLECTING_INFO:
            return None
        intent = self._classify_intent(message).intent
        if intent in {
            IntentType.GREETING, IntentType.GOODBYE, IntentType.HELP,
            IntentType.LOOKUP_BOOKING, IntentType.CANCEL_BOOKING,
            IntentType.MODIFY_BOOKING,
        }:
            return None

        ctx = state.booking_context
        slots = _slots_from_message(message)
        if ctx.duration is not None and not ctx.selected_course_options and ctx.catalog_courses:
            price_match = re.search(r"\b([\d,]+)\s*(?:vnd|đ)\b", message.casefold())
            if price_match:
                ctx.primary_price = int(price_match.group(1).replace(',', ''))
        expected = (
            "duration" if ctx.duration is None else
            "date" if not ctx.date else
            "time" if not ctx.start_time and not ctx.time_preference else
            "number_of_people" if ctx.number_of_people is None else None
        )
        if expected in {"duration", "time", "number_of_people"}:
            value, recognized = contextual_number(message, expected)
            if recognized and value is None:
                msg = (
                    "Please enter a valid time, such as 12pm or 23:00."
                    if expected == "time" else
                    "Please use a number greater than zero."
                )
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            if recognized:
                slots["start_time" if expected == "time" else expected] = value
        if expected == "date" and "date" not in slots and _looks_like_date(message):
            msg = "Please enter a valid date: today, tomorrow, or YYYY-MM-DD."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        if expected == "time" and "start_time" not in slots:
            ambiguous_time = ambiguous_time_expression(message)
            if ambiguous_time:
                msg = (
                    f"Bạn vui lòng nói rõ '{ambiguous_time}' là sáng hay chiều/tối (ví dụ: 1 giờ chiều hay 13:00)?"
                    if detect_language(message) == "vi"
                    else f"Could you clarify whether '{ambiguous_time}' is AM or PM (for example, 1:00 PM)?"
                )
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
        if expected == "time" and "start_time" not in slots and _looks_like_time(message):
            msg = "Please enter a valid time, such as 12pm or 23:00."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        if slots.get("date"):
            ctx.date = slots["date"]
        if slots.get("start_time"):
            ctx.start_time = slots["start_time"]
            ctx.time_preference = None
        if slots.get("time_preference"):
            ctx.time_preference = slots["time_preference"]
        if slots.get("number_of_people"):
            ctx.number_of_people = slots["number_of_people"]
        if slots.get("phone_number"):
            ctx.phone_number = slots["phone_number"]
        await self._extract_therapist_preference_from_message(message, state)

        invalid_duration = False
        if slots.get("duration"):
            options = self._selected_course_durations(state)
            if options and slots["duration"] not in options:
                invalid_duration = True
            else:
                ctx.duration = slots["duration"]
        return await self._advance_booking_details(
            state, conversation, invalid_duration=invalid_duration
        )

    def _selected_course_durations(self, state: ConversationState) -> list[int]:
        if len(state.booking_context.selected_course_options) > 1:
            return [sum(item['duration'] for item in state.booking_context.selected_course_options)]
        if state.booking_context.course_duration_options:
            return state.booking_context.course_duration_options
        try:
            result = SearchCoursesResponse.model_validate(state.last_tool_result)
        except ValueError:
            return []
        for course in result.data:
            if course.courseId == state.booking_context.course_id:
                return [item.duration for item in course.durations] or (
                    [course.duration] if course.duration is not None else []
                )
        return []

    def _available_slots(self, state: ConversationState) -> list[SlotInfo]:
        """Use only capacity-eligible slots from the last availability response."""
        try:
            result = SearchAvailableSlotsResponse.model_validate(state.last_tool_result)
        except ValueError:
            return []
        if not result.success:
            return []
        party_size = state.booking_context.number_of_people or 1
        ctx = state.booking_context
        return [slot for slot in result.data if slot.availableCapacity >= party_size
                and (ctx.therapist_preference_type != "specific"
                     or (slot.availableTherapistIds is not None
                         and ctx.therapist_preference_value in slot.availableTherapistIds))]

    def _nearby_slots(
        self, state: ConversationState, preferred: str, excluded: set[str] | None = None
    ) -> list[str]:
        target = time.fromisoformat(preferred)
        target_minutes = target.hour * 60 + target.minute
        candidates = {
            slot.startTime.strftime("%H:%M") for slot in self._available_slots(state)
        } - (excluded or set())

        def distance(value: str) -> tuple[int, str]:
            slot_time = time.fromisoformat(value)
            minutes = slot_time.hour * 60 + slot_time.minute
            return abs(minutes - target_minutes), value

        return sorted(
            candidates,
            key=distance,
        )[:3]

    def _suggest_slot_reply(
        self,
        state: ConversationState,
        conversation: Conversation,
        prefix: str,
        excluded: set[str] | None = None,
    ) -> IntentResponse:
        state.offered_slot_time = None
        state.slot_confirmed = False
        state.suggested_alternatives = []
        state.suggested_slots = []
        preferred = state.booking_context.start_time or "00:00"
        alternatives = self._nearby_slots(state, preferred, excluded)
        state.suggested_slot_times = alternatives
        if alternatives:
            listed = ", ".join(alternatives)
            msg = f"{prefix} Nearby available times: {listed}. Choose one or suggest another time."
        else:
            ctx = state.booking_context
            msg = (
                f"{prefix} I couldn't find an eligible slot for these booking details "
                f"at {ctx.shop_name} on {ctx.date}. Please choose another date or change a preference."
            )
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    @staticmethod
    def _booking_date_iso(ctx: BookingContext) -> str | None:
        if ctx.date in {"today", "tomorrow"}:
            from datetime import timedelta

            return (local_today() + timedelta(days=1 if ctx.date == "tomorrow" else 0)).isoformat()
        return ctx.date

    async def _fetch_suggested_slots(self, state: ConversationState) -> list[SuggestedSlot]:
        """Ask Flask for the nearest free slots (same day first, then later days).

        Flask owns availability, so a failure here only means the caller falls back to
        the same-day list it already has.
        """
        ctx = state.booking_context
        booking_date = self._booking_date_iso(ctx)
        if (
            self._tool_registry is None or not ctx.shop_id or not booking_date
            or not ctx.duration or not ctx.number_of_people
        ):
            return []
        try:
            request = SuggestSlotsRequest(
                shopId=ctx.shop_id,
                date=date.fromisoformat(booking_date),
                startTime=time.fromisoformat(ctx.start_time or "12:00"),
                duration=ctx.duration,
                numberOfPeople=ctx.number_of_people,
                gender=ctx.therapist_preference_value if ctx.therapist_preference_type == "gender" else None,
                therapistId=int(ctx.therapist_preference_value) if ctx.therapist_preference_type == "specific" else None,
                courseIds=",".join(str(item["courseId"]) for item in ctx.selected_course_options) or None,
            )
            result = await self._tool_registry.get("suggestSlots").execute(request)
        except Exception:
            self._logger.warning("suggestSlots unavailable; using same-day times only", exc_info=True)
            return []
        get_metrics().incr("tools_executed_total", labels={"tool": "suggestSlots"})
        if not isinstance(result, SuggestSlotsResponse) or not result.success:
            return []
        return result.data

    @staticmethod
    def _suggestions_from_error(error: ChatbotError) -> list[SuggestedSlot] | None:
        """Flask attaches the nearest free slots to a busy-slot rejection."""
        raw = error.details.get("suggestedSlots") if isinstance(error.details, dict) else None
        if not isinstance(raw, list):
            return None
        parsed: list[SuggestedSlot] = []
        for item in raw:
            try:
                parsed.append(SuggestedSlot.model_validate(item))
            except ValueError:
                continue
        return parsed or None

    async def _suggest_alternatives(
        self,
        state: ConversationState,
        conversation: Conversation,
        prefix: str,
        excluded: set[str] | None = None,
        flask_suggestions: list[SuggestedSlot] | None = None,
    ) -> IntentResponse:
        """Offer Flask's nearest free slots, which may fall on later days."""
        suggestions = (
            flask_suggestions if flask_suggestions is not None
            else await self._fetch_suggested_slots(state)
        )
        ctx = state.booking_context
        day = self._booking_date_iso(ctx)
        options = [
            item for item in suggestions
            if not (
                item.date.isoformat() == day
                and item.startTime.strftime("%H:%M") in (excluded or set())
            )
        ][:3]
        if not options:
            return self._suggest_slot_reply(state, conversation, prefix, excluded)

        state.offered_slot_time = None
        state.slot_confirmed = False
        state.suggested_alternatives = []
        state.suggested_slots = [
            {
                "date": item.date.isoformat(),
                "startTime": item.startTime.strftime("%H:%M"),
                "endTime": item.endTime.strftime("%H:%M"),
                "therapists": [person.name for person in item.availableTherapists],
            }
            for item in options
        ]
        if all(item["date"] == day for item in state.suggested_slots):
            times = [item["startTime"] for item in state.suggested_slots]
            state.suggested_slot_times = times
            msg = f"{prefix} Nearby available times: {', '.join(times)}. Choose one or suggest another time."
        else:
            state.suggested_slot_times = []
            listed = ", ".join(f"{item['date']} {item['startTime']}" for item in state.suggested_slots)
            msg = f"{prefix} Nearest available times: {listed}. Choose one or suggest another time."
        conversation.add_message("assistant", msg)
        return IntentResponse(
            True, msg, state, conversation, data={"suggestions": state.suggested_slots}
        )

    async def _recover_alternatives(
        self, state: ConversationState, conversation: Conversation, reason: str,
    ) -> IntentResponse:
        """Use Flask's nearest slots, then verified broader choices when none exist."""
        suggestions = await self._fetch_suggested_slots(state)
        if suggestions:
            return await self._suggest_alternatives(
                state, conversation, reason, flask_suggestions=suggestions,
            )
        if self._nearby_slots(state, state.booking_context.start_time or "00:00"):
            return self._suggest_slot_reply(state, conversation, reason)
        return await self._recommend_alternatives(state, conversation, reason)

    def _offer_slot_reply(
        self, state: ConversationState, conversation: Conversation, selected: str
    ) -> IntentResponse:
        state.offered_slot_time = selected
        state.slot_confirmed = False
        state.suggested_slot_times = []
        state.suggested_alternatives = []
        state.suggested_slots = []
        ctx = state.booking_context
        staff_suffix = ""
        if ctx.therapist_preference_type == "specific":
            try:
                result = SearchAvailableSlotsResponse.model_validate(state.last_tool_result)
                staff = next((item.name for item in result.therapists or []
                              if item.therapistId == ctx.therapist_preference_value), None)
                staff_suffix = f", with {staff}" if staff else ""
            except ValueError:
                pass
        msg = (
            f"{ctx.course_name} at {ctx.shop_name}: {selected} on {ctx.date} "
            f"is available for {ctx.number_of_people} people and {ctx.duration} minutes"
            f"{staff_suffix}. Confirm this slot?"
        )
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _recommend_alternatives(
        self, state: ConversationState, conversation: Conversation, reason: str,
    ) -> IntentResponse:
        """Display Flask-verified options without changing the customer's draft."""
        try:
            current = SearchAvailableSlotsResponse.model_validate(state.last_tool_result)
            if not current.success:
                msg = "I couldn't verify availability right now. Please try again."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            options = await find_alternatives(state.booking_context, current, self._tool_registry)
        except (ValueError, TypeError):
            options = []
        if not options:
            return self._suggest_slot_reply(state, conversation, reason)
        state.offered_slot_time = None
        state.slot_confirmed = False
        state.suggested_slot_times = []
        state.suggested_alternatives = options
        state.suggested_slots = []
        lines = []
        for index, item in enumerate(options, 1):
            changes = "; ".join(item.tradeoffs) if item.tradeoffs else "same booking details; different time"
            lines.append(
                f"{index}. {item.start_time} on {item.date}, {item.shop_name}, "
                f"{item.course_name}, {item.duration} minutes, {item.number_of_people} "
                f"{'guest' if item.number_of_people == 1 else 'guests'}, "
                f"{item.price:,} VND per guest "
                f"({changes})"
            )
        msg = (
            f"{reason} These choices were available when checked, but may change:\n"
            + "\n".join(lines)
            + "\nChoose an option number. I will recheck it before asking you to confirm."
        )
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _handle_alternative_reply(
        self, message: str, state: ConversationState, conversation: Conversation,
    ) -> IntentResponse | None:
        if state.phase != ConversationPhase.SEARCHING_SLOTS or not state.suggested_alternatives:
            return None
        reply = message.casefold().strip().strip(".!?")
        choice = re.fullmatch(r"(?:option\s*)?([1-3])", reply)
        ordinal = re.fullmatch(r"(?:the\s+)?(first|second|third)(?:\s+(?:one|option))?", reply)
        index = int(choice.group(1)) - 1 if choice else (
            {"first": 0, "second": 1, "third": 2}[ordinal.group(1)] if ordinal else None
        )
        if index is None:
            if _is_affirmative_reply(reply):
                msg = "Please choose an option number so I can recheck the exact choice."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            return None
        if index >= len(state.suggested_alternatives):
            msg = "That option wasn't listed. Please choose one of the option numbers shown."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        option = state.suggested_alternatives[index]
        old_context = state.booking_context.model_copy(deep=True)
        state.invalidate_availability()
        ctx = state.booking_context
        state.select_shop(option.shop_id, option.shop_name)
        ctx.course_id, ctx.course_name = option.course_id, option.course_name
        ctx.course_duration_options = [option.duration]
        ctx.catalog_courses = [CourseInfo(
            courseId=option.course_id, courseName=option.course_name,
            durations=[{"duration": option.duration, "price": option.price}],
            courseType="main", status="Active",
        ).model_dump(mode="json")]
        ctx.selected_course_options = [{
            "courseId": option.course_id, "courseName": option.course_name,
            "courseType": "main", "duration": option.duration, "price": option.price,
        }]
        ctx.addon_ids = []
        ctx.primary_price = option.price
        ctx.duration, ctx.date = option.duration, option.date
        ctx.start_time, ctx.time_preference = option.start_time, None
        ctx.number_of_people = option.number_of_people
        if option.therapist_id:
            ctx.therapist_id = option.therapist_id
            ctx.therapist_preference_type = "specific"
            ctx.therapist_preference_value = option.therapist_id
        elif option.number_of_people != old_context.number_of_people or option.shop_id != old_context.shop_id:
            ctx.therapist_id = ctx.therapist_preference_type = ctx.therapist_preference_value = None
        try:
            fresh = await self._fetch_available_slots(state)
        except ChatbotError:
            state.booking_context = old_context
            msg = "I couldn't recheck that option. Please ask me to check availability again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.last_tool_result = fresh.model_dump(mode="json")
        if not fresh.success or option.start_time not in {
            slot.startTime.strftime("%H:%M") for slot in self._available_slots(state)
        }:
            state.booking_context = old_context
            state.invalidate_availability()
            msg = "That option is no longer available. Please ask me to check availability again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        return self._offer_slot_reply(state, conversation, option.start_time)

    async def _handle_slot_reply(
        self, message: str, state: ConversationState, conversation: Conversation
    ) -> IntentResponse | None:
        if state.phase != ConversationPhase.SEARCHING_SLOTS or not state.last_tool_result:
            return None
        try:
            SearchAvailableSlotsResponse.model_validate(state.last_tool_result)
        except ValueError:
            return None

        reply = message.casefold().strip()
        if _is_affirmative_reply(reply):
            if not state.offered_slot_time:
                msg = "Please choose one of the suggested times first."
                conversation.add_message("assistant", msg)
                return IntentResponse(True, msg, state, conversation)
            chosen = state.offered_slot_time
            if chosen not in {
                slot.startTime.strftime("%H:%M") for slot in self._available_slots(state)
            }:
                return await self._recommend_alternatives(
                    state, conversation, "That time is no longer available."
                )
            state.booking_context.start_time = chosen
            state.offered_slot_time = None
            state.slot_confirmed = True
            state.suggested_slot_times = []
            if state.booking_context.number_of_people == 1 and state.booking_context.therapist_preference_type is None:
                state, ok = self._conversation_manager.transition(state, "select_slot")
                if not ok:
                    return self._transition_failed(state, conversation)
                return await self._offer_therapist_choice(state, conversation)
            state, ok = self._conversation_manager.transition(state, "confirm_slot")
            if not ok:
                return self._transition_failed(state, conversation)
            if state.booking_context.phone_number:
                return await self._prepare_booking_confirmation(state, conversation)
            msg = "What phone number should we use for the booking?"
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)

        if reply in {"no", "n", "reject", "another time"}:
            rejected = {state.offered_slot_time} if state.offered_slot_time else set()
            return self._suggest_slot_reply(
                state, conversation, "Okay, choose a different time.", rejected
            )

        if _is_help(message) or _is_goodbye(message):
            return None

        if reply.startswith(("no,", "no ")):
            state.offered_slot_time = None
            message = message[3:].strip(" ,")
            reply = message.casefold()
        parsed = _slots_from_message(message)
        if "date" not in parsed and _looks_like_date(message):
            msg = "Please enter a valid date: today, tomorrow, or YYYY-MM-DD."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        new_date = parsed.get("date")
        if new_date:
            state.booking_context.date = new_date
            if parsed.get("start_time"):
                state.booking_context.start_time = parsed["start_time"]
            state.offered_slot_time = None
            state.slot_confirmed = False
            state.suggested_slot_times = []
            state.last_tool_result = None
            return await self._run_search_slots(state, conversation, get_metrics())
        selected = parsed.get("start_time")
        if not selected:
            value, recognized = contextual_number(message, "time")
            if recognized and value is None:
                msg = "Please enter a valid time, such as 12pm or 23:00."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            if recognized:
                selected = value
        if not selected:
            change = re.search(r"\b(?:try|prefer|to|choose)\s+([\d:]+\s*(?:am|pm)?)", reply)
            if change:
                selected = _slots_from_message(change.group(1)).get("start_time")
        if not selected:
            ordinal = re.fullmatch(
                r"(?:the )?(first|second|third|1st|2nd|3rd)(?: one| option)?", reply
            )
            if ordinal:
                index = {
                    "first": 0, "1st": 0, "second": 1, "2nd": 1,
                    "third": 2, "3rd": 2,
                }[ordinal.group(1)]
                if index < len(state.suggested_slot_times):
                    selected = state.suggested_slot_times[index]
                elif index < len(state.suggested_slots):
                    chosen_slot = state.suggested_slots[index]
                    state.booking_context.date = chosen_slot["date"]
                    selected = chosen_slot["startTime"]
        if not selected and re.fullmatch(r"(?:that one|that time|the same one)", reply):
            options = [state.offered_slot_time] if state.offered_slot_time else state.suggested_slot_times
            if len(options) == 1:
                selected = options[0]
        if not selected:
            msg = (
                "Please enter a valid time, such as 12pm or 23:00."
                if _looks_like_time(message)
                else "Please choose an available time or another date."
            )
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)

        state.booking_context.start_time = selected
        state.offered_slot_time = None
        state.slot_confirmed = False
        state.suggested_slot_times = []
        state.last_tool_result = None
        return await self._run_search_slots(state, conversation, get_metrics())

    async def _offer_therapist_choice(self, state: ConversationState, conversation: Conversation) -> IntentResponse:
        ctx = state.booking_context
        try:
            result = SearchAvailableSlotsResponse.model_validate(state.last_tool_result)
            selected = next(slot for slot in result.data if slot.startTime.strftime("%H:%M") == ctx.start_time)
            ids = set(selected.availableTherapistIds or [])
            available = [therapist for therapist in result.therapists or [] if therapist.therapistId in ids]
        except (ValueError, StopIteration):
            available = []
        if not available:
            # Older slot responses do not carry therapist details. The customer
            # can still book with the API's supported no-preference option.
            ctx.therapist_preference_type = "no_preference"
            state.awaiting_draft_change = None
            state.phase = ConversationPhase.COLLECTING_PHONE
            if ctx.phone_number:
                return await self._prepare_booking_confirmation(state, conversation)
            msg = "What phone number should we use for the booking?"
        else:
            if any(choice.type == "staff" for choice in choices_for_state(state)):
                msg = "Would you prefer any available staff member or choose one below?"
            else:
                names = ", ".join(item.name for item in available)
                genders = ", ".join(sorted({item.gender for item in available}))
                msg = f"For {ctx.start_time}, would you prefer any staff member, {genders}, or one of: {names}?"
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _handle_therapist_reply(
        self, message: str, state: ConversationState, conversation: Conversation
    ) -> IntentResponse | None:
        if state.phase != ConversationPhase.SELECTING_THERAPIST:
            return None
        ctx = state.booking_context
        result = SearchAvailableSlotsResponse.model_validate(state.last_tool_result)
        slot = next((item for item in result.data if item.startTime.strftime("%H:%M") == ctx.start_time), None)
        ids = set(slot.availableTherapistIds or []) if slot else set()
        available = [item for item in result.therapists or [] if item.therapistId in ids]
        reply = unaccent(message).strip(" .!?,")
        preference_reply = re.sub(r"^(?:nhan vien|ky thuat vien|therapist|staff)\s+", "", reply)
        if preference_reply != reply and preference_reply in {"nu", "nam", "female", "male", "bat ky", "any"}:
            reply = preference_reply
        if re.fullmatch(r"(?:bat ky|any)(?:\s+available)?(?:\s+(?:nhan vien|ky thuat vien|staff(?: member)?|therapist))?(?:\s+nao)?", reply):
            reply = "any"
        preference_type: str | None = None
        preference_value: int | str | None = None
        invalid_reason: str | None = None
        if reply in {"any", "any therapist", "any staff", "no preference", "either", "bat ky", "khong quan trong"}:
            preference_type = "no_preference"
        elif reply in {"male", "female", "male therapist", "female therapist", "male staff", "female staff", "nam", "nu"}:
            selected_gender = "Male" if reply.startswith("male") or reply == "nam" else "Female"
            if state.editing_draft or any(item.gender == selected_gender for item in available):
                preference_type = "gender"
                preference_value = selected_gender
            else:
                invalid_reason = "No staff member of that gender is available at this time."
        else:
            match = re.fullmatch(r"(?:(?:therapist|staff|nhan vien|id)\s*#?\s*)?(\d+)", reply)
            pool = (result.therapists or []) if state.editing_draft else available
            candidates = [item for item in pool if (
                (match and item.therapistId == int(match.group(1)))
                or (len(reply) >= 2 and reply in unaccent(item.name))
            )]
            if len(candidates) == 1:
                preference_type = "specific"
                preference_value = candidates[0].therapistId
            elif len(candidates) > 1:
                invalid_reason = "More than one available staff member matches. Please use a full name or ID."
        if preference_type is None:
            if state.awaiting_draft_change == "therapist":
                state.record_draft_change("therapist", message, "awaiting_value")
            msg = invalid_reason or "Please choose any staff member, an offered gender, or a listed staff member by name or ID."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        old_preference = (ctx.therapist_preference_type, ctx.therapist_preference_value)
        ctx.therapist_preference_type = preference_type
        ctx.therapist_preference_value = preference_value
        try:
            fresh = await self._fetch_available_slots(state)
        except ChatbotError:
            ctx.therapist_preference_type, ctx.therapist_preference_value = old_preference
            if state.latest_change_field == "therapist":
                state.record_draft_change("therapist", message, "failed")
            msg = "I couldn't check that staff choice right now. Please try again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        if not fresh.success:
            ctx.therapist_preference_type, ctx.therapist_preference_value = old_preference
            state.record_draft_change("therapist", message, "failed")
            msg = "I couldn't check that staff choice right now. Please try again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.last_tool_result = fresh.model_dump(mode="json")
        if ctx.start_time not in {
            item.startTime.strftime("%H:%M") for item in self._available_slots(state)
        }:
            state.awaiting_draft_change = None
            state.record_draft_change("therapist", message, "applied")
            state.phase = ConversationPhase.SEARCHING_SLOTS
            state.slot_confirmed = False
            return await self._recover_alternatives(state, conversation, "That staff member is unavailable at the selected time.")
        state.phase = ConversationPhase.COLLECTING_PHONE
        state.awaiting_draft_change = None
        state.record_draft_change("therapist", message, "applied")
        if ctx.phone_number:
            return await self._prepare_booking_confirmation(state, conversation)
        msg = "What phone number should we use for the booking?"
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _handle_phone_reply(
        self, message: str, state: ConversationState, conversation: Conversation
    ) -> IntentResponse | None:
        if state.phase != ConversationPhase.COLLECTING_PHONE:
            return None
        if _is_help(message) or _is_goodbye(message):
            return None
        phone = BOOKING_PHONE_RE.search(message)
        if not phone:
            if state.awaiting_booking_verification and state.lookup_pending_phone:
                msg = "Please enter the 6-digit verification code sent to your phone."
            elif looks_like_phone_attempt(message):
                msg = "That phone number looks incomplete or invalid. Please enter 10-11 digits, for example 0901234567."
            else:
                msg = "Please provide a booking phone number, for example 0901234567."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.awaiting_booking_verification = False
        state.lookup_pending_phone = None
        state.booking_context.phone_number = phone.group(0)
        return await self._prepare_booking_confirmation(state, conversation)

    @staticmethod
    def _canonical_phone(value: str | None) -> str | None:
        if not value:
            return None
        cleaned = re.sub(r"[\s\-()]+", "", value.strip())
        if cleaned.startswith("+84"):
            return "0" + cleaned[3:]
        if cleaned.startswith("84") and len(cleaned) >= 11:
            return "0" + cleaned[2:]
        return cleaned

    async def _send_booking_otp_challenge(
        self, phone: str, state: ConversationState, conversation: Conversation
    ) -> IntentResponse:
        assert self._http_client is not None
        try:
            await self._http_client.post("/booking-access/challenges", json={"phoneNumber": phone})
        except ChatbotError as error:
            msg = error.message or "Could not send verification code right now. Please try again shortly."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.lookup_pending_phone = phone
        state.awaiting_booking_verification = True
        state.phase = ConversationPhase.COLLECTING_PHONE
        msg = (
            f"I've sent a 6-digit verification code to {phone}. "
            "Please enter the code to verify your phone number and continue booking."
        )
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _prepare_booking_confirmation(
        self, state: ConversationState, conversation: Conversation
    ) -> IntentResponse:
        ctx = state.booking_context
        if state.awaiting_draft_change or not all((
            ctx.shop_id, ctx.course_id, ctx.duration, ctx.date, ctx.start_time,
            ctx.number_of_people, ctx.phone_number,
        )):
            state.pending_action = None
            msg = "Please complete the requested booking change before confirming."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        selections = ctx.selected_course_options or [{
            'courseId': ctx.course_id, 'courseName': ctx.course_name,
            'courseType': 'main', 'duration': ctx.duration, 'price': None,
        }]
        main = [item for item in selections if item['courseType'] == 'main']
        addons = [item for item in selections if item['courseType'] == 'addon']
        services_payload = [
            {"personIndex": index, "courseId": item['courseId']}
            for index in range(1, ctx.number_of_people + 1)
            for item in main
        ]
        addons_payload = [
            {"personIndex": index, "courseId": item['courseId']}
            for index in range(1, ctx.number_of_people + 1)
            for item in addons
        ]
        selected_courses_payload = [
            {'courseId': item['courseId'], 'duration': item['duration'], 'price': item['price']}
            for item in selections if item.get('price') is not None
        ] or None

        quote_data: dict[str, Any] | None = None
        if self._http_client is not None:
            verified_phone = self._canonical_phone(state.lookup_access_phone)
            current_phone = self._canonical_phone(ctx.phone_number)
            token_valid = (
                bool(state.lookup_access_token)
                and verified_phone is not None
                and verified_phone == current_phone
                and (
                    state.lookup_access_verified_at is None
                    or time_module.time() - state.lookup_access_verified_at < 1800
                )
            )
            if not token_valid:
                return await self._send_booking_otp_challenge(ctx.phone_number, state, conversation)
            try:
                quote_resp = await self._http_client.post(
                    "/bookings/quote",
                    json={
                        "phoneNumber": ctx.phone_number,
                        "shopId": ctx.shop_id,
                        "duration": ctx.duration,
                        "numberOfPeople": ctx.number_of_people,
                        "courseId": main[0]['courseId'] if main else ctx.course_id,
                        "services": services_payload,
                        "addOns": addons_payload,
                        "selectedCourses": selected_courses_payload,
                    },
                    headers={"Authorization": f"Bearer {state.lookup_access_token}"},
                )
                quote_data = quote_resp.get("data") or quote_resp
            except ChatbotError as error:
                if error.code in {ChatbotErrorCode.UNAUTHORIZED, ChatbotErrorCode.FORBIDDEN}:
                    state.lookup_access_token = None
                    state.lookup_access_phone = None
                    state.lookup_access_verified_at = None
                    return await self._send_booking_otp_challenge(ctx.phone_number, state, conversation)
                self._logger.warning("Booking quote failed, falling back to local estimate: %s", error.message)

        request = CreateBookingRequest(
            shopId=ctx.shop_id,
            phoneNumber=ctx.phone_number,
            bookingDate=date.fromisoformat(ctx.date),
            startTime=time.fromisoformat(ctx.start_time),
            duration=ctx.duration,
            numberOfPeople=ctx.number_of_people,
            services=services_payload,
            addOns=addons_payload,
            selectedCourses=selected_courses_payload,
            therapistPreferenceType=ctx.therapist_preference_type,
            therapistPreferenceValue=ctx.therapist_preference_value,
            idempotencyKey=uuid4(),
            accessToken=state.lookup_access_token,
        )
        state.last_create_idempotency_key = str(request.idempotencyKey)
        state.pending_action = PendingAction(
            tool_name="createBooking", arguments=request.model_dump(mode="json")
        )
        state.set_write_status("not_started")
        state, ok = self._conversation_manager.transition(state, "prepare_booking")
        if not ok:
            return self._transition_failed(state, conversation)
        selection_summary = ", ".join(f"{item['courseName']} {item['duration']} min" for item in selections)
        price_summary = sum(item['price'] or 0 for item in selections) * ctx.number_of_people
        therapist_label = ctx.therapist_preference_value
        if ctx.therapist_preference_type == "specific":
            try:
                slots = SearchAvailableSlotsResponse.model_validate(state.last_tool_result)
                therapist_label = next(
                    item.name for item in slots.therapists or []
                    if item.therapistId == ctx.therapist_preference_value
                )
            except (ValueError, StopIteration):
                pass
        if quote_data and quote_data.get("finalAmount") is not None:
            orig = int(quote_data.get("originalAmount") or price_summary)
            rank = quote_data.get("loyaltyRank") or "Bronze"
            disc_pct = int(quote_data.get("discountPercent") or 0)
            disc_amt = int(quote_data.get("discountAmount") or 0)
            final_amt = int(quote_data.get("finalAmount") or orig)
            if disc_pct > 0 and disc_amt > 0:
                pricing_text = (
                    f"original price {orig:,} VND, loyalty rank {rank} "
                    f"({disc_pct}% discount: -{disc_amt:,} VND), final price {final_amt:,} VND, "
                )
            else:
                pricing_text = f"loyalty rank {rank} (0% discount), total {final_amt:,} VND, "
        elif all(item.get('price') is not None for item in selections):
            pricing_text = f"total {price_summary:,} VND, "
        else:
            pricing_text = ""
        msg = (
            f"Please confirm booking: {selection_summary} at {ctx.shop_name} on {ctx.date} "
            f"at {ctx.start_time} for {ctx.number_of_people} people, {ctx.duration} minutes, "
            + pricing_text
            + (f"staff member {therapist_label}, " if ctx.therapist_preference_type in {'specific', 'gender'} else "")
            + f"phone {ctx.phone_number}. Shall I book it?"
        )
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _handle_booking_confirmation_reply(
        self, message: str, state: ConversationState, conversation: Conversation,
        session: SessionData,
    ) -> IntentResponse | None:
        if (
            state.phase != ConversationPhase.CONFIRMING_ACTION
            or not state.pending_action
            or state.pending_action.tool_name != "createBooking"
        ):
            return None
        ctx = state.booking_context
        pending = state.pending_action.arguments
        expected = {
            "shopId": ctx.shop_id,
            "phoneNumber": ctx.phone_number,
            "bookingDate": ctx.date,
            "startTime": ctx.start_time,
            "duration": ctx.duration,
            "numberOfPeople": ctx.number_of_people,
            "therapistPreferenceType": ctx.therapist_preference_type,
            "therapistPreferenceValue": ctx.therapist_preference_value,
        }
        pending_time = pending.get("startTime")
        if isinstance(pending_time, str):
            try:
                pending_time = time.fromisoformat(pending_time).strftime("%H:%M")
            except ValueError:
                pass
        selected = ctx.selected_course_options
        pending_courses = pending.get("selectedCourses") or []
        current_courses = [
            {"courseId": item["courseId"], "duration": item["duration"], "price": item["price"]}
            for item in selected if item.get("price") is not None
        ]
        pending_main_ids = {item.get("courseId") for item in pending.get("services") or []}
        current_main_ids = ({item["courseId"] for item in selected if item.get("courseType") == "main"}
                            if selected else {ctx.course_id})
        pending_addon_ids = {item.get("courseId") for item in pending.get("addOns") or []}
        current_addon_ids = {item["courseId"] for item in selected if item.get("courseType") == "addon"}
        if (state.awaiting_draft_change or pending_time != ctx.start_time
                or any(pending.get(key) != value for key, value in expected.items() if key != "startTime")
                or ctx.course_id not in current_main_ids or pending_main_ids != current_main_ids
                or pending_addon_ids != current_addon_ids
                or (selected and pending_courses != current_courses)):
            state.invalidate_availability()
            state.phase = ConversationPhase.COLLECTING_INFO
            msg = "Booking details changed. Please review the latest details before confirming."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        reply = message.casefold().strip()
        if state.pending_confirmation_expired():
            state.invalidate_availability()
            state.phase = ConversationPhase.SEARCHING_SLOTS
            if reply in {"no", "n", "cancel"}:
                msg = "Booking not submitted. Choose a time to continue."
                conversation.add_message("assistant", msg)
                return IntentResponse(True, msg, state, conversation)
            try:
                fresh = await self._fetch_available_slots(state)
            except ChatbotError:
                msg = ("The previous confirmation expired. Your other details are saved. "
                       "I couldn't check availability right now. Please try again.")
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            state.last_tool_result = fresh.model_dump(mode="json")
            if not fresh.success:
                msg = ("The previous confirmation expired. Your other details are saved. "
                       "I couldn't check availability right now. Please try again.")
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            selected = state.booking_context.start_time
            if selected in {slot.startTime.strftime("%H:%M") for slot in self._available_slots(state)}:
                state.slot_confirmed = True
                state.phase = ConversationPhase.COLLECTING_PHONE
                renewed = await self._prepare_booking_confirmation(state, conversation)
                renewed.message = "The previous confirmation expired. I rechecked the time. " + renewed.message
                renewed.conversation.history[-1][1] = renewed.message
                return renewed
            return await self._recover_alternatives(
                state, conversation,
                "The previous confirmation expired. Your other details are saved. "
                f"{selected} is unavailable.",
            )
        if reply in {"no", "n", "cancel"}:
            state.pending_action = None
            state.phase = ConversationPhase.SEARCHING_SLOTS
            state.slot_confirmed = False
            return self._suggest_slot_reply(
                state, conversation, "Booking not submitted. Choose a time to continue."
            )
        if not _is_affirmative_reply(reply):
            msg = "Please confirm or cancel this booking."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)

        try:
            result = await self._fetch_available_slots(state)
        except ChatbotError:
            msg = "I couldn't recheck that time right now. Please confirm again in a moment."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        if not result.success:
            msg = "I couldn't verify the slot. Please try confirming again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.last_tool_result = result.model_dump(mode="json")
        selected = state.booking_context.start_time
        if selected not in {
            slot.startTime.strftime("%H:%M") for slot in self._available_slots(state)
        }:
            state.pending_action = None
            state.phase = ConversationPhase.SEARCHING_SLOTS
            return await self._recover_alternatives(
                state, conversation, f"{selected} is no longer available."
            )

        assert self._tool_registry is not None
        orchestrator = self._tool_orchestrator or ToolOrchestrator(self._tool_registry)
        await self._checkpoint_write(state, conversation, session)
        pending_before = state.pending_action.model_copy(deep=True)
        try:
            booking = await orchestrator.execute_pending_action(state)
        except ChatbotError as error:
            if error.code in {
                ChatbotErrorCode.TIME_SLOT_UNAVAILABLE,
                ChatbotErrorCode.THERAPIST_UNAVAILABLE,
                ChatbotErrorCode.BOOKING_CONFLICT,
            }:
                state.pending_action = None
                state.set_write_status("rejected")
                state.phase = ConversationPhase.SEARCHING_SLOTS
                state.slot_confirmed = False
                try:
                    fresh = await self._fetch_available_slots(state)
                except ChatbotError:
                    state.last_tool_result = None
                    msg = "The booking was not completed, and I couldn't refresh availability. Please ask me to check times again."
                    conversation.add_message("assistant", msg)
                    return IntentResponse(False, msg, state, conversation)
                state.last_tool_result = fresh.model_dump(mode="json")
                if not fresh.success:
                    msg = "The booking was not completed. I couldn't refresh availability; please try again."
                    conversation.add_message("assistant", msg)
                    return IntentResponse(False, msg, state, conversation)
                flask_suggestions = self._suggestions_from_error(error)
                if flask_suggestions:
                    return await self._suggest_alternatives(
                        state, conversation, "The selected slot could not be booked.",
                        flask_suggestions=flask_suggestions,
                    )
                return await self._recover_alternatives(
                    state, conversation, "The selected slot could not be booked."
                )
            if error.code in {
                ChatbotErrorCode.GATEWAY_TIMEOUT,
                ChatbotErrorCode.GATEWAY_CONNECTION_ERROR,
                ChatbotErrorCode.INTERNAL_SERVER_ERROR,
            }:
                state.phase = ConversationPhase.BOOKING_UNCERTAIN
                msg = (
                    "I couldn't verify whether your booking was created. "
                    "Please ask me to check your booking by phone before trying again."
                )
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            if error.code in {ChatbotErrorCode.UNAUTHORIZED, ChatbotErrorCode.FORBIDDEN} and self._http_client is not None:
                state.pending_action = None
                state.set_write_status("rejected")
                state.lookup_access_token = None
                state.lookup_access_phone = None
                state.lookup_access_verified_at = None
                return await self._send_booking_otp_challenge(ctx.phone_number, state, conversation)
            state.pending_action = None
            state.set_write_status("rejected")
            state.slot_confirmed = False
            if error.code == ChatbotErrorCode.VALIDATION_ERROR and "phone" in error.message.casefold():
                state.phase = ConversationPhase.COLLECTING_PHONE
                state.booking_context.phone_number = None
            else:
                state.phase = ConversationPhase.COLLECTING_INFO
            msg = f"The booking was not created: {error.message} Please correct the details before confirming again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        except Exception:
            self._logger.exception("Booking result could not be verified")
            state.phase = ConversationPhase.BOOKING_UNCERTAIN
            msg = (
                "I couldn't verify whether your booking was created. "
                "Please ask me to check your booking by phone before trying again."
            )
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        if not booking.get("success"):
            state.set_write_status("rejected")
            state.phase = ConversationPhase.COLLECTING_INFO
            msg = "The booking was not completed. Please review the details before trying again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        if not booking.get("bookingCode") or (booking.get("status") and booking["status"] not in {"Booked", "PENDING_PAYMENT", "CONFIRMED"}):
            state.pending_action = pending_before
            state.phase = ConversationPhase.BOOKING_UNCERTAIN
            msg = "I couldn't verify the booking result. Please check your booking by phone before trying again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        # Flask has confirmed the write. Persist that fact before a local phase
        # transition so a rejected transition cannot make a retry submit again.
        state.set_write_status("committed")
        state, ok = self._conversation_manager.transition(state, "booking_created")
        if not ok:
            self._logger.error("Confirmed booking transition rejected", extra={
                "phase": state.phase.value, "original_error": state.error_message,
            })
            state.finish_booking(booking["bookingCode"], booking.get("bookingId"))
            msg = f"Flask confirmed your booking. Code: {booking['bookingCode']}."
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)
        state.finish_booking(booking["bookingCode"], booking.get("bookingId"))
        assignments = booking.get("therapistAssignments") or []
        names = [item.get("therapistName") for item in assignments if item.get("therapistName")]
        if not names and booking.get("therapistName"):
            names = [booking["therapistName"]]
        assigned = f" Assigned staff member{'s' if len(names) > 1 else ''}: {', '.join(names)}." if names else ""
        booking_id = f" Booking ID: {booking['bookingId']}." if booking.get("bookingId") else ""
        status_text = f" Status: {booking['status']}." if booking.get("status") else ""
        price_text = ""
        if booking.get("totalAmount") is not None:
            if booking.get("discountAmount") and booking.get("discountPercent"):
                price_text = (
                    f" Total: {int(booking['totalAmount']):,} VND "
                    f"(loyalty rank {booking.get('loyaltyRank') or ''}, "
                    f"{int(booking['discountPercent'])}% discount applied)."
                )
            else:
                price_text = f" Total: {int(booking['totalAmount']):,} VND."
        if booking.get("status") == "PENDING_PAYMENT":
            payment_data = self._build_pending_payment_data(
                booking_id=booking.get("bookingId"),
                booking_code=booking.get("bookingCode"),
                status=booking.get("status"),
                total_amount=booking.get("totalAmount"),
                currency=booking.get("currency"),
                hold=booking.get("hold"),
                payment=booking.get("payment"),
                payment_token=booking.get("paymentToken"),
                invoice_url=booking.get("invoiceUrl"),
            )
            msg = self._format_pending_payment_message(
                booking_code=booking["bookingCode"],
                status_text=status_text,
                booking_id_text=booking_id,
                price_text=price_text,
                assigned=assigned,
                payment=booking.get("payment"),
                invoice_url=payment_data["invoiceUrl"],
            )
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation, data=payment_data)
        msg = f"Flask confirmed your booking. Code: {booking['bookingCode']}.{status_text}{booking_id}{price_text}{assigned}"
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    @staticmethod
    def _build_pending_payment_data(
        *,
        booking_id: int | None,
        booking_code: str | None,
        status: str | None,
        total_amount: int | float | None,
        currency: str | None,
        hold: dict | None,
        payment: dict | None,
        payment_token: str | None,
        invoice_url: str | None,
    ) -> dict:
        """Build the structured payment payload returned with PENDING_PAYMENT responses."""
        return {
            "bookingId": booking_id,
            "bookingCode": booking_code,
            "status": status,
            "totalAmount": total_amount,
            "currency": currency,
            "hold": hold,
            "payment": payment,
            "paymentToken": payment_token,
            "invoiceUrl": invoice_url or f"/bookings/{booking_id}/pay",
        }

    @staticmethod
    def _format_pending_payment_message(
        *,
        booking_code: str,
        status_text: str,
        booking_id_text: str,
        price_text: str,
        assigned: str,
        payment: dict | None,
        invoice_url: str,
    ) -> str:
        """Format the SePay bank-transfer payment prompt for a temporarily reserved booking."""
        tx_ref = payment.get("transactionRef") if isinstance(payment, dict) else None
        ref_text = f" Transfer reference: {tx_ref}." if tx_ref else ""
        return (
            f"Your appointment slot is temporarily reserved. Code: {booking_code}."
            f"{status_text}{booking_id_text}{price_text}{assigned}{ref_text} "
            f"Please complete the bank transfer via QR on the payment page ({invoice_url}) within 10 minutes."
        )

    async def _advance_booking_details(
        self, state: ConversationState, conversation: Conversation, invalid_duration: bool = False
    ) -> IntentResponse:
        ctx = state.booking_context
        options = self._selected_course_durations(state)
        if ctx.duration is not None and options and ctx.duration not in options:
            ctx.duration = None
            ctx.selected_course_options = []
            invalid_duration = True
        has_main_option = any(item.get("courseType") == "main" for item in ctx.selected_course_options)
        if ctx.duration is not None and not has_main_option and ctx.catalog_courses:
            primary = next((CourseInfo.model_validate(item) for item in ctx.catalog_courses
                            if item.get('courseId') == ctx.course_id), None)
            if primary:
                choices = [item for item in _valid_course_options(primary) if item.duration == ctx.duration
                           and (ctx.primary_price is None or item.price == ctx.primary_price)]
                if len(choices) != 1:
                    labels = ", ".join(f"{item.duration} min at {item.price:,} VND" for item in _valid_course_options(primary))
                    msg = f"Choose an exact option for {primary.courseName}: {labels}."
                    conversation.add_message("assistant", msg)
                    return IntentResponse(False, msg, state, conversation)
                retained_addons = [item for item in ctx.selected_course_options if item.get("courseType") == "addon"]
                ctx.selected_course_options = [{
                    'courseId': primary.courseId, 'courseName': primary.courseName,
                    'courseType': 'main', 'duration': choices[0].duration, 'price': choices[0].price,
                }, *retained_addons]
                ctx.primary_price = choices[0].price
                ctx.duration = sum(item["duration"] for item in ctx.selected_course_options)
        if ctx.selected_course_options and ctx.service_selection_confirmed is False:
            msg = "Review your services and total duration, add any extras if you like, then confirm services to continue."
        elif ctx.duration is None:
            choices = ", ".join(str(value) for value in options)
            msg = (
                ("That duration isn't available. " if invalid_duration else "")
                + f"What duration would you like for {ctx.course_name}? "
                + (f"Available: {choices} minutes." if choices else "Please specify minutes.")
            )
        elif not ctx.date:
            msg = "What date would you like?"
        elif date.fromisoformat(ctx.date) < local_today():
            ctx.date = None
            msg = "That date has passed. What date would you like instead?"
        elif not ctx.start_time and not ctx.time_preference:
            msg = "What start time would you like? You can choose the guest count first to see available times."
        elif not ctx.number_of_people:
            msg = "For how many people?"
        elif state.slot_confirmed:
            if ctx.phone_number:
                state.phase = ConversationPhase.COLLECTING_PHONE
                return await self._prepare_booking_confirmation(state, conversation)
            state.phase = ConversationPhase.COLLECTING_PHONE
            msg = "What phone number should we use for the booking?"
        else:
            return await self._run_search_slots(state, conversation, get_metrics())
        if state.is_selecting_services() and ctx.course_id and ctx.catalog_courses and not any(
            choice.type == "addon" for choice in choices_for_state(state)
        ):
            addons = [CourseInfo.model_validate(item) for item in ctx.catalog_courses
                      if item.get("courseType") == "addon"]
            if addons:
                msg += "\n" + _service_fallback(addons)
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    def _classify_intent(self, message: str) -> Intent:
        """Classify user intent with deterministic, conversation-first rules."""
        msg = message.strip()
        lower = msg.lower()
        plain = unaccent(msg)

        if state_pending_action_yes_no(self, msg):
            return Intent(intent=IntentType.UNKNOWN, response="Please confirm or cancel the pending action.")

        if _is_greeting(msg):
            return Intent(intent=IntentType.GREETING, response=_welcome_message())
        if _is_goodbye(msg):
            return Intent(intent=IntentType.GOODBYE, response=_goodbye_message())
        if _is_help(msg):
            return Intent(intent=IntentType.HELP, response=_help_message())

        ss_intent = classify_self_service_intent(msg)
        if ss_intent is not None:
            return Intent(intent=ss_intent)

        if any(k in lower for k in ["lookup", "find my booking", "check my booking", "check booking", "booking status"]):
            return Intent(intent=IntentType.LOOKUP_BOOKING)
        if re.search(r"\b(?:is|was|has) my booking (?:confirmed|booked|successful)\b|\bdid you (?:confirm|book) my booking\b", lower):
            return Intent(intent=IntentType.LOOKUP_BOOKING)
        if re.search(r"\bhuy\b.*\b(?:booking|appointment|reservation|lich)\b", plain):
            return Intent(intent=IntentType.CANCEL_BOOKING)
        if not lower.startswith(("how do", "how can", "what is the policy")) and re.search(r"\b(cancel|modify|change|reschedule)\s+(?:my|the|a)?\s*(?:booking|appointment|reservation)\b", lower):
            return Intent(intent=IntentType.CANCEL_BOOKING if "cancel" in lower else IntentType.MODIFY_BOOKING)
        if lower in {"branch locations", "shops"}:
            return Intent(intent=IntentType.SEARCH_SHOPS)
        if lower == "what courses do you have":
            return Intent(intent=IntentType.SEARCH_COURSES)
        if lower in {"i have a question", "faq"} or _is_catalog_question(msg) or re.match(r"^what\s+is\s+.+\bmassage\b", lower):
            return Intent(intent=IntentType.FAQ)
        if lower.startswith(("what happens if", "do you provide")) or (
            lower.startswith(("how do", "how can", "what is the policy")) and ("cancel" in lower or "book" in lower)
        ):
            return Intent(intent=IntentType.FAQ)
        if any(k in lower for k in ["eligibility", "eligible", "blocked"]):
            return Intent(intent=IntentType.CHECK_ELIGIBILITY)
        if _is_booking_intent(msg) and not re.search(r"\b(?:huy|cancel|doi|chuyen|sua|modify|change|reschedule|shift)\b", plain):
            return Intent(intent=IntentType.BOOK_MASSAGE, slots=_slots_from_message(msg))

        from chatbot.conversation.nlu_classifier import predict_intent_ml

        ml_intent, _ = predict_intent_ml(msg)
        if ml_intent != IntentType.UNKNOWN:
            if ml_intent == IntentType.BOOK_MASSAGE:
                return Intent(intent=IntentType.BOOK_MASSAGE, slots=_slots_from_message(msg))
            if ml_intent == IntentType.GREETING:
                return Intent(intent=IntentType.GREETING, response=_welcome_message())
            return Intent(intent=ml_intent)

        return Intent(intent=IntentType.UNKNOWN, response=_unknown_message())

    async def _handle_intent(
        self,
        intent: Intent,
        message: str,
        state: ConversationState,
        session_id: str,
        conversation: Conversation,
    ) -> IntentResponse:
        """Handle parsed intent and return a natural conversational response."""
        metrics = get_metrics()
        metrics.incr("intents_handled_total", labels={"intent": intent.intent.value})

        if intent.intent in {IntentType.GREETING, IntentType.GOODBYE, IntentType.HELP}:
            response_message = intent.response or _welcome_message()
            if intent.intent == IntentType.GOODBYE:
                state = self._conversation_manager.reset(state)
            conversation.add_message("assistant", response_message)
            return IntentResponse(True, response_message, state, conversation)

        if message.casefold().strip() in {"retry", "try again"}:
            if state.phase == ConversationPhase.SEARCHING_SHOPS:
                ctx = state.booking_context
                selection = " ".join(value for value in (ctx.shop_name, ctx.course_name) if value)
                return await self._run_search_shops(state, conversation, metrics,
                                                    selection_message=selection or None)
            if state.phase == ConversationPhase.SEARCHING_COURSES:
                return await self._run_search_courses(state, conversation, metrics)
            if state.phase == ConversationPhase.SEARCHING_SLOTS:
                return await self._run_search_slots(state, conversation, metrics)

        if intent.intent == IntentType.BOOK_MASSAGE:
            return await self._handle_booking_intent(intent, message, state, conversation, metrics)

        if intent.intent == IntentType.UNKNOWN:
            info = state.information_context
            chat = small_talk_reply(message, (detect_language(message) or "vi") == "vi")
            if chat:
                conversation.add_message("assistant", chat)
                return IntentResponse(True, chat, state, conversation)
            if detect_language(message) == "vi":
                if info.last_kind == "course" and info.last_names:
                    response_message = (f"Bạn muốn xem giá, mô tả hay đặt lịch cho {info.last_names[0]}? "
                                        "Ví dụ: 'Giá dịch vụ này?' hoặc nêu thời lượng cụ thể.")
                elif info.last_kind == "shop" or info.shop_id:
                    info.pending_slot = "branch_detail"
                    info.pending_intent = IntentType.STORE_INQUIRY
                    response_message = ("Bạn muốn hỏi về địa chỉ, giờ mở cửa hay dịch vụ của chi nhánh? "
                                        "Ví dụ: 'Cơ sở đó mở cửa khi nào?'")
                else:
                    response_message = ("Bạn muốn hỏi về chi nhánh, bảng giá, gợi ý dịch vụ hay đặt lịch? "
                                        "Ví dụ: 'Có cơ sở nào?' hoặc 'Massage chân giá bao nhiêu?'")
            elif info.last_kind == "course" and info.last_names:
                response_message = (f"Would you like prices, a description, or booking details for {info.last_names[0]}? "
                                    "For example: 'How much is this service?' or specify a duration.")
            elif info.last_kind == "shop" or info.shop_id:
                info.pending_slot = "branch_detail"
                info.pending_intent = IntentType.STORE_INQUIRY
                response_message = ("Would you like the branch address, hours, or service list? "
                                    "For example: 'What are its opening hours?'")
            else:
                response_message = ("Would you like branch details, prices, a service suggestion, or a booking? "
                                    "For example: 'What locations do you have?' or 'How much is foot massage?'")
            response_message += self._booking_resume_prompt(state)
            conversation.add_message("assistant", response_message)
            return IntentResponse(True, response_message, state, conversation)

        if intent.intent == IntentType.SEARCH_SHOPS:
            return await self._run_search_shops(state, conversation, metrics)
        if intent.intent == IntentType.SEARCH_COURSES:
            return await self._run_search_courses(state, conversation, metrics)
        if intent.intent == IntentType.SEARCH_SLOTS:
            return await self._run_search_slots(state, conversation, metrics)
        if intent.intent == IntentType.CHECK_ELIGIBILITY:
            return await self._run_check_eligibility(state, conversation, metrics)
        if intent.intent == IntentType.LOOKUP_BOOKING:
            return await self._run_lookup_booking(message, state, conversation, metrics)
        if intent.intent == IntentType.FAQ:
            return await self._run_faq(message, state, conversation, metrics)

        response_message = _unknown_message()
        conversation.add_message("assistant", response_message)
        return IntentResponse(False, response_message, state, conversation)

    async def _handle_booking_intent(
        self,
        intent: Intent,
        message: str,
        state: ConversationState,
        conversation: Conversation,
        metrics: Any,
    ) -> IntentResponse:
        """Handle BOOK_MASSAGE intent with auto slot-filling."""
        # Update context with extracted slots
        slots = intent.slots or {}
        ctx = state.booking_context
        for key in ("date", "start_time", "time_preference", "duration", "number_of_people", "phone_number"):
            if key in slots:
                setattr(ctx, key, slots[key])

        # No shop yet — auto search shops
        if ctx.shop_id is None:
            metrics.incr("slot_filling_auto_search_shops_total")
            return await self._run_search_shops(
                state, conversation, metrics,
                selection_message=message,
            )

        await self._extract_therapist_preference_from_message(message, state)

        # Have shop but no course — search courses
        if ctx.course_id is None:
            metrics.incr("slot_filling_auto_search_courses_total")
            return await self._run_search_courses(
                state, conversation, metrics, selection_message=message,
            )

        if state.phase == ConversationPhase.COLLECTING_INFO:
            return await self._advance_booking_details(state, conversation)

        # Have course+date but no slot — search slots
        if state.phase == ConversationPhase.SEARCHING_SLOTS:
            return await self._run_search_slots(state, conversation, metrics)
        state.phase = ConversationPhase.COLLECTING_INFO
        return await self._advance_booking_details(state, conversation)

    def _missing_slot_hint(self, ctx: BookingContext) -> str:
        missing = []
        if not ctx.date:
            missing.append("date")
        if not ctx.start_time:
            missing.append("time")
        if not ctx.duration:
            missing.append("duration")
        if not ctx.number_of_people:
            missing.append("number of people")
        return "I still need: " + ", ".join(missing) + ". "

    async def _run_search_shops(
        self,
        state: ConversationState,
        conversation: Conversation,
        metrics: Any,
        intro: str = "",
        selection_message: str | None = None,
    ) -> IntentResponse:
        assert self._tool_registry is not None
        if state.phase != ConversationPhase.SEARCHING_SHOPS:
            state, ok = self._conversation_manager.transition(state, "search_shops")
            if not ok:
                return self._transition_failed(state, conversation)

        tool = self._tool_registry.get("searchShops")
        try:
            result = await tool.execute(SearchShopsRequest())
        except ChatbotError:
            msg = "I couldn't check shops right now. Your booking details are saved; please try again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.last_tool_result = result.model_dump(mode="json")
        metrics.incr("tools_executed_total", labels={"tool": "searchShops"})
        if not result.success:
            msg = f"Sorry, I couldn't fetch the shops right now. {result.message}"
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        shops: list[ShopInfo] = [shop for shop in (result.data or [])
                                 if shop.status.casefold() not in {"closed", "inactive"}]
        if not shops:
            msg = (intro + "I couldn't find any shops available right now.").strip()
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)
        if selection_message:
            selected, _ = _shop_selection(selection_message, shops)
            if re.search(r"\b(?:same branch|same shop)\b", selection_message.casefold()) and state.previous_shop_id:
                selected = next((item for item in shops if item.shopId == state.previous_shop_id), None)
            if selected is not None:
                state.select_shop(selected.shopId, selected.shopName)
                return await self._run_search_courses(
                    state, conversation, metrics,
                    selection_message=selection_message,
                )
            if state.booking_context.course_id is None and (
                service_concepts(selection_message)
                or re.search(
                    r"\b(?:thai|swedish|deep tissue|herbal|thao duoc|bam huyet|acupressure|facial|scrub|cham soc)\b",
                    unaccent(selection_message),
                )
            ):
                state.booking_context.requested_course_query = selection_message
        prompt = "Which branch would you like to book at?"
        names = "\n".join(f"- {_shop_label(s)}" for s in shops)
        msg = prompt
        if not any(choice.type == "branch" for choice in choices_for_state(state)):
            msg += f"\n{names}"
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation, data={"shops": [s.model_dump() for s in shops]})

    async def _run_search_courses(
        self,
        state: ConversationState,
        conversation: Conversation,
        metrics: Any,
        intro: str = "",
        selection_message: str | None = None,
    ) -> IntentResponse:
        assert self._tool_registry is not None
        if state.booking_context.shop_id is None:
            return await self._run_search_shops(
                state, conversation, metrics, intro="I need a shop first. "
            )
        if state.phase != ConversationPhase.SEARCHING_COURSES:
            state, ok = self._conversation_manager.transition(state, "select_shop")
            if not ok:
                return self._transition_failed(state, conversation)

        tool = self._tool_registry.get("searchCourses")
        try:
            result = await tool.execute(SearchCoursesRequest(shopId=state.booking_context.shop_id))
        except ChatbotError:
            msg = "I couldn't check services right now. Your booking details are saved; please try again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        metrics.incr("tools_executed_total", labels={"tool": "searchCourses"})
        if not result.success:
            msg = f"Sorry, I couldn't fetch the courses. {result.message}"
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        courses = [course for course in result.data or [] if course.courseType in {'main', 'addon'}
                   and course.status not in {'inactive', 'Inactive'} and _valid_course_options(course)]
        state.last_tool_result = SearchCoursesResponse(success=True, data=courses, message=result.message).model_dump(mode="json")
        state.booking_context.catalog_courses = [course.model_dump(mode="json") for course in courses]
        if not any(course.courseType == 'main' for course in courses):
            msg = f"{intro}No main courses are bookable at that shop right now."
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)
        if selection_message:
            await self._extract_therapist_preference_from_message(selection_message, state)
            selected, _ = _course_selection(selection_message, courses)
            if selected is not None and selected.courseType == 'main':
                ctx = state.booking_context
                self._set_primary_course(state, selected, courses, selection_message)
                state, ok = self._conversation_manager.transition(state, "choose_course")
                if not ok:
                    return self._transition_failed(state, conversation)
                return await self._advance_booking_details(state, conversation)
        msg = "Which service would you like? Please choose a main service below!"
        if not any(choice.type == "service" for choice in choices_for_state(state)):
            msg += "\n" + _service_fallback(courses)
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation, data={"courses": [c.model_dump() for c in courses]})

    async def _run_search_slots(
        self,
        state: ConversationState,
        conversation: Conversation,
        metrics: Any,
        intro: str = "",
        missing_hint: str = "",
    ) -> IntentResponse:
        assert self._tool_registry is not None
        ctx = state.booking_context
        if ctx.shop_id is None:
            return await self._run_search_shops(
                state, conversation, metrics, intro="I need a shop first. "
            )
        if ctx.course_id is None:
            return await self._run_search_courses(
                state, conversation, metrics, intro="I need a service first. "
            )

        missing = []
        if not ctx.date:
            missing.append("date")
        if not ctx.start_time and not ctx.time_preference:
            missing.append("time")
        if not ctx.duration:
            missing.append("duration")
        if not ctx.number_of_people:
            missing.append("number of people")
        if missing:
            msg = (
                f"{intro}{missing_hint}To find a slot, I need: " + ", ".join(missing) + "."
            )
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)

        if state.phase != ConversationPhase.SEARCHING_SLOTS:
            action = (
                "search_slots" if state.phase == ConversationPhase.COLLECTING_INFO
                else "select_course"
            )
            state, ok = self._conversation_manager.transition(state, action)
            if not ok:
                return self._transition_failed(state, conversation)

        try:
            result = await self._fetch_available_slots(state)
        except ChatbotError:
            msg = "I couldn't check availability right now. Your booking details are saved; please try again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.last_tool_result = result.model_dump(mode="json")
        if not result.success:
            msg = f"Sorry, I couldn't find slots. {result.message}"
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        preferred = ctx.start_time
        if preferred is None and ctx.time_preference:
            matching = sorted((
                slot.startTime.strftime("%H:%M")
                for slot in self._available_slots(state)
                if matches_preference(slot.startTime.strftime("%H:%M"), ctx.time_preference)
            ), key=lambda value: preference_rank(value, ctx.time_preference))[:3]
            state.offered_slot_time = None
            state.suggested_slot_times = matching
            if matching:
                msg = (
                    f"Available {ctx.time_preference.split(':', 1)[0]} times: "
                    f"{', '.join(matching)}. Which works for you?"
                )
            else:
                return await self._recommend_alternatives(
                    state, conversation,
                    f"I couldn't find a time matching {ctx.time_preference.split(':', 1)[0]} on {ctx.date}.",
                )
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)
        available_times = {
            slot.startTime.strftime("%H:%M") for slot in self._available_slots(state)
        }
        if preferred in available_times:
            if ctx.therapist_preference_type in {"specific", "gender"}:
                ctx.therapist_availability_verified = True
            return self._offer_slot_reply(state, conversation, preferred)
        return await self._recover_alternatives(
            state, conversation, f"{preferred} is unavailable."
        )

    async def _fetch_available_slots(
        self, state: ConversationState
    ) -> SearchAvailableSlotsResponse:
        """Fetch the full day once so matching and nearby choices share the result."""
        assert self._tool_registry is not None
        ctx = state.booking_context
        booking_date = ctx.date
        if booking_date in {"today", "tomorrow"}:
            from datetime import timedelta

            offset = 1 if booking_date == "tomorrow" else 0
            booking_date = (local_today() + timedelta(days=offset)).isoformat()
        request = SearchAvailableSlotsRequest(
            shopId=ctx.shop_id,
            date=date.fromisoformat(booking_date),
            duration=ctx.duration,
            numberOfPeople=ctx.number_of_people,
            courseIds=",".join(str(item["courseId"]) for item in ctx.selected_course_options) if ctx.selected_course_options else str(ctx.course_id),
            gender=ctx.therapist_preference_value if ctx.therapist_preference_type == "gender" else None,
            showTherapists=ctx.number_of_people == 1,
        )
        tool = self._tool_registry.get("searchAvailableSlots")
        result = await tool.execute(request)
        get_metrics().incr("tools_executed_total", labels={"tool": "searchAvailableSlots"})
        return result

    async def _run_check_eligibility(
        self,
        state: ConversationState,
        conversation: Conversation,
        metrics: Any,
    ) -> IntentResponse:
        assert self._tool_registry is not None
        phone = state.booking_context.phone_number
        if not phone:
            msg = "I just need your phone number to check eligibility."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)

        state, ok = self._conversation_manager.transition(state, "select_therapist")
        if not ok and state.phase != ConversationPhase.CHECKING_ELIGIBILITY:
            return self._transition_failed(state, conversation)

        tool = self._tool_registry.get("checkEligibility")
        result = await tool.execute(CheckEligibilityRequest(phoneNumber=phone))
        state.last_tool_result = result.model_dump(mode="json")
        metrics.incr("tools_executed_total", labels={"tool": "checkEligibility"})
        if not result.success:
            msg = f"Sorry, I couldn't check eligibility. {result.message}"
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        data = result.data
        if data.isEligible:
            msg = "This phone number is eligible to book."
        else:
            msg = "Sorry, this phone number is not eligible to book."
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    @staticmethod
    def _clear_management_selection(state: ConversationState, *, keep_action: bool = False) -> None:
        """Clear transient booking selection state while preserving phone OTP verification."""
        if not keep_action:
            state.management_action = None
        state.management_booking_id = None
        state.management_booking_code = None
        state.management_booking_date = None
        state.management_booking_start_time = None
        state.management_proposed_date = None
        state.management_suggested_slot_times = []
        state.management_bookings = []
        state.lookup_code = None
        state.lookup_date_filter = None
        state.lookup_date_query = None

    @staticmethod
    def _booking_service_names(booking: BookingInfo) -> list[str]:
        names = [item.courseName for item in booking.services if item.courseName]
        names.extend(item.courseName for item in booking.addOns if item.courseName)
        return names

    @classmethod
    def _serialize_management_booking(cls, booking: BookingInfo) -> dict[str, Any]:
        return {
            "bookingId": booking.bookingId,
            "bookingCode": booking.bookingCode,
            "shopId": booking.shopId,
            "shopName": booking.shopName,
            "bookingDate": booking.bookingDate.isoformat(),
            "startTime": booking.startTime.strftime("%H:%M"),
            "numberOfPeople": booking.numberOfPeople,
            "status": booking.status,
            "services": cls._booking_service_names(booking),
            "packageId": booking.packageId,
            "packageKind": booking.packageKind,
        }

    @classmethod
    def _format_booking_line(cls, booking: BookingInfo, index: int | None = None) -> str:
        services = cls._booking_service_names(booking)
        service_text = ", ".join(services) if services else "Massage service"
        guest_text = f"{booking.numberOfPeople} guest" if booking.numberOfPeople == 1 else f"{booking.numberOfPeople} guests"
        pkg_tag = f" [Package session: {booking.packageKind or 'package'}]" if booking.packageId is not None else " [Standalone]"
        prefix = f"{index}. " if index is not None else ""
        return (
            f"{prefix}{booking.shopName} on {booking.bookingDate.isoformat()} at {booking.startTime.strftime('%H:%M')} "
            f"({service_text}, {guest_text}, status: {booking.status}){pkg_tag} [{booking.bookingCode}]"
        )

    @staticmethod
    def _normalized_status(status: str | None) -> str:
        return (status or "").strip().upper()

    @staticmethod
    def _is_upcoming_booking(booking: BookingInfo) -> bool:
        now_vn = datetime.now(LOCAL_ZONE)
        today_vn = now_vn.date()
        if booking.bookingDate > today_vn:
            return True
        if booking.bookingDate < today_vn:
            return False
        return booking.startTime > now_vn.time().replace(tzinfo=None)

    @staticmethod
    def _extract_lookup_date_query(message: str, *, intent: IntentType | None = None) -> dict[str, Any] | None:
        parsed = parse_date_expression(message)
        if not parsed:
            return None
        if intent == IntentType.MODIFY_BOOKING:
            plain = unaccent(message)
            if re.search(r"\b(?:to|sang)\b", plain) and not re.search(r"\b(?:on|for|ngay)\b.*\b(?:to|sang)\b", plain):
                return None
        return parsed

    def _select_management_booking(
        self,
        booking: BookingInfo,
        state: ConversationState,
        conversation: Conversation,
        *,
        allow_ineligible_error: bool = False,
    ) -> IntentResponse:
        allowed_statuses = (
            {"BOOKED", "CONFIRMED", "PENDING_PAYMENT"}
            if state.management_action == "cancel"
            else {"BOOKED", "CONFIRMED"}
        )
        if state.management_action and self._normalized_status(booking.status) not in allowed_statuses:
            if allow_ineligible_error:
                msg = f"Booking {booking.bookingCode} is {booking.status}; only confirmed bookings can be changed or cancelled."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
        state.management_booking_id = booking.bookingId
        state.management_booking_code = booking.bookingCode
        state.management_booking_date = booking.bookingDate.isoformat()
        state.management_booking_start_time = booking.startTime.strftime("%H:%M")
        state.management_bookings = []
        summary = self._format_booking_line(booking)
        if state.management_action == "cancel":
            pending = CancelBookingRequest(
                bookingId=booking.bookingId,
                accessToken=state.lookup_access_token,
                idempotencyKey=uuid4(),
            )
            state.pending_action = PendingAction(
                tool_name="cancelBooking", arguments=pending.model_dump(mode="json")
            )
            state.set_write_status("not_started")
            state.phase = ConversationPhase.CONFIRMING_ACTION
            if booking.packageId is not None:
                policy = (
                    "Package session cancellation policy: cancelling this session only cancels this single visit "
                    "and does not cancel your entire package (sessions cancelled at least 2 hours before start are returned per package rules)."
                )
            else:
                policy = (
                    "Cancellation policy: free cancellation applies 2 hours or more before the start time "
                    "(paid bookings are refunded in full); cancelling within 2 hours is recorded as a late cancellation."
                )
            msg = f"Please confirm cancellation of booking {booking.bookingCode}: {summary}. {policy} Shall I cancel this booking?"
        elif state.management_action == "modify":
            state.phase = ConversationPhase.LOOKING_UP_BOOKING
            msg = f"Booking {booking.bookingCode} ({summary}) is verified. What would you like to change (new date or exact start time)?"
        else:
            msg = f"Found it! Booking {booking.bookingCode}: {summary}."
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _start_booking_management(
        self, intent: IntentType, message: str, state: ConversationState,
        conversation: Conversation, metrics: Any,
    ) -> IntentResponse:
        state.pending_action = None
        self._clear_management_selection(state, keep_action=False)
        code_match = re.search(r"BK\d{12}", message.upper())
        state.management_action = "cancel" if intent == IntentType.CANCEL_BOOKING else "modify"
        date_query = self._extract_lookup_date_query(message, intent=intent)
        state.lookup_code = code_match.group(0) if code_match else (
            state.completed_booking.booking_code
            if state.completed_booking and not date_query
            else None
        )
        state.lookup_date_query = date_query
        state.lookup_date_filter = date_query["date"] if date_query else None
        state.phase = ConversationPhase.LOOKING_UP_BOOKING
        return await self._run_lookup_booking(message, state, conversation, metrics)

    async def _check_management_slot(
        self, state: ConversationState, target_date: str,
    ) -> SearchAvailableSlotsResponse | None:
        """Flask excludes the authorized booking's own reservation from this check."""
        assert self._tool_registry is not None
        try:
            tool = self._tool_registry.get("searchBookingSlots")
        except KeyError:
            return None
        if not tool or not state.lookup_access_token or not state.management_booking_id:
            return None
        try:
            result = await tool.execute(SearchBookingSlotsRequest(
                bookingId=state.management_booking_id,
                date=date.fromisoformat(target_date),
                accessToken=state.lookup_access_token,
            ))
        except (ChatbotError, ValueError):
            return None
        return result if result.success else None

    def _management_unavailable_reply(
        self, state: ConversationState, conversation: Conversation,
        target_date: str, target_time: str, result: SearchAvailableSlotsResponse,
    ) -> IntentResponse:
        state.pending_action = None
        state.phase = ConversationPhase.LOOKING_UP_BOOKING
        state.management_proposed_date = target_date
        state.management_suggested_slot_times = sorted({
            slot.startTime.strftime("%H:%M") for slot in result.data
            if slot.startTime.strftime("%H:%M") != target_time
        }, key=lambda value: (
            abs((time.fromisoformat(value).hour * 60 + time.fromisoformat(value).minute)
                - (time.fromisoformat(target_time).hour * 60 + time.fromisoformat(target_time).minute)),
            value,
        ))[:3]
        if state.management_suggested_slot_times:
            choices = ", ".join(f"{index}. {value}" for index, value in
                                enumerate(state.management_suggested_slot_times, 1))
            msg = (f"{target_time} is unavailable for this booking on {target_date}. "
                   f"Verified nearby times: {choices}. Choose an option number or another date/time.")
        else:
            msg = (f"{target_time} is unavailable for this booking on {target_date}. "
                   "Please choose another date or time.")
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _handle_management_reply(
        self, message: str, state: ConversationState, conversation: Conversation,
        session: SessionData,
    ) -> IntentResponse | None:
        if not state.management_action and not (
            state.phase == ConversationPhase.LOOKING_UP_BOOKING and (state.management_bookings or state.lookup_date_filter)
        ):
            return None
        if state.pending_action and state.pending_action.tool_name in {"modifyBooking", "cancelBooking"}:
            if state.pending_confirmation_expired():
                state.pending_action = None
                self._clear_management_selection(state, keep_action=False)
                state.phase = ConversationPhase.LOOKING_UP_BOOKING
                msg = "That confirmation expired. Please verify the booking before another change."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            if message.casefold().strip() in {"no", "n", "cancel"}:
                state.pending_action = None
                self._clear_management_selection(state, keep_action=False)
                state.phase = ConversationPhase.LOOKING_UP_BOOKING
                msg = "No booking change was submitted."
                conversation.add_message("assistant", msg)
                return IntentResponse(True, msg, state, conversation)
            if not _is_affirmative_reply(message):
                msg = "Please confirm or decline this booking change."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            if state.pending_action.tool_name == "modifyBooking":
                arguments = state.pending_action.arguments
                target_date = arguments.get("bookingDate") or state.management_booking_date
                target_time = arguments.get("startTime") or state.management_booking_start_time
                if target_time:
                    target_time = time.fromisoformat(target_time).strftime("%H:%M")
                fresh = await self._check_management_slot(state, target_date) if target_date and target_time else None
                if fresh is None:
                    msg = "I couldn't recheck that booking change. Please confirm again later."
                    conversation.add_message("assistant", msg)
                    return IntentResponse(False, msg, state, conversation)
                if target_time not in {slot.startTime.strftime("%H:%M") for slot in fresh.data}:
                    return self._management_unavailable_reply(
                        state, conversation, target_date, target_time, fresh,
                    )
            assert self._tool_registry is not None
            orchestrator = self._tool_orchestrator or ToolOrchestrator(self._tool_registry)
            action = state.management_action
            await self._checkpoint_write(state, conversation, session)
            pending_before = state.pending_action.model_copy(deep=True)
            try:
                result = await orchestrator.execute_pending_action(state)
            except ChatbotError as error:
                self._logger.warning(
                    "Booking %s failed: code=%s booking_id=%s message=%s",
                    action,
                    error.code,
                    state.management_booking_id,
                    error.message,
                )
                uncertain = error.retryable or error.code in {
                    ChatbotErrorCode.GATEWAY_TIMEOUT, ChatbotErrorCode.GATEWAY_CONNECTION_ERROR,
                    ChatbotErrorCode.INTERNAL_SERVER_ERROR,
                }
                if not uncertain:
                    state.pending_action = None
                    state.set_write_status("rejected")
                state.phase = (ConversationPhase.BOOKING_UNCERTAIN if uncertain
                               else ConversationPhase.LOOKING_UP_BOOKING)
                if error.code in {ChatbotErrorCode.UNAUTHORIZED, ChatbotErrorCode.FORBIDDEN}:
                    state.lookup_access_token = None
                    state.lookup_access_phone = None
                    state.lookup_access_verified_at = None
                    self._clear_management_selection(state, keep_action=False)
                msg = ("I couldn't verify the booking change. Please ask me to check again."
                       if uncertain else
                       f"The booking was not {('cancelled' if action == 'cancel' else 'updated')}: {error.message}")
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            except Exception:
                state.phase = ConversationPhase.BOOKING_UNCERTAIN
                msg = "I couldn't verify the booking change. Please check its status before trying again."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            self._clear_management_selection(state, keep_action=False)
            expected_statuses = {"Cancelled", "CANCELLED"} if action == "cancel" else {"Booked", "CONFIRMED"}
            if (not result.get("success") or not result.get("bookingId")
                    or result.get("status") not in expected_statuses):
                state.pending_action = pending_before
                state.phase = ConversationPhase.BOOKING_UNCERTAIN
                msg = "I couldn't verify the booking change. Please check its status before trying again."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            state.phase = ConversationPhase.ACTION_COMPLETE
            state.set_write_status("committed")
            status = result.get("status")
            status_text = f" Status: {status}." if status else ""
            msg = f"Flask confirmed booking {result['bookingId']} was {('cancelled' if action == 'cancel' else 'updated')}.{status_text}"
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)

        if state.management_booking_id is None:
            choice_match = re.fullmatch(r"__booking_choice__:(\d+)", message.strip())
            if choice_match and state.management_bookings:
                chosen_id = int(choice_match.group(1))
                matched = next((item for item in state.management_bookings if item.get("bookingId") == chosen_id), None)
                if matched and state.lookup_access_token and (state.lookup_access_phone or state.lookup_phone):
                    state.lookup_code = matched.get("bookingCode")
                    return await self._run_lookup_booking(message, state, conversation, get_metrics())
            plain_reply = unaccent(message).strip(" .!?")
            if state.management_bookings:
                opt_match = re.fullmatch(
                    r"(?:option\s*|chon\s*|so\s*|booking\s*|lich\s*)?(\d+)",
                    plain_reply,
                )
                ordinal = re.fullmatch(r"(?:the\s+)?(first|second|third|fourth|fifth)(?:\s+(?:one|option|booking))?", plain_reply)
                idx = (
                    int(opt_match.group(1)) - 1
                    if opt_match
                    else ({"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4}[ordinal.group(1)] if ordinal else None)
                )
                if idx is not None:
                    if 0 <= idx < len(state.management_bookings):
                        matched = state.management_bookings[idx]
                        state.lookup_code = matched.get("bookingCode")
                        return await self._run_lookup_booking(message, state, conversation, get_metrics())
                    msg = "That option wasn't listed. Please choose one of the option numbers shown."
                    conversation.add_message("assistant", msg)
                    return IntentResponse(False, msg, state, conversation)
            if re.search(r"\b(?:all\s+dates?|all\s+bookings?|tat\s+ca|xem\s+tat\s+ca)\b", plain_reply):
                state.lookup_date_filter = None
                state.lookup_date_query = None
                return await self._run_lookup_booking("", state, conversation, get_metrics())
            new_date = parse_date_expression(message)
            if new_date:
                state.lookup_date_query = new_date
                state.lookup_date_filter = new_date["date"]
                state.lookup_code = None
                return await self._run_lookup_booking("", state, conversation, get_metrics())
            code_match = re.search(r"BK\d{12}", message.upper())
            if code_match and state.lookup_access_token and (state.lookup_access_phone or state.lookup_phone):
                state.lookup_code = code_match.group(0)
                return await self._run_lookup_booking(message, state, conversation, get_metrics())
            return None

        if state.management_action != "modify":
            return None
        changes = extract_booking_details(message)
        reply = message.casefold().strip().strip(".!?")
        if state.management_suggested_slot_times:
            choice = re.fullmatch(r"(?:option\s*)?([1-3])", reply)
            ordinal = re.fullmatch(r"(?:the\s+)?(first|second|third)(?:\s+(?:one|option))?", reply)
            index = int(choice.group(1)) - 1 if choice else (
                {"first": 0, "second": 1, "third": 2}[ordinal.group(1)] if ordinal else None
            )
            if index is not None:
                if index >= len(state.management_suggested_slot_times):
                    msg = "That option wasn't listed. Please choose one of the option numbers shown."
                    conversation.add_message("assistant", msg)
                    return IntentResponse(False, msg, state, conversation)
                changes = {"date": state.management_proposed_date,
                           "start_time": state.management_suggested_slot_times[index]}
            elif _is_affirmative_reply(reply):
                msg = "Please choose an option number so I can recheck the exact choice."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
        patch: dict[str, Any] = {}
        if "date" in changes:
            patch["bookingDate"] = changes["date"]
        if "start_time" in changes:
            patch["startTime"] = changes["start_time"]
        if not patch:
            plain_msg = unaccent(message)
            if re.search(r"\b(?:branch|shop|location|chi nhanh|cua hang|guest|people|person|so nguoi|so khach|nguoi)\b", plain_msg):
                msg = "Changing the branch or guest count on an existing booking is not supported. You can change the date or time, or cancel and create a new booking."
            else:
                msg = (
                    "Tell me the new date or exact start time. For course, duration, "
                    "or therapist changes, use the verified booking edit form."
                )
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        target_date = patch.get("bookingDate") or state.management_booking_date
        target_time = patch.get("startTime") or state.management_booking_start_time
        fresh = await self._check_management_slot(state, target_date) if target_date and target_time else None
        if fresh is None:
            msg = "I couldn't verify availability for that booking change. Please try again."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        if target_time not in {slot.startTime.strftime("%H:%M") for slot in fresh.data}:
            return self._management_unavailable_reply(
                state, conversation, target_date, target_time, fresh,
            )
        state.management_suggested_slot_times = []
        state.management_proposed_date = None
        request = ModifyBookingRequest(
            bookingId=state.management_booking_id,
            accessToken=state.lookup_access_token,
            idempotencyKey=uuid4(),
            **patch,
        )
        state.pending_action = PendingAction(
            tool_name="modifyBooking", arguments=request.model_dump(mode="json")
        )
        state.set_write_status("not_started")
        state.phase = ConversationPhase.CONFIRMING_ACTION
        description = ", ".join(f"{key} {value}" for key, value in patch.items())
        msg = f"Please confirm changing booking {state.management_booking_code} to {description}. Shall I submit this change?"
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _run_lookup_booking(
        self,
        message: str,
        state: ConversationState,
        conversation: Conversation,
        metrics: Any,
    ) -> IntentResponse:
        assert self._tool_registry is not None
        m = re.search(r"BK\d{12}", message.upper())
        booking_code = m.group(0) if m else (
            state.lookup_code or (
                state.completed_booking.booking_code
                if state.completed_booking and not state.lookup_date_filter
                else None
            )
        )
        if message:
            parsed_date = self._extract_lookup_date_query(
                message,
                intent=IntentType.MODIFY_BOOKING if state.management_action == "modify" else None,
            )
            if parsed_date:
                state.lookup_date_query = parsed_date
                state.lookup_date_filter = parsed_date["date"]
        phone_match = re.search(r"(?<!\d)(?:\+?84|0)\d{8,10}(?!\d)|(?<!\d)\d{9,11}(?!\d)", message)
        raw_phone = (
            phone_match.group(0)
            if phone_match
            else state.lookup_access_phone or state.lookup_phone or state.booking_context.phone_number
        )
        phone = self._canonical_phone(raw_phone) if raw_phone else None
        if not phone:
            state.lookup_code = booking_code
            state.lookup_awaiting_phone = True
            msg = "Please share the phone number used for your booking."
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.lookup_awaiting_phone = False
        verified_canon = self._canonical_phone(state.lookup_access_phone) if state.lookup_access_phone else None
        prev_canon = self._canonical_phone(state.lookup_phone) if state.lookup_phone else None
        if (verified_canon and verified_canon != phone) or (not verified_canon and prev_canon and prev_canon != phone):
            state.lookup_access_token = None
            state.lookup_access_phone = None
            state.lookup_access_verified_at = None
            state.lookup_pending_phone = None
            state.management_bookings = []
        state.lookup_phone = phone
        if not state.lookup_access_token:
            assert self._http_client is not None
            try:
                challenge = await self._http_client.post('/booking-access/challenges', json={'phoneNumber': phone})
            except ChatbotError:
                msg = "I couldn't send a verification code right now. Please try again later."
                conversation.add_message('assistant', msg)
                return IntentResponse(False, msg, state, conversation)
            state.lookup_pending_phone = phone
            state.lookup_code = booking_code
            delivery = (challenge.get('data') or {}).get('delivery')
            msg = ("For local development, the six-digit verification code is in the Flask API terminal. Please reply with it."
                   if delivery == 'terminal' else
                   "Please reply with the six-digit verification code sent to that phone.")
            conversation.add_message('assistant', msg)
            return IntentResponse(True, msg, state, conversation)
        tool = self._tool_registry.get("lookupBooking")
        date_from_param = None
        if state.management_action and not booking_code:
            date_from_param = local_today().isoformat()
        try:
            result = await tool.execute(LookupBookingRequest(
                bookingCode=booking_code,
                phoneNumber=phone,
                accessToken=state.lookup_access_token,
                dateFrom=date_from_param,
            ))
        except ChatbotError as error:
            if error.code in {ChatbotErrorCode.UNAUTHORIZED, ChatbotErrorCode.FORBIDDEN}:
                state.lookup_access_token = None
                state.lookup_access_phone = None
                state.lookup_access_verified_at = None
            state.lookup_code = booking_code
            msg = ("Phone verification expired. Please ask me to check the booking again."
                   if error.code == ChatbotErrorCode.UNAUTHORIZED else
                   "I couldn't check that booking right now. Please ask me to check again.")
            msg += self._booking_resume_prompt(state)
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        state.lookup_code = None
        metrics.incr("tools_executed_total", labels={"tool": "lookupBooking"})
        if not result.success:
            msg = f"Sorry, I couldn't look that up. {result.message}"
            conversation.add_message("assistant", msg)
            return IntentResponse(False, msg, state, conversation)
        bookings = result.data or []
        if state.phase == ConversationPhase.BOOKING_UNCERTAIN:
            ctx = state.booking_context
            matches = [
                booking for booking in bookings
                if booking.shopId == ctx.shop_id
                and booking.bookingDate.isoformat() == ctx.date
                and booking.startTime.strftime("%H:%M") == ctx.start_time
                and booking.numberOfPeople == ctx.number_of_people
            ]
            if not matches:
                msg = (
                    "I couldn't verify that booking yet. Please contact the shop "
                    "before trying to book the same visit again."
                )
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)
            bookings = matches
            if len(matches) == 1:
                ctx.booking_code = matches[0].bookingCode
            # A matching older booking does not prove the uncertain POST succeeded.
            msg = (
                "I found a booking matching those details, but I can't tell whether "
                "the timed-out request created it. Please use the booking code below "
                "or contact the shop before trying to book again."
            )
            if matches:
                msg += f" Matching code: {matches[0].bookingCode}."
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)

        if state.management_action:
            allowed_statuses = (
                {"BOOKED", "CONFIRMED", "PENDING_PAYMENT"}
                if state.management_action == "cancel"
                else {"BOOKED", "CONFIRMED"}
            )
            if booking_code and len(bookings) == 1 and self._normalized_status(bookings[0].status) not in allowed_statuses:
                return self._select_management_booking(
                    bookings[0], state, conversation, allow_ineligible_error=True,
                )
            bookings = [
                item for item in bookings
                if self._normalized_status(item.status) in allowed_statuses
                and self._is_upcoming_booking(item)
            ]
            bookings.sort(key=lambda item: (item.bookingDate, item.startTime, item.bookingId))
            if not bookings:
                state.management_bookings = []
                msg = "I couldn't find any eligible bookings for this verified phone number."
                conversation.add_message("assistant", msg)
                return IntentResponse(False, msg, state, conversation)

        if state.lookup_date_query and not state.lookup_date_query.get("year_specified", True):
            q_month = state.lookup_date_query.get("month")
            q_day = state.lookup_date_query.get("day")
            matching_dates = sorted({
                item.bookingDate for item in bookings
                if item.bookingDate.month == q_month and item.bookingDate.day == q_day
            })
            if len(matching_dates) > 1:
                date_options = ", ".join(d.isoformat() for d in matching_dates)
                msg = f"Multiple years match that date ({date_options}). Which exact date do you mean?"
                conversation.add_message("assistant", msg)
                return IntentResponse(True, msg, state, conversation)
            if len(matching_dates) == 1:
                state.lookup_date_filter = matching_dates[0].isoformat()

        if state.lookup_date_filter:
            bookings = [
                item for item in bookings
                if item.bookingDate.isoformat() == state.lookup_date_filter
            ]
            if not bookings:
                state.management_bookings = []
                state.phase = ConversationPhase.LOOKING_UP_BOOKING
                msg = f"No eligible bookings were found on {state.lookup_date_filter}. Would you like to check another date?"
                conversation.add_message("assistant", msg)
                return IntentResponse(True, msg, state, conversation)

        if state.management_action:
            if len(bookings) > 1:
                total_eligible = len(bookings)
                visible = bookings[:5] if not state.lookup_date_filter else bookings
                state.phase = ConversationPhase.LOOKING_UP_BOOKING
                state.management_bookings = [
                    self._serialize_management_booking(item) for item in visible
                ]
                lines = "\n".join(
                    self._format_booking_line(item, index)
                    for index, item in enumerate(visible, 1)
                )
                extra = (
                    f" (showing the {len(visible)} nearest upcoming out of {total_eligible}; mention a date like 'ngày mai' or '10/12' to filter)"
                    if total_eligible > len(visible)
                    else ""
                )
                msg = (
                    f"I found {total_eligible} eligible bookings to {state.management_action}{extra}. "
                    f"Please select an option number:\n{lines}"
                )
                conversation.add_message("assistant", msg)
                return IntentResponse(True, msg, state, conversation)
            return self._select_management_booking(bookings[0], state, conversation)

        if not bookings:
            state.management_bookings = []
            msg = "I couldn't find a matching booking for that phone number."
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)
        if len(bookings) > 1:
            state.phase = ConversationPhase.LOOKING_UP_BOOKING
            state.management_bookings = [
                self._serialize_management_booking(item) for item in bookings
            ]
            lines = "\n".join(
                self._format_booking_line(item, index)
                for index, item in enumerate(bookings, 1)
            )
            msg = f"I found {len(bookings)} bookings for your phone number:\n{lines}"
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)
        b = bookings[0]
        summary = self._format_booking_line(b)
        msg = f"Found it! Booking {b.bookingCode}: {summary}."
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    async def _verify_lookup_code(self, code, state, conversation, metrics):
        assert self._http_client is not None
        phone = state.lookup_pending_phone
        try:
            result = await self._http_client.post('/booking-access/verifications', json={'phoneNumber': phone, 'code': code})
        except ChatbotError:
            if state.awaiting_booking_verification:
                msg = "That verification code was invalid or expired. Please enter a valid 6-digit code."
            else:
                msg = "That verification code was invalid or expired. Please ask me to check the booking again."
                state.lookup_pending_phone = None
            conversation.add_message('assistant', msg)
            return IntentResponse(False, msg, state, conversation)
        state.lookup_access_token = result['data']['accessToken']
        state.lookup_access_phone = phone
        state.lookup_access_verified_at = time_module.time()
        state.lookup_pending_phone = None
        if state.awaiting_booking_verification:
            state.awaiting_booking_verification = False
            resumed = await self._prepare_booking_confirmation(state, conversation)
            if resumed.success and resumed.state.phase == ConversationPhase.CONFIRMING_ACTION:
                resumed.message = "Phone number verified successfully. " + resumed.message
                resumed.conversation.history[-1][1] = resumed.message
            return resumed
        if state.self_service_action and getattr(self, "_self_service", None) is not None:
            ss_res = await self._self_service.handle(None, "", state, conversation)
            if ss_res is not None:
                ss_success, ss_msg, ss_data = ss_res
                return IntentResponse(ss_success, ss_msg, state, conversation, data=ss_data)
        return await self._run_lookup_booking(phone, state, conversation, metrics)

    async def _run_live_shop_information(
        self,
        message: str,
        state: ConversationState,
        conversation: Conversation,
        metrics: Any,
    ) -> IntentResponse:
        """Answer hours and catalog prices from Flask without changing booking state."""
        assert self._tool_registry is not None
        try:
            shops = await self._tool_registry.get("searchShops").execute(SearchShopsRequest())
            metrics.incr("tools_executed_total", labels={"tool": "searchShops"})
            if not shops.success:
                raise ValueError("Shop lookup was unsuccessful")
            selected, selection_status = _shop_selection(message, shops.data)
            names_another_place = bool(re.search(r"\b(?:at|in)\s+[A-Za-z]", message))
            if (selected is None and selection_status == "unrelated"
                    and not names_another_place and state.booking_context.shop_id is not None):
                selected = next(
                    (shop for shop in shops.data if shop.shopId == state.booking_context.shop_id),
                    None,
                )
            if selected is None:
                names = ", ".join(shop.shopName for shop in shops.data)
                msg = f"Which shop do you mean? Available shops: {names}." if names else (
                    "I couldn't verify a shop for that question right now."
                )
            elif _is_hours_question(message):
                msg = (
                    f"The current listing shows {selected.shopName}'s hours as "
                    f"{selected.openTime:%H:%M}–{selected.closeTime:%H:%M}."
                )
            else:
                courses = await self._tool_registry.get("searchCourses").execute(
                    SearchCoursesRequest(shopId=selected.shopId)
                )
                metrics.incr("tools_executed_total", labels={"tool": "searchCourses"})
                if not courses.success:
                    raise ValueError("Catalog lookup was unsuccessful")
                bookable = [
                    course for course in courses.data
                    if course.courseType in {"main", "addon"}
                    and course.status not in {"inactive", "Inactive"}
                    and _valid_course_options(course)
                ]
                matched, match_status = _course_selection(message, bookable)
                if matched is not None:
                    bookable = [matched]
                elif match_status == "invalid":
                    bookable = []
                if not bookable:
                    msg = f"I couldn't find a current bookable price for that service at {selected.shopName}."
                else:
                    lines = [
                        f"- {course.courseName}: " + ", ".join(
                            f"{option.duration} min — {option.price:,}đ"
                            for option in _valid_course_options(course)
                        )
                        for course in bookable
                    ]
                    msg = f"Current catalog for {selected.shopName}:\n" + "\n".join(lines)
        except (ChatbotError, ValueError):
            msg = "I couldn't verify that live shop information right now. Please try again shortly."
        msg += self._booking_resume_prompt(state)
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation)

    @staticmethod
    def _is_late_arrival_question(message: str) -> bool:
        plain = unaccent(message)
        return bool(
            re.search(r"\b(?:late arrival|den muon|di tre|den tre|tre gio|muon gio|cham gio)\b", plain)
            or re.search(r"\btới\s+(?:muộn|trễ)\b", message.lower())
            or re.search(r"\b(?:dat lich|dat cho|book)\b.*\b(?:luc|at)\s*\d{1,2}.*\d{1,2}.*\b(?:toi|den|arrive|come)\b", plain)
        )

    @staticmethod
    def _late_arrival_fallback(is_vi: bool) -> str:
        if is_vi:
            return (
                "Nếu bạn đến muộn so với giờ đã đặt, thời gian phục vụ có thể bị ảnh hưởng tùy tình trạng lịch của chi nhánh. "
                "Hiện hệ thống chưa có thông tin chính thức về chính sách đến trễ, bạn nên liên hệ chi nhánh trước để được hỗ trợ."
            )
        return (
            "If you arrive late for your appointment, your service time may be affected depending on the branch's schedule. "
            "An official late-arrival policy is not currently available in the system, so please contact the branch directly for assistance."
        )

    async def _run_faq(
        self,
        message: str,
        state: ConversationState,
        conversation: Conversation,
        metrics: Any,
    ) -> IntentResponse:
        assert self._tool_registry is not None
        if is_late_question(message):
            msg = late_arrival_reply(message, detect_language(message) != "en") + self._booking_resume_prompt(state)
            state.information_context.pending_calc = {"kind": "late"}
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)
        if _is_price_question(message) or _is_hours_question(message) or _is_catalog_question(message):
            return await self._run_live_shop_information(message, state, conversation, metrics)
        plain_msg = unaccent(message)
        is_vi = detect_language(message) == "vi"
        topic_terms = re.findall(
            r"\b(?:cancel(?:lation)?|refund|payment|late arrival|walk.in|prepar(?:ation|e)|"
            r"package|weekly|daily|loyalty|points?|tier|rank|otp|verif(?:y|ication)|"
            r"therapist|group|couple|private room|"
            r"thanh toan|den muon|di tre|chuan bi|chinh sach|huy lich|hoan tien|"
            r"goi|hang tuan|hang ngay|diem thuong|hang thanh vien|xac thuc|"
            r"nhan vien|ky thuat vien|nhom|cap doi|phong rieng)\b",
            plain_msg,
        )
        if topic_terms:
            state.information_context.faq_topic = " ".join(dict.fromkeys(topic_terms[:3]))
        query = message
        is_followup = bool(re.search(
            r"\b(?:that|it|this|there|con.*thi sao|the con|vay con|goi do|dich vu do)\b",
            plain_msg,
        )) or (len(plain_msg.split()) <= 5 and not topic_terms)
        if not topic_terms and state.information_context.faq_topic and is_followup:
            query = f"{state.information_context.faq_topic} {message}".strip()
        if not self._tool_registry.has("faqSearch"):
            if self._is_late_arrival_question(message):
                msg = self._late_arrival_fallback(is_vi)
            else:
                msg = (
                    "Hệ thống chưa cấu hình cơ sở tri thức nên tôi chưa thể trả lời câu hỏi này."
                    if is_vi
                    else "I don't have a knowledge base configured, so I can't answer that yet."
                )
            msg += self._booking_resume_prompt(state)
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)
        tool = self._tool_registry.get("faqSearch")
        try:
            result = await tool.execute(FAQSearchRequest(
                query=query,
                topK=min(self._settings.vector_store_top_k, 10),
                shopId=state.information_context.shop_id or state.booking_context.shop_id,
            ))
        except Exception:
            self._logger.exception("Knowledge search failed")
            msg = (
                "Hiện tại không thể tra cứu cơ sở tri thức. Vui lòng thử lại sau ít phút."
                if is_vi
                else "I couldn't search our knowledge base right now. Please try again shortly."
            )
            msg += self._booking_resume_prompt(state)
            conversation.add_message("assistant", msg)
            return IntentResponse(True, msg, state, conversation)
        metrics.incr("tools_executed_total", labels={"tool": "faqSearch"})
        evidence_items = answerable_items(query, result.data)
        if not evidence_items:
            if self._is_late_arrival_question(message):
                msg = self._late_arrival_fallback(is_vi)
            elif _is_health_question(message):
                msg = (
                    "Tôi không thể xác nhận hiệu quả điều trị hoặc mức độ phù hợp y tế cá nhân từ tài liệu hướng dẫn. "
                    "Vui lòng tham khảo ý kiến bác sĩ hoặc chuyên gia y tế."
                    if is_vi
                    else "I can't verify treatment effects or personal medical suitability "
                    "from our knowledge base. Please consult a qualified clinician."
                )
            else:
                msg = small_talk_reply(message, is_vi) or no_answer_reply(is_vi)
        else:
            sources = "; ".join(dict.fromkeys(
                f"{item.citation.document_title} — {item.citation.heading}"
                if item.citation.heading else item.citation.document_title
                for item in evidence_items
            ))
            fallback = evidence_items[0].content.split("\n\n", 1)[-1].strip()
            unsupported_policy = bool(re.search(
                r"\b(?:not (?:been )?published|not documented|not available in this knowledge base|"
                r"chua duoc cong bo|chua duoc ghi nhan)\b",
                unaccent(fallback),
            ))
            recent_history = [
                {"role": role, "content": content}
                for role, content in conversation.history[:-1][-4:]
            ]
            if self._settings.openai_api_key and not unsupported_policy:
                try:
                    excerpts_payload = [
                        {"source": f"{item.citation.document_title} — {item.citation.heading or ''}",
                         "content": item.content}
                        for item in evidence_items
                    ]
                    if recent_history:
                        generated = await self._llm_service.generate_grounded_answer(
                            message, excerpts_payload, history=recent_history
                        )
                    else:
                        generated = await self._llm_service.generate_grounded_answer(
                            message, excerpts_payload
                        )
                    msg = fallback if not generated or _contains_live_booking_claim(generated) else generated
                except Exception:
                    self._logger.exception("Knowledge answer generation failed")
                    msg = fallback
            else:
                msg = fallback
            if is_vi and re.search(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", msg, re.IGNORECASE):
                msg = f"Theo thông tin từ hệ thống: {msg}\n\nNguồn: {sources}"
            else:
                msg = f"According to our knowledge base: {msg}\n\nSource: {sources}"
        msg += self._booking_resume_prompt(state)
        conversation.add_message("assistant", msg)
        return IntentResponse(True, msg, state, conversation,
                              data=[item.model_dump(mode="json") for item in evidence_items])

    def _booking_resume_prompt(self, state: ConversationState) -> str:
        """Point back to the exact outstanding booking choice after an FAQ."""
        ctx = state.booking_context
        prompts = {
            ConversationPhase.SEARCHING_SHOPS: "Which shop would you like?",
            ConversationPhase.SEARCHING_COURSES: "Which service would you like?",
            ConversationPhase.COLLECTING_PHONE: "What phone number should we use?",
            ConversationPhase.CONFIRMING_ACTION: "Please confirm these booking details or tell me what to change.",
        }
        if state.phase == ConversationPhase.COLLECTING_INFO:
            if ctx.selected_course_options and ctx.service_selection_confirmed is False:
                prompt = "Review your services and total duration, add any extras if you like, then confirm services to continue."
            elif ctx.duration is None:
                prompt = "What duration would you like?"
            elif not ctx.date:
                prompt = "What date would you like?"
            elif not ctx.start_time and not ctx.time_preference:
                prompt = "What time would you prefer?"
            elif not ctx.number_of_people:
                prompt = "For how many people?"
            else:
                prompt = None
        elif state.phase == ConversationPhase.SEARCHING_SLOTS:
            if state.offered_slot_time:
                prompt = f"Would you like {state.offered_slot_time}?"
            elif state.suggested_slot_times:
                prompt = "Which of those available times works for you?"
            else:
                prompt = "What time or date would you prefer?"
        else:
            prompt = prompts.get(state.phase)
        return f"\n\nFor your booking: {prompt}" if prompt else ""


def state_pending_action_yes_no(endpoint: Any, message: str) -> bool:
    """Helper kept for clarity in _classify_intent; not used as a hot path."""
    return False


def create_app() -> FastAPI:
    """Create FastAPI application."""
    configure_logging()
    app = FastAPI(title="Chatbot Service", version="1.0.0")

    # Ponytail: explicit origin list so browser accepts the response with credentials.
    # Wildcard origins + credentials are rejected by browsers; add prod origins here.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    chat_endpoint = ChatEndpoint()

    @app.on_event("startup")
    async def startup() -> None:
        await chat_endpoint.initialize()
        chat_endpoint.start_stt_warmup()

    @app.on_event("shutdown")
    async def shutdown() -> None:
        await chat_endpoint.close()

    @app.middleware("http")
    async def trace_middleware(request: Request, call_next: Any) -> Any:
        return await tracing_middleware(request, call_next)

    @app.post("/chat", response_model=ChatResponse)
    async def chat(request: ChatRequest) -> ChatResponse:
        try:
            session_key = UUID(request.session_id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail="session_id must be a UUIDv4 bearer secret") from error
        if session_key.version != 4 or str(session_key) != request.session_id:
            raise HTTPException(status_code=422, detail="session_id must be a UUIDv4 bearer secret")
        return await chat_endpoint.process_message(request)

    @app.get("/transcribe/status")
    async def transcribe_status() -> dict:
        return {"available": chat_endpoint.transcription_available, "engine": chat_endpoint.transcription_engine}

    @app.post("/transcribe")
    async def transcribe(request: Request) -> dict:
        """Raw audio body (audio/webm, audio/mp4, ...) in, text out. No audio is stored."""
        session_id = request.headers.get("x-session-id", "")
        try:
            if UUID(session_id).version != 4:
                raise ValueError
        except ValueError as error:
            raise HTTPException(status_code=422, detail="X-Session-Id must be a UUIDv4") from error
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Recording is too long")
        audio = await request.body()
        if not audio:
            raise HTTPException(status_code=422, detail="Empty recording")
        if len(audio) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Recording is too long")
        try:
            text = await chat_endpoint.transcribe_audio(
                audio, request.headers.get("content-type", ""), session_id,
                request.headers.get("x-locale"))
        except RateLimitExceeded as error:
            raise HTTPException(status_code=429, detail="Too many requests") from error
        return {"text": text}

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    @app.get("/metrics")
    async def metrics() -> dict:
        return {**get_metrics().render(), "durable": summary()}

    return app
