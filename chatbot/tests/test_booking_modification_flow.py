"""Multi-turn edits to an unfinished booking use one saved draft and Flask reads."""

from datetime import timedelta

import pytest

from chatbot.app.chat_endpoint import ChatRequest
from chatbot.conversation.booking_details import local_today
from chatbot.conversation.state import ConversationPhase
from chatbot.models import SearchAvailableSlotsResponse
from chatbot.tests.test_customer_experience import setup_journey, saved, send


def modification_journey(slots):
    endpoint, sessions, slot_tool, create = setup_journey(slots)
    endpoint._rate_limiter.check = lambda _session_id: None
    return endpoint, sessions, slot_tool, create


def staff_slots(*, female=True, male=True):
    ids = ([1] if female else []) + ([2] if male else [])
    return SearchAvailableSlotsResponse(
        success=True, message="Success",
        data=[{"startTime": "17:00", "endTime": "18:00", "availableCapacity": len(ids),
               "availableTherapistIds": ids}],
        therapists=[{"therapistId": 1, "name": "Aiko Tanaka", "gender": "Female"},
                    {"therapistId": 2, "name": "Minh Nguyen", "gender": "Male"}],
    )


async def ready_booking(endpoint):
    await send(endpoint, "Book a massage for 1 person tomorrow at 17:00 for 15m")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "any")
    return await send(endpoint, "0901234567")


@pytest.mark.asyncio
@pytest.mark.parametrize("answer,kind,value", [
    ("Nhân viên nữ", "gender", "Female"),
    ("Nhân viên nam", "gender", "Male"),
    ("Bất kỳ nhân viên nào", "no_preference", None),
    ("Aiko Tanaka", "specific", 1),
    ("female therapist", "gender", "Female"),
    ("male therapist", "gender", "Male"),
    ("any available staff member", "no_preference", None),
])
async def test_staff_edit_keeps_target_until_answer_and_rechecks_current_time(answer, kind, value):
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    slots.execute.return_value = staff_slots()
    assert (await ready_booking(endpoint)).phase == ConversationPhase.CONFIRMING_ACTION
    await send(endpoint, "go back")
    selected = await send(endpoint, "change therapist")
    assert selected.phase == ConversationPhase.SELECTING_THERAPIST
    assert saved(sessions).awaiting_draft_change == "therapist"
    reply = await send(endpoint, answer)
    draft = saved(sessions)
    assert reply.success
    assert reply.phase == ConversationPhase.CONFIRMING_ACTION
    assert draft.booking_context.therapist_preference_type == kind
    assert draft.booking_context.therapist_preference_value == value
    assert draft.booking_context.start_time == "17:00"
    assert draft.pending_action.arguments["therapistPreferenceType"] == kind
    assert draft.pending_action.arguments["therapistPreferenceValue"] == value
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_staff_edit_requests_new_time_when_gender_excludes_current_slot():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    slots.execute.return_value = staff_slots()
    await ready_booking(endpoint)
    await send(endpoint, "go back")
    await send(endpoint, "change therapist")
    slots.execute.return_value = SearchAvailableSlotsResponse(
        success=True, message="Success",
        data=[{"startTime": "18:00", "endTime": "19:00", "availableCapacity": 1,
               "availableTherapistIds": [1]}],
        therapists=[{"therapistId": 1, "name": "Aiko Tanaka", "gender": "Female"}],
    )
    changed = await send(endpoint, "Nhân viên nữ")
    draft = saved(sessions)
    assert changed.phase == ConversationPhase.SEARCHING_SLOTS
    assert draft.booking_context.therapist_preference_value == "Female"
    assert draft.booking_context.start_time == "17:00"
    assert not draft.slot_confirmed
    assert draft.pending_action is None
    assert "18:00" in changed.message
    await send(endpoint, "18:00")
    updated = await send(endpoint, "yes")
    assert updated.phase == ConversationPhase.CONFIRMING_ACTION
    assert saved(sessions).pending_action.arguments["startTime"].startswith("18:00")
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_staff_edit_reopens_staff_after_current_time_expires():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    slots.execute.return_value = staff_slots()
    await ready_booking(endpoint)
    await send(endpoint, "go back")
    slots.execute.return_value = SearchAvailableSlotsResponse(
        success=True, message="Success",
        data=[{"startTime": "18:00", "endTime": "19:00", "availableCapacity": 1,
               "availableTherapistIds": [1]}],
        therapists=[{"therapistId": 1, "name": "Aiko Tanaka", "gender": "Female"}],
    )
    offered = await send(endpoint, "change therapist")
    assert offered.phase == ConversationPhase.SEARCHING_SLOTS
    assert "18:00" in offered.message
    assert saved(sessions).booking_context.therapist_preference_type is None
    await send(endpoint, "18:00")
    staff = await send(endpoint, "yes")
    assert staff.phase == ConversationPhase.SELECTING_THERAPIST
    assert saved(sessions).pending_action is None
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_staff_recheck_keeps_previous_preference_and_edit_open():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    slots.execute.return_value = staff_slots()
    await ready_booking(endpoint)
    await send(endpoint, "go back")
    await send(endpoint, "change therapist")
    slots.execute.return_value = SearchAvailableSlotsResponse(
        success=False, message="Unavailable", data=[],
    )
    failed = await send(endpoint, "Nhân viên nữ")
    assert not failed.success
    assert saved(sessions).phase == ConversationPhase.SELECTING_THERAPIST
    assert saved(sessions).booking_context.therapist_preference_type == "no_preference"
    assert saved(sessions).awaiting_draft_change == "therapist"
    assert saved(sessions).pending_action is None
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_service_edit_reopens_choices_and_blocks_old_confirmation():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    await ready_booking(endpoint)
    await send(endpoint, "go back")
    offered = await send(endpoint, "dịch vụ")
    assert offered.phase == ConversationPhase.SEARCHING_COURSES
    assert saved(sessions).awaiting_draft_change == "course"
    assert saved(sessions).pending_action is None
    assert any(choice.courseName == "Dry Head Spa" for choice in offered.choices)
    await send(endpoint, "yes")
    create.execute.assert_not_awaited()
    picked = await endpoint.process_message(ChatRequest(
        session_id="s1", choice={"type": "service", "courseId": 1, "duration": 30}
    ))
    assert picked.booking_progress["stage"] == "service"
    picked = await endpoint.process_message(ChatRequest(
        session_id="s1", choice={"type": "service_confirmation"}
    ))
    assert saved(sessions).booking_context.duration == 30
    assert saved(sessions).booking_context.selected_course_options[0]["price"] == 3000
    assert slots.execute.await_args.args[0].duration == 30
    assert picked.phase != ConversationPhase.CONFIRMING_ACTION
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_incomplete_staff_edit_cannot_create_and_can_switch_to_service():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    slots.execute.return_value = staff_slots()
    await ready_booking(endpoint)
    await send(endpoint, "go back")
    await send(endpoint, "change therapist")
    await send(endpoint, "yes")
    create.execute.assert_not_awaited()
    assert saved(sessions).awaiting_draft_change == "therapist"
    offered = await send(endpoint, "dịch vụ")
    assert offered.phase == ConversationPhase.SEARCHING_COURSES
    assert saved(sessions).awaiting_draft_change == "course"
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancelled_draft_edit_clears_target_and_create_permission():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    slots.execute.return_value = staff_slots()
    await ready_booking(endpoint)
    await send(endpoint, "go back")
    await send(endpoint, "change therapist")
    assert saved(sessions).editing_draft
    await send(endpoint, "start over")
    assert not saved(sessions).editing_draft
    assert saved(sessions).awaiting_draft_change is None
    assert saved(sessions).pending_action is None
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_service_then_staff_and_multiple_edits_use_latest_draft():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    slots.execute.return_value = staff_slots()
    await ready_booking(endpoint)
    await send(endpoint, "go back")
    await send(endpoint, "change service")
    await endpoint.process_message(ChatRequest(
        session_id="s1", choice={"type": "service", "courseId": 1, "duration": 30}
    ))
    await endpoint.process_message(ChatRequest(
        session_id="s1", choice={"type": "service_confirmation"}
    ))
    assert slots.execute.await_args.args[0].duration == 30
    await send(endpoint, "yes")
    assert saved(sessions).phase == ConversationPhase.CONFIRMING_ACTION
    reopened = await send(endpoint, "nhân viên")
    assert reopened.phase == ConversationPhase.SELECTING_THERAPIST
    updated = await send(endpoint, "Minh Nguyen")
    assert updated.phase == ConversationPhase.CONFIRMING_ACTION
    assert "3,000" in updated.message
    assert saved(sessions).pending_action.arguments["therapistPreferenceValue"] == 2
    assert saved(sessions).pending_action.arguments["selectedCourses"][0]["price"] == 3000
    create.execute.assert_not_awaited()
    booked = await send(endpoint, "yes")
    assert booked.phase == ConversationPhase.BOOKING_COMPLETE
    submitted = create.execute.await_args.args[0]
    assert submitted.duration == 30
    assert submitted.therapistPreferenceValue == 2
    assert submitted.selectedCourses[0].price == 3000
    assert create.execute.await_count == 1


@pytest.mark.asyncio
async def test_service_edit_rechecks_named_staff_and_requests_another_time():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    slots.execute.return_value = staff_slots()
    await ready_booking(endpoint)
    await send(endpoint, "go back")
    await send(endpoint, "change therapist")
    await send(endpoint, "Aiko Tanaka")
    await send(endpoint, "change service")
    slots.execute.return_value = SearchAvailableSlotsResponse(
        success=True, message="Success",
        data=[{"startTime": "17:00", "endTime": "18:00", "availableCapacity": 1,
               "availableTherapistIds": [2]},
              {"startTime": "18:00", "endTime": "19:00", "availableCapacity": 1,
               "availableTherapistIds": [1]}],
        therapists=[{"therapistId": 1, "name": "Aiko Tanaka", "gender": "Female"},
                    {"therapistId": 2, "name": "Minh Nguyen", "gender": "Male"}],
    )
    changed = await endpoint.process_message(ChatRequest(
        session_id="s1", choice={"type": "service", "courseId": 2, "duration": 15}
    ))
    assert changed.booking_progress["stage"] == "service"
    changed = await endpoint.process_message(ChatRequest(
        session_id="s1", choice={"type": "service_confirmation"}
    ))
    assert changed.phase == ConversationPhase.SEARCHING_SLOTS
    assert saved(sessions).booking_context.course_id == 2
    assert saved(sessions).booking_context.therapist_preference_value == 1
    assert saved(sessions).pending_action is None
    assert slots.execute.await_args.args[0].courseIds == "2"
    assert "18:00" in changed.message
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_date_guest_time_and_contact_targets_preserve_independent_fields():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2), ("18:00", 2)])
    await ready_booking(endpoint)
    await send(endpoint, "go back")
    day = (local_today() + timedelta(days=3)).isoformat()
    await send(endpoint, "date")
    await send(endpoint, day)
    assert saved(sessions).booking_context.date == day
    await send(endpoint, "yes")
    await send(endpoint, "guests")
    await send(endpoint, "2")
    assert saved(sessions).booking_context.number_of_people == 2
    assert saved(sessions).booking_context.shop_id == 1
    assert saved(sessions).booking_context.phone_number == "0901234567"
    await send(endpoint, "yes")
    await send(endpoint, "time")
    await send(endpoint, "18:00")
    await send(endpoint, "yes")
    await send(endpoint, "contact")
    assert saved(sessions).awaiting_draft_change == "phone_number"
    await send(endpoint, "0909876543")
    draft = saved(sessions)
    assert draft.phase == ConversationPhase.CONFIRMING_ACTION
    assert draft.pending_action.arguments["bookingDate"] == day
    assert draft.pending_action.arguments["startTime"].startswith("18:00")
    assert draft.pending_action.arguments["numberOfPeople"] == 2
    assert draft.pending_action.arguments["phoneNumber"] == "0909876543"
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_stale_pending_create_is_rejected_before_flask_write():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    await ready_booking(endpoint)
    altered = saved(sessions)
    altered.booking_context.phone_number = "0909876543"
    sessions["s1"].conversation_state = altered.model_dump()
    reply = await send(endpoint, "yes")
    assert not reply.success
    assert saved(sessions).pending_action is None
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_vietnamese_edit_stays_vietnamese_through_clarification_and_summary():
    endpoint, sessions, slots, create = modification_journey([("17:00", 2)])
    slots.execute.return_value = staff_slots()
    await send(endpoint, "Tôi muốn đặt lịch massage cho 1 người ngày mai lúc 17 giờ 15 phút")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "có")
    await send(endpoint, "bất kỳ")
    await send(endpoint, "0901234567")
    assert sessions["s1"].context["locale"] == "vi"
    await endpoint.process_message(ChatRequest(
        session_id="s1", choice={"type": "confirmation", "action": "change"}
    ))
    offered = await send(endpoint, "đổi nhân viên")
    assert "nhân viên" in offered.message
    changed = await send(endpoint, "Nhân viên nữ")
    assert changed.phase == ConversationPhase.CONFIRMING_ACTION
    assert "Vui lòng xác nhận" in changed.message
    assert "Please confirm" not in changed.message
    create.execute.assert_not_awaited()
