from datetime import datetime, timedelta
from enum import Enum
from typing import Any
from typing import Literal

from pydantic import BaseModel, Field

from chatbot.models.intent import IntentType


class ConversationPhase(str, Enum):
    """Conversation phases for deterministic flow."""

    GREETING = "greeting"
    COLLECTING_INFO = "collecting_info"
    SEARCHING_SHOPS = "searching_shops"
    SEARCHING_COURSES = "searching_courses"
    SEARCHING_SLOTS = "searching_slots"
    COLLECTING_PHONE = "collecting_phone"
    SELECTING_THERAPIST = "selecting_therapist"
    CHECKING_ELIGIBILITY = "checking_eligibility"
    CONFIRMING_ACTION = "confirming_action"  # Generic for any write action
    ACTION_COMPLETE = "action_complete"  # Generic for any write action
    BOOKING_COMPLETE = "booking_complete" # specific for booking
    BOOKING_UNCERTAIN = "booking_uncertain"
    LOOKING_UP_BOOKING = "looking_up_booking"
    FAQ_SEARCH = "faq_search"
    ERROR = "error"


class PendingAction(BaseModel):
    tool_name: str
    arguments: dict[str, Any]
    timestamp: datetime = Field(default_factory=datetime.now)
    status: str = "pending"  # pending, executing, completed, cancelled, expired


class BookingContext(BaseModel):
    """Active, unfinished booking draft; never a confirmed booking record."""

    shop_id: int | None = None
    shop_name: str | None = None
    course_id: int | None = None
    course_name: str | None = None
    course_duration_options: list[int] = Field(default_factory=list)
    addon_ids: list[int] = Field(default_factory=list)
    catalog_courses: list[dict[str, Any]] = Field(default_factory=list)
    selected_course_options: list[dict[str, Any]] = Field(default_factory=list)
    primary_price: int | None = None
    date: str | None = None
    start_time: str | None = None
    time_preference: str | None = None
    duration: int | None = None
    number_of_people: int | None = None
    therapist_id: int | None = None
    therapist_preference_type: str | None = None
    therapist_preference_value: int | str | None = None
    preferred_therapist_name: str | None = None
    therapist_availability_verified: bool = False
    phone_number: str | None = None
    booking_code: str | None = None
    requested_course_query: str | None = None
    service_selection_confirmed: bool | None = None


class CompletedBooking(BaseModel):
    """Reference to a Flask-confirmed booking, separate from the active draft."""

    booking_code: str
    booking_id: int | None = None


class BookingAlternative(BaseModel):
    """A provisional choice assembled only from Flask catalog and slot responses."""

    shop_id: int
    shop_name: str
    course_id: int
    course_name: str
    duration: int
    price: int
    date: str
    start_time: str
    number_of_people: int
    therapist_id: int | None = None
    therapist_name: str | None = None
    tradeoffs: list[str] = Field(default_factory=list)


class InformationContext(BaseModel):
    """Public inquiry references, independent of the booking draft."""

    shop_id: int | None = None
    shop_name: str | None = None
    course_id: int | None = None
    course_name: str | None = None
    awaiting_booking_course: bool = False
    recommendation_request: str | None = None
    pending_intent: IntentType | None = None
    pending_slot: Literal["shop", "branch_detail"] | None = None
    pending_message: str | None = None
    last_requested_information: Literal["hours", "address", "services", "prices"] | None = None
    therapist_id: int | None = None
    date: str | None = None
    faq_topic: str | None = None
    last_kind: Literal["shop", "course", "therapist"] | None = None
    last_ids: list[int] = Field(default_factory=list)
    last_names: list[str] = Field(default_factory=list)
    pending_calc: dict | None = None  # a calculation waiting for the customer's number


class ConversationState(BaseModel):
    """Conversation state for deterministic flow."""

    phase: ConversationPhase = ConversationPhase.GREETING
    booking_context: BookingContext = Field(default_factory=BookingContext)
    completed_booking: CompletedBooking | None = None
    information_context: InformationContext = Field(default_factory=InformationContext)
    pending_action: PendingAction | None = None  # Updated to store structured PendingAction
    last_create_idempotency_key: str | None = None
    last_write_operation_id: str | None = None
    last_write_status: Literal["not_started", "in_progress", "committed", "rejected"] | None = None
    lookup_code: str | None = None
    lookup_phone: str | None = None
    lookup_date_filter: str | None = None
    lookup_date_query: dict[str, Any] | None = None
    lookup_awaiting_phone: bool = False
    lookup_pending_phone: str | None = None
    lookup_access_phone: str | None = None
    lookup_access_token: str | None = None
    lookup_access_verified_at: float | None = None
    awaiting_booking_verification: bool = False
    management_action: str | None = None
    management_booking_id: int | None = None
    management_booking_code: str | None = None
    management_booking_date: str | None = None
    management_booking_start_time: str | None = None
    management_proposed_date: str | None = None
    management_suggested_slot_times: list[str] = Field(default_factory=list)
    management_bookings: list[dict[str, Any]] = Field(default_factory=list)
    self_service_action: Literal[
        "purchase_package", "view_packages", "pause_package", "view_invoices", "view_loyalty"
    ] | None = None
    self_service_phone: str | None = None
    self_service_invoice_ref: str | None = None
    package_purchase_draft: dict[str, Any] = Field(default_factory=dict)
    package_pause_draft: dict[str, Any] = Field(default_factory=dict)
    last_tool_result: dict | None = None
    previous_shop_id: int | None = None
    editing_draft: bool = False
    awaiting_draft_change: Literal["shop", "course", "date", "start_time", "number_of_people", "duration", "therapist", "phone_number"] | None = None
    latest_change_field: str | None = None
    latest_change_value: str | int | None = None
    latest_change_status: Literal["awaiting_value", "applied", "failed"] | None = None
    offered_slot_time: str | None = None
    slot_confirmed: bool = False
    suggested_slot_times: list[str] = Field(default_factory=list)
    suggested_alternatives: list[BookingAlternative] = Field(default_factory=list)
    suggested_slots: list[dict[str, Any]] = Field(default_factory=list)
    error_message: str | None = None
    step_count: int = 0

    def set_write_status(self, status: Literal["not_started", "in_progress", "committed", "rejected"]) -> None:
        self.last_write_status = status
        if self.pending_action:
            self.last_write_operation_id = str(self.pending_action.arguments.get("idempotencyKey") or "") or None

    def pending_confirmation_expired(self) -> bool:
        return bool(self.pending_action and self.pending_action.status == "pending"
                    and datetime.now() - self.pending_action.timestamp > timedelta(minutes=5))

    def is_selecting_services(self) -> bool:
        return (
            self.phase in {ConversationPhase.SEARCHING_COURSES, ConversationPhase.COLLECTING_INFO}
            and self.booking_context.service_selection_confirmed is False
        )

    def invalidate_availability(self) -> None:
        """Discard every choice derived from an earlier availability check."""
        if self.pending_action and self.pending_action.tool_name == "createBooking":
            self.pending_action = None
        self.booking_context.therapist_availability_verified = False
        self.offered_slot_time = None
        self.slot_confirmed = False
        self.suggested_slot_times = []
        self.suggested_alternatives = []
        self.suggested_slots = []
        self.last_tool_result = None

    def record_draft_change(self, field: str, value: str | int | None, status: Literal["awaiting_value", "applied", "failed"]) -> None:
        """Keep the most recent request outcome separate from the confirmed draft."""
        self.latest_change_field = field
        self.latest_change_value = value
        self.latest_change_status = status

    def select_shop(self, shop_id: int, shop_name: str) -> None:
        """A branch change invalidates its catalog and all later choices."""
        ctx = self.booking_context
        if ctx.shop_id is not None and ctx.shop_id != shop_id:
            ctx.course_id = ctx.course_name = None
            ctx.course_duration_options = []
            ctx.catalog_courses = []
            ctx.selected_course_options = []
            ctx.addon_ids = []
            ctx.requested_course_query = None
            ctx.primary_price = ctx.duration = None
            ctx.therapist_id = ctx.therapist_preference_type = ctx.therapist_preference_value = None
            self.invalidate_availability()
        ctx.shop_id, ctx.shop_name = shop_id, shop_name
        self.previous_shop_id = shop_id

    def finish_booking(self, booking_code: str, booking_id: int | None = None) -> None:
        """End a confirmed create without discarding the conversation or write result."""
        self.completed_booking = CompletedBooking(
            booking_code=booking_code, booking_id=booking_id,
        )
        self.booking_context = BookingContext()
        self.pending_action = None
        self.previous_shop_id = None
        self.last_tool_result = None
        self.awaiting_draft_change = None
        self.editing_draft = False
        self.latest_change_field = None
        self.latest_change_value = None
        self.latest_change_status = None
        self.offered_slot_time = None
        self.slot_confirmed = False
        self.suggested_slot_times = []
        self.suggested_alternatives = []
        self.suggested_slots = []
        self.phase = ConversationPhase.BOOKING_COMPLETE
        self.error_message = None

    def assert_invariants(self) -> None:
        """Check invariants at saved turn boundaries and in trace evaluations."""
        ctx = self.booking_context
        if ctx.course_id is not None and ctx.shop_id is None:
            raise ValueError("A selected service requires a selected shop")
        if self.slot_confirmed and (not ctx.start_time or not ctx.date or not ctx.duration):
            raise ValueError("A confirmed slot requires date, time and duration")
        if self.suggested_alternatives and (self.phase != ConversationPhase.SEARCHING_SLOTS or self.slot_confirmed):
            raise ValueError("Provisional alternatives require an unconfirmed slot search")
        if self.pending_action and self.pending_action.tool_name == "createBooking":
            if self.awaiting_draft_change is not None:
                raise ValueError("An incomplete draft edit cannot have a pending create")
            if self.phase not in {ConversationPhase.CONFIRMING_ACTION, ConversationPhase.BOOKING_UNCERTAIN}:
                raise ValueError("A create action requires confirmation or reconciliation")
            if self.pending_action.status == "pending" and self.phase != ConversationPhase.CONFIRMING_ACTION:
                raise ValueError("An unconfirmed create action cannot be uncertain")
        if self.phase == ConversationPhase.BOOKING_COMPLETE and not self.completed_booking:
            raise ValueError("A completed booking requires its Flask booking code")
        if self.phase == ConversationPhase.BOOKING_COMPLETE and ctx != BookingContext():
            raise ValueError("A completed booking cannot retain an active draft")

    def booking_progress(self) -> dict[str, Any]:
        """Return the customer-facing progress from the saved draft."""
        if self.phase == ConversationPhase.BOOKING_COMPLETE:
            return {"active": False, "stage": None, "details": {},
                    "missing": [], "requires_confirmation": False}
        if self.pending_action and self.pending_action.tool_name in {"modifyBooking", "cancelBooking"}:
            return {
                "active": True,
                "stage": "confirmation",
                "details": {"booking_code": self.management_booking_code} if self.management_booking_code else {},
                "missing": [],
                "requires_confirmation": self.pending_action.status == "pending",
            }
        if self.management_action == "modify" and self.management_booking_id:
            return {
                "active": True,
                "stage": "time",
                "details": {"booking_code": self.management_booking_code,
                            "date": self.management_proposed_date or self.management_booking_date},
                "missing": [],
                "requires_confirmation": False,
            }
        stages = {
            ConversationPhase.SEARCHING_SHOPS: "shop",
            ConversationPhase.SEARCHING_COURSES: "service",
            ConversationPhase.COLLECTING_INFO: "details",
            ConversationPhase.SEARCHING_SLOTS: "time",
            ConversationPhase.SELECTING_THERAPIST: "therapist",
            ConversationPhase.COLLECTING_PHONE: "contact",
            ConversationPhase.CONFIRMING_ACTION: "confirmation",
            ConversationPhase.BOOKING_UNCERTAIN: "verification",
        }
        stage = (
            "verification"
            if self.awaiting_booking_verification
            else ("service" if self.is_selecting_services() else stages.get(self.phase))
        )
        if stage is None:
            return {"active": False, "stage": None, "details": {},
                    "missing": [], "requires_confirmation": False}
        ctx = self.booking_context
        therapist_label = None
        if ctx.number_of_people == 1:
            if ctx.therapist_preference_type == "no_preference":
                therapist_label = "Any therapist"
            elif ctx.therapist_preference_type == "gender" and ctx.therapist_preference_value in {"Male", "Female"}:
                therapist_label = f"{ctx.therapist_preference_value} therapist"
            elif ctx.therapist_preference_type == "specific":
                try:
                    from chatbot.models import SearchAvailableSlotsResponse
                    slots = SearchAvailableSlotsResponse.model_validate(self.last_tool_result)
                    therapist_label = next((item.name for item in slots.therapists or []
                                            if item.therapistId == ctx.therapist_preference_value), None)
                except (TypeError, ValueError):
                    pass
        fields = {
            "shop": ctx.shop_name,
            "service": ctx.course_name,
            "add_ons": ", ".join(item["courseName"] for item in ctx.selected_course_options
                                    if item.get("courseType") == "addon") or None,
            "date": ctx.date,
            "duration": ctx.duration,
            "people": ctx.number_of_people,
            "time": ctx.start_time if stage in {"therapist", "contact", "confirmation", "complete", "verification"} else None,
            "time_preference": ctx.time_preference,
            "therapist": therapist_label,
            "phone": ctx.phone_number,
            "booking_code": ctx.booking_code,
            "status": "Booked" if stage == "complete" else None,
            "price_per_guest": (
                sum(item["price"] for item in ctx.selected_course_options)
                if ctx.selected_course_options
                and all(isinstance(item.get("price"), int) for item in ctx.selected_course_options)
                else ctx.primary_price
            ),
            "total_price": (
                sum(item["price"] for item in ctx.selected_course_options) * ctx.number_of_people
                if ctx.number_of_people and ctx.selected_course_options
                and all(isinstance(item.get("price"), int) for item in ctx.selected_course_options)
                else ctx.primary_price * ctx.number_of_people
                if ctx.number_of_people and ctx.primary_price is not None else None
            ),
        }
        missing = [
            label for label, value in (
                ("shop", ctx.shop_id), ("service", ctx.course_id),
                ("duration", ctx.duration), ("date", ctx.date),
                ("people", ctx.number_of_people),
                ("time", ctx.start_time if stage in {"therapist", "contact", "confirmation", "complete", "verification"} else None),
                ("phone", ctx.phone_number),
            ) if value is None
        ]
        return {
            "active": stage is not None,
            "stage": stage,
            "details": {key: value for key, value in fields.items() if value is not None},
            "missing": missing,
            "requires_confirmation": (
                self.phase == ConversationPhase.CONFIRMING_ACTION
                and self.pending_action is not None
                and self.pending_action.status == "pending"
            ),
        }



class StateTransition(BaseModel):
    """State transition definition."""
    from_phase: ConversationPhase
    action: str
    to_phase: ConversationPhase
    required_context: list[str] = Field(default_factory=list)


# Deterministic state transitions for read-only flow
STATE_TRANSITIONS: list[StateTransition] = [
    StateTransition(
        from_phase=ConversationPhase.GREETING,
        action="search_shops",
        to_phase=ConversationPhase.SEARCHING_SHOPS,
    ),
    StateTransition(
        from_phase=ConversationPhase.SEARCHING_SHOPS,
        action="select_shop",
        to_phase=ConversationPhase.SEARCHING_COURSES,
        required_context=["shop_id"],
    ),
    StateTransition(
        from_phase=ConversationPhase.SEARCHING_COURSES,
        action="select_course",
        to_phase=ConversationPhase.SEARCHING_SLOTS,
        required_context=["course_id", "date", "duration", "number_of_people"],
    ),
    StateTransition(
        from_phase=ConversationPhase.SEARCHING_COURSES,
        action="choose_course",
        to_phase=ConversationPhase.COLLECTING_INFO,
        required_context=["course_id"],
    ),
    StateTransition(
        from_phase=ConversationPhase.COLLECTING_INFO,
        action="search_slots",
        to_phase=ConversationPhase.SEARCHING_SLOTS,
        required_context=["course_id", "date", "duration", "number_of_people"],
    ),
    StateTransition(
        from_phase=ConversationPhase.SEARCHING_SLOTS,
        action="select_slot",
        to_phase=ConversationPhase.SELECTING_THERAPIST,
        required_context=["start_time"],
    ),
    StateTransition(
        from_phase=ConversationPhase.SEARCHING_SLOTS,
        action="confirm_slot",
        to_phase=ConversationPhase.COLLECTING_PHONE,
        required_context=["start_time"],
    ),
    StateTransition(
        from_phase=ConversationPhase.SEARCHING_SLOTS,
        action="change_booking_date",
        to_phase=ConversationPhase.COLLECTING_INFO,
        required_context=["course_id"],
    ),
    StateTransition(
        from_phase=ConversationPhase.COLLECTING_PHONE,
        action="prepare_booking",
        to_phase=ConversationPhase.CONFIRMING_ACTION,
        required_context=[
            "shop_id", "course_id", "date", "start_time", "duration",
            "number_of_people", "phone_number",
        ],
    ),
    StateTransition(
        from_phase=ConversationPhase.CONFIRMING_ACTION,
        action="booking_created",
        to_phase=ConversationPhase.BOOKING_COMPLETE,
    ),
    StateTransition(
        from_phase=ConversationPhase.SELECTING_THERAPIST,
        action="select_therapist",
        to_phase=ConversationPhase.CHECKING_ELIGIBILITY,
        required_context=["phone_number"],
    ),
    StateTransition(
        from_phase=ConversationPhase.CHECKING_ELIGIBILITY,
        action="confirm_booking",
        to_phase=ConversationPhase.CONFIRMING_ACTION,
        required_context=["therapist_preference_type"],
    ),
    StateTransition(
        from_phase=ConversationPhase.CONFIRMING_ACTION,
        action="execute_write",
        to_phase=ConversationPhase.ACTION_COMPLETE,
    ),
    StateTransition(
        from_phase=ConversationPhase.GREETING,
        action="lookup_booking",
        to_phase=ConversationPhase.LOOKING_UP_BOOKING,
        required_context=["booking_code"],
    ),
    StateTransition(
        from_phase=ConversationPhase.GREETING,
        action="faq_search",
        to_phase=ConversationPhase.FAQ_SEARCH,
    ),
]


class ConversationManager:
    """Manages deterministic conversation flow."""

    def __init__(self) -> None:
        self._transitions = {t.action: t for t in STATE_TRANSITIONS}

    def can_transition(self, current_phase: ConversationPhase, action: str) -> bool:
        """Check if transition is valid."""
        if action not in self._transitions:
            return False
        transition = self._transitions[action]
        return transition.from_phase == current_phase

    def get_next_phase(
        self, current_phase: ConversationPhase, action: str
    ) -> ConversationPhase | None:
        """Get next phase for action."""
        if action not in self._transitions:
            return None
        transition = self._transitions[action]
        if transition.from_phase != current_phase:
            return None
        return transition.to_phase

    def validate_context(self, action: str, context: BookingContext) -> tuple[bool, list[str]]:
        """Validate required context for action."""
        if action not in self._transitions:
            return False, ["Unknown action"]
        transition = self._transitions[action]
        missing = [
            key for key in transition.required_context if getattr(context, key, None) is None
        ]
        return len(missing) == 0, missing

    def transition(self, state: ConversationState, action: str) -> tuple[ConversationState, bool]:
        """Execute a declared transition without changing phase on failure."""
        if not self.can_transition(state.phase, action):
            previous_phase = state.phase
            state.error_message = f"Invalid transition: {action} from {previous_phase}"
            return state, False

        next_phase = self.get_next_phase(state.phase, action)
        if next_phase is None:
            state.error_message = f"Invalid transition: {action} from {state.phase}"
            return state, False

        valid, missing = self.validate_context(action, state.booking_context)
        if not valid:
            state.error_message = f"Missing context for {action}: {missing}"
            return state, False

        state.phase = next_phase
        state.step_count += 1
        state.error_message = None
        return state, True

    def recover_error_state(self, state: ConversationState) -> ConversationState:
        """Recheck catalog and availability after an invalid saved phase.

        Explicit customer details survive. Catalog IDs and provisional choices
        must be fetched from Flask again. An in-progress write keeps its exact
        pending request so the existing reconciliation path can replay its key.
        """
        pending = state.pending_action
        if pending and pending.status == "in_progress":
            state.phase = ConversationPhase.BOOKING_UNCERTAIN
            state.error_message = None
            return state

        ctx = state.booking_context
        if ctx.booking_code and (state.last_write_status == "committed"
                                 or state.phase == ConversationPhase.BOOKING_COMPLETE):
            state.finish_booking(ctx.booking_code)
            state.error_message = None
            return state
        if state.completed_booking and state.last_write_status == "committed":
            state.phase = ConversationPhase.BOOKING_COMPLETE
            state.error_message = None
            return state
        if ctx.booking_code:
            state.pending_action = None
            state.phase = ConversationPhase.BOOKING_UNCERTAIN
            state.error_message = None
            return state

        state.pending_action = None
        state.invalidate_availability()
        ctx.shop_id = None
        ctx.course_id = None
        ctx.course_duration_options = []
        ctx.addon_ids = []
        ctx.catalog_courses = []
        ctx.selected_course_options = []
        ctx.primary_price = None
        ctx.therapist_id = None
        ctx.therapist_preference_type = None
        ctx.therapist_preference_value = None
        ctx.booking_code = None
        state.previous_shop_id = None
        state.phase = (ConversationPhase.SEARCHING_SHOPS if any((
            ctx.shop_name, ctx.course_name, ctx.date, ctx.start_time,
            ctx.duration, ctx.number_of_people, ctx.phone_number,
        )) else ConversationPhase.GREETING)
        state.error_message = None
        return state

    def reset(self, state: ConversationState) -> ConversationState:
        """Reset conversation to greeting."""
        state.phase = ConversationPhase.GREETING
        state.booking_context = BookingContext()
        state.completed_booking = None
        state.information_context = InformationContext()
        state.pending_action = None
        state.last_create_idempotency_key = None
        state.last_write_operation_id = None
        state.last_write_status = None
        state.lookup_code = None
        state.lookup_phone = None
        state.lookup_date_filter = None
        state.lookup_date_query = None
        state.lookup_awaiting_phone = False
        state.lookup_pending_phone = None
        state.lookup_access_phone = None
        state.lookup_access_token = None
        state.lookup_access_verified_at = None
        state.awaiting_booking_verification = False
        state.management_action = None
        state.management_booking_id = None
        state.management_booking_code = None
        state.management_booking_date = None
        state.management_booking_start_time = None
        state.management_proposed_date = None
        state.management_suggested_slot_times = []
        state.management_bookings = []
        state.self_service_action = None
        state.self_service_phone = None
        state.self_service_invoice_ref = None
        state.package_purchase_draft = {}
        state.package_pause_draft = {}
        state.last_tool_result = None
        state.previous_shop_id = None
        state.awaiting_draft_change = None
        state.editing_draft = False
        state.latest_change_field = None
        state.latest_change_value = None
        state.latest_change_status = None
        state.offered_slot_time = None
        state.slot_confirmed = False
        state.suggested_slot_times = []
        state.suggested_slots = []
        state.suggested_alternatives = []
        state.error_message = None
        state.step_count = 0
        return state

    def clear_pending_action(self, state: ConversationState) -> None:
        """Clear pending action."""
        state.pending_action = None

