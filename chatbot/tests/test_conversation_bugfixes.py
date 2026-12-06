"""Regression tests for Vietnamese time parsing, NLU, filtering, state, and reset."""

from datetime import date, time, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.conversation.booking_details import (
    ambiguous_time_expression,
    extract_booking_details,
    extract_therapist_gender,
    local_today,
)
from chatbot.conversation.inquiries import classify_information
from chatbot.conversation.language import canonicalize_vietnamese, spoken_numbers_to_digits
from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.models import (
    CourseDuration,
    CourseInfo,
    GetTherapistProfileResponse,
    GetTherapistsResponse,
    ListTherapistsResponse,
    SearchAvailableSlotsResponse,
    SearchCoursesResponse,
    SearchShopsResponse,
    ShopInfo,
    SlotInfo,
    TherapistInfo,
    TherapistProfile,
)
from chatbot.models.intent import IntentType
from chatbot.session.store import RedisSessionStore, SessionData


def _make_registry():
    shops = [
        ShopInfo(shopId=1, shopName="Chi nhánh Thảo Điền", address="123 Thảo Điền", phoneNumber="0900000001", openTime="08:00", closeTime="22:00", status="active"),
        ShopInfo(shopId=2, shopName="Chi nhánh Quận 1", address="45 Lê Lợi", phoneNumber="0900000002", openTime="08:00", closeTime="22:00", status="active"),
    ]
    courses = [
        CourseInfo(
            courseId=10,
            courseName="Massage toàn thân",
            courseType="main",
            status="active",
            durations=[CourseDuration(duration=60, price=500000), CourseDuration(duration=90, price=700000)],
        ),
        CourseInfo(
            courseId=11,
            courseName="Massage chân",
            courseType="main",
            status="active",
            durations=[CourseDuration(duration=45, price=350000)],
        ),
        CourseInfo(
            courseId=20,
            courseName="Đá nóng bổ sung",
            courseType="addon",
            status="active",
            durations=[CourseDuration(duration=15, price=120000)],
        ),
    ]
    staff = [
        TherapistProfile(
            therapistId=101,
            name="Trương Khánh Linh",
            gender="Female",
            specialties="Massage toàn thân",
            courseIds=[10],
        ),
        TherapistProfile(
            therapistId=102,
            name="Trương Khánh Vy",
            gender="Female",
            specialties="Massage chân",
            courseIds=[11],
        ),
        TherapistProfile(
            therapistId=103,
            name="Nguyễn Văn Minh",
            gender="Male",
            specialties="Massage toàn thân",
            courseIds=[10],
        ),
    ]
    tomorrow = local_today() + timedelta(days=1)

    tools = {
        "searchShops": MagicMock(execute=AsyncMock(return_value=SearchShopsResponse(success=True, data=shops, message="OK"))),
        "searchCourses": MagicMock(execute=AsyncMock(return_value=SearchCoursesResponse(success=True, data=courses, message="OK"))),
        "listTherapists": MagicMock(execute=AsyncMock(return_value=ListTherapistsResponse(success=True, data=staff, message="OK"))),
        "getTherapistProfile": MagicMock(execute=AsyncMock(return_value=GetTherapistProfileResponse(success=True, data=staff[0], message="OK"))),
        "getTherapists": MagicMock(execute=AsyncMock(return_value=GetTherapistsResponse(
            success=True,
            data=[
                TherapistInfo(therapistId=101, name="Trương Khánh Linh", gender="Female", isAvailable=True),
                TherapistInfo(therapistId=102, name="Trương Khánh Vy", gender="Female", isAvailable=False),
            ],
            message="OK",
        ))),
        "searchAvailableSlots": MagicMock(execute=AsyncMock(return_value=SearchAvailableSlotsResponse(
            success=True,
            data=[
                SlotInfo(startTime=time(13, 0), endTime=time(14, 0), availableCapacity=1, availableTherapistIds=[101]),
                SlotInfo(startTime=time(15, 0), endTime=time(16, 0), availableCapacity=1, availableTherapistIds=[102]),
            ],
            therapists=[
                TherapistInfo(therapistId=101, name="Trương Khánh Linh", gender="Female"),
                TherapistInfo(therapistId=102, name="Trương Khánh Vy", gender="Female"),
            ],
            message="OK",
        ))),
    }
    registry = MagicMock()
    registry.has.side_effect = lambda name: name in tools
    registry.get.side_effect = lambda name: tools[name]
    return registry, tools, tomorrow


def _make_endpoint(registry):
    session = SessionData(session_id="test-session")
    store = MagicMock(spec=RedisSessionStore)
    store.get_session = AsyncMock(side_effect=[None, session, session, session, session, session])
    store.create_session = AsyncMock(return_value=session)
    store.save_session = AsyncMock()
    endpoint = ChatEndpoint(session_store=store, tool_registry=registry)
    endpoint._initialized = True
    return endpoint, session


@pytest.mark.parametrize("text, expected_time", [
    ("9h", "09:00"),
    ("9h30", "09:30"),
    ("12h", "12:00"),
    ("12 giờ trưa", "12:00"),
    ("12 giờ đêm", "00:00"),
    ("13h", "13:00"),
    ("1 giờ chiều", "13:00"),
    ("2 giờ chiều", "14:00"),
    ("7 giờ tối", "19:00"),
    ("8h15", "08:15"),
    ("Có nhân viên nữ nào rảnh ngày mai 12 giờ không?", "12:00"),
])
def test_vietnamese_time_parsing_cases(text: str, expected_time: str) -> None:
    normalized = canonicalize_vietnamese(spoken_numbers_to_digits(text))
    details = extract_booking_details(normalized)
    assert details.get("start_time") == expected_time


def test_ambiguous_bare_time_not_converted_to_midnight_or_1am() -> None:
    normalized = canonicalize_vietnamese(spoken_numbers_to_digits("1 giờ"))
    details = extract_booking_details(normalized)
    assert "start_time" not in details
    assert ambiguous_time_expression(normalized) is not None


def test_gender_extraction_does_not_false_positive_on_nam_years() -> None:
    assert extract_therapist_gender("Có nhân viên nữ nào rảnh ngày mai 12 giờ không?") == "Female"
    assert extract_therapist_gender("kỹ thuật viên nam") == "Male"
    assert extract_therapist_gender("5 năm kinh nghiệm") is None


@pytest.mark.asyncio
async def test_issue_a_booking_flow_preserves_all_context_and_preferred_therapist() -> None:
    registry, tools, tomorrow = _make_registry()
    endpoint, session = _make_endpoint(registry)

    r1 = await endpoint.process_message(ChatRequest(
        message="Tôi muốn đặt massage toàn thân 60 phút tại chi nhánh Thảo Điền cho 1 người, nhân viên Trương Khánh Linh vào lúc 13h, số điện thoại 0977777777.",
        session_id=session.session_id,
    ))
    assert r1.success
    ctx = session.conversation_state["booking_context"]
    assert ctx["shop_id"] == 1
    assert ctx["course_id"] == 10
    assert ctx["duration"] == 60
    assert ctx["number_of_people"] == 1
    assert ctx["start_time"] == "13:00"
    assert ctx["phone_number"] == "0977777777"
    assert ctx["therapist_preference_type"] == "specific"
    assert ctx["therapist_preference_value"] == 101
    assert ctx["preferred_therapist_name"] == "Trương Khánh Linh"
    assert ctx["therapist_availability_verified"] is False

    r2 = await endpoint.process_message(ChatRequest(message="xác nhận", session_id=session.session_id))
    assert r2.success
    assert "ngày" in r2.message.lower()

    r3 = await endpoint.process_message(ChatRequest(message="ngày mai", session_id=session.session_id))
    assert r3.success
    ctx3 = session.conversation_state["booking_context"]
    assert ctx3["date"] == tomorrow.isoformat()
    assert ctx3["phone_number"] == "0977777777"
    assert ctx3["therapist_preference_value"] == 101
    assert ctx3["therapist_availability_verified"] is True
    assert "13:00" in r3.message


@pytest.mark.asyncio
async def test_issue_b_late_arrival_question_does_not_dump_catalog() -> None:
    registry, tools, _ = _make_registry()
    endpoint, session = _make_endpoint(registry)
    msg = "Tôi đặt lịch lúc 9h, 9h30 tôi tới thì như thế nào?"
    assert classify_information(msg, ConversationState()) == IntentType.POLICY_FAQ

    r = await endpoint.process_message(ChatRequest(message=msg, session_id=session.session_id))
    assert r.success
    assert "Massage toàn thân" not in r.message
    assert "chi nhánh" in r.message.lower()
    tools["searchCourses"].execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_issue_c_and_d_12_gio_and_gender_filtering() -> None:
    registry, tools, tomorrow = _make_registry()
    endpoint, session = _make_endpoint(registry)

    r = await endpoint.process_message(ChatRequest(
        message="Có nhân viên nữ nào rảnh ngày mai 12 giờ không? chi nhánh Thảo Điền",
        session_id=session.session_id,
    ))
    assert r.success
    req = tools["getTherapists"].execute.call_args.args[0]
    assert req.startTime == time(12, 0)
    assert req.date == tomorrow
    assert req.gender == "Female"
    assert "Trương Khánh Linh" in r.message
    assert "Trương Khánh Vy" not in r.message
    assert "Nguyễn Văn Minh" not in r.message


@pytest.mark.asyncio
async def test_issue_e_qualification_filtering() -> None:
    registry, _, _ = _make_registry()
    endpoint, session = _make_endpoint(registry)

    r = await endpoint.process_message(ChatRequest(
        message="Nhân viên chuyên massage chân tại Thảo Điền có những ai?",
        session_id=session.session_id,
    ))
    assert r.success
    assert "Trương Khánh Vy" in r.message
    assert "Trương Khánh Linh" not in r.message
    assert "Nguyễn Văn Minh" not in r.message


@pytest.mark.asyncio
async def test_issue_f_staff_availability_uses_course_duration_and_returns_slots() -> None:
    registry, tools, tomorrow = _make_registry()
    endpoint, session = _make_endpoint(registry)

    r = await endpoint.process_message(ChatRequest(
        message="Nhân viên Trương Khánh Vy tại chi nhánh Thảo Điền rảnh giờ nào ngày mai?",
        session_id=session.session_id,
    ))
    assert r.success
    assert "15:00" in r.message
    assert tools["searchAvailableSlots"].execute.call_args.args[0].date == tomorrow


@pytest.mark.asyncio
async def test_issue_g_additional_services_excludes_main_services() -> None:
    registry, _, _ = _make_registry()
    endpoint, session = _make_endpoint(registry)

    r = await endpoint.process_message(ChatRequest(
        message="Có những dịch vụ bổ sung nào?",
        session_id=session.session_id,
    ))
    assert r.success
    assert "Đá nóng bổ sung" in r.message
    assert "Massage toàn thân" not in r.message


@pytest.mark.asyncio
async def test_issue_h_vietnamese_reset_clears_booking_state_before_inquiry() -> None:
    registry, _, _ = _make_registry()
    endpoint, session = _make_endpoint(registry)

    await endpoint.process_message(ChatRequest(
        message="Tôi muốn đặt massage toàn thân 60 phút tại Thảo Điền",
        session_id=session.session_id,
    ))
    assert session.conversation_state["booking_context"]["course_id"] == 10

    r_reset = await endpoint.process_message(ChatRequest(
        message="làm lại từ đầu",
        session_id=session.session_id,
    ))
    assert r_reset.phase == ConversationPhase.GREETING
    assert session.conversation_state["booking_context"]["course_id"] is None
    assert session.conversation_state["booking_context"]["shop_id"] is None

    r_info = await endpoint.process_message(ChatRequest(
        message="Tôi đặt lịch lúc 9h, 9h30 tôi tới thì như thế nào?",
        session_id=session.session_id,
    ))
    assert r_info.phase == ConversationPhase.GREETING
    assert "chi nhánh" in r_info.message.lower()
