"""Structured replies share the saved conversation and Flask catalog checks."""

from datetime import date, time, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.app.chat_choices import (
    BranchChoice, ConfirmationChoice, DateChoice, GuestsChoice, ServiceChoice, StaffChoice, TimeChoice,
    choices_for_state,
)
from chatbot.conversation.state import ConversationPhase, ConversationState, PendingAction
from chatbot.conversation.booking_details import local_today
from chatbot.models import (
    CourseInfo, SearchAvailableSlotsResponse, SearchCoursesResponse,
    SearchShopsResponse, ShopInfo, SlotInfo,
)
from chatbot.models.conversation import Conversation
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
    with pytest.raises(ValidationError):
        ChatRequest(session_id="s", choice={"type": "staff", "preferenceType": "specific", "preferenceValue": 0})
    with pytest.raises(ValidationError):
        ChatRequest(session_id="s", choice={"type": "staff", "preferenceType": "gender", "preferenceValue": "Other"})


def test_same_day_slot_suggestions_are_one_time_only_choice():
    day = date.today() + timedelta(days=2)
    state = ConversationState(phase=ConversationPhase.SEARCHING_SLOTS)
    state.booking_context.date = day.isoformat()
    state.booking_context.number_of_people = 2
    state.suggested_slot_times = ["17:00"]
    state.suggested_slots = [{"date": day.isoformat(), "startTime": "17:00", "endTime": "18:00"}]
    state.last_tool_result = SearchAvailableSlotsResponse(
        success=True, data=[SlotInfo(startTime=time(17), endTime=time(18), availableCapacity=2)],
        message="ok",
    ).model_dump(mode="json")

    choices = choices_for_state(state)
    times = [choice for choice in choices if choice.type == "time"]
    assert len(times) == 1
    assert times[0].label == "17:00"
    assert times[0].date == day


def staff_slots(ids=(1, 3)) -> SearchAvailableSlotsResponse:
    return SearchAvailableSlotsResponse(success=True,
        data=[{"startTime": "12:00", "endTime": "13:00", "availableCapacity": len(ids),
               "availableTherapistIds": list(ids)}],
        therapists=[{"therapistId": 1, "name": "Aiko Tanaka", "gender": "Female"},
                    {"therapistId": 3, "name": "Minh Nguyen", "gender": "Male"},
                    {"therapistId": 8, "name": "Busy Staff", "gender": "Female"}], message="ok")


def staff_state(slots: SearchAvailableSlotsResponse | None = None) -> ConversationState:
    state = ConversationState(phase=ConversationPhase.SELECTING_THERAPIST)
    ctx = state.booking_context
    ctx.shop_id, ctx.shop_name = 12, "Quận 1 Spa"
    ctx.course_id, ctx.course_name = 7, "Massage toàn thân"
    ctx.duration, ctx.number_of_people = 60, 1
    ctx.date, ctx.start_time = (local_today() + timedelta(days=2)).isoformat(), "12:00"
    state.last_tool_result = (slots or staff_slots()).model_dump(mode="json")
    return state


def test_staff_cards_only_show_available_people_for_one_guest():
    state = staff_state()
    choices = choices_for_state(state)
    assert [(item.preferenceType, item.preferenceValue, item.label) for item in choices] == [
        ("no_preference", None, "Any therapist"),
        ("gender", "Female", "Female therapist"),
        ("gender", "Male", "Male therapist"),
        ("specific", 1, "Aiko Tanaka"),
        ("specific", 3, "Minh Nguyen"),
    ]
    state.booking_context.number_of_people = 2
    assert choices_for_state(state) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("choice,reply,kind,value", [
    (StaffChoice(type="staff", preferenceType="specific", preferenceValue=1), "Aiko Tanaka", "specific", 1),
    (StaffChoice(type="staff", preferenceType="gender", preferenceValue="Female"), "female", "gender", "Female"),
    (StaffChoice(type="staff", preferenceType="no_preference"), "any", "no_preference", None),
])
async def test_typed_and_text_staff_share_booking_path(choice, reply, kind, value):
    slots = staff_slots()
    typed, typed_session = endpoint_with_state(staff_state(slots), slots=slots)
    text, text_session = endpoint_with_state(staff_state(slots), slots=slots)
    typed_result = await typed.process_message(ChatRequest(session_id="choice-test", choice=choice))
    text_result = await text.process_message(ChatRequest(session_id="choice-test", message=reply))
    assert typed_result.phase == text_result.phase == ConversationPhase.COLLECTING_PHONE
    for session in (typed_session, text_session):
        ctx = ConversationState.model_validate(session.conversation_state).booking_context
        assert (ctx.therapist_preference_type, ctx.therapist_preference_value) == (kind, value)
    expected_label = "Aiko Tanaka" if kind == "specific" else "Female therapist" if kind == "gender" else "Any therapist"
    assert typed_result.booking_progress["details"]["therapist"] == expected_label


@pytest.mark.asyncio
async def test_stale_staff_click_refreshes_choices_without_changing_selection():
    state = staff_state()
    endpoint, session = endpoint_with_state(state, slots=staff_slots((3,)))
    result = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=StaffChoice(
        type="staff", preferenceType="specific", preferenceValue=1)))
    assert result.phase == ConversationPhase.SELECTING_THERAPIST
    assert not result.success
    assert {item.preferenceValue for item in result.choices if item.preferenceType == "specific"} == {3}
    saved = ConversationState.model_validate(session.conversation_state)
    assert saved.booking_context.therapist_preference_type is None


@pytest.mark.asyncio
async def test_change_selected_staff_reopens_choices_and_updates_saved_draft():
    state = staff_state()
    state.phase = ConversationPhase.COLLECTING_PHONE
    state.booking_context.therapist_preference_type = "specific"
    state.booking_context.therapist_preference_value = 1
    slots = staff_slots()
    endpoint, session = endpoint_with_state(state, slots=slots)
    change = await endpoint.process_message(ChatRequest(session_id="choice-test", message="change therapist"))
    assert change.phase == ConversationPhase.SELECTING_THERAPIST
    assert {item.preferenceValue for item in change.choices if item.preferenceType == "specific"} == {1, 3}
    selected = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=StaffChoice(
        type="staff", preferenceType="specific", preferenceValue=3)))
    assert selected.phase == ConversationPhase.COLLECTING_PHONE
    assert selected.booking_progress["details"]["therapist"] == "Minh Nguyen"
    saved = ConversationState.model_validate(session.conversation_state)
    assert saved.booking_context.therapist_preference_value == 3


def test_staff_prompt_falls_back_to_names_without_ids_when_cards_fail(monkeypatch):
    from chatbot.app import chat_endpoint
    state = staff_state()
    endpoint, _ = endpoint_with_state(state, slots=staff_slots())
    normal = endpoint._offer_therapist_choice(state, Conversation())
    assert normal.message == "Would you prefer any available staff member or choose one below?"
    assert len(choices_for_state(state)) == 5
    monkeypatch.setattr(chat_endpoint, "choices_for_state", lambda _state: [])
    fallback = endpoint._offer_therapist_choice(state, Conversation())
    assert "Aiko Tanaka" in fallback.message and "Minh Nguyen" in fallback.message
    assert "Busy Staff" not in fallback.message and "ID" not in fallback.message


def test_service_card_description_uses_catalog_first_sentence():
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=[course().model_copy(update={
            "description": "Massage các vùng trên cơ thể. Phù hợp khi muốn thư giãn toàn thân."
        })], message="ok").model_dump(mode="json"))
    assert choices_for_state(state)[0].description == "Massage các vùng trên cơ thể."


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
async def test_text_and_typed_branch_service_selection_save_the_same_draft():
    initial = ConversationState(phase=ConversationPhase.SEARCHING_SHOPS,
        last_tool_result=SearchShopsResponse(success=True, data=[shop()], message="ok").model_dump(mode="json"))
    typed, typed_session = endpoint_with_state(initial)
    text, text_session = endpoint_with_state(initial)
    for endpoint, branch_answer, service_answer in (
        (typed, BranchChoice(type="branch", branchId=12), ServiceChoice(type="service", courseId=7, duration=60)),
        (text, "Quận 1 Spa", "Massage toàn thân 60 min"),
    ):
        await endpoint.process_message(ChatRequest(session_id="choice-test", **(
            {"choice": branch_answer} if isinstance(branch_answer, BranchChoice) else {"message": branch_answer})))
        await endpoint.process_message(ChatRequest(session_id="choice-test", **(
            {"choice": service_answer} if isinstance(service_answer, ServiceChoice) else {"message": service_answer})))
    typed_ctx = ConversationState.model_validate(typed_session.conversation_state).booking_context
    text_ctx = ConversationState.model_validate(text_session.conversation_state).booking_context
    assert (typed_ctx.shop_id, typed_ctx.course_id, typed_ctx.duration, typed_ctx.primary_price) == (
        text_ctx.shop_id, text_ctx.course_id, text_ctx.duration, text_ctx.primary_price)


@pytest.mark.asyncio
async def test_selection_prompts_and_text_fallback_when_choices_unavailable(monkeypatch):
    from chatbot.app import chat_endpoint
    state = ConversationState()
    endpoint, session = endpoint_with_state(state)
    normal = await endpoint.process_message(ChatRequest(session_id="choice-test", message="Tôi muốn đặt lịch massage", locale="vi"))
    assert normal.message == "Bạn muốn đặt lịch tại chi nhánh nào?"
    assert normal.choices[0].label == shop().shopName
    monkeypatch.setattr(chat_endpoint, "choices_for_state", lambda _state: [])
    fallback = await endpoint.process_message(ChatRequest(session_id="choice-test", message="retry", locale="vi"))
    assert shop().shopName in fallback.message
    assert "12 Lê Lợi" not in fallback.message and "id:" not in fallback.message
    assert fallback.choices == []
    monkeypatch.undo()
    selected = await endpoint.process_message(ChatRequest(session_id="choice-test", message=shop().shopName, locale="vi"))
    assert selected.message == "Bạn muốn chọn dịch vụ nào? Hãy chọn một dịch vụ chính bên dưới nhé!"
    monkeypatch.setattr(chat_endpoint, "choices_for_state", lambda _state: [])
    services = await endpoint.process_message(ChatRequest(session_id="choice-test", message="retry", locale="vi"))
    assert "Massage toàn thân" in services.message
    assert "30 phút — 300,000đ" in services.message
    assert "60 phút — 500,000đ" in services.message


@pytest.mark.asyncio
async def test_change_selected_branch_and_service_reopens_validated_cards():
    second = shop().model_copy(update={"shopId": 13, "shopName": "Quận 2 Spa"})
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    state.booking_context.shop_id, state.booking_context.shop_name = 12, shop().shopName
    state.booking_context.course_id, state.booking_context.course_name = 7, course().courseName
    state.booking_context.duration = 60
    endpoint, session = endpoint_with_state(state, shops=[shop(), second])
    change = await endpoint.process_message(ChatRequest(session_id="choice-test", message="change branch"))
    assert change.phase == ConversationPhase.SEARCHING_SHOPS
    assert {item.branchId for item in change.choices} == {12, 13}
    chosen = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=BranchChoice(type="branch", branchId=13)))
    assert chosen.phase == ConversationPhase.COLLECTING_INFO
    saved = ConversationState.model_validate(session.conversation_state)
    assert saved.booking_context.shop_id == 13 and saved.booking_context.course_id == 7
    assert chosen.booking_progress["details"]["shop"] == second.shopName
    change_service = await endpoint.process_message(ChatRequest(session_id="choice-test", message="change service"))
    assert change_service.phase == ConversationPhase.SEARCHING_COURSES
    assert any(item.type == "service" for item in change_service.choices)
    selected = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=ServiceChoice(type="service", courseId=7, duration=30)))
    assert selected.booking_progress["details"]["service"] == course().courseName
    assert selected.booking_progress["details"]["duration"] == 30


@pytest.mark.asyncio
async def test_reselecting_the_same_branch_returns_to_the_saved_booking_step():
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    state.booking_context.shop_id, state.booking_context.shop_name = 12, shop().shopName
    state.booking_context.course_id, state.booking_context.course_name = 7, course().courseName
    state.booking_context.duration = 60
    endpoint, session = endpoint_with_state(state)
    await endpoint.process_message(ChatRequest(session_id="choice-test", message="change branch"))
    answer = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=BranchChoice(type="branch", branchId=12)))
    saved = ConversationState.model_validate(session.conversation_state)
    assert answer.success and answer.phase == ConversationPhase.COLLECTING_INFO
    assert saved.booking_context.shop_id == 12 and saved.booking_context.course_id == 7


@pytest.mark.asyncio
async def test_calendar_date_text_and_date_correction_share_saved_draft():
    first_day = local_today() + timedelta(days=2)
    second_day = first_day + timedelta(days=1)
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    ctx = state.booking_context
    ctx.shop_id, ctx.shop_name = 12, shop().shopName
    ctx.course_id, ctx.course_name, ctx.duration = 7, course().courseName, 60
    ctx.catalog_courses = [course().model_dump(mode="json")]
    endpoint, session = endpoint_with_state(state)
    first = await endpoint.process_message(ChatRequest(session_id="choice-test", message=first_day.isoformat()))
    assert first.success and first.booking_progress["details"]["date"] == first_day.isoformat()
    changed = await endpoint.process_message(ChatRequest(session_id="choice-test", message=f"change date to {second_day.isoformat()}"))
    assert changed.success and changed.booking_progress["details"]["date"] == second_day.isoformat()
    assert ConversationState.model_validate(session.conversation_state).booking_context.date == second_day.isoformat()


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
async def test_service_name_rechecks_current_catalog_price():
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=[course()], message="ok").model_dump(mode="json"))
    state.booking_context.shop_id = 12
    updated = CourseInfo.model_validate({**course().model_dump(), "durations": [{"duration": 60, "price": 550000}]})
    endpoint, session = endpoint_with_state(state, courses=[updated])
    answer = await endpoint.process_message(ChatRequest(session_id="choice-test", message="Massage toàn thân 60 min"))
    assert answer.success
    saved = ConversationState.model_validate(session.conversation_state)
    assert saved.booking_context.selected_course_options[0]["price"] == 550000


@pytest.mark.asyncio
async def test_vietnamese_service_request_selects_the_matching_card():
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=[course(), CourseInfo(
            courseId=8, courseName="Massage chân", courseType="main", status="Active",
            durations=[{"duration": 30, "price": 240000}])], message="ok").model_dump(mode="json"))
    state.booking_context.shop_id = 12
    endpoint, session = endpoint_with_state(state, courses=[course(), CourseInfo(
        courseId=8, courseName="Massage chân", courseType="main", status="Active",
        durations=[{"duration": 30, "price": 240000}])])
    answer = await endpoint.process_message(ChatRequest(session_id="choice-test", message="Tôi muốn massage chân"))
    assert answer.success and answer.phase == ConversationPhase.COLLECTING_INFO
    assert ConversationState.model_validate(session.conversation_state).booking_context.course_id == 8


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
