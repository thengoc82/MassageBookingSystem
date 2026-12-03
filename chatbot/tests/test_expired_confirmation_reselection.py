"""An expired create confirmation retains the draft and rechecks Flask slots."""

from datetime import datetime, timedelta

import pytest

from chatbot.app.chat_endpoint import ChatRequest
from chatbot.conversation.state import ConversationPhase
from chatbot.models import SearchAvailableSlotsResponse
from chatbot.tests.test_customer_experience import setup_journey, saved, send


async def ready(endpoint, *, start="17:00"):
    await send(endpoint, f"Book a massage for 2 people tomorrow at {start} for 15m")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    return await send(endpoint, "0901234567")


def expire(sessions):
    state = saved(sessions)
    old_key = state.pending_action.arguments["idempotencyKey"]
    state.pending_action.timestamp = datetime.now() - timedelta(minutes=6)
    sessions["s1"].conversation_state = state.model_dump()
    return old_key


@pytest.mark.asyncio
async def test_expired_confirmation_rechecks_valid_draft_and_requires_fresh_yes():
    endpoint, sessions, slots, create = setup_journey([("17:00", 2)])
    assert (await ready(endpoint)).phase == ConversationPhase.CONFIRMING_ACTION
    old_key = expire(sessions)
    refreshed = await send(endpoint, "vâng")
    state = saved(sessions)
    assert refreshed.phase == ConversationPhase.CONFIRMING_ACTION
    assert "17:00" in refreshed.message
    assert "đã hết hạn" in refreshed.message
    assert "Please confirm" not in refreshed.message
    assert state.booking_context.shop_id == 1
    assert state.booking_context.course_id == 1
    assert state.booking_context.phone_number == "0901234567"
    assert state.pending_action.arguments["idempotencyKey"] != old_key
    assert state.pending_action.timestamp > datetime.now() - timedelta(minutes=1)
    assert slots.execute.await_count >= 2
    create.execute.assert_not_awaited()
    new_key = state.pending_action.arguments["idempotencyKey"]
    booked = await send(endpoint, "vâng")
    assert booked.phase == ConversationPhase.BOOKING_COMPLETE
    assert create.execute.await_count == 1
    assert str(create.execute.await_args.args[0].idempotencyKey) == new_key


@pytest.mark.asyncio
async def test_declining_expired_confirmation_keeps_draft_without_renewing():
    endpoint, sessions, slots, create = setup_journey([("17:00", 2)])
    await ready(endpoint)
    previous_checks = slots.execute.await_count
    expire(sessions)

    declined = await send(endpoint, "no")

    assert declined.phase == ConversationPhase.SEARCHING_SLOTS
    assert declined.booking_progress["missing"] == ["time"]
    assert saved(sessions).booking_context.phone_number == "0901234567"
    assert saved(sessions).pending_action is None
    assert slots.execute.await_count == previous_checks
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_expired_unavailable_slot_preserves_details_and_requires_selection():
    endpoint, sessions, slots, create = setup_journey([("16:00", 2)])
    endpoint._rate_limiter.check = lambda _session_id: None
    await ready(endpoint, start="16:00")
    expire(sessions)
    slots.execute.return_value = SearchAvailableSlotsResponse(
        success=True, message="Success",
        data=[{"startTime": value, "endTime": "18:00", "availableCapacity": 2}
              for value in ("17:00", "17:15", "17:30")],
    )
    sessions["s1"].context["locale"] = "vi"
    expired = await send(endpoint, "vâng")
    state = saved(sessions)
    assert expired.phase == ConversationPhase.SEARCHING_SLOTS
    assert "17:00" in expired.message
    assert "Please" not in expired.message and "expired" not in expired.message
    assert state.pending_action is None
    assert not state.slot_confirmed
    assert state.booking_context.shop_id == 1
    assert state.booking_context.course_id == 1
    assert state.booking_context.duration == 15
    assert state.booking_context.number_of_people == 2
    assert state.booking_context.phone_number == "0901234567"
    assert expired.booking_progress["stage"] == "time"
    assert "time" in expired.booking_progress["missing"]
    assert not expired.booking_progress["requires_confirmation"]
    assert expired.booking_progress["details"]["service"] == "Full Body Massage"
    assert expired.booking_progress["details"]["date"] == state.booking_context.date
    assert expired.booking_progress["details"]["duration"] == 15
    assert expired.booking_progress["details"]["people"] == 2
    assert expired.booking_progress["details"]["phone"] == "0901234567"
    assert "time" not in expired.booking_progress["details"]
    assert {choice.startTime.strftime("%H:%M") for choice in expired.choices if choice.type == "time"} == {"17:00", "17:15", "17:30"}
    create.execute.assert_not_awaited()

    unavailable = await send(endpoint, "12pm")
    assert unavailable.phase == ConversationPhase.SEARCHING_SLOTS
    assert "17:00" in unavailable.message
    assert saved(sessions).offered_slot_time is None
    assert saved(sessions).booking_context.start_time == "12:00"
    assert unavailable.booking_progress["missing"] == ["time"]
    selected = await send(endpoint, "17:15")
    assert selected.phase == ConversationPhase.SEARCHING_SLOTS
    assert saved(sessions).offered_slot_time == "17:15"
    assert saved(sessions).pending_action is None
    summary = await send(endpoint, "vâng")
    assert summary.phase == ConversationPhase.CONFIRMING_ACTION
    assert summary.booking_progress["details"]["time"] == "17:15"
    assert summary.booking_progress["requires_confirmation"]
    assert "Please confirm" not in summary.message
    create.execute.assert_not_awaited()
    booked = await send(endpoint, "vâng")
    assert booked.phase == ConversationPhase.BOOKING_COMPLETE
    assert create.execute.await_count == 1
    assert create.execute.await_args.args[0].startTime.strftime("%H:%M") == "17:15"


@pytest.mark.asyncio
async def test_ui_time_choice_from_suggestions_rechecks_and_updates_shared_draft():
    endpoint, sessions, slots, create = setup_journey([("16:00", 2)])
    await ready(endpoint, start="16:00")
    expire(sessions)
    slots.execute.return_value = SearchAvailableSlotsResponse(
        success=True, message="Success",
        data=[{"startTime": "17:00", "endTime": "18:00", "availableCapacity": 2}],
    )
    offered = await send(endpoint, "yes")
    assert offered.phase == ConversationPhase.SEARCHING_SLOTS
    assert saved(sessions).booking_context.start_time == "16:00"
    choice = next(item for item in offered.choices if item.type == "time")
    selected = await endpoint.process_message(ChatRequest(
        session_id="s1", choice={"type": "time", "date": choice.date,
                                 "startTime": choice.startTime},
    ))
    assert selected.phase == ConversationPhase.CONFIRMING_ACTION
    assert saved(sessions).booking_context.start_time == "17:00"
    assert selected.booking_progress["details"]["time"] == "17:00"
    assert slots.execute.await_count >= 3
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_yes_does_not_choose_the_only_suggested_time():
    endpoint, sessions, slots, create = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage for 2 people tomorrow at 12pm for 15m")
    await send(endpoint, "Shinjuku Store")
    unavailable = await send(endpoint, "Full Body Massage")
    assert unavailable.phase == ConversationPhase.SEARCHING_SLOTS
    assert saved(sessions).booking_context.start_time == "12:00"
    assert saved(sessions).suggested_slot_times == ["17:00"]
    again = await send(endpoint, "yes")
    assert again.phase == ConversationPhase.SEARCHING_SLOTS
    assert saved(sessions).booking_context.start_time == "12:00"
    assert saved(sessions).offered_slot_time is None
    assert saved(sessions).pending_action is None
    create.execute.assert_not_awaited()
