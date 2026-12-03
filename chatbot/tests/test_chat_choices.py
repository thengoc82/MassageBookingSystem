"""Structured replies share the saved conversation and Flask catalog checks."""

from datetime import date, time, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.app.chat_choices import (
    BranchChoice, ConfirmationChoice, DateChoice, GuestsChoice, ServiceChoice, TimeChoice,
    choices_for_state,
)
from chatbot.conversation.state import ConversationPhase, ConversationState, PendingAction
from chatbot.models import (
    CourseInfo, SearchAvailableSlotsResponse, SearchCoursesResponse,
    SearchShopsResponse, ShopInfo, SlotInfo,
)
from chatbot.session.store import SessionData


def shop() -> ShopInfo:
    return ShopInfo(shopId=12, shopName="Quận 1 Spa", address="12 Lê Lợi",
                    phoneNumber="0901234567", status="Open", openTime=time(9), closeTime=time(21))


def course() -> CourseInfo:
    return CourseInfo(courseId=7, courseName="Massage toàn thân", description="Relaxing massage",
                      courseType="main", status="Active", durations=[{"duration": 30, "price": 300000},
                                                                         {"duration": 60, "price": 500000}])


def endpoint_with_state(state: ConversationState, shops=None, courses=None, slots=None):
    endpoint = ChatEndpoint()
    session = SessionData(session_id="choice-test", conversation_state=state.model_dump())
    store = MagicMock()
    store.get_session = AsyncMock(return_value=session)
    store.save_session = AsyncMock()
    endpoint._session_store = store
    registry = MagicMock()
    tools = {
        "searchShops": SearchShopsResponse(success=True, data=shops if shops is not None else [shop()], message="ok"),
        "searchCourses": SearchCoursesResponse(success=True, data=courses if courses is not None else [course()], message="ok"),
        "searchAvailableSlots": slots,
    }
    registry.get.side_effect = lambda name: MagicMock(execute=AsyncMock(return_value=tools[name]))
    endpoint._tool_registry = registry
    endpoint._initialized = True
    return endpoint, session


def test_request_has_exactly_one_typed_answer():
    with pytest.raises(ValidationError):
        ChatRequest(session_id="s")
    with pytest.raises(ValidationError):
        ChatRequest(session_id="s", message="hello", choice={"type": "branch", "branchId": 12})
    with pytest.raises(ValidationError):
        ChatRequest(session_id="s", choice={"type": "service", "courseId": 7, "duration": -1})


@pytest.mark.asyncio
async def test_branch_then_service_choice_uses_saved_ids_and_published_price():
    state = ConversationState(phase=ConversationPhase.SEARCHING_SHOPS,
                              last_tool_result=SearchShopsResponse(success=True, data=[shop()], message="ok").model_dump(mode="json"))
    endpoint, session = endpoint_with_state(state)
    branch = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=BranchChoice(type="branch", branchId=12)))
    assert branch.success and branch.phase == ConversationPhase.SEARCHING_COURSES
    assert {(item.courseId, item.duration, item.price) for item in branch.choices} == {(7, 30, 300000), (7, 60, 500000)}
    service = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=ServiceChoice(type="service", courseId=7, duration=60)))
    assert service.success and service.phase == ConversationPhase.COLLECTING_INFO
    saved = ConversationState.model_validate(session.conversation_state)
    assert saved.booking_context.shop_id == 12
    assert saved.booking_context.selected_course_options[0]["price"] == 500000
    assert saved.booking_context.duration == 60


@pytest.mark.asyncio
async def test_wrong_step_and_removed_duration_leave_draft_unchanged():
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
                              last_tool_result=SearchCoursesResponse(success=True, data=[course()], message="ok").model_dump(mode="json"))
    state.booking_context.shop_id = 12
    endpoint, session = endpoint_with_state(state, courses=[])
    before = ConversationState.model_validate(session.conversation_state).booking_context.model_copy(deep=True)
    wrong = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=BranchChoice(type="branch", branchId=12)))
    stale = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=ServiceChoice(type="service", courseId=7, duration=60)))
    assert wrong.error == stale.error == "INVALID_CHOICE"
    after = ConversationState.model_validate(session.conversation_state)
    assert after.phase == ConversationPhase.SEARCHING_COURSES
    assert after.booking_context == before
    assert after.last_tool_result["data"] == []


@pytest.mark.asyncio
async def test_price_change_refreshes_choice_without_silent_repricing():
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
                              last_tool_result=SearchCoursesResponse(success=True, data=[course()], message="ok").model_dump(mode="json"))
    state.booking_context.shop_id = 12
    updated = CourseInfo.model_validate({**course().model_dump(), "durations": [
        {"duration": 30, "price": 300000}, {"duration": 60, "price": 550000},
    ]})
    endpoint, session = endpoint_with_state(state, courses=[updated])
    stale = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=ServiceChoice(type="service", courseId=7, duration=60)))
    assert stale.error == "INVALID_CHOICE"
    assert "price changed" in stale.message
    assert any(item.duration == 60 and item.price == 550000 for item in stale.choices)
    assert ConversationState.model_validate(session.conversation_state).booking_context.course_id is None
    accepted = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=ServiceChoice(type="service", courseId=7, duration=60)))
    assert accepted.success
    assert ConversationState.model_validate(session.conversation_state).booking_context.selected_course_options[0]["price"] == 550000


@pytest.mark.asyncio
async def test_time_choice_rechecks_flask_and_stale_slot_does_not_advance():
    day = date.today() + timedelta(days=2)
    state = ConversationState(phase=ConversationPhase.SEARCHING_SLOTS)
    ctx = state.booking_context
    ctx.shop_id, ctx.course_id, ctx.date, ctx.duration, ctx.number_of_people = 12, 7, day.isoformat(), 60, 1
    ctx.start_time = "14:30"
    state.suggested_slot_times = ["14:30"]
    state.last_tool_result = SearchAvailableSlotsResponse(success=True, data=[SlotInfo(startTime=time(14, 30), endTime=time(15, 30), availableCapacity=1)], message="ok").model_dump(mode="json")
    fresh = SearchAvailableSlotsResponse(success=True, data=[], message="ok")
    endpoint, session = endpoint_with_state(state, slots=fresh)
    result = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=TimeChoice(type="time", date=day, startTime=time(14, 30))))
    assert result.error == "INVALID_CHOICE"
    assert ConversationState.model_validate(session.conversation_state).booking_context.start_time == "14:30"
    assert ConversationState.model_validate(session.conversation_state).phase == ConversationPhase.SEARCHING_SLOTS


@pytest.mark.asyncio
async def test_stale_suggested_date_does_not_replace_current_date():
    current = date.today() + timedelta(days=2)
    suggested = current + timedelta(days=1)
    state = ConversationState(phase=ConversationPhase.SEARCHING_SLOTS)
    ctx = state.booking_context
    ctx.shop_id, ctx.course_id, ctx.date, ctx.duration, ctx.number_of_people = 12, 7, current.isoformat(), 60, 2
    ctx.start_time = "14:30"
    state.suggested_slots = [{"date": suggested.isoformat(), "startTime": "15:00", "endTime": "16:00"}]
    endpoint, session = endpoint_with_state(state, slots=SearchAvailableSlotsResponse(success=True, data=[], message="ok"))
    answer = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=DateChoice(type="date", date=suggested)))
    assert answer.error == "INVALID_CHOICE"
    assert ConversationState.model_validate(session.conversation_state).booking_context.date == current.isoformat()
    assert all(item.date != suggested for item in answer.choices)


@pytest.mark.asyncio
async def test_guest_choice_can_precede_time_and_exposes_flask_slots():
    day = date.today() + timedelta(days=2)
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    ctx = state.booking_context
    ctx.shop_id, ctx.shop_name = 12, "Quận 1 Spa"
    ctx.course_id, ctx.course_name = 7, "Massage toàn thân"
    ctx.date, ctx.duration = day.isoformat(), 60
    slots = SearchAvailableSlotsResponse(success=True, data=[
        SlotInfo(startTime=time(14, 30), endTime=time(15, 30), availableCapacity=2),
    ], message="ok")
    endpoint, session = endpoint_with_state(state, slots=slots)
    answer = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=GuestsChoice(type="guests", numberOfPeople=2)))
    assert answer.success and answer.phase == ConversationPhase.COLLECTING_INFO
    assert any(item.type == "time" and item.startTime == time(14, 30) for item in answer.choices)
    assert ConversationState.model_validate(session.conversation_state).booking_context.number_of_people == 2


def test_only_create_confirmation_gets_booking_actions():
    state = ConversationState(phase=ConversationPhase.CONFIRMING_ACTION,
                              pending_action=PendingAction(tool_name="createBooking", arguments={}))
    assert {item.action for item in choices_for_state(state)} == {"confirm", "change", "cancel"}
    state.pending_action = PendingAction(tool_name="cancelBooking", arguments={})
    assert choices_for_state(state) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("action,phase", [
    ("change", ConversationPhase.COLLECTING_INFO),
    ("cancel", ConversationPhase.GREETING),
])
async def test_change_and_cancel_choices_never_create_booking(action, phase):
    state = ConversationState(phase=ConversationPhase.CONFIRMING_ACTION,
                              pending_action=PendingAction(tool_name="createBooking", arguments={}))
    state.booking_context.shop_id = 12
    endpoint, session = endpoint_with_state(state)
    answer = await endpoint.process_message(ChatRequest(
        session_id="choice-test", choice=ConfirmationChoice(type="confirmation", action=action),
    ))
    assert answer.success and answer.phase == phase
    assert ConversationState.model_validate(session.conversation_state).pending_action is None
    endpoint._tool_registry.get.assert_not_called()
