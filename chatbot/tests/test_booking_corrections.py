"""Customer corrections at the persisted chat boundary."""

from datetime import date, time
from unittest.mock import AsyncMock

import pytest

from chatbot.app.chat_endpoint import ChatRequest
from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.models import CourseInfo, SearchCoursesResponse, ShopInfo
from chatbot.gateway.errors import GatewayTimeoutError
from chatbot.tests.test_shop_selection_flow import make_endpoint
from chatbot.tests.test_customer_experience import setup_journey, saved, send
from chatbot.tests.test_preference_slot_flow import make_endpoint as make_staff_endpoint, therapist_slot_response, send as staff_send, saved_state as staff_saved


SHOPS = [
    ShopInfo(shopId=1, shopName="An Nhiên Bến Thành", address="Q1", phoneNumber="1",
             status="Open", openTime=time(9), closeTime=time(21)),
    ShopInfo(shopId=2, shopName="An Nhiên Thảo Điền", address="Q2", phoneNumber="2",
             status="Open", openTime=time(9), closeTime=time(21)),
]


@pytest.fixture
def december_second(monkeypatch):
    """Pin the customer's December 3/4 repro independent of test run date."""
    today = lambda *_args, **_kwargs: date(2026, 12, 2)
    monkeypatch.setattr("chatbot.conversation.booking_details.local_today", today)
    monkeypatch.setattr("chatbot.app.chat_endpoint.local_today", today)
    monkeypatch.setattr("chatbot.conversation.inquiries.local_today", today)


def setup():
    sessions = {}
    endpoint, tools = make_endpoint(sessions, shops=SHOPS)
    catalogs = {
        1: [CourseInfo(courseId=10, courseName="Massage toàn thân", courseType="main",
                       duration=60, price=500000, status="Active")],
        2: [CourseInfo(courseId=20, courseName="Massage chân", courseType="main",
                       duration=30, price=200000, status="Active")],
    }

    async def courses(request):
        return SearchCoursesResponse(success=True, data=catalogs[request.shopId], message="Success")

    tools.get("searchCourses").execute = AsyncMock(side_effect=courses)
    return endpoint, sessions, tools


async def say(endpoint, message):
    response = await endpoint.process_message(ChatRequest(message=message, session_id="s1"))
    if response.booking_progress and response.booking_progress["stage"] == "service" and any(
        choice.type == "service_confirmation" for choice in response.choices
    ):
        return await endpoint.process_message(ChatRequest(
            choice={"type": "service_confirmation"}, session_id="s1"))
    return response


def state(sessions):
    return ConversationState.model_validate(sessions["s1"].conversation_state)


@pytest.mark.asyncio
async def test_vietnamese_catalog_question_is_read_only():
    endpoint, sessions, tools = setup()
    response = await say(endpoint, "Có dịch vụ gì ở chi nhánh An Nhiên Bến Thành?")
    assert "Massage toàn thân" in response.message
    assert "60 phút: 500,000" in response.message
    assert state(sessions).booking_context.shop_id is None
    assert tools.get("searchCourses").execute.await_args.args[0].shopId == 1


@pytest.mark.asyncio
async def test_complete_branch_change_resolves_target_and_catalog():
    endpoint, sessions, tools = setup()
    await say(endpoint, "Đặt lịch massage ở An Nhiên Bến Thành ngày mai cho 2 người")
    response = await say(endpoint, "Đổi chi nhánh sang An Nhiên Thảo Điền")
    draft = state(sessions).booking_context
    assert response.phase == ConversationPhase.SEARCHING_COURSES
    assert draft.shop_id == 2
    assert draft.number_of_people == 2
    assert any(choice.courseName == "Massage chân" for choice in response.choices)
    assert "Branch changed" not in response.message
    assert tools.get("searchCourses").execute.await_args.args[0].shopId == 2


@pytest.mark.asyncio
async def test_date_correction_and_incomplete_guest_count_do_not_reuse_old_confirmation(december_second):
    endpoint, sessions, _ = setup()
    await say(endpoint, "Đặt lịch ở An Nhiên Bến Thành ngày mai cho 2 người")
    await say(endpoint, "Massage toàn thân")
    before = state(sessions).booking_context.date
    changed = await say(endpoint, "Đổi ngày 4/12")
    assert state(sessions).booking_context.date != before
    assert state(sessions).booking_context.date.endswith("-12-04")
    assert changed.phase != ConversationPhase.CONFIRMING_ACTION
    missing = await say(endpoint, "Đổi số khách")
    assert "người" in missing.message
    assert state(sessions).booking_context.number_of_people == 2


@pytest.mark.asyncio
async def test_branch_name_alone_and_location_suffix_change_branch():
    endpoint, sessions, _ = setup()
    await say(endpoint, "Đặt lịch ở An Nhiên Bến Thành")
    changed = await say(endpoint, "Thảo Điền")
    assert changed.phase == ConversationPhase.SEARCHING_COURSES
    assert state(sessions).booking_context.shop_id == 2


@pytest.mark.asyncio
async def test_failed_branch_catalog_lookup_keeps_prior_details():
    endpoint, sessions, tools = setup()
    await say(endpoint, "Đặt lịch ở An Nhiên Bến Thành ngày mai cho 2 người")
    before = state(sessions).booking_context.model_dump()
    tools.get("searchCourses").execute.side_effect = ValueError("down")
    failed = await say(endpoint, "Đổi sang An Nhiên Thảo Điền")
    assert not failed.success
    assert state(sessions).booking_context.model_dump() == before
    assert state(sessions).latest_change_status == "failed"
    assert "unchanged" in failed.message or "không thay đổi" in failed.message


@pytest.mark.asyncio
async def test_correction_at_confirmation_rechecks_and_replaces_pending_create(december_second):
    endpoint, sessions, slots, create = setup_journey([("17:00", 2), ("16:00", 2)])
    await send(endpoint, "Book a massage for 2 people tomorrow at 17:00 for 15m")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    assert saved(sessions).pending_action is not None
    changed = await send(endpoint, "Change date to 4/12")
    assert saved(sessions).booking_context.date.endswith("-12-04")
    assert saved(sessions).latest_change_status == "applied"
    assert saved(sessions).pending_action is None
    assert slots.execute.await_args.args[0].date.isoformat().endswith("-12-04")
    assert changed.phase == ConversationPhase.SEARCHING_SLOTS
    create.execute.assert_not_awaited()
    summary = await send(endpoint, "yes")
    assert "12-04" in summary.message
    create.execute.assert_not_awaited()
    await send(endpoint, "yes")
    assert create.execute.await_args.args[0].bookingDate.isoformat().endswith("-12-04")


@pytest.mark.asyncio
async def test_incomplete_correction_blocks_old_confirmation_and_applies_followup():
    endpoint, sessions, slots, create = setup_journey([("17:00", 2), ("16:00", 2)])
    await send(endpoint, "Book a massage for 2 people tomorrow at 17:00 for 15m")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    asked = await send(endpoint, "Change number of guests")
    assert "how many people" in asked.message.lower()
    assert saved(sessions).pending_action is None
    create.execute.assert_not_awaited()
    await send(endpoint, "yes")
    create.execute.assert_not_awaited()
    changed = await send(endpoint, "3")
    assert saved(sessions).booking_context.number_of_people == 3
    assert slots.execute.await_args.args[0].numberOfPeople == 3
    assert changed.phase == ConversationPhase.SEARCHING_SLOTS
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_time_and_service_corrections_keep_confirmation_closed():
    endpoint, sessions, _, create = setup_journey([("17:00", 2), ("16:00", 2)])
    await send(endpoint, "Book a massage for 2 people tomorrow at 17:00 for 15m")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    changed_time = await send(endpoint, "Change time to 16:00")
    assert saved(sessions).booking_context.start_time == "16:00"
    assert changed_time.phase == ConversationPhase.SEARCHING_SLOTS
    assert saved(sessions).pending_action is None
    changed_service = await send(endpoint, "Change service to Dry Head Spa")
    assert saved(sessions).booking_context.course_name == "Dry Head Spa"
    assert changed_service.phase != ConversationPhase.CONFIRMING_ACTION
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_vietnamese_service_question_during_booking_preserves_draft():
    endpoint, sessions, tools = setup()
    await say(endpoint, "Đặt lịch ở An Nhiên Bến Thành ngày mai cho 2 người")
    before = state(sessions).booking_context.model_dump()
    answer = await say(endpoint, "Chi nhánh An Nhiên Bến Thành có dịch vụ gì và giá bao nhiêu?")
    assert "Massage toàn thân" in answer.message
    assert "500" in answer.message
    assert " at An Nhiên" not in answer.message
    assert "What duration" not in answer.message
    assert state(sessions).booking_context.model_dump() == before
    assert tools.get("searchCourses").execute.await_args.args[0].shopId == 1


@pytest.mark.asyncio
async def test_group_change_rechecks_capacity_and_clears_staff_preference():
    endpoint, sessions, slots, create = setup_journey([("17:00", 3)])
    await send(endpoint, "Book a massage for 2 people tomorrow at 17:00 for 15m")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    revised = await send(endpoint, "Change guests to 3 people")
    assert revised.phase == ConversationPhase.SEARCHING_SLOTS
    assert slots.execute.await_args.args[0].numberOfPeople == 3
    assert saved(sessions).booking_context.therapist_preference_type is None
    assert saved(sessions).pending_action is None
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_vietnamese_time_change_is_a_draft_edit_not_booking_lookup():
    endpoint, sessions, slots, create = setup_journey([("17:00", 2), ("16:00", 2)])
    await send(endpoint, "Book a massage for 2 people tomorrow at 17:00 for 15m")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    changed = await send(endpoint, "Đổi giờ sang 16:00")
    assert saved(sessions).booking_context.start_time == "16:00"
    assert changed.phase == ConversationPhase.SEARCHING_SLOTS
    assert slots.execute.await_args.args[0].date.isoformat() == saved(sessions).booking_context.date
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_availability_api_failure_rolls_back_requested_date_and_blocks_create(december_second):
    endpoint, sessions, slots, create = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage for 2 people tomorrow at 17:00 for 15m")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    old_date = saved(sessions).booking_context.date
    slots.execute.side_effect = GatewayTimeoutError()
    failed = await send(endpoint, "Change date to 4/12")
    assert not failed.success
    assert saved(sessions).booking_context.date == old_date
    assert saved(sessions).latest_change_status == "failed"
    assert saved(sessions).pending_action is None
    create.execute.assert_not_awaited()
    await send(endpoint, "yes")
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_compatible_branch_change_reprices_from_new_catalog():
    endpoint, sessions, tools = setup()

    async def courses(request):
        price = 500000 if request.shopId == 1 else 650000
        course_id = 10 if request.shopId == 1 else 30
        return SearchCoursesResponse(success=True, data=[CourseInfo(
            courseId=course_id, courseName="Massage toàn thân", courseType="main",
            duration=60, price=price, status="Active",
        )], message="Success")

    tools.get("searchCourses").execute.side_effect = courses
    await say(endpoint, "Đặt lịch ở An Nhiên Bến Thành ngày mai cho 2 người 60 phút lúc 16:00")
    before = state(sessions).booking_context
    assert before.course_id == 10
    changed = await say(endpoint, "Đổi chi nhánh sang An Nhiên Thảo Điền")
    draft = state(sessions).booking_context
    assert draft.shop_id == 2
    assert draft.course_id == 30
    assert draft.duration == 60
    assert draft.date == before.date
    assert draft.number_of_people == 2
    assert draft.selected_course_options[0]["price"] == 650000
    assert state(sessions).latest_change_status == "applied"
    assert changed.phase == ConversationPhase.SEARCHING_SLOTS


@pytest.mark.asyncio
async def test_duration_change_reprices_the_selected_course():
    endpoint, sessions, slots, create = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage for 2 people tomorrow at 17:00 for 15m")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    before = saved(sessions).booking_context.selected_course_options[0]
    assert before["duration"] == 15
    changed = await send(endpoint, "Change duration to 30 minutes")
    after = saved(sessions).booking_context.selected_course_options[0]
    assert changed.phase == ConversationPhase.SEARCHING_SLOTS
    assert after["duration"] == 30
    assert after["price"] == 3000
    assert slots.execute.await_args.args[0].duration == 30
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_invalid_duration_at_confirmation_cannot_submit_old_draft():
    endpoint, sessions, _, create = setup_journey([("17:00", 2)])
    await send(endpoint, "Book a massage for 2 people tomorrow at 17:00 for 15m")
    await send(endpoint, "Shinjuku Store")
    await send(endpoint, "Full Body Massage")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    assert saved(sessions).pending_action is not None
    rejected = await send(endpoint, "Change duration to 999 minutes")
    assert not rejected.success
    assert saved(sessions).latest_change_status == "failed"
    assert saved(sessions).pending_action is None
    await send(endpoint, "yes")
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_specific_therapist_change_rechecks_live_availability():
    endpoint, sessions, slots, create = make_staff_endpoint(therapist_slot_response())
    current = staff_saved(sessions)
    current.booking_context.number_of_people = 1
    sessions["s1"].conversation_state = current.model_dump()
    await staff_send(endpoint, "12:00")
    await staff_send(endpoint, "yes")
    await staff_send(endpoint, "any")
    changed = await staff_send(endpoint, "Change therapist to Aiko Tanaka")
    assert changed.phase == ConversationPhase.COLLECTING_PHONE
    assert staff_saved(sessions).booking_context.therapist_preference_type == "specific"
    assert staff_saved(sessions).booking_context.therapist_preference_value == 1
    assert staff_saved(sessions).latest_change_status == "applied"
    assert slots.execute.await_count >= 3
    create.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_date_without_value_then_followup_updates_only_date(december_second):
    endpoint, sessions, _ = setup()
    await say(endpoint, "Đặt lịch ở An Nhiên Bến Thành ngày mai cho 2 người")
    previous = state(sessions).booking_context.date
    question = await say(endpoint, "Đổi ngày")
    assert "ngày" in question.message
    assert state(sessions).booking_context.date == previous
    assert state(sessions).latest_change_status == "awaiting_value"
    await say(endpoint, "4/12")
    assert state(sessions).booking_context.date.endswith("-12-04")
    assert state(sessions).booking_context.number_of_people == 2
    assert state(sessions).latest_change_status == "applied"


@pytest.mark.asyncio
async def test_english_branch_change_then_vietnamese_course_change():
    endpoint, sessions, _ = setup()
    await say(endpoint, "Đặt lịch ở An Nhiên Bến Thành ngày mai cho 2 người")
    changed_branch = await say(endpoint, "Change my branch to Thao Dien")
    assert state(sessions).booking_context.shop_id == 2
    assert "Branch changed" in changed_branch.message
    changed_course = await say(endpoint, "Đổi dịch vụ sang massage chân")
    assert state(sessions).booking_context.course_id == 20
    assert "Đã đổi sang dịch vụ" in changed_course.message
    assert "What duration" not in changed_course.message
    assert "Available:" not in changed_course.message


@pytest.mark.asyncio
async def test_unknown_branch_does_not_replace_selected_branch():
    endpoint, sessions, _ = setup()
    await say(endpoint, "Đặt lịch ở An Nhiên Bến Thành ngày mai cho 2 người")
    old = state(sessions).booking_context.model_dump()
    reply = await say(endpoint, "Đổi chi nhánh sang Không Tồn Tại")
    assert not reply.success
    assert state(sessions).booking_context.model_dump() == old
    assert state(sessions).latest_change_status == "awaiting_value"


@pytest.mark.asyncio
async def test_guest_count_change_clears_named_therapist_before_group_recheck():
    endpoint, sessions, slots, create = make_staff_endpoint(therapist_slot_response())
    current = staff_saved(sessions)
    current.booking_context.number_of_people = 1
    sessions["s1"].conversation_state = current.model_dump()
    await staff_send(endpoint, "12:00")
    await staff_send(endpoint, "yes")
    await staff_send(endpoint, "Aiko Tanaka")
    assert staff_saved(sessions).booking_context.therapist_preference_type == "specific"
    changed = await staff_send(endpoint, "Change guests to 2 people")
    assert changed.phase == ConversationPhase.SEARCHING_SLOTS
    assert staff_saved(sessions).booking_context.therapist_preference_type is None
    assert staff_saved(sessions).booking_context.therapist_preference_value is None
    assert slots.execute.await_args.args[0].numberOfPeople == 2
    create.execute.assert_not_awaited()
