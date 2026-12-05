"""Labeled Phase 2 traces through the saved chat state."""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from chatbot.app.chat_endpoint import ChatRequest, _course_selection, _shop_selection
from chatbot.conversation.booking_details import local_today
from chatbot.conversation.state import ConversationPhase, ConversationState, PendingAction
from chatbot.gateway.errors import GatewayTimeoutError, ValidationError
from chatbot.models import CancelBookingRequest, CancelBookingResponse, CreateBookingResponse
from chatbot.session.store import SessionData
from chatbot.tests.test_customer_experience import setup_journey
from chatbot.tests.test_shop_selection_flow import COURSES, SHOPS


async def send(endpoint, text):
    response = await endpoint.process_message(ChatRequest(message=text, session_id="s1"))
    if response.booking_progress and response.booking_progress["stage"] == "service" and any(
        choice.type == "service_confirmation" for choice in response.choices
    ):
        response = await endpoint.process_message(ChatRequest(
            choice={"type": "service_confirmation"}, session_id="s1"))
    session = await endpoint._session_store.get_session("s1")
    if session is not None:
        state = ConversationState.model_validate(session.conversation_state)
        if state.awaiting_booking_verification:
            return await endpoint.process_message(ChatRequest(message="123456", session_id="s1"))
    return response


def saved(sessions):
    state = ConversationState(**sessions["s1"].conversation_state)
    state.assert_invariants()
    return state


def test_conflicting_name_and_ordinal_requires_clarification():
    assert _shop_selection("the first shop at Shibuya Store", SHOPS) == (None, "ambiguous")
    assert _course_selection("the first service: Dry Head Spa", COURSES) == (None, "ambiguous")


def test_unaccented_catalog_names_resolve_only_to_flask_options():
    shop = SHOPS[0].model_copy(update={"shopName": "Chi nhánh Quận Một"})
    course = COURSES[0].model_copy(update={"courseName": "Massage thư giãn"})
    assert _shop_selection("chi nhanh quan mot", [shop])[0] == shop
    assert _course_selection("massage thu gian", [course])[0] == course


@pytest.mark.asyncio
async def test_full_draft_from_reordered_multi_entity_turn():
    endpoint, sessions, slots, create = setup_journey([("17:00", 2)])
    day = (local_today() + timedelta(days=2)).isoformat()
    response = await send(endpoint, f"For 2 people, 15 min Full Body Massage at Shinjuku Store on {day} at 5pm, phone 0901234567. Book it.")
    ctx = saved(sessions).booking_context
    assert (ctx.shop_id, ctx.course_id, ctx.date, ctx.start_time, ctx.duration,
            ctx.number_of_people, ctx.phone_number) == (1, 1, day, "17:00", 15, 2, "0901234567")
    assert response.phase == ConversationPhase.SEARCHING_SLOTS
    assert slots.execute.await_count == 1
    create.execute.assert_not_awaited()
    assert (await send(endpoint, "yes")).phase == ConversationPhase.CONFIRMING_ACTION
    assert (await send(endpoint, "yes")).phase == ConversationPhase.BOOKING_COMPLETE
    request = create.execute.await_args.args[0]
    assert request.shopId == 1
    assert request.duration == 15
    assert request.numberOfPeople == 2
    assert {item.courseId for item in request.services} == {1}


@pytest.mark.asyncio
async def test_ordinal_reference_uses_displayed_order_and_keeps_other_details():
    endpoint, sessions, _, _ = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage tomorrow at 5pm for 2 people 15 min")
    response = await send(endpoint, "the first one")
    assert response.phase == ConversationPhase.SEARCHING_COURSES
    ctx = saved(sessions).booking_context
    assert ctx.shop_id == 1
    assert ctx.date == (local_today() + timedelta(days=1)).isoformat()
    assert ctx.start_time == "17:00"
    assert ctx.duration == 15


@pytest.mark.asyncio
async def test_same_branch_uses_saved_choice_after_relisting():
    endpoint, sessions, _, _ = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage tomorrow at 5pm for 2 people 15 min")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    assert saved(sessions).booking_context.shop_id == 1
    assert (await send(endpoint, "show shops")).phase == ConversationPhase.SEARCHING_SHOPS
    assert saved(sessions).booking_context.shop_id is None
    assert saved(sessions).previous_shop_id == 1
    assert (await send(endpoint, "same branch")).phase == ConversationPhase.SEARCHING_COURSES
    assert saved(sessions).booking_context.shop_id == 1


@pytest.mark.asyncio
async def test_ambiguous_reference_and_two_times_do_not_overwrite_draft():
    endpoint, sessions, _, _ = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage tomorrow at 5pm for 2 people 15 min")
    ambiguous = await send(endpoint, "that one")
    assert "more than one shop" in ambiguous.message.lower()
    assert saved(sessions).booking_context.shop_id is None
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    before = saved(sessions).booking_context.start_time
    ambiguous_time = await send(endpoint, "Maybe 4pm or 5pm")
    assert "more than one time" in ambiguous_time.message.lower()
    assert saved(sessions).booking_context.start_time == before


@pytest.mark.asyncio
async def test_faq_interruption_then_date_correction_invalidates_slot_offer():
    endpoint, sessions, slots, create = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage tomorrow at 5pm for 2 people 15 min")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    before = saved(sessions)
    assert before.offered_slot_time == "17:00"
    await send(endpoint, "What is the cancellation policy?")
    assert saved(sessions).offered_slot_time == "17:00"
    changed = await send(endpoint, "Change it to 2030-01-03 at 5pm")
    ctx = saved(sessions).booking_context
    assert ctx.date == "2030-01-03"
    assert ctx.start_time == "17:00"
    assert changed.phase == ConversationPhase.SEARCHING_SLOTS
    assert slots.execute.await_count == 2
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_checkpoint_cannot_start_flask_write():
    endpoint, sessions, _, create = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage tomorrow at 5pm for 2 people 15 min")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    store = endpoint._session_store
    original_save = store.save_session.side_effect

    async def fail_checkpoint(session):
        if session.context.get("write_in_progress"):
            raise OSError("Redis unavailable")
        await original_save(session)

    store.save_session.side_effect = fail_checkpoint
    result = await send(endpoint, "yes")
    assert result.error == "WRITE_NOT_STARTED"
    create.execute.assert_not_awaited()
    assert saved(sessions).pending_action.status == "pending"


@pytest.mark.asyncio
async def test_result_save_failure_reconciles_from_prewrite_checkpoint():
    endpoint, sessions, _, create = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage tomorrow at 5pm for 2 people 15 min")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    operation_id = saved(sessions).pending_action.arguments['idempotencyKey']
    store = endpoint._session_store
    original_save = store.save_session.side_effect
    committed = False
    failed_once = False

    async def flask_commit(request):
        nonlocal committed
        committed = True
        return CreateBookingResponse(success=True, bookingId=91, bookingCode="BK202611230001", status="Booked")

    async def lose_result_save(session):
        nonlocal failed_once
        if committed and not failed_once:
            failed_once = True
            raise OSError("Redis unavailable after Flask commit")
        await original_save(session)

    create.execute = AsyncMock(side_effect=flask_commit)
    endpoint._tool_registry.get.side_effect = (
        lambda original: lambda name: create if name == "createBooking" else original(name)
    )(endpoint._tool_registry.get.side_effect)
    store.save_session.side_effect = lose_result_save
    uncertain = await send(endpoint, "yes")
    assert uncertain.error == "WRITE_RECONCILIATION_REQUIRED"
    assert uncertain.booking_progress["stage"] == "verification"
    assert saved(sessions).pending_action.status == "in_progress"
    resolved = await send(endpoint, "check result")
    assert resolved.phase == ConversationPhase.BOOKING_COMPLETE
    assert saved(sessions).last_write_status == "committed"
    assert create.execute.await_count == 2
    assert all(str(call.args[0].idempotencyKey) == operation_id for call in create.execute.await_args_list)


@pytest.mark.asyncio
async def test_cancel_timeout_replays_same_key_without_a_second_operation():
    endpoint, sessions, _, _ = setup_journey([])
    key = "a3ab6f39-51de-4bd2-ab3e-0d2c5ac5f780"
    state = ConversationState(
        phase=ConversationPhase.CONFIRMING_ACTION,
        management_action="cancel", management_booking_id=91,
        management_booking_code="BK202611230001", lookup_access_token="verified-token",
        pending_action=PendingAction(tool_name="cancelBooking", arguments={
            "bookingId": 91, "accessToken": "verified-token", "idempotencyKey": key,
        }),
    )
    sessions["s1"] = SessionData(session_id="s1", conversation_state=state.model_dump())
    cancel = MagicMock()
    cancel.RequestModel = CancelBookingRequest
    cancel.execute = AsyncMock(side_effect=[
        GatewayTimeoutError(), CancelBookingResponse(success=True, bookingId=91, status="Cancelled"),
    ])
    original_get = endpoint._tool_registry.get.side_effect
    endpoint._tool_registry.get.side_effect = lambda name: cancel if name == "cancelBooking" else original_get(name)
    uncertain = await send(endpoint, "yes")
    assert uncertain.phase == ConversationPhase.BOOKING_UNCERTAIN
    assert saved(sessions).last_write_status == "in_progress"
    resolved = await send(endpoint, "check result")
    assert resolved.phase == ConversationPhase.ACTION_COMPLETE
    assert saved(sessions).last_write_status == "committed"
    assert cancel.execute.await_count == 2
    assert all(str(call.args[0].idempotencyKey) == key for call in cancel.execute.await_args_list)


@pytest.mark.asyncio
async def test_rejection_and_restart_keep_state_consistent():
    endpoint, sessions, _, create = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage tomorrow at 5pm for 2 people 15 min")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    rejected = await send(endpoint, "no")
    assert rejected.phase == ConversationPhase.SEARCHING_SLOTS
    assert saved(sessions).offered_slot_time is None
    await send(endpoint, "5pm")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    key = saved(sessions).pending_action.arguments['idempotencyKey']
    create.execute.side_effect = GatewayTimeoutError()
    assert (await send(endpoint, "yes")).phase == ConversationPhase.BOOKING_UNCERTAIN
    restored, _, _, replay = setup_journey([("17:00", 2)])
    restored._session_store = endpoint._session_store
    finished = await send(restored, "check result")
    assert finished.phase == ConversationPhase.BOOKING_COMPLETE
    assert str(replay.execute.await_args.args[0].idempotencyKey) == key
    saved(sessions).assert_invariants()


@pytest.mark.asyncio
async def test_expired_management_token_can_be_reverified_before_replay():
    endpoint, sessions, _, _ = setup_journey([])
    key = "a3ab6f39-51de-4bd2-ab3e-0d2c5ac5f780"
    state = ConversationState(
        phase=ConversationPhase.BOOKING_UNCERTAIN,
        management_action="cancel", management_booking_id=91,
        lookup_phone="0901234567",
        pending_action=PendingAction(tool_name="cancelBooking", status="in_progress", arguments={
            "bookingId": 91, "accessToken": None, "idempotencyKey": key,
        }),
    )
    state.set_write_status("in_progress")
    sessions["s1"] = SessionData(session_id="s1", conversation_state=state.model_dump())
    cancel = MagicMock()
    cancel.RequestModel = CancelBookingRequest
    cancel.execute = AsyncMock(return_value=CancelBookingResponse(
        success=True, bookingId=91, status="Cancelled",
    ))
    original_get = endpoint._tool_registry.get.side_effect
    endpoint._tool_registry.get.side_effect = lambda name: cancel if name == "cancelBooking" else original_get(name)
    challenge = await send(endpoint, "check result")
    assert "six-digit code" in challenge.message
    cancel.execute.assert_not_awaited()
    finished = await send(endpoint, "123456")
    assert finished.phase == ConversationPhase.ACTION_COMPLETE
    assert cancel.execute.await_args.args[0].accessToken == "verified-token"
    assert str(cancel.execute.await_args.args[0].idempotencyKey) == key


@pytest.mark.asyncio
async def test_flask_rejection_is_recorded_and_never_replayed():
    endpoint, sessions, _, create = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage tomorrow at 5pm for 2 people 15 min")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    assert saved(sessions).last_write_status == "not_started"
    create.execute.side_effect = ValidationError("phone invalid")
    rejected = await send(endpoint, "yes")
    assert rejected.phase == ConversationPhase.COLLECTING_PHONE
    assert saved(sessions).last_write_status == "rejected"
    assert saved(sessions).pending_action is None
    await send(endpoint, "yes")
    create.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_expired_confirmation_rechecks_before_create():
    endpoint, sessions, slots, create = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage tomorrow at 5pm for 2 people 15 min")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    state = saved(sessions)
    old_key = state.pending_action.arguments["idempotencyKey"]
    state.pending_action.timestamp = datetime.now() - timedelta(minutes=6)
    sessions["s1"].conversation_state = state.model_dump()
    expired = await send(endpoint, "yes")
    assert expired.phase == ConversationPhase.CONFIRMING_ACTION
    assert saved(sessions).pending_action.arguments["idempotencyKey"] != old_key
    assert slots.execute.await_count >= 2
    create.execute.assert_not_awaited()
