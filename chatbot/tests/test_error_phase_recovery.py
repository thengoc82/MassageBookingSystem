"""Regression tests for a persisted ERROR phase blocking later booking turns."""

import pytest
from unittest.mock import AsyncMock

from chatbot.app.chat_endpoint import ChatRequest
from chatbot.conversation.state import (
    BookingContext, ConversationManager, ConversationPhase, ConversationState,
)
from chatbot.gateway.errors import GatewayConnectionError, GatewayTimeoutError
from chatbot.models import CourseInfo
from chatbot.session.store import SessionData
from chatbot.tests.test_shop_selection_flow import make_endpoint
from chatbot.tests.test_customer_experience import setup_journey, send, saved


EXACT_REQUEST = (
    "Book Full Body Massage at Shinjuku Store on 2026-12-09 "
    "at 17:00 for 1 person, 60 minutes."
)


def endpoint_with_course(sessions):
    return make_endpoint(sessions, courses=[CourseInfo(
        courseId=1, courseName="Full Body Massage", courseType="main",
        durations=[{"duration": 60, "price": 6000}],
    )])


@pytest.mark.asyncio
@pytest.mark.parametrize("saved_shop", [False, True])
async def test_exact_booking_request_recovers_from_persisted_error(saved_shop) -> None:
    sessions = {}
    endpoint, _ = endpoint_with_course(sessions)
    sessions["s1"] = SessionData(
        session_id="s1",
        conversation_state=ConversationState(
            phase=ConversationPhase.ERROR,
            booking_context=(BookingContext(shop_id=1, shop_name="Shinjuku Store")
                             if saved_shop else BookingContext()),
            error_message="Missing context for select_course: ['duration']",
        ).model_dump(),
    )

    response = await endpoint.process_message(ChatRequest(
        message=EXACT_REQUEST, session_id="s1",
    ))

    assert response.phase != ConversationPhase.ERROR, response.message
    assert "Invalid transition" not in response.message
    assert ConversationState(**sessions["s1"].conversation_state).booking_context.shop_id == 1


def test_invalid_transition_keeps_original_phase_and_context() -> None:
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
                              booking_context=BookingContext(shop_id=1))
    changed, ok = ConversationManager().transition(state, "search_shops")
    assert not ok
    assert changed.phase == ConversationPhase.SEARCHING_COURSES
    assert changed.booking_context.shop_id == 1
    assert changed.error_message == "Invalid transition: search_shops from ConversationPhase.SEARCHING_COURSES"


def test_error_with_unverified_booking_code_requires_lookup() -> None:
    state = ConversationState(
        phase=ConversationPhase.ERROR,
        booking_context=BookingContext(booking_code="BK202612020001"),
    )
    recovered = ConversationManager().recover_error_state(state)
    assert recovered.phase == ConversationPhase.BOOKING_UNCERTAIN
    assert recovered.booking_context.booking_code == "BK202612020001"


@pytest.mark.asyncio
async def test_invalid_transition_does_not_poison_next_booking() -> None:
    sessions = {}
    endpoint, _ = endpoint_with_course(sessions)
    sessions["s1"] = SessionData(session_id="s1", conversation_state=ConversationState(
        phase=ConversationPhase.BOOKING_COMPLETE,
        booking_context=BookingContext(booking_code="BK202612020001"),
    ).model_dump())
    invalid = await endpoint.process_message(ChatRequest(message="show shops", session_id="s1"))
    assert "Invalid transition" not in invalid.message
    assert invalid.phase != ConversationPhase.ERROR
    fresh = await endpoint.process_message(ChatRequest(message=EXACT_REQUEST, session_id="s1"))
    assert fresh.phase != ConversationPhase.ERROR


@pytest.mark.asyncio
async def test_legacy_completed_session_moves_confirmed_code_out_of_active_draft() -> None:
    sessions = {}
    endpoint, _ = endpoint_with_course(sessions)
    sessions["s1"] = SessionData(session_id="s1", conversation_state=ConversationState(
        phase=ConversationPhase.BOOKING_COMPLETE,
        booking_context=BookingContext(
            booking_code="BK202612020001", shop_id=1, shop_name="Shinjuku Store",
            phone_number="0901234567",
        ),
        last_write_status="committed",
    ).model_dump())
    answer = await endpoint.process_message(ChatRequest(message="hello", session_id="s1"))
    assert answer.booking_progress["active"] is False
    assert saved(sessions).completed_booking.booking_code == "BK202612020001"
    assert saved(sessions).booking_context == BookingContext()


@pytest.mark.asyncio
async def test_new_booking_after_failed_booking_revalidates_explicit_shop() -> None:
    sessions = {}
    endpoint, _ = endpoint_with_course(sessions)
    sessions["s1"] = SessionData(session_id="s1", conversation_state=ConversationState(
        phase=ConversationPhase.ERROR,
        booking_context=BookingContext(shop_id=1, shop_name="Shinjuku Store",
                                       date="2026-12-09", duration=60),
        error_message="Invalid transition: select_course from ConversationPhase.COLLECTING_INFO",
    ).model_dump())
    response = await endpoint.process_message(ChatRequest(
        message=EXACT_REQUEST.replace("Shinjuku", "Shibuya"), session_id="s1"))
    assert response.phase != ConversationPhase.ERROR
    assert ConversationState(**sessions["s1"].conversation_state).booking_context.shop_id == 2


@pytest.mark.asyncio
async def test_repeated_request_after_error_remains_usable() -> None:
    sessions = {"s1": SessionData(session_id="s1", conversation_state={
        "phase": "error", "error_message": "Invalid transition: search_shops from ConversationPhase.ERROR",
    })}
    endpoint, _ = endpoint_with_course(sessions)
    first = await endpoint.process_message(ChatRequest(message=EXACT_REQUEST, session_id="s1"))
    second = await endpoint.process_message(ChatRequest(message=EXACT_REQUEST, session_id="s1"))
    assert first.phase != ConversationPhase.ERROR
    assert second.phase != ConversationPhase.ERROR
    assert "Invalid transition" not in second.message


@pytest.mark.asyncio
async def test_start_over_after_error_clears_draft_then_allows_new_booking() -> None:
    sessions = {"s1": SessionData(session_id="s1", conversation_state=ConversationState(
        phase=ConversationPhase.ERROR,
        booking_context=BookingContext(shop_name="Shinjuku Store", date="2026-12-09"),
        error_message="Invalid transition: select_shop from ConversationPhase.ERROR",
    ).model_dump())}
    endpoint, _ = endpoint_with_course(sessions)
    restarted = await endpoint.process_message(ChatRequest(message="start over", session_id="s1"))
    assert restarted.phase == ConversationPhase.GREETING
    assert saved(sessions).booking_context.date is None
    booked = await endpoint.process_message(ChatRequest(message=EXACT_REQUEST, session_id="s1"))
    assert booked.booking_progress["stage"] == "service"
    confirmed = await endpoint.process_message(ChatRequest(
        choice={"type": "service_confirmation"}, session_id="s1"))
    assert confirmed.phase == ConversationPhase.SEARCHING_SLOTS


@pytest.mark.asyncio
async def test_inconsistent_write_checkpoint_blocks_new_create() -> None:
    sessions = {"s1": SessionData(session_id="s1", conversation_state={
        "phase": "error", "last_write_status": "in_progress",
        "booking_context": {"shop_name": "Shinjuku Store"},
    })}
    endpoint, _ = endpoint_with_course(sessions)
    blocked = await endpoint.process_message(ChatRequest(message=EXACT_REQUEST, session_id="s1"))
    assert blocked.error == "SESSION_RECOVERY_REQUIRED"
    assert blocked.phase == ConversationPhase.BOOKING_UNCERTAIN
    assert sessions["s1"].conversation_state["last_write_status"] == "in_progress"


@pytest.mark.asyncio
@pytest.mark.parametrize("state_data", [
    {"phase": "removed_phase", "booking_context": {"date": "2026-12-09", "number_of_people": 1}},
    {"phase": "searching_courses", "booking_context": {"date": "2026-12-09", "number_of_people": 1}},
    {"phase": "error", "booking_context": {"date": "2026-12-09", "number_of_people": 1,
                                            "duration": "invalid"}},
])
async def test_stale_redis_state_preserves_safe_details(state_data) -> None:
    sessions = {"s1": SessionData(session_id="s1", conversation_state=state_data)}
    endpoint, _ = endpoint_with_course(sessions)
    response = await endpoint.process_message(ChatRequest(message=EXACT_REQUEST, session_id="s1"))
    assert response.phase != ConversationPhase.ERROR
    state = ConversationState(**sessions["s1"].conversation_state)
    assert state.booking_context.date == "2026-12-09"
    assert state.booking_context.shop_id == 1


@pytest.mark.asyncio
async def test_read_api_failure_can_retry_without_losing_draft() -> None:
    sessions = {}
    endpoint, registry = endpoint_with_course(sessions)
    shops = registry.get("searchShops")
    shops.execute.side_effect = [GatewayConnectionError(), shops.execute.return_value]
    failed = await endpoint.process_message(ChatRequest(message=EXACT_REQUEST, session_id="s1"))
    assert failed.phase == ConversationPhase.SEARCHING_SHOPS
    assert "try again" in failed.message.lower()
    retried = await endpoint.process_message(ChatRequest(message=EXACT_REQUEST, session_id="s1"))
    assert retried.phase != ConversationPhase.ERROR
    assert ConversationState(**sessions["s1"].conversation_state).booking_context.date == "2026-12-09"


@pytest.mark.asyncio
async def test_error_with_in_progress_write_replays_same_key_once() -> None:
    endpoint, sessions, _, create = setup_journey([("17:00", 2)])
    for message in (
        "Book a massage for 1 person tomorrow at 5pm for 15m", "Shinjuku Store",
        "Full Body Massage", "yes", "0901234567",
    ):
        await send(endpoint, message)
    state = saved(sessions)
    key = state.pending_action.arguments["idempotencyKey"]
    state.pending_action.status = "in_progress"
    state.phase = ConversationPhase.ERROR
    state.error_message = "Invalid transition: booking_created from ConversationPhase.ERROR"
    sessions["s1"].conversation_state = state.model_dump()
    recovered = await send(endpoint, "check result")
    assert recovered.phase == ConversationPhase.BOOKING_COMPLETE
    assert create.execute.await_count == 1
    assert str(create.execute.await_args.args[0].idempotencyKey) == key
    assert saved(sessions).pending_action is None


@pytest.mark.asyncio
async def test_write_timeout_recovery_does_not_start_new_operation() -> None:
    endpoint, sessions, _, create = setup_journey([("17:00", 2)])
    for message in (
        "Book a massage for 1 person tomorrow at 5pm for 15m", "Shinjuku Store",
        "Full Body Massage", "yes", "0901234567",
    ):
        await send(endpoint, message)
    original_key = saved(sessions).pending_action.arguments["idempotencyKey"]
    response = create.execute.return_value
    create.execute = AsyncMock(side_effect=[GatewayTimeoutError(), response])
    uncertain = await send(endpoint, "yes")
    assert uncertain.phase == ConversationPhase.BOOKING_UNCERTAIN
    resolved = await send(endpoint, "check result")
    assert resolved.phase == ConversationPhase.BOOKING_COMPLETE
    keys = [str(call.args[0].idempotencyKey) for call in create.execute.await_args_list]
    assert keys == [original_key, original_key]


@pytest.mark.asyncio
async def test_transition_failure_after_confirmed_create_keeps_booking_complete(monkeypatch) -> None:
    endpoint, sessions, _, create = setup_journey([("17:00", 2)])
    for message in (
        "Book a massage for 1 person tomorrow at 5pm for 15m", "Shinjuku Store",
        "Full Body Massage", "yes", "0901234567",
    ):
        await send(endpoint, message)
    transition = endpoint._conversation_manager.transition

    def reject_completion(state, action):
        if action == "booking_created":
            state.error_message = "Invalid transition: booking_created from ConversationPhase.ERROR"
            return state, False
        return transition(state, action)

    monkeypatch.setattr(endpoint._conversation_manager, "transition", reject_completion)
    booked = await send(endpoint, "yes")
    assert booked.phase == ConversationPhase.BOOKING_COMPLETE
    assert saved(sessions).last_write_status == "committed"
    assert saved(sessions).completed_booking.booking_code
    await send(endpoint, "yes")
    assert create.execute.await_count == 1
