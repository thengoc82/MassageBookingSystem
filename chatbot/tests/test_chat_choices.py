"""Structured replies share the saved conversation and Flask catalog checks."""

from datetime import date, time, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest, _is_course_change_request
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


def addons() -> list[CourseInfo]:
    return [course(),
            CourseInfo(courseId=8, courseName="Massage tinh dầu", courseType="addon",
                       status="Active", durations=[{"duration": 15, "price": 100000}]),
            CourseInfo(courseId=9, courseName="Chăm sóc đầu", courseType="addon",
                       status="Active", durations=[{"duration": 20, "price": 120000}])]


def test_addon_command_does_not_capture_guest_or_booking_changes():
    state = ConversationState()
    state.booking_context.course_id = 7
    state.booking_context.catalog_courses = [item.model_dump(mode="json") for item in addons()]
    assert _is_course_change_request("Thêm massage tinh dầu", state)
    assert not _is_course_change_request("Add another guest", state)
    assert not _is_course_change_request("Remove my booking", state)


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


@pytest.mark.asyncio
async def test_staff_prompt_falls_back_to_names_without_ids_when_cards_fail(monkeypatch):
    from chatbot.app import chat_endpoint
    state = staff_state()
    endpoint, _ = endpoint_with_state(state, slots=staff_slots())
    normal = await endpoint._offer_therapist_choice(state, Conversation())
    assert normal.message == "Would you prefer any available staff member or choose one below?"
    assert len(choices_for_state(state)) == 5
    monkeypatch.setattr(chat_endpoint, "choices_for_state", lambda _state: [])
    fallback = await endpoint._offer_therapist_choice(state, Conversation())
    assert "Aiko Tanaka" in fallback.message and "Minh Nguyen" in fallback.message
    assert "Busy Staff" not in fallback.message and "ID" not in fallback.message


def test_service_card_description_uses_catalog_first_sentence():
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=[course().model_copy(update={
            "description": "Massage các vùng trên cơ thể. Phù hợp khi muốn thư giãn toàn thân."
        })], message="ok").model_dump(mode="json"))
    assert choices_for_state(state)[0].description == "Massage các vùng trên cơ thể."


@pytest.mark.asyncio
async def test_addon_text_fallback_when_structured_controls_fail(monkeypatch):
    from chatbot.app import chat_endpoint
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    ctx = state.booking_context
    ctx.shop_id, ctx.course_id, ctx.course_name, ctx.duration = 12, 7, course().courseName, 60
    ctx.service_selection_confirmed = False
    ctx.catalog_courses = [item.model_dump(mode="json") for item in addons()]
    ctx.selected_course_options = [{"courseId": 7, "courseName": course().courseName,
                                    "courseType": "main", "duration": 60, "price": 500000}]
    endpoint, _ = endpoint_with_state(state, courses=addons())
    monkeypatch.setattr(chat_endpoint, "choices_for_state", lambda _state: [])
    result = await endpoint._advance_booking_details(state, Conversation())
    assert "Massage tinh dầu" in result.message
    assert "15 min" in result.message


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
async def test_primary_selection_waits_for_service_confirmation_before_date():
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=addons(), message="ok").model_dump(mode="json"))
    state.booking_context.shop_id = 12
    endpoint, session = endpoint_with_state(state, courses=addons())
    primary = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=ServiceChoice(
        type="service", courseId=7, duration=60, price=500000)))
    assert primary.booking_progress["stage"] == "service"
    assert primary.booking_progress["details"]["price_per_guest"] == 500000
    assert "date" not in primary.message.lower()
    assert any(item.type == "addon" and not item.disabled for item in primary.choices)
    assert any(item.type == "service_confirmation" for item in primary.choices)
    assert ConversationState.model_validate(session.conversation_state).booking_context.date is None


@pytest.mark.asyncio
async def test_service_confirmation_is_shared_by_text_and_ui_with_optional_addons():
    for confirm_by_ui in (False, True):
        state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
            last_tool_result=SearchCoursesResponse(success=True, data=addons(), message="ok").model_dump(mode="json"))
        state.booking_context.shop_id = 12
        endpoint, session = endpoint_with_state(state, courses=addons())
        primary = await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
            "type": "service", "courseId": 7, "duration": 60, "price": 500000}))
        assert primary.booking_progress["stage"] == "service"
        assert not primary.booking_progress["details"].get("add_ons")
        if confirm_by_ui:
            confirmed = await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
                "type": "service_confirmation"}))
        else:
            confirmed = await endpoint.process_message(ChatRequest(session_id="choice-test", message="Xác nhận dịch vụ"))
        assert confirmed.phase == ConversationPhase.COLLECTING_INFO
        assert confirmed.booking_progress["stage"] == "details"
        assert "date" in confirmed.message.lower() or "ngày" in confirmed.message.lower()
        assert ConversationState.model_validate(session.conversation_state).booking_context.service_selection_confirmed is True


@pytest.mark.parametrize("phase", [
    ConversationPhase.COLLECTING_INFO,
    ConversationPhase.SEARCHING_SLOTS,
    ConversationPhase.SELECTING_THERAPIST,
    ConversationPhase.COLLECTING_PHONE,
    ConversationPhase.CONFIRMING_ACTION,
])
def test_confirmed_service_catalog_is_not_offered_in_later_steps(phase):
    state = ConversationState(phase=phase)
    ctx = state.booking_context
    ctx.shop_id, ctx.shop_name = 12, shop().shopName
    ctx.course_id, ctx.course_name = 7, course().courseName
    ctx.catalog_courses = [item.model_dump(mode="json") for item in addons()]
    ctx.selected_course_options = [
        {"courseId": 7, "courseName": course().courseName, "courseType": "main", "duration": 60, "price": 500000},
        {"courseId": 8, "courseName": "Massage tinh dầu", "courseType": "addon", "duration": 15, "price": 100000},
    ]
    ctx.addon_ids, ctx.duration = [8], 75
    ctx.service_selection_confirmed = True
    offered = choices_for_state(state)
    assert not any(item.type in {"service", "addon", "service_confirmation"} for item in offered)
    assert state.booking_progress()["details"]["service"] == course().courseName
    assert state.booking_progress()["details"]["add_ons"] == "Massage tinh dầu"


@pytest.mark.asyncio
@pytest.mark.parametrize("message", ["change service", "đổi dịch vụ"])
async def test_service_change_reopens_catalog_and_confirming_closes_it_again(message):
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    ctx = state.booking_context
    ctx.shop_id, ctx.shop_name = 12, shop().shopName
    ctx.course_id, ctx.course_name = 7, course().courseName
    ctx.catalog_courses = [item.model_dump(mode="json") for item in addons()]
    ctx.selected_course_options = [
        {"courseId": 7, "courseName": course().courseName, "courseType": "main", "duration": 60, "price": 500000},
        {"courseId": 8, "courseName": "Massage tinh dầu", "courseType": "addon", "duration": 15, "price": 100000},
    ]
    ctx.addon_ids, ctx.duration = [8], 75
    ctx.service_selection_confirmed = True
    endpoint, session = endpoint_with_state(state, courses=addons())
    reopened = await endpoint.process_message(ChatRequest(session_id="choice-test", message=message))
    assert reopened.booking_progress["stage"] == "service"
    assert any(item.type == "service" for item in reopened.choices)
    assert any(item.type == "addon" for item in reopened.choices)
    assert any(item.type == "service_confirmation" for item in reopened.choices)
    assert reopened.booking_progress["details"]["add_ons"] == "Massage tinh dầu"
    confirmed = await endpoint.process_message(ChatRequest(session_id="choice-test", choice={"type": "service_confirmation"}))
    assert confirmed.booking_progress["stage"] == "details"
    assert not any(item.type in {"service", "addon", "service_confirmation"} for item in confirmed.choices)
    assert confirmed.booking_progress["details"]["add_ons"] == "Massage tinh dầu"
    assert ConversationState.model_validate(session.conversation_state).booking_context.addon_ids == [8]


@pytest.mark.asyncio
async def test_service_confirmation_rejects_stale_catalog_price():
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=addons(), message="ok").model_dump(mode="json"))
    state.booking_context.shop_id = 12
    endpoint, session = endpoint_with_state(state, courses=addons())
    await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "service", "courseId": 7, "duration": 60, "price": 500000}))
    changed = [CourseInfo.model_validate({**course().model_dump(),
                "durations": [{"duration": 60, "price": 550000}]}), *addons()[1:]]
    endpoint._tool_registry.get.side_effect = lambda _name: MagicMock(execute=AsyncMock(
        return_value=SearchCoursesResponse(success=True, data=changed, message="ok")))
    rejected = await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "service_confirmation"}))
    assert not rejected.success
    assert rejected.booking_progress["stage"] == "service"
    assert ConversationState.model_validate(session.conversation_state).booking_context.service_selection_confirmed is False


@pytest.mark.asyncio
async def test_unified_service_step_tracks_multiple_addons_and_primary_changes():
    catalog = addons() + [CourseInfo(courseId=10, courseName="Massage chân", courseType="main",
                                     status="Active", durations=[{"duration": 30, "price": 200000}])]
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=catalog, message="ok").model_dump(mode="json"))
    state.booking_context.shop_id = 12
    state.booking_context.number_of_people = 2
    endpoint, session = endpoint_with_state(state, courses=catalog)
    await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "service", "courseId": 7, "duration": 60, "price": 500000}))
    await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "addon", "courseId": 8, "duration": 15, "price": 100000, "action": "add"}))
    added = await endpoint.process_message(ChatRequest(session_id="choice-test", message="Thêm Chăm sóc đầu"))
    assert added.booking_progress["stage"] == "service"
    assert added.booking_progress["details"]["duration"] == 95
    assert added.booking_progress["details"]["total_price"] == 1440000
    assert {item.courseId for item in added.choices if item.type == "addon" and item.selected} == {8, 9}
    changed = await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "service", "courseId": 10, "duration": 30, "price": 200000}))
    assert changed.booking_progress["stage"] == "service"
    assert changed.booking_progress["details"]["duration"] == 65
    assert [item["courseId"] for item in ConversationState.model_validate(session.conversation_state).booking_context.selected_course_options] == [10, 8, 9]
    removed = await endpoint.process_message(ChatRequest(session_id="choice-test", message="Bỏ dịch vụ bổ sung"))
    assert removed.booking_progress["details"]["duration"] == 30
    assert removed.booking_progress["details"]["total_price"] == 400000
    assert removed.booking_progress["stage"] == "service"


@pytest.mark.asyncio
async def test_addon_choices_share_draft_with_text_and_update_total_duration_and_price():
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=addons(), message="ok").model_dump(mode="json"))
    state.booking_context.shop_id = 12
    state.booking_context.number_of_people = 2
    endpoint, session = endpoint_with_state(state, courses=addons())
    primary = await endpoint.process_message(ChatRequest(session_id="choice-test", choice=ServiceChoice(
        type="service", courseId=7, duration=60)))
    assert {item.courseId for item in primary.choices if item.type == "addon"} == {8, 9}
    first = next(item for item in primary.choices if item.type == "addon" and item.courseId == 8)
    added = await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "addon", "courseId": 8, "duration": 15, "price": 100000, "action": "add"}))
    assert added.booking_progress["details"]["duration"] == 75
    assert added.booking_progress["details"]["total_price"] == 1200000
    assert any(item.type == "addon" and item.courseId == 8 and item.selected for item in added.choices)
    await endpoint.process_message(ChatRequest(session_id="choice-test", message="Thêm Chăm sóc đầu"))
    saved = ConversationState.model_validate(session.conversation_state)
    assert [item["courseId"] for item in saved.booking_context.selected_course_options] == [7, 8, 9]
    assert saved.booking_context.duration == 95
    assert saved.booking_progress()["details"]["total_price"] == 1440000
    saved.booking_context.date = (local_today() + timedelta(days=2)).isoformat()
    saved.booking_context.start_time = "10:00"
    saved.booking_context.phone_number = "0901234567"
    saved.lookup_access_token = "verified-token"
    saved.lookup_access_phone = "0901234567"
    saved.phase = ConversationPhase.COLLECTING_PHONE
    await endpoint._prepare_booking_confirmation(saved, Conversation())
    payload = saved.pending_action.arguments
    assert payload["duration"] == 95
    assert payload["services"] == [{"personIndex": 1, "courseId": 7}, {"personIndex": 2, "courseId": 7}]
    assert payload["addOns"] == [
        {"personIndex": 1, "courseId": 8}, {"personIndex": 1, "courseId": 9},
        {"personIndex": 2, "courseId": 8}, {"personIndex": 2, "courseId": 9},
    ]
    assert [(item["courseId"], item["duration"], item["price"]) for item in payload["selectedCourses"]] == [
        (7, 60, 500000), (8, 15, 100000), (9, 20, 120000),
    ]
    assert first.courseName == "Massage tinh dầu"
    removed = await endpoint.process_message(ChatRequest(session_id="choice-test", message="Bỏ Massage tinh dầu"))
    saved = ConversationState.model_validate(session.conversation_state)
    assert [item["courseId"] for item in saved.booking_context.selected_course_options] == [7, 9]
    assert removed.booking_progress["details"]["duration"] == 80
    removed_by_ui = await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "addon", "courseId": 9, "duration": 20, "price": 120000, "action": "remove"}))
    assert removed_by_ui.booking_progress["details"]["duration"] == 60
    await endpoint.process_message(ChatRequest(session_id="choice-test", message="Thêm massage tinh dầu"))
    cleared = await endpoint.process_message(ChatRequest(session_id="choice-test", message="Bỏ dịch vụ bổ sung"))
    assert cleared.booking_progress["details"]["duration"] == 60
    assert ConversationState.model_validate(session.conversation_state).booking_context.addon_ids == []


@pytest.mark.asyncio
async def test_addon_choice_requires_primary_service():
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=addons(), message="ok").model_dump(mode="json"))
    state.booking_context.shop_id = 12
    endpoint, session = endpoint_with_state(state, courses=addons())
    offered = choices_for_state(state)
    assert any(item.type == "addon" and item.disabled for item in offered)
    reply = await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "addon", "courseId": 8, "duration": 15, "price": 100000, "action": "add"}))
    assert reply.error == "INVALID_CHOICE"
    assert ConversationState.model_validate(session.conversation_state).booking_context.course_id is None


@pytest.mark.asyncio
async def test_changing_primary_keeps_addon_and_marks_old_time_for_recheck():
    catalog = addons() + [CourseInfo(courseId=10, courseName="Massage chân", courseType="main",
                                     status="Active", durations=[{"duration": 30, "price": 200000}])]
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=catalog, message="ok").model_dump(mode="json"))
    state.booking_context.shop_id = 12
    endpoint, session = endpoint_with_state(state, courses=catalog)
    await endpoint.process_message(ChatRequest(session_id="choice-test", choice=ServiceChoice(type="service", courseId=7, duration=60)))
    await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "addon", "courseId": 8, "duration": 15, "price": 100000, "action": "add"}))
    session.conversation_state["booking_context"]["start_time"] = "10:00"
    changed = await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "service", "courseId": 10, "duration": 30, "price": 200000}))
    saved = ConversationState.model_validate(session.conversation_state)
    assert [item["courseId"] for item in saved.booking_context.selected_course_options] == [10, 8]
    assert saved.booking_context.duration == 45
    assert saved.booking_context.start_time == "10:00"
    assert not saved.slot_confirmed
    assert changed.booking_progress["details"]["service"] == "Massage chân"


@pytest.mark.asyncio
async def test_availability_request_uses_all_selected_ids_and_total_duration():
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    ctx = state.booking_context
    ctx.shop_id, ctx.course_id, ctx.duration, ctx.number_of_people = 12, 7, 95, 2
    ctx.date = (local_today() + timedelta(days=2)).isoformat()
    ctx.selected_course_options = [
        {"courseId": 7, "duration": 60, "price": 500000, "courseType": "main"},
        {"courseId": 8, "duration": 15, "price": 100000, "courseType": "addon"},
        {"courseId": 9, "duration": 20, "price": 120000, "courseType": "addon"},
    ]
    endpoint, _ = endpoint_with_state(state)
    tool = MagicMock(execute=AsyncMock(return_value=SearchAvailableSlotsResponse(success=True, data=[], message="ok")))
    endpoint._tool_registry.get.return_value = tool
    endpoint._tool_registry.get.side_effect = None
    await endpoint._fetch_available_slots(state)
    request = tool.execute.await_args.args[0]
    assert (request.duration, request.courseIds, request.numberOfPeople) == (95, "7,8,9", 2)


@pytest.mark.asyncio
async def test_selected_addon_can_be_removed_after_catalog_price_changes():
    updated = [course(), CourseInfo(courseId=8, courseName="Massage tinh dầu", courseType="addon",
                                    status="Active", durations=[{"duration": 15, "price": 150000}])]
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    ctx = state.booking_context
    ctx.shop_id, ctx.course_id, ctx.course_name, ctx.duration = 12, 7, course().courseName, 75
    ctx.catalog_courses = [item.model_dump(mode="json") for item in updated]
    ctx.service_selection_confirmed = False
    ctx.selected_course_options = [
        {"courseId": 7, "courseName": course().courseName, "courseType": "main", "duration": 60, "price": 500000},
        {"courseId": 8, "courseName": "Massage tinh dầu", "courseType": "addon", "duration": 15, "price": 100000},
    ]
    endpoint, session = endpoint_with_state(state, courses=updated)
    choice = next(item for item in choices_for_state(state) if item.type == "addon" and item.selected)
    reply = await endpoint.process_message(ChatRequest(session_id="choice-test", choice={
        "type": "addon", "courseId": choice.courseId, "duration": choice.duration,
        "price": choice.price, "action": "remove"}))
    assert reply.success
    assert [item["courseId"] for item in ConversationState.model_validate(
        session.conversation_state).booking_context.selected_course_options] == [7]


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
    assert {item.action for item in choices_for_state(state)} == {"confirm", "cancel"}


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


@pytest.mark.asyncio
@pytest.mark.parametrize("locale", ["en", "vi"])
async def test_confirmed_addons_are_not_repeated_in_date_guest_time_staff_or_phone_prompts(locale):
    day = local_today() + timedelta(days=2)
    state = ConversationState(
        phase=ConversationPhase.SEARCHING_COURSES,
        last_tool_result=SearchCoursesResponse(success=True, data=addons(), message="ok").model_dump(mode="json"),
    )
    state.booking_context.shop_id = 12
    state.booking_context.shop_name = shop().shopName
    endpoint, session = endpoint_with_state(state, courses=addons(), slots=staff_slots())

    await endpoint.process_message(ChatRequest(
        session_id="choice-test", locale=locale,
        choice={"type": "service", "courseId": 7, "duration": 60, "price": 500000},
    ))
    await endpoint.process_message(ChatRequest(
        session_id="choice-test", locale=locale,
        choice={"type": "addon", "courseId": 8, "duration": 15, "price": 100000, "action": "add"},
    ))
    date_prompt = await endpoint.process_message(ChatRequest(
        session_id="choice-test", locale=locale,
        choice={"type": "service_confirmation"},
    ))
    assert date_prompt.booking_progress["stage"] == "details"
    assert date_prompt.booking_progress["details"]["service"] == "Massage toàn thân"
    assert date_prompt.booking_progress["details"]["add_ons"] == "Massage tinh dầu"
    assert date_prompt.booking_progress["details"]["duration"] == 75
    for forbidden in ("Dịch vụ bổ sung", "Additional services", "Massage tinh dầu", "Chăm sóc đầu"):
        assert forbidden not in date_prompt.message

    guest_or_time_prompt = await endpoint.process_message(ChatRequest(
        session_id="choice-test", locale=locale, message=day.isoformat(),
    ))
    for forbidden in ("Dịch vụ bổ sung", "Additional services", "Massage tinh dầu", "Chăm sóc đầu"):
        assert forbidden not in guest_or_time_prompt.message

    time_prompt = await endpoint.process_message(ChatRequest(
        session_id="choice-test", locale=locale,
        choice=GuestsChoice(type="guests", numberOfPeople=1),
    ))
    for forbidden in ("Dịch vụ bổ sung", "Additional services", "Massage tinh dầu", "Chăm sóc đầu"):
        assert forbidden not in time_prompt.message

    slot_offer = await endpoint.process_message(ChatRequest(
        session_id="choice-test", locale=locale,
        choice=TimeChoice(type="time", date=day, startTime=time(12, 0)),
    ))
    for forbidden in ("Dịch vụ bổ sung", "Additional services", "Massage tinh dầu", "Chăm sóc đầu"):
        assert forbidden not in slot_offer.message

    staff_prompt = await endpoint.process_message(ChatRequest(
        session_id="choice-test", locale=locale,
        choice=TimeChoice(type="time", date=day, startTime=time(12, 0)),
    ))
    assert staff_prompt.phase == ConversationPhase.SELECTING_THERAPIST
    for forbidden in ("Dịch vụ bổ sung", "Additional services", "Massage tinh dầu", "Chăm sóc đầu"):
        assert forbidden not in staff_prompt.message

    phone_prompt = await endpoint.process_message(ChatRequest(
        session_id="choice-test", locale=locale,
        choice=StaffChoice(type="staff", preferenceType="specific", preferenceValue=1),
    ))
    assert phone_prompt.phase == ConversationPhase.COLLECTING_PHONE
    for forbidden in ("Dịch vụ bổ sung", "Additional services", "Massage tinh dầu", "Chăm sóc đầu"):
        assert forbidden not in phone_prompt.message

    confirmation = await endpoint.process_message(ChatRequest(
        session_id="choice-test", locale=locale, message="0901234567",
    ))
    assert confirmation.phase == ConversationPhase.CONFIRMING_ACTION
    assert confirmation.booking_progress["stage"] == "confirmation"
    assert confirmation.booking_progress["details"]["service"] == "Massage toàn thân"
    assert confirmation.booking_progress["details"]["add_ons"] == "Massage tinh dầu"
    assert confirmation.booking_progress["details"]["duration"] == 75
    assert confirmation.booking_progress["details"]["total_price"] == 600000
    assert "Massage toàn thân" in confirmation.message
    assert "Massage tinh dầu" in confirmation.message
    saved = ConversationState.model_validate(session.conversation_state)
    assert [item["courseName"] for item in saved.booking_context.selected_course_options] == [
        "Massage toàn thân", "Massage tinh dầu",
    ]


@pytest.mark.asyncio
async def test_initial_message_with_all_details_preserves_slots_and_avoids_duplicate_questions():
    day = local_today() + timedelta(days=1)
    thao_dien = ShopInfo(
        shopId=15, shopName="An Nhiên - Thảo Điền", address="88 Thảo Điền",
        phoneNumber="0909888777", status="Open", openTime=time(9), closeTime=time(21),
    )
    catalog = [
        *addons(),
        CourseInfo(
            courseId=10, courseName="Massage chân", description="Foot massage",
            courseType="main", status="Active", durations=[{"duration": 30, "price": 240000}],
        ),
    ]
    slots = SearchAvailableSlotsResponse(
        success=True,
        data=[SlotInfo(startTime=time(12, 0), endTime=time(12, 30), availableCapacity=2, availableTherapistIds=[1])],
        therapists=[{"therapistId": 1, "name": "Minh Anh", "gender": "Female"}],
        message="ok",
    )
    for initial_msg in (
        "Tôi muốn đặt massage toàn thân ở An Nhiên - Thảo Điền vào ngày mai lúc 12:00 cho 1 người",
        "I want to book a full-body massage at An Nhiên - Thảo Điền tomorrow at 12:00 for 1 person",
    ):
        endpoint, session = endpoint_with_state(
            ConversationState(), shops=[shop(), thao_dien], courses=catalog, slots=slots,
        )
        first = await endpoint.process_message(ChatRequest(session_id="choice-test", message=initial_msg))
        assert first.phase == ConversationPhase.COLLECTING_INFO
        assert first.booking_progress["details"]["shop"] == "An Nhiên - Thảo Điền"
        assert first.booking_progress["details"]["service"] == "Massage toàn thân"
        assert first.booking_progress["details"]["date"] == day.isoformat()
        assert first.booking_progress["details"]["people"] == 1
        assert "which service" not in first.message.lower()
        assert "chọn dịch vụ nào" not in first.message.lower()
        assert any(c.type == "addon" and c.disabled for c in first.choices)

        dur = await endpoint.process_message(ChatRequest(session_id="choice-test", message="Massage toàn thân 30 phút", locale="vi"))
        assert dur.phase == ConversationPhase.COLLECTING_INFO
        assert "Bạn muốn đặt trong bao lâu?" not in dur.message
        assert "What duration would you like?" not in dur.message
        assert dur.booking_progress["details"]["duration"] == 30
        assert dur.booking_progress["details"]["price_per_guest"] == 300000
        assert any(c.type == "addon" and not c.disabled for c in dur.choices)
        assert any(c.type == "service_confirmation" for c in dur.choices)

        confirmed = await endpoint.process_message(ChatRequest(session_id="choice-test", message="không", locale="vi"))
        saved = ConversationState.model_validate(session.conversation_state)
        assert saved.booking_context.shop_id == 15
        assert saved.booking_context.course_id == 7
        assert saved.booking_context.duration == 30
        assert saved.booking_context.date == day.isoformat()
        assert saved.booking_context.start_time == "12:00"
        assert saved.booking_context.number_of_people == 1
        assert saved.booking_context.service_selection_confirmed is True
        assert confirmed.phase in {ConversationPhase.SEARCHING_SLOTS, ConversationPhase.SELECTING_THERAPIST}


@pytest.mark.asyncio
async def test_service_requested_before_branch_is_reused_after_branch_selection():
    thao_dien = ShopInfo(
        shopId=15, shopName="An Nhiên - Thảo Điền", address="88 Thảo Điền",
        phoneNumber="0909888777", status="Open", openTime=time(9), closeTime=time(21),
    )
    catalog = [
        *addons(),
        CourseInfo(
            courseId=10, courseName="Massage chân", description="Foot massage",
            courseType="main", status="Active", durations=[{"duration": 30, "price": 240000}],
        ),
    ]
    endpoint, session = endpoint_with_state(ConversationState(), shops=[shop(), thao_dien], courses=catalog)
    turn1 = await endpoint.process_message(ChatRequest(
        session_id="choice-test", message="I want to book a full-body massage tomorrow at 12:00 for 1 person",
    ))
    assert turn1.phase == ConversationPhase.SEARCHING_SHOPS

    turn2 = await endpoint.process_message(ChatRequest(
        session_id="choice-test", choice=BranchChoice(type="branch", branchId=15),
    ))
    assert turn2.phase == ConversationPhase.COLLECTING_INFO
    assert turn2.booking_progress["details"]["shop"] == "An Nhiên - Thảo Điền"
    assert turn2.booking_progress["details"]["service"] == "Massage toàn thân"
    assert turn2.booking_progress["details"]["people"] == 1
    assert "duration" in turn2.message.lower() or "thời lượng" in turn2.message.lower()
    assert "which service" not in turn2.message.lower()


@pytest.mark.asyncio
async def test_text_and_button_service_duration_selection_share_state_and_unlock_addons():
    for use_button in (False, True):
        state = ConversationState(
            phase=ConversationPhase.SEARCHING_COURSES,
            last_tool_result=SearchCoursesResponse(success=True, data=addons(), message="ok").model_dump(mode="json"),
        )
        state.booking_context.shop_id = 12
        state.booking_context.shop_name = shop().shopName
        state.booking_context.date = (local_today() + timedelta(days=1)).isoformat()
        state.booking_context.start_time = "12:00"
        state.booking_context.number_of_people = 1
        endpoint, session = endpoint_with_state(state, courses=addons())

        if use_button:
            res = await endpoint.process_message(ChatRequest(
                session_id="choice-test",
                choice=ServiceChoice(type="service", courseId=7, duration=30, price=300000),
            ))
        else:
            await endpoint.process_message(ChatRequest(session_id="choice-test", message="Massage toàn thân"))
            res = await endpoint.process_message(ChatRequest(session_id="choice-test", message="30 phút", locale="vi"))

        assert res.phase == ConversationPhase.COLLECTING_INFO
        assert res.booking_progress["stage"] == "service"
        assert res.booking_progress["details"]["service"] == "Massage toàn thân"
        assert res.booking_progress["details"]["duration"] == 30
        assert res.booking_progress["details"]["price_per_guest"] == 300000
        assert res.booking_progress["details"]["total_price"] == 300000
        assert any(c.type == "addon" and not c.disabled for c in res.choices)
        assert any(c.type == "service_confirmation" for c in res.choices)
        assert "Bạn muốn đặt trong bao lâu?" not in res.message

        addon_res = await endpoint.process_message(ChatRequest(
            session_id="choice-test",
            choice={"type": "addon", "courseId": 8, "duration": 15, "price": 100000, "action": "add"},
        ))
        assert addon_res.booking_progress["details"]["duration"] == 45
        assert addon_res.booking_progress["details"]["total_price"] == 400000
        saved = ConversationState.model_validate(session.conversation_state)
        assert saved.booking_context.addon_ids == [8]
        assert saved.booking_context.date == (local_today() + timedelta(days=1)).isoformat()
        assert saved.booking_context.start_time == "12:00"
        assert saved.booking_context.number_of_people == 1
