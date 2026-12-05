"""Chatbot requests exercised against the real Flask booking routes."""

import json
import os
from datetime import datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from app.extensions import db
from app.models import Booking, Course
from app.services import booking_access
from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.app.config import Settings
from chatbot.conversation.draft_changes import bare_change_field, correction_field
from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.gateway.client import HTTPClient
from chatbot.session.store import RedisSessionStore, SessionData
from chatbot.tools.registry import ToolRegistry
from chatbot.tools.search_tools import (
    LookupBookingTool, SearchAvailableSlotsTool, SearchBookingSlotsTool,
    SearchCoursesTool, SearchShopsTool,
)
from chatbot.tools.write_tools import CancelBookingTool, CreateBookingTool, ModifyBookingTool


class MemorySessions:
    def __init__(self):
        self.sessions = {}

    async def get_session(self, session_id):
        saved = self.sessions.get(session_id)
        return SessionData.model_validate_json(saved.model_dump_json()) if saved else None

    async def create_session(self, session_id, user_id=None):
        session = SessionData(session_id=session_id, user_id=user_id)
        await self.save_session(session)
        return session

    async def save_session(self, session):
        self.sessions[session.session_id] = SessionData.model_validate_json(session.model_dump_json())


def make_chat(app, session_store=None):
    calls = []

    def flask_transport(request):
        body = json.loads(request.content) if request.content else None
        response = app.test_client().open(
            request.url.path, method=request.method,
            query_string=request.url.query.decode(),
            json=body, headers=dict(request.headers),
        )
        calls.append((request.method, request.url.path, body, response.status_code))
        return httpx.Response(response.status_code, json=response.get_json())

    gateway = HTTPClient()
    gateway._client = httpx.AsyncClient(
        base_url="http://flask.test/api", transport=httpx.MockTransport(flask_transport),
    )
    registry = ToolRegistry()
    for name, tool in (
        ("searchShops", SearchShopsTool(gateway)),
        ("searchCourses", SearchCoursesTool(gateway)),
        ("searchAvailableSlots", SearchAvailableSlotsTool(gateway)),
        ("searchBookingSlots", SearchBookingSlotsTool(gateway)),
        ("lookupBooking", LookupBookingTool(gateway)),
        ("createBooking", CreateBookingTool(gateway)),
        ("modifyBooking", ModifyBookingTool(gateway)),
        ("cancelBooking", CancelBookingTool(gateway)),
    ):
        registry.register(name, tool)
    sessions = session_store if session_store is not None else MemorySessions()
    chat = ChatEndpoint(
        settings=Settings(openai_api_key=None), http_client=gateway,
        session_store=sessions, tool_registry=registry,
    )
    chat._initialized = True
    return chat, sessions, calls


async def send(chat, message, session="chat-contract"):
    response = await chat.process_message(ChatRequest(message=message, session_id=session))
    saved = await chat._session_store.get_session(session)
    state = ConversationState.model_validate(saved.conversation_state)
    if (state.awaiting_draft_change != "course"
            and not (bare_change_field(message) or correction_field(message))
            and response.booking_progress
            and response.booking_progress["stage"] == "service" and any(
        choice.type == "service_confirmation" for choice in response.choices
    )):
        return await chat.process_message(ChatRequest(
            choice={"type": "service_confirmation"}, session_id=session))
    return response


@pytest.mark.asyncio
@pytest.mark.parametrize("use_redis", [False, True])
async def test_exact_shinjuku_booking_recovers_from_error_and_creates_once(
    app, sample_shop, sample_courses, sample_therapists, use_redis,
):
    if use_redis and os.getenv("TA12_REDIS_FLASK") != "1":
        pytest.skip("requires a reachable, isolated Redis database")
    sample_shop.name = "Shinjuku Store"
    sample_courses[0].name = "Full Body Massage"
    db.session.commit()
    store = (RedisSessionStore(Settings(
        redis_url=os.getenv("TA12_REDIS_URL", "redis://127.0.0.1:6379/15"),
        openai_api_key=None,
    )) if use_redis else None)
    chat, sessions, calls = make_chat(app, store)
    session_id = str(uuid4()) if use_redis else "chat-contract"
    initial = SessionData(
        session_id=session_id,
        conversation_state=ConversationState(
            phase=ConversationPhase.ERROR,
            error_message="Invalid transition: select_shop from ConversationPhase.ERROR",
        ).model_dump(),
    )
    if use_redis:
        await sessions.save_session(initial)
    else:
        sessions.sessions[session_id] = initial

    requested = await send(chat, "Book Full Body Massage at Shinjuku Store on 2026-12-09 at 17:00 for 1 person, 60 minutes.", session_id)
    assert requested.phase == ConversationPhase.SEARCHING_SLOTS
    assert "17:00" in requested.message
    assert any(call[:2] == ("GET", "/api/shops") for call in calls)
    assert any(call[:2] == ("GET", "/api/shops/1/courses") for call in calls)
    assert any("available-slots" in call[1] and call[3] == 200 for call in calls)

    therapist = await send(chat, "yes", session_id)
    assert therapist.phase == ConversationPhase.SELECTING_THERAPIST
    phone = await send(chat, "no preference", session_id)
    assert phone.phase == ConversationPhase.COLLECTING_PHONE
    confirmation = await send(chat, "0901234567", session_id)
    assert confirmation.phase == ConversationPhase.CONFIRMING_ACTION
    assert Booking.query.count() == 0
    booked = await send(chat, "yes", session_id)
    assert booked.phase == ConversationPhase.BOOKING_COMPLETE
    booking = Booking.query.one()
    assert booking.shop_id == sample_shop.id
    assert [service.course_id for service in booking.services] == [sample_courses[0].id]
    assert booking.booking_date.isoformat() == "2026-12-09"
    assert booking.start_time.strftime("%H:%M") == "17:00"
    assert (datetime.combine(booking.booking_date, booking.end_time)
            - datetime.combine(booking.booking_date, booking.start_time)).total_seconds() == 3600
    assert booking.number_of_people == 1
    assert booking.status == "PENDING_PAYMENT"
    assert booked.booking_progress["active"] is False
    assert booking.booking_code in booked.message
    assert booked.data["invoiceUrl"] == f"/bookings/{booking.id}/pay"
    repeated = await send(chat, "yes", session_id)
    assert repeated.phase == ConversationPhase.BOOKING_COMPLETE
    assert Booking.query.count() == 1
    assert len([call for call in calls if call[:2] == ("POST", "/api/bookings")]) == 1
    if use_redis:
        persisted = ConversationState.model_validate((await sessions.get_session(session_id)).conversation_state)
        assert persisted.phase == ConversationPhase.BOOKING_COMPLETE
        assert persisted.booking_context.booking_code is None
        assert persisted.completed_booking.booking_code == booking.booking_code
        await sessions.delete_session(session_id)
        await sessions.close()


@pytest.mark.asyncio
async def test_real_redis_state_matches_flask_after_confirmed_create(
    app, sample_shop, sample_courses, sample_therapists, monkeypatch,
):
    if os.getenv("TA12_REDIS_FLASK") != "1":
        pytest.skip("requires a reachable, isolated Redis database")
    from app.services import booking_access

    redis_url = os.getenv("TA12_REDIS_URL", "redis://127.0.0.1:6379/15")
    captured_codes = []
    orig_deliver = booking_access._DELIVERY_PROVIDERS["terminal"]

    def capture_terminal(phone, code):
        captured_codes.append(code)
        orig_deliver(phone, code)

    monkeypatch.setitem(booking_access._DELIVERY_PROVIDERS, "terminal", capture_terminal)
    app.config["BOOKING_ACCESS_DELIVERY_PROVIDER"] = "terminal"
    app.config["BOOKING_ACCESS_RUNTIME_ENV"] = "development"
    app.config["BOOKING_ACCESS_REDIS_URL"] = redis_url
    app.debug = True

    settings = Settings(redis_url=redis_url, openai_api_key=None)
    sessions = RedisSessionStore(settings)
    chat, _, calls = make_chat(app, sessions)
    session_id = str(uuid4())
    booking_date = (datetime.utcnow().date() + timedelta(days=7)).isoformat()
    try:
        for message in (
            f"Book a massage for 1 person on {booking_date} at 10am",
            "Test Spa", "Full Body 60m", "yes", "no preference", "0901234567",
        ):
            reply = await send(chat, message, session_id)
        assert len(captured_codes) == 1
        # Verify bad OTP fails safely, then real OTP succeeds
        bad_otp = await send(chat, "000000", session_id)
        assert bad_otp.phase != ConversationPhase.CONFIRMING_ACTION
        reply = await send(chat, captured_codes[0], session_id)
        assert reply.phase == ConversationPhase.CONFIRMING_ACTION
        assert Booking.query.count() == 0
        stored = ConversationState(**(await sessions.get_session(session_id)).conversation_state)
        stored.assert_invariants()
        assert stored.pending_action is not None

        confirmed = await send(chat, "yes", session_id)
        assert confirmed.phase == ConversationPhase.BOOKING_COMPLETE
        booking = Booking.query.one()
        stored = ConversationState(**(await sessions.get_session(session_id)).conversation_state)
        stored.assert_invariants()
        assert stored.phase == ConversationPhase.BOOKING_COMPLETE
        assert stored.booking_context.booking_code is None
        assert stored.completed_booking.booking_code == booking.booking_code
        assert stored.pending_action is None and stored.last_write_status == "committed"
        assert len([call for call in calls if call[:2] == ("POST", "/api/bookings")]) == 1
        await sessions.delete_session(session_id)
        assert await sessions.get_session(session_id) is None
        assert Booking.query.count() == 1
    finally:
        await sessions.delete_session(session_id)
        await sessions.close()


@pytest.mark.asyncio
async def test_named_therapist_booking_reaches_flask_after_confirmation(
    app, sample_shop, sample_courses, sample_therapists,
):
    chat, sessions, calls = make_chat(app)
    booking_date = (datetime.utcnow().date() + timedelta(days=7)).isoformat()

    await send(chat, f"Book a massage for 1 person on {booking_date} at 10am")
    await send(chat, "Test Spa")
    offered = await send(chat, "Full Body 60m")
    assert "10:00" in offered.message
    choice = await send(chat, "yes")
    assert any(item.type == "staff" and item.label == "Therapist B" for item in choice.choices)
    await send(chat, "Therapist B")
    confirmation = await send(chat, "0901234567")
    assert confirmation.phase == ConversationPhase.CONFIRMING_ACTION
    assert "therapist" in confirmation.message.lower()
    rechoice = await send(chat, "change therapist")
    assert rechoice.phase == ConversationPhase.SELECTING_THERAPIST
    confirmation = await send(chat, "Therapist B")
    assert confirmation.phase == ConversationPhase.CONFIRMING_ACTION
    assert not [call for call in calls if call[:2] == ("POST", "/api/bookings")]

    booked = await send(chat, "yes")
    assert booked.phase == ConversationPhase.BOOKING_COMPLETE
    assert "Therapist B" in booked.message
    posts = [call for call in calls if call[:2] == ("POST", "/api/bookings")]
    assert len(posts) == 1 and posts[0][3] == 201
    payload = posts[0][2]
    assert payload["therapistPreferenceType"] == "specific"
    assert payload["therapistPreferenceValue"] == sample_therapists[1].id
    assert payload["selectedCourses"] == [
        {"courseId": sample_courses[0].id, "duration": 60, "price": 6000}
    ]
    assert Booking.query.one().therapist_id == sample_therapists[1].id


@pytest.mark.asyncio
async def test_vietnamese_confirmation_and_staff_preference_reach_flask(
    app, sample_shop, sample_courses, sample_therapists,
):
    chat, sessions, calls = make_chat(app)
    booking_date = (datetime.utcnow().date() + timedelta(days=7)).isoformat()

    await send(chat, f"Tôi muốn đặt lịch massage cho 1 người ngày {booking_date} lúc 10 giờ")
    await send(chat, "Test Spa")
    offered = await send(chat, "Full Body 60m")
    assert "10:00" in offered.message
    staff = await send(chat, "có")
    assert staff.phase == ConversationPhase.SELECTING_THERAPIST
    assert "nhân viên" in staff.message
    phone = await send(chat, "nữ")
    assert "số điện thoại" in phone.message
    confirmation = await send(chat, "0901234567")
    assert confirmation.phase == ConversationPhase.CONFIRMING_ACTION
    booked = await send(chat, "vâng")

    assert booked.phase == ConversationPhase.BOOKING_COMPLETE
    assert "giữ chỗ tạm thời" in booked.message
    posts = [call for call in calls if call[:2] == ("POST", "/api/bookings")]
    assert len(posts) == 1 and posts[0][3] == 201
    assert posts[0][2]["therapistPreferenceType"] == "gender"
    assert posts[0][2]["therapistPreferenceValue"] == "Female"
    assert sessions.sessions["chat-contract"].context["locale"] == "vi"
    assert Booking.query.one().therapist_id in {sample_therapists[0].id, sample_therapists[2].id}


@pytest.mark.asyncio
async def test_draft_service_then_staff_changes_create_latest_flask_booking(
    app, sample_shop, sample_courses, sample_therapists,
):
    chat, sessions, calls = make_chat(app)
    chat._rate_limiter.check = lambda _session_id: None
    booking_date = (datetime.utcnow().date() + timedelta(days=7)).isoformat()

    await send(chat, f"Book a massage for 1 person on {booking_date} at 10am")
    await send(chat, "Test Spa")
    await send(chat, "Full Body 60m")
    await send(chat, "yes")
    await send(chat, "any")
    assert (await send(chat, "0901234567")).phase == ConversationPhase.CONFIRMING_ACTION

    await chat.process_message(ChatRequest(
        session_id="chat-contract", choice={"type": "confirmation", "action": "change"},
    ))
    services = await send(chat, "dịch vụ")
    assert services.phase == ConversationPhase.SEARCHING_COURSES
    assert any(item.courseId == sample_courses[1].id for item in services.choices)
    assert Booking.query.count() == 0
    changed = await chat.process_message(ChatRequest(
        session_id="chat-contract", choice={"type": "service", "courseId": sample_courses[1].id,
                                             "duration": 30},
    ))
    assert changed.booking_progress["stage"] == "service"
    changed = await chat.process_message(ChatRequest(
        session_id="chat-contract", choice={"type": "service_confirmation"},
    ))
    assert changed.phase == ConversationPhase.SEARCHING_SLOTS
    assert any("available-slots" in path for _, path, _, _ in calls)
    assert (await send(chat, "yes")).phase == ConversationPhase.CONFIRMING_ACTION
    staff = await send(chat, "nhân viên")
    assert staff.phase == ConversationPhase.SELECTING_THERAPIST
    summary = await send(chat, "Nhân viên nữ")
    assert summary.phase == ConversationPhase.CONFIRMING_ACTION
    assert "Head Spa" in summary.message and "3,000" in summary.message
    assert Booking.query.count() == 0

    booked = await send(chat, "yes")
    assert booked.phase == ConversationPhase.BOOKING_COMPLETE
    posts = [call for call in calls if call[:2] == ("POST", "/api/bookings")]
    assert len(posts) == 1 and posts[0][3] == 201
    payload = posts[0][2]
    assert payload["services"] == [{"personIndex": 1, "courseId": sample_courses[1].id}]
    assert payload["selectedCourses"] == [{"courseId": sample_courses[1].id,
                                            "duration": 30, "price": 3000}]
    assert payload["therapistPreferenceType"] == "gender"
    assert payload["therapistPreferenceValue"] == "Female"
    assert Booking.query.one().services[0].course_id == sample_courses[1].id
    assert Booking.query.one().therapist_id in {sample_therapists[0].id, sample_therapists[2].id}


@pytest.mark.asyncio
async def test_verified_chat_edit_and_cancel_use_flask_ownership(
    app, sample_shop, sample_courses, sample_therapists, monkeypatch,
):
    from test_booking_access import FakeRedis

    redis = FakeRedis()
    sent_codes = []
    monkeypatch.setattr(booking_access, "_redis", lambda: redis)
    monkeypatch.setattr(booking_access, "_deliver_code", lambda phone, code: sent_codes.append(code) or "fake")
    chat, _, calls = make_chat(app)
    booking_date = (datetime.utcnow().date() + timedelta(days=7)).isoformat()
    created = app.test_client().post("/api/bookings", json={
        "phoneNumber": "0901234567", "shopId": sample_shop.id,
        "bookingDate": booking_date, "startTime": "10:00", "duration": 60,
        "numberOfPeople": 1, "courseId": sample_courses[0].id,
    }).get_json()["data"]
    assert app.test_client().post(
        f"/api/bookings/{created['bookingId']}/payment/simulate",
        json={"outcome": "success"},
        headers={"X-Payment-Token": created["paymentToken"]},
    ).status_code == 200
    code = created["bookingCode"]

    challenge = await send(chat, f"Modify my booking {code} 0901234567")
    assert "verification code" in challenge.message
    verified = await send(chat, sent_codes[-1])
    assert "new date or exact start time" in verified.message
    pending = await send(chat, "11:00")
    assert pending.booking_progress["requires_confirmation"] is True
    assert Booking.query.one().start_time.strftime("%H:%M") == "10:00"
    updated = await send(chat, "yes")
    assert updated.phase == ConversationPhase.ACTION_COMPLETE
    assert Booking.query.one().start_time.strftime("%H:%M") == "11:00"

    await send(chat, f"Cancel my booking {code} 0901234567")
    pending_cancel = await send(chat, "yes")
    assert pending_cancel.phase == ConversationPhase.ACTION_COMPLETE
    assert Booking.query.one().status == "CANCELLED"
    writes = [(method, path) for method, path, _, _ in calls if method == "PATCH"]
    checks = [call for call in calls if call[:2] == (
        "GET", f"/api/bookings/{created['bookingId']}/available-slots")]
    assert len(checks) == 2 and all(call[3] == 200 for call in checks)
    assert writes == [("PATCH", f"/api/bookings/{created['bookingId']}"),
                      ("PATCH", f"/api/bookings/{created['bookingId']}/cancel")]


@pytest.mark.asyncio
async def test_group_courses_and_addon_survive_chat_confirmation(
    app, sample_shop, sample_courses, sample_therapists,
):
    addon = Course(
        shop_id=sample_shop.id, name="Aroma Addon", duration=15, price=1500,
        course_type="addon", status="active",
    )
    db.session.add(addon)
    db.session.commit()
    for therapist in sample_therapists:
        therapist.qualified_courses.append(addon)
    db.session.commit()
    chat, _, calls = make_chat(app)
    chat._rate_limiter.check = lambda _session_id: None
    booking_date = (datetime.utcnow().date() + timedelta(days=7)).isoformat()

    await send(chat, f"Book a massage for 2 people on {booking_date} at 10am")
    await send(chat, "Test Spa")
    await send(chat, "Full Body 60m")
    await send(chat, "add Head Spa 30 min 3,000 VND")
    await send(chat, "add Aroma Addon 15 min 1,500 VND")
    await send(chat, "10am")
    await send(chat, "yes")
    confirmation = await send(chat, "0901234567")
    assert "105 minutes" in confirmation.message
    booked = await send(chat, "yes")
    assert booked.phase == ConversationPhase.BOOKING_COMPLETE
    payload = [call[2] for call in calls if call[:2] == ("POST", "/api/bookings")][0]
    assert payload["duration"] == 105
    assert payload["numberOfPeople"] == 2
    assert payload["services"] == [
        {"personIndex": 1, "courseId": sample_courses[0].id},
        {"personIndex": 1, "courseId": sample_courses[1].id},
        {"personIndex": 2, "courseId": sample_courses[0].id},
        {"personIndex": 2, "courseId": sample_courses[1].id},
    ]
    assert payload["addOns"] == [
        {"personIndex": 1, "courseId": addon.id},
        {"personIndex": 2, "courseId": addon.id},
    ]
    assert payload["selectedCourses"] == [
        {"courseId": sample_courses[0].id, "duration": 60, "price": 6000},
        {"courseId": sample_courses[1].id, "duration": 30, "price": 3000},
        {"courseId": addon.id, "duration": 15, "price": 1500},
    ]
    assert len(Booking.query.one().services) == 4
    assert len(Booking.query.one().addons) == 2


@pytest.mark.asyncio
async def test_flask_blocked_customer_rejection_keeps_chat_draft(
    app, sample_shop, sample_courses, sample_therapists, sample_customer,
):
    chat, sessions, calls = make_chat(app)
    booking_date = (datetime.utcnow().date() + timedelta(days=7)).isoformat()
    await send(chat, f"Book a massage for 2 people on {booking_date} at 10am")
    await send(chat, "Test Spa")
    await send(chat, "Full Body 60m")
    await send(chat, "yes")
    await send(chat, sample_customer.phone_number)
    sample_customer.is_blocked = True
    db.session.commit()

    rejected = await send(chat, "yes")
    assert rejected.phase != ConversationPhase.BOOKING_COMPLETE
    assert "not created" in rejected.message
    assert Booking.query.count() == 0
    assert sessions.sessions["chat-contract"].conversation_state["booking_context"]["shop_id"] == sample_shop.id
    assert [call[3] for call in calls if call[:2] == ("POST", "/api/bookings")] == [422]


@pytest.mark.asyncio
async def test_gender_choice_filters_slots_and_reaches_flask(
    app, sample_shop, sample_courses, sample_therapists,
):
    chat, _, calls = make_chat(app)
    booking_date = (datetime.utcnow().date() + timedelta(days=7)).isoformat()
    await send(chat, f"Book a massage for 1 person on {booking_date} at 10am")
    await send(chat, "Test Spa")
    await send(chat, "Full Body 60m")
    await send(chat, "yes")
    await send(chat, "Female")
    await send(chat, "0901234567")
    booked = await send(chat, "yes")
    assert booked.phase == ConversationPhase.BOOKING_COMPLETE
    slot_queries = [call for call in calls if call[:2] == ("GET", f"/api/shops/{sample_shop.id}/available-slots")]
    assert len(slot_queries) >= 3
    posts = [call for call in calls if call[:2] == ("POST", "/api/bookings")]
    assert posts[0][2]["therapistPreferenceType"] == "gender"
    assert posts[0][2]["therapistPreferenceValue"] == "Female"
    assert Booking.query.one().therapist.gender == "Female"


@pytest.mark.asyncio
async def test_verified_other_phone_cannot_cancel_booking(
    app, sample_shop, sample_courses, sample_therapists, monkeypatch,
):
    from test_booking_access import FakeRedis

    redis = FakeRedis()
    sent_codes = []
    monkeypatch.setattr(booking_access, "_redis", lambda: redis)
    monkeypatch.setattr(booking_access, "_deliver_code", lambda phone, code: sent_codes.append(code) or "fake")
    created = app.test_client().post("/api/bookings", json={
        "phoneNumber": "0901234567", "shopId": sample_shop.id,
        "bookingDate": (datetime.utcnow().date() + timedelta(days=7)).isoformat(),
        "startTime": "10:00", "duration": 60, "courseId": sample_courses[0].id,
    }).get_json()["data"]
    chat, _, calls = make_chat(app)

    await send(chat, f"Cancel my booking {created['bookingCode']} 0987654321")
    denied = await send(chat, sent_codes[-1])

    assert "couldn't find" in denied.message
    assert Booking.query.one().status == "Booked"
    assert not [call for call in calls if call[0] == "PATCH"]
