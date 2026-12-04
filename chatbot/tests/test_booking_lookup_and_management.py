"""Tests for phone-verified booking lookup, selection, cancellation, rescheduling, and Vietnamese date filtering."""

from datetime import date, time, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from chatbot.app.chat_endpoint import ChatRequest
from chatbot.conversation.booking_details import local_today, parse_date_expression
from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.gateway.errors import ChatbotError, ChatbotErrorCode
from chatbot.models import (
    BookingInfo,
    BookingService,
    CancelBookingRequest,
    CancelBookingResponse,
    LookupBookingResponse,
    ModifyBookingRequest,
    ModifyBookingResponse,
    SearchAvailableSlotsResponse,
    SlotInfo,
)
from chatbot.tests.test_customer_experience import setup_journey


def _make_booking(
    *,
    booking_id: int,
    booking_code: str,
    shop_name: str = "Shinjuku Store",
    phone: str = "0901234567",
    booking_date: date,
    start_time: time = time(10, 0),
    people: int = 1,
    status: str = "CONFIRMED",
    service_name: str = "Full Body Massage",
) -> BookingInfo:
    return BookingInfo(
        bookingId=booking_id,
        bookingCode=booking_code,
        shopId=1,
        shopName=shop_name,
        phoneNumber=phone,
        bookingDate=booking_date,
        startTime=start_time,
        numberOfPeople=people,
        status=status,
        services=[BookingService(personIndex=1, courseId=1, courseName=service_name)],
    )


def _setup_management_journey(bookings_by_phone: dict[str, list[BookingInfo]]):
    endpoint, sessions, _, _ = setup_journey([("10:00", 2)])
    state_bookings = {phone: list(items) for phone, items in bookings_by_phone.items()}

    def _post(path, json=None, headers=None):
        if path.endswith("/challenges"):
            return {"success": True, "data": {"delivery": "terminal"}}
        if path.endswith("/verifications"):
            phone = (json or {}).get("phoneNumber")
            code = (json or {}).get("code")
            if code != "654321":
                raise ChatbotError(ChatbotErrorCode.UNAUTHORIZED, "Invalid or expired verification code")
            return {"success": True, "data": {"accessToken": f"token-{phone}"}}
        raise AssertionError(f"Unexpected POST {path}")

    endpoint._http_client.post = AsyncMock(side_effect=_post)

    async def _lookup(request):
        expected_token = f"token-{request.phoneNumber}"
        if request.accessToken != expected_token:
            raise ChatbotError(ChatbotErrorCode.UNAUTHORIZED, "Token mismatch or expired")
        items = list(state_bookings.get(request.phoneNumber, []))
        if request.bookingCode:
            items = [b for b in items if b.bookingCode == request.bookingCode]
        if request.dateFrom:
            items = [b for b in items if b.bookingDate.isoformat() >= request.dateFrom]
        if request.dateTo:
            items = [b for b in items if b.bookingDate.isoformat() <= request.dateTo]
        return LookupBookingResponse(
            success=True,
            data=items,
            message="Success",
            pagination={"page": 1, "size": 20, "total": len(items), "totalPages": 1},
        )

    async def _cancel(request):
        for phone, items in state_bookings.items():
            for idx, b in enumerate(items):
                if b.bookingId == request.bookingId:
                    if request.accessToken != f"token-{phone}":
                        raise ChatbotError(ChatbotErrorCode.NOT_FOUND, "Booking not found")
                    items[idx] = b.model_copy(update={"status": "CANCELLED"})
                    return CancelBookingResponse(success=True, bookingId=b.bookingId, status="CANCELLED")
        raise ChatbotError(ChatbotErrorCode.NOT_FOUND, "Booking not found")

    async def _modify(request):
        for phone, items in state_bookings.items():
            for idx, b in enumerate(items):
                if b.bookingId == request.bookingId:
                    if request.accessToken != f"token-{phone}":
                        raise ChatbotError(ChatbotErrorCode.NOT_FOUND, "Booking not found")
                    updates = {}
                    if request.bookingDate:
                        updates["bookingDate"] = request.bookingDate
                    if request.startTime:
                        updates["startTime"] = request.startTime
                    items[idx] = b.model_copy(update=updates)
                    return ModifyBookingResponse(success=True, bookingId=b.bookingId, status="CONFIRMED")
        raise ChatbotError(ChatbotErrorCode.NOT_FOUND, "Booking not found")

    async def _booking_slots(request):
        return SearchAvailableSlotsResponse(
            success=True,
            message="Success",
            data=[
                SlotInfo(startTime=time(10, 0), endTime=time(11, 0), availableCapacity=2, availableTherapistIds=[1]),
                SlotInfo(startTime=time(14, 0), endTime=time(15, 0), availableCapacity=2, availableTherapistIds=[1]),
            ],
        )

    lookup_tool = MagicMock()
    lookup_tool.execute = AsyncMock(side_effect=_lookup)
    cancel_tool = MagicMock()
    cancel_tool.RequestModel = CancelBookingRequest
    cancel_tool.execute = AsyncMock(side_effect=_cancel)
    modify_tool = MagicMock()
    modify_tool.RequestModel = ModifyBookingRequest
    modify_tool.execute = AsyncMock(side_effect=_modify)
    booking_slots_tool = MagicMock()
    booking_slots_tool.execute = AsyncMock(side_effect=_booking_slots)

    original_get = endpoint._tool_registry.get.side_effect
    endpoint._tool_registry.get.side_effect = lambda name: {
        "lookupBooking": lookup_tool,
        "cancelBooking": cancel_tool,
        "modifyBooking": modify_tool,
        "searchBookingSlots": booking_slots_tool,
    }.get(name) or original_get(name)

    return endpoint, sessions, state_bookings, lookup_tool, cancel_tool, modify_tool


@pytest.mark.asyncio
async def test_1_single_eligible_booking_auto_retrieved_and_cancelled_without_booking_id():
    day = local_today() + timedelta(days=3)
    b1 = _make_booking(booking_id=101, booking_code="BK202612070001", booking_date=day)
    endpoint, sessions, _, lookup_tool, cancel_tool, _ = _setup_management_journey({"0901234567": [b1]})

    ask_phone = await endpoint.process_message(ChatRequest(message="I want to cancel my booking", session_id="s1"))
    assert "phone number" in ask_phone.message.lower()
    assert "booking code" not in ask_phone.message.lower()
    assert "booking id" not in ask_phone.message.lower()

    otp_prompt = await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    assert "verification code" in otp_prompt.message.lower()

    confirm_prompt = await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))
    assert confirm_prompt.phase == ConversationPhase.CONFIRMING_ACTION
    assert "Shinjuku Store" in confirm_prompt.message
    assert "Full Body Massage" in confirm_prompt.message
    assert "Cancellation policy" in confirm_prompt.message
    assert cancel_tool.execute.await_count == 0
    assert lookup_tool.execute.await_args.args[0].bookingCode is None

    done = await endpoint.process_message(ChatRequest(message="yes", session_id="s1"))
    assert done.phase == ConversationPhase.ACTION_COMPLETE
    assert cancel_tool.execute.await_count == 1
    assert cancel_tool.execute.await_args.args[0].bookingId == 101


@pytest.mark.asyncio
async def test_2_multiple_bookings_display_structured_choices_and_select_without_typing_id():
    d1 = local_today() + timedelta(days=2)
    d2 = local_today() + timedelta(days=4)
    b1 = _make_booking(
        booking_id=201, booking_code="BK202612060001", shop_name="Shinjuku Store",
        booking_date=d1, start_time=time(10, 0), people=1, status="CONFIRMED", service_name="Full Body Massage",
    )
    b2 = _make_booking(
        booking_id=202, booking_code="BK202612080002", shop_name="Ginza Spa",
        booking_date=d2, start_time=time(15, 30), people=2, status="Booked", service_name="Hot Stone Therapy",
    )
    endpoint, sessions, _, _, cancel_tool, _ = _setup_management_journey({"0901234567": [b1, b2]})

    await endpoint.process_message(ChatRequest(message="Cancel my booking", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    choices_resp = await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))

    assert choices_resp.phase == ConversationPhase.LOOKING_UP_BOOKING
    assert "Shinjuku Store" in choices_resp.message
    assert "Ginza Spa" in choices_resp.message
    assert "Full Body Massage" in choices_resp.message
    assert "Hot Stone Therapy" in choices_resp.message
    assert "2 guests" in choices_resp.message
    assert len(choices_resp.choices) == 2
    assert choices_resp.choices[0].type == "booking"
    assert choices_resp.choices[0].bookingId == 201
    assert choices_resp.choices[1].bookingId == 202

    # Select via BookingChoice (internal bookingId)
    confirm_prompt = await endpoint.process_message(
        ChatRequest(choice={"type": "booking", "bookingId": 202}, session_id="s1")
    )
    assert confirm_prompt.phase == ConversationPhase.CONFIRMING_ACTION
    assert "Ginza Spa" in confirm_prompt.message
    done = await endpoint.process_message(ChatRequest(message="yes", session_id="s1"))
    assert done.phase == ConversationPhase.ACTION_COMPLETE
    assert cancel_tool.execute.await_args.args[0].bookingId == 202


@pytest.mark.asyncio
async def test_3_and_4_consecutive_cancel_then_modify_then_cancel_preserve_otp_and_find_other_bookings():
    d1 = local_today() + timedelta(days=2)
    d2 = local_today() + timedelta(days=5)
    b1 = _make_booking(booking_id=301, booking_code="BK202612060001", booking_date=d1, start_time=time(10, 0))
    b2 = _make_booking(booking_id=302, booking_code="BK202612090002", booking_date=d2, start_time=time(11, 0))
    endpoint, sessions, _, _, cancel_tool, modify_tool = _setup_management_journey({"0901234567": [b1, b2]})

    # Even if completed_booking was set from an earlier booking in the same session, it must NOT break lookup!
    await endpoint.process_message(ChatRequest(message="Cancel my booking", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    listed = await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))
    assert len(listed.choices) == 2

    # Cancel option 1
    await endpoint.process_message(ChatRequest(message="1", session_id="s1"))
    cancelled = await endpoint.process_message(ChatRequest(message="yes", session_id="s1"))
    assert cancelled.phase == ConversationPhase.ACTION_COMPLETE
    assert cancel_tool.execute.await_count == 1

    # Consecutive operation: modify another appointment WITHOUT re-asking OTP or booking ID!
    modify_resp = await endpoint.process_message(ChatRequest(message="I want to modify another appointment", session_id="s1"))
    assert "verification code" not in modify_resp.message.lower()
    assert "BK202612090002" in modify_resp.message
    assert "What would you like to change" in modify_resp.message

    # Reschedule to 14:00
    confirm_mod = await endpoint.process_message(ChatRequest(message="14:00", session_id="s1"))
    assert confirm_mod.phase == ConversationPhase.CONFIRMING_ACTION
    modified = await endpoint.process_message(ChatRequest(message="yes", session_id="s1"))
    assert modified.phase == ConversationPhase.ACTION_COMPLETE
    assert modify_tool.execute.await_count == 1
    assert modify_tool.execute.await_args.args[0].bookingId == 302

    # Consecutive operation 3: cancel the remaining appointment without re-verifying OTP
    cancel_second = await endpoint.process_message(ChatRequest(message="Cancel my booking", session_id="s1"))
    assert cancel_second.phase == ConversationPhase.CONFIRMING_ACTION
    assert "verification code" not in cancel_second.message.lower()


@pytest.mark.asyncio
async def test_5_expired_verification_session_requires_fresh_otp():
    day = local_today() + timedelta(days=3)
    b1 = _make_booking(booking_id=401, booking_code="BK202612070001", booking_date=day)
    endpoint, sessions, _, _, _, _ = _setup_management_journey({"0901234567": [b1]})

    await endpoint.process_message(ChatRequest(message="Cancel my booking", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))

    # Simulate 31 minutes elapsed -> session verification expired
    state = ConversationState.model_validate(sessions["s1"].conversation_state)
    state.lookup_access_verified_at -= 1860
    sessions["s1"].conversation_state = state.model_dump()

    next_req = await endpoint.process_message(ChatRequest(message="Cancel my booking", session_id="s1"))
    assert "verification code" in next_req.message.lower()
    restored = ConversationState.model_validate(sessions["s1"].conversation_state)
    assert restored.lookup_access_token is None


@pytest.mark.asyncio
async def test_6_different_phone_number_requires_new_otp():
    day = local_today() + timedelta(days=3)
    b1 = _make_booking(booking_id=501, booking_code="BK202612070001", phone="0901234567", booking_date=day)
    b2 = _make_booking(booking_id=502, booking_code="BK202612070002", phone="0987654321", booking_date=day)
    endpoint, _, _, _, _, _ = _setup_management_journey({"0901234567": [b1], "0987654321": [b2]})

    await endpoint.process_message(ChatRequest(message="Cancel my booking", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))

    # Switch to a different phone number -> must require fresh OTP
    other_phone = await endpoint.process_message(ChatRequest(message="Check booking for 0987654321", session_id="s1"))
    assert "verification code" in other_phone.message.lower()


@pytest.mark.asyncio
async def test_7_and_10_cannot_access_other_customer_booking_and_ownership_revalidated():
    day = local_today() + timedelta(days=3)
    b_other = _make_booking(booking_id=601, booking_code="BK202612079999", phone="0987654321", booking_date=day)
    b_mine = _make_booking(booking_id=602, booking_code="BK202612070002", phone="0901234567", booking_date=day)
    endpoint, sessions, _, _, cancel_tool, _ = _setup_management_journey({
        "0901234567": [b_mine],
        "0987654321": [b_other],
    })

    await endpoint.process_message(ChatRequest(message="Cancel my booking BK202612079999", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    denied = await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))
    assert "couldn't find" in denied.message.lower()
    assert cancel_tool.execute.await_count == 0

    # Even if a tampered BookingChoice for bookingId=601 is sent, it is rejected
    await endpoint.process_message(ChatRequest(message="Cancel my booking", session_id="s1"))
    tampered = await endpoint.process_message(ChatRequest(choice={"type": "booking", "bookingId": 601}, session_id="s1"))
    assert not tampered.success
    assert cancel_tool.execute.await_count == 0


@pytest.mark.asyncio
async def test_8_and_9_no_eligible_bookings_and_cancelled_completed_excluded():
    day = local_today() + timedelta(days=3)
    cancelled_b = _make_booking(booking_id=701, booking_code="BK202612070001", booking_date=day, status="CANCELLED")
    completed_b = _make_booking(booking_id=702, booking_code="BK202612070002", booking_date=day, status="COMPLETED")
    active_b = _make_booking(booking_id=703, booking_code="BK202612070003", booking_date=day, status="CONFIRMED")

    # Case 8: 0 eligible bookings (only cancelled & completed exist)
    endpoint_empty, _, _, _, _, _ = _setup_management_journey({"0901234567": [cancelled_b, completed_b]})
    await endpoint_empty.process_message(ChatRequest(message="Cancel my booking", session_id="s1"))
    await endpoint_empty.process_message(ChatRequest(message="0901234567", session_id="s1"))
    none_resp = await endpoint_empty.process_message(ChatRequest(message="654321", session_id="s1"))
    assert "couldn't find any eligible bookings" in none_resp.message.lower()

    # Case 9: 1 active + 1 cancelled + 1 completed -> only the 1 active booking is actionable
    endpoint_mixed, _, _, _, _, _ = _setup_management_journey({"0901234567": [cancelled_b, completed_b, active_b]})
    await endpoint_mixed.process_message(ChatRequest(message="Cancel my booking", session_id="s1"))
    await endpoint_mixed.process_message(ChatRequest(message="0901234567", session_id="s1"))
    only_active = await endpoint_mixed.process_message(ChatRequest(message="654321", session_id="s1"))
    assert only_active.phase == ConversationPhase.CONFIRMING_ACTION
    assert "BK202612070003" in only_active.message


def test_vietnamese_natural_language_date_parsing_asia_ho_chi_minh():
    # Reference date: Friday 2026-12-04 in Asia/Ho_Chi_Minh
    ref = date(2026, 12, 4)
    assert parse_date_expression("Hôm nay", today=ref)["date"] == "2026-12-04"
    assert parse_date_expression("Ngày mai", today=ref)["date"] == "2026-12-05"
    assert parse_date_expression("Ngày 10/12", today=ref)["date"] == "2026-12-10"
    assert parse_date_expression("Thứ Hai tuần sau", today=ref)["date"] == "2026-12-07"
    assert parse_date_expression("Lịch ngày 06 tháng 12", today=ref)["date"] == "2026-12-06"
    # Yearless date in the past rolls to next year by default
    parsed_past = parse_date_expression("Ngày 01/12", today=ref)
    assert parsed_past["date"] == "2027-01-12" or parsed_past["date"] == "2027-12-01"
    assert parsed_past["date"] == "2027-12-01"
    assert parsed_past["year_specified"] is False


@pytest.mark.asyncio
async def test_vietnamese_date_filtering_replacement_and_empty_date_prompt():
    today = local_today()
    tomorrow = today + timedelta(days=1)
    other_day = today + timedelta(days=6)
    b_today = _make_booking(booking_id=801, booking_code="BK202612040001", booking_date=today, start_time=time(10, 0))
    b_tomorrow = _make_booking(booking_id=802, booking_code="BK202612050002", booking_date=tomorrow, start_time=time(14, 0))
    b_other = _make_booking(booking_id=803, booking_code="BK202612100003", booking_date=other_day, start_time=time(16, 0))
    endpoint, sessions, _, _, cancel_tool, _ = _setup_management_journey({"0901234567": [b_today, b_tomorrow, b_other]})

    # Ask to cancel for a date with no bookings (e.g. today + 3 days)
    empty_day = today + timedelta(days=3)
    await endpoint.process_message(ChatRequest(message=f"Hủy lịch ngày {empty_day.strftime('%d/%m')}", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    no_match = await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))
    assert empty_day.isoformat() in no_match.message
    assert "ngày khác" in no_match.message.lower()

    # Change requested date to "Ngày mai" -> replaces previous date filter without re-asking OTP!
    tomorrow_resp = await endpoint.process_message(ChatRequest(message="Ngày mai", session_id="s1"))
    assert "verification code" not in tomorrow_resp.message.lower()
    assert tomorrow_resp.phase == ConversationPhase.CONFIRMING_ACTION
    assert "BK202612050002" in tomorrow_resp.message

    # Confirm cancellation
    done = await endpoint.process_message(ChatRequest(message="có", session_id="s1"))
    assert done.phase == ConversationPhase.ACTION_COMPLETE
    assert cancel_tool.execute.await_args.args[0].bookingId == 802


@pytest.mark.asyncio
async def test_yearless_date_disambiguation_asks_clarification_when_multiple_years_match():
    b_2026 = _make_booking(booking_id=901, booking_code="BK202612100001", booking_date=date(2026, 12, 10))
    b_2027 = _make_booking(booking_id=902, booking_code="BK202712100002", booking_date=date(2027, 12, 10))
    endpoint, _, _, _, _, _ = _setup_management_journey({"0901234567": [b_2026, b_2027]})

    await endpoint.process_message(ChatRequest(message="Hủy lịch ngày 10/12", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    clarify = await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))
    assert "2026-12-10" in clarify.message
    assert "2027-12-10" in clarify.message


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "phrase",
    [
        "Tôi muốn đổi thông tin lịch hẹn",
        "Tôi muốn đổi lịch hẹn",
        "Tôi muốn thay đổi giờ massage",
        "Tôi muốn chuyển lịch sang ngày khác",
    ],
)
async def test_vietnamese_modification_intents_enter_management_flow(phrase: str):
    day = local_today() + timedelta(days=3)
    b1 = _make_booking(booking_id=1001, booking_code="BK202612070001", booking_date=day)
    endpoint, sessions, _, _, _, _ = _setup_management_journey({"0901234567": [b1]})

    resp = await endpoint.process_message(ChatRequest(message=phrase, session_id="s1"))
    state = ConversationState.model_validate(sessions["s1"].conversation_state)
    assert state.management_action == "modify"
    assert state.phase == ConversationPhase.LOOKING_UP_BOOKING
    assert "số điện thoại" in resp.message.lower()


@pytest.mark.asyncio
async def test_lookup_excludes_past_shows_concise_nearest_5_and_distinguishes_packages():
    today = local_today()
    past_b = _make_booking(booking_id=1100, booking_code="BK202611010000", booking_date=today - timedelta(days=5))
    # Two distinct bookings at same branch/date/time: one standalone, one recurring package session
    standalone = _make_booking(
        booking_id=1101, booking_code="BK202612060001", shop_name="An Nhiên - Bến Thành",
        booking_date=today + timedelta(days=1), start_time=time(14, 0),
    )
    pkg_session = _make_booking(
        booking_id=1102, booking_code="BK202612060002", shop_name="An Nhiên - Bến Thành",
        booking_date=today + timedelta(days=1), start_time=time(14, 0),
    ).model_copy(update={"packageId": 55, "packageKind": "daily"})
    extra = [
        _make_booking(
            booking_id=1103 + idx,
            booking_code=f"BK2026121{idx}000{idx}",
            booking_date=today + timedelta(days=2 + idx),
        )
        for idx in range(6)
    ]
    endpoint, _, _, _, cancel_tool, _ = _setup_management_journey({
        "0901234567": [past_b, standalone, pkg_session, *extra]
    })

    await endpoint.process_message(ChatRequest(message="Hủy lịch hẹn", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    listed = await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))

    # Past booking excluded (8 eligible total), concise list shows nearest 5, both 1101 and 1102 kept!
    assert len(listed.choices) == 5
    assert past_b.bookingCode not in listed.message
    assert standalone.bookingCode in listed.message
    assert pkg_session.bookingCode in listed.message
    assert any(c.packageId == 55 for c in listed.choices)

    # Filter by "ngày mai" shows both appointments on tomorrow, select package session 1102
    tomorrow_resp = await endpoint.process_message(ChatRequest(message="ngày mai", session_id="s1"))
    assert len(tomorrow_resp.choices) == 2

    confirm_prompt = await endpoint.process_message(
        ChatRequest(choice={"type": "booking", "bookingId": 1102}, session_id="s1")
    )
    assert confirm_prompt.phase == ConversationPhase.CONFIRMING_ACTION
    assert any(c.type == "confirmation" and c.action == "confirm" for c in confirm_prompt.choices)
    assert "package" in confirm_prompt.message.lower()

    done = await endpoint.process_message(
        ChatRequest(choice={"type": "confirmation", "action": "confirm"}, session_id="s1")
    )
    assert done.phase == ConversationPhase.ACTION_COMPLETE
    assert cancel_tool.execute.await_args.args[0].bookingId == 1102


@pytest.mark.asyncio
async def test_backend_422_cancellation_error_preserves_state_and_returns_vietnamese():
    day = local_today() + timedelta(days=1)
    b1 = _make_booking(booking_id=1201, booking_code="BK202612060001", shop_name="An Nhiên - Bến Thành", booking_date=day)
    endpoint, sessions, _, _, cancel_tool, _ = _setup_management_journey({"0901234567": [b1]})
    cancel_tool.execute = AsyncMock(
        side_effect=ChatbotError(ChatbotErrorCode.BUSINESS_RULE_VIOLATION, "Only pending or confirmed bookings can be cancelled")
    )

    await endpoint.process_message(ChatRequest(message="Tôi muốn hủy lịch hẹn", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    confirm_prompt = await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))
    assert confirm_prompt.phase == ConversationPhase.CONFIRMING_ACTION

    failed = await endpoint.process_message(ChatRequest(message="có", session_id="s1"))
    assert not failed.success
    assert "không thể hủy lịch hẹn" in failed.message.lower()
    assert "traceback" not in failed.message.lower()
    state = ConversationState.model_validate(sessions["s1"].conversation_state)
    assert state.management_booking_id == 1201
    assert state.lookup_access_token is not None

