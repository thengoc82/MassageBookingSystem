from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

from chatbot.app.chat_choices import (
    AddonChoice,
    AddonContinueChoice,
    BranchChoice,
    ConfirmationChoice,
    DateChoice,
    PackageChoice,
    TimeChoice,
    TreatmentChoice,
    package_start_date_choices,
)
from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.app.config import Settings
from chatbot.conversation.self_service import SelfServiceHandler
from chatbot.conversation.state import ConversationManager, ConversationPhase
from chatbot.gateway.errors import ChatbotError, ChatbotErrorCode
from chatbot.session.store import SessionData
from chatbot.tools.registry import ToolRegistry
from chatbot.tools.search_tools import (
    CheckPackageHoldEligibilityTool,
    GetInvoiceTool,
    GetLoyaltyTool,
    GetPackageDetailTool,
    ListCustomerPackagesTool,
    ListInvoicesTool,
    ListPackagePlansTool,
    PreviewPackageScheduleTool,
    SearchAvailableSlotsTool,
    SearchCoursesTool,
    SearchShopsTool,
)
from chatbot.tools.write_tools import HoldPackageTool, PurchasePackageTool


class InMemorySessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionData] = {}
        self._tokens: dict[str, str] = {}

    @asynccontextmanager
    async def session_lock(self, session_id: str):
        yield

    async def create_session(self, session_id: str, user_id: str | None = None) -> SessionData:
        session = SessionData(session_id=session_id, user_id=user_id)
        self._sessions[session_id] = session
        return session

    async def get_session(self, session_id: str) -> SessionData | None:
        session = self._sessions.get(session_id)
        if session and session_id in self._tokens:
            session.conversation_state["lookup_access_token"] = self._tokens[session_id]
        return session

    async def save_session(self, session: SessionData) -> None:
        state_copy = dict(session.conversation_state)
        token = state_copy.pop("lookup_access_token", None)
        pending = state_copy.get("pending_action")
        if isinstance(pending, dict) and isinstance(pending.get("arguments"), dict):
            pending["arguments"].pop("accessToken", None)
        if token:
            self._tokens[session.session_id] = token
        else:
            self._tokens.pop(session.session_id, None)
        self._sessions[session.session_id] = SessionData(
            session_id=session.session_id,
            user_id=session.user_id,
            conversation_state=state_copy,
            conversation_history=list(session.conversation_history),
        )

    async def close(self) -> None:
        return None


def _build_endpoint(http_client: MagicMock) -> ChatEndpoint:
    registry = ToolRegistry()
    registry.register("searchShops", SearchShopsTool(http_client))
    registry.register("searchCourses", SearchCoursesTool(http_client))
    registry.register("searchAvailableSlots", SearchAvailableSlotsTool(http_client))
    registry.register("listPackagePlans", ListPackagePlansTool(http_client))
    registry.register("previewPackageSchedule", PreviewPackageScheduleTool(http_client))
    registry.register("listCustomerPackages", ListCustomerPackagesTool(http_client))
    registry.register("getPackageDetail", GetPackageDetailTool(http_client))
    registry.register("checkPackageHoldEligibility", CheckPackageHoldEligibilityTool(http_client))
    registry.register("listInvoices", ListInvoicesTool(http_client))
    registry.register("getInvoice", GetInvoiceTool(http_client))
    registry.register("getLoyalty", GetLoyaltyTool(http_client))
    registry.register("purchasePackage", PurchasePackageTool(http_client))
    registry.register("holdPackage", HoldPackageTool(http_client))

    ep = ChatEndpoint(
        settings=Settings(openai_api_key=""),
        http_client=http_client,
        session_store=InMemorySessionStore(),
        conversation_manager=ConversationManager(),
        tool_registry=registry,
    )
    ep._self_service = SelfServiceHandler(registry, http_client)
    ep._initialized = True
    return ep


def _weekly_plans():
    return {
        "success": True,
        "data": [
            {
                "planId": 10,
                "name": "Weekly Massage Package - 3 Months",
                "packageType": "weekly",
                "days": 90,
                "discountPercent": 20,
                "bonusTickets": 0,
                "price": 2400000,
                "serviceDuration": 60,
                "durationValue": 3,
                "durationUnit": "months",
                "sessionsPerWeek": 1,
                "cancelDeadlineHours": 2,
            }
        ],
        "message": "Success",
    }


def _shops():
    return {
        "success": True,
        "data": [
            {
                "shopId": 1,
                "shopName": "An Nhiên - Bến Thành",
                "address": "123 Lê Lợi",
                "phoneNumber": "0281111222",
                "status": "Open",
                "openTime": "09:00",
                "closeTime": "21:00",
            }
        ],
        "message": "Success",
    }


def _courses():
    return {
        "success": True,
        "data": [
            {
                "courseId": 10,
                "courseName": "Massage toàn thân",
                "durations": [{"duration": 60, "price": 300000}],
                "courseType": "main",
            }
        ],
        "message": "Success",
    }


def _addon_routes(path, kw, addons=()):
    """Flask add-on / quote endpoints (default: branch has no add-ons)."""
    params = kw.get("params") or {}
    if path == "/packages/plans/10/addons":
        return {"success": True, "data": list(addons)}
    if path == "/packages/plans/10/quote":
        ids = [int(i) for i in str(params.get("addOnIds") or "").split(",") if i]
        chosen = [a for a in addons if a["courseId"] in ids]
        total = sum(a["price"] for a in chosen)
        return {"success": True, "data": {
            "planId": 10, "basePrice": 2400000, "addOns": chosen, "addOnTotal": total,
            "totalPrice": 2400000 + total,
        }}
    return None


def _available_slots(times=("09:00", "10:00", "13:00", "15:00")):
    def _plus_60(hhmm: str) -> str:
        h, m = map(int, hhmm.split(":"))
        return f"{h + 1:02d}:{m:02d}"

    return {
        "success": True,
        "data": [
            {"startTime": t, "endTime": _plus_60(t), "availableCapacity": 2}
            for t in times
        ],
        "message": "Success",
    }


def _preview_response(slot_time: str, start_date: str = "2026-12-06", *, force_unavailable: bool = False):
    is_open = "09:00" <= slot_time <= "20:00"
    ok = is_open and not force_unavailable
    return {
        "success": True,
        "data": {
            "planId": 10,
            "packageType": "weekly",
            "shopId": 1,
            "courseId": 10,
            "startDate": start_date,
            "endDate": "2027-03-05",
            "fixedWeekday": 6,
            "fixedTime": slot_time,
            "serviceDuration": 60,
            "totalSessions": 13,
            "allAvailable": ok,
            "occurrences": [],
            "unavailableDates": [] if ok else [
                {"date": start_date, "reason": "Branch is closed at this time" if not is_open else "No bed available"}
            ],
        },
        "message": "Success",
    }


async def _start_weekly_package_to_datetime_step(ep: ChatEndpoint, sid: str):
    await ep.process_message(ChatRequest(session_id=sid, message="Tôi muốn mua gói massage"))
    r_pkg = await ep.process_message(ChatRequest(session_id=sid, choice=PackageChoice(type="package", packageId=10)))
    return r_pkg


def test_package_date_suggestions_disable_invalid_weekdays_and_closed_today():
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    today = now.date()
    tomorrow = today + timedelta(days=1)
    choices = package_start_date_choices({
        "fixedWeekday": tomorrow.weekday(), "shopCloseTime": "00:00",
    })
    assert choices[0].label == "Hôm nay" and choices[0].disabled
    assert choices[1].label == "Ngày mai" and not choices[1].disabled
    assert choices[-1].type == "date_picker" and choices[-1].minDate == tomorrow


@pytest.mark.asyncio
async def test_package_addons_multiselect_skip_invalid_date_and_pre_otp_summary():
    addons = (
        {"courseId": 21, "courseName": "Đá nóng", "duration": 15, "price": 80000},
        {"courseId": 22, "courseName": "Ngâm chân", "duration": 10, "price": 50000},
    )

    def _get_handler(path, **kw):
        if path == "/packages/plans": return _weekly_plans()
        if path == "/shops": return _shops()
        if path == "/shops/1/courses": return _courses()
        if path == "/shops/1/available-slots": return _available_slots()
        if path == "/packages/plans/10/preview": return _preview_response(kw["params"]["slotTime"])
        if (extra := _addon_routes(path, kw, addons)) is not None: return extra
        raise AssertionError(f"Unexpected GET {path}")

    http = MagicMock()
    http.get = AsyncMock(side_effect=_get_handler)
    http.post = AsyncMock(side_effect=lambda path, **kw: {
        "/booking-access/challenges": {"success": True, "data": {"delivery": "terminal"}},
    }[path])
    ep = _build_endpoint(http)
    sid = "sess-package-addons"
    first = await _start_weekly_package_to_datetime_step(ep, sid)
    assert {c.type for c in first.choices} == {"addon", "addon_continue"}
    assert "đã được" in first.message and "tính phí" in first.message

    selected_one = await ep.process_message(ChatRequest(session_id=sid, choice=AddonChoice(
        type="addon", courseId=21, duration=15, price=80000, action="add")))
    assert next(c for c in selected_one.choices if c.courseId == 21).selected
    selected_two = await ep.process_message(ChatRequest(session_id=sid, choice=AddonChoice(
        type="addon", courseId=22, duration=10, price=50000, action="add")))
    assert sum(c.selected for c in selected_two.choices if c.type == "addon") == 2
    date_step = await ep.process_message(ChatRequest(session_id=sid, choice=AddonContinueChoice(type="addon_continue")))
    assert [c.label for c in date_step.choices[:2]] == ["Hôm nay", "Ngày mai"]
    bad = await ep.process_message(ChatRequest(session_id=sid, choice=DateChoice(type="date", date="2026-12-04")))
    assert bad.success is False and bad.error == "INVALID_CHOICE"
    session = await ep._session_store.get_session(sid)
    assert session.conversation_state["package_purchase_draft"].get("startDate") is None

    pre_otp = await ep.process_message(ChatRequest(
        session_id=sid, message="2026-12-06 lúc 10:00 chuyển khoản QR số 0901234567"))
    assert "mã xác minh" in pre_otp.message.lower()
    for item in ("Weekly Massage Package", "An Nhiên", "Massage toàn thân", "Đá nóng", "Ngâm chân",
                 "2026-12-06", "10:00", "Chuyển khoản QR", "2.530.000"):
        assert item in pre_otp.message
    assert http.post.call_count == 1
    draft = (await ep._session_store.get_session(sid)).conversation_state["package_purchase_draft"]
    assert draft["addOnIds"] == [21, 22] and draft["startDate"] == "2026-12-06"


@pytest.mark.asyncio
async def test_package_addons_can_be_skipped_and_rejected_if_unoffered():
    addon = {"courseId": 21, "courseName": "Đá nóng", "duration": 15, "price": 80000}
    def _get_handler(path, **kw):
        if path == "/packages/plans": return _weekly_plans()
        if path == "/shops": return _shops()
        if path == "/shops/1/courses": return _courses()
        if (extra := _addon_routes(path, kw, (addon,))) is not None: return extra
        raise AssertionError(path)
    http = MagicMock()
    http.get = AsyncMock(side_effect=_get_handler)
    http.post = AsyncMock()
    ep = _build_endpoint(http)
    sid = "sess-package-skip"
    await _start_weekly_package_to_datetime_step(ep, sid)
    invalid = await ep.process_message(ChatRequest(session_id=sid, choice=AddonChoice(
        type="addon", courseId=999, duration=15, price=80000, action="add")))
    assert invalid.error == "INVALID_CHOICE"
    skipped = await ep.process_message(ChatRequest(session_id=sid, choice=AddonContinueChoice(type="addon_continue")))
    assert any(c.type == "date_picker" for c in skipped.choices)
    draft = (await ep._session_store.get_session(sid)).conversation_state["package_purchase_draft"]
    assert draft["addOnIds"] == [] and draft["quote"]["totalPrice"] == 2400000


@pytest.mark.asyncio
async def test_changing_treatment_prunes_addons_and_changing_branch_refetches():
    calls = []
    async def _get_handler(path, **kw):
        calls.append((path, kw.get("params")))
        if path.endswith("/addons"):
            params = kw["params"]
            ids = [21, 22] if params["shopId"] == 1 and params["courseId"] == 10 else (
                [22] if params["shopId"] == 1 else [23]
            )
            return {"data": [
                {"courseId": i, "courseName": f"Addon {i}", "duration": 15, "price": 80000}
                for i in ids
            ]}
        raise AssertionError(path)

    http = MagicMock()
    http.get = AsyncMock(side_effect=_get_handler)
    handler = SelfServiceHandler(ToolRegistry(), http)
    draft = {"planId": 10, "shopId": 1, "courseId": 10}
    await handler._ensure_addons(draft)
    draft["addOnIds"] = [21, 22]
    draft["courseId"] = 11
    handler._reset_addons(draft, keep_ids=True)
    await handler._ensure_addons(draft)
    assert draft["addOnIds"] == [22]
    assert [a["courseId"] for a in draft["addOnOptions"]] == [22]
    draft["shopId"] = 2
    handler._reset_addons(draft)
    await handler._ensure_addons(draft)
    assert draft["addOnIds"] == []
    assert [a["courseId"] for a in draft["addOnOptions"]] == [23]
    assert [params for path, params in calls] == [
        {"shopId": 1, "courseId": 10}, {"shopId": 1, "courseId": 11}, {"shopId": 2, "courseId": 11},
    ]


@pytest.mark.asyncio
async def test_confirm_blocks_purchase_if_flask_addon_price_changes():
    addon_price = 80000
    def _get_handler(path, **kw):
        if path == "/packages/plans": return _weekly_plans()
        if path == "/shops": return _shops()
        if path == "/shops/1/courses": return _courses()
        if path == "/shops/1/available-slots": return _available_slots()
        if path == "/packages/plans/10/preview": return _preview_response(kw["params"]["slotTime"])
        addon = {"courseId": 21, "courseName": "Đá nóng", "duration": 15, "price": addon_price}
        if (extra := _addon_routes(path, kw, (addon,))) is not None: return extra
        raise AssertionError(path)

    http = MagicMock()
    http.get = AsyncMock(side_effect=_get_handler)
    http.post = AsyncMock(side_effect=lambda path, **kw: {
        "/booking-access/challenges": {"success": True, "data": {"delivery": "terminal"}},
        "/booking-access/verifications": {"success": True, "data": {"accessToken": "tok-price"}},
    }[path])
    ep = _build_endpoint(http)
    sid = "sess-price-change"
    await _start_weekly_package_to_datetime_step(ep, sid)
    await ep.process_message(ChatRequest(session_id=sid, choice=AddonChoice(
        type="addon", courseId=21, duration=15, price=80000, action="add")))
    await ep.process_message(ChatRequest(session_id=sid, choice=AddonContinueChoice(type="addon_continue")))
    await ep.process_message(ChatRequest(
        session_id=sid, message="2026-12-06 lúc 10:00 chuyển khoản QR số 0901234567"))
    confirmed = await ep.process_message(ChatRequest(session_id=sid, message="123456"))
    assert confirmed.phase == ConversationPhase.CONFIRMING_ACTION
    assert "2.480.000" in confirmed.message
    addon_price = 90000
    rejected = await ep.process_message(ChatRequest(
        session_id=sid, choice=ConfirmationChoice(type="confirmation", action="confirm")))
    assert rejected.success is False
    assert "Giá hoặc dịch vụ thêm đã thay đổi" in rejected.message
    assert not any(call.args[0] == "/packages" for call in http.post.call_args_list)


@pytest.mark.asyncio
async def test_unavailable_package_start_date_is_rejected_before_otp():
    def _get_handler(path, **kw):
        if path == "/packages/plans": return _weekly_plans()
        if path == "/shops": return _shops()
        if path == "/shops/1/courses": return _courses()
        if path == "/shops/1/available-slots": return _available_slots()
        if path == "/packages/plans/10/preview":
            return _preview_response(kw["params"]["slotTime"], force_unavailable=True)
        if (extra := _addon_routes(path, kw)) is not None: return extra
        raise AssertionError(path)

    http = MagicMock()
    http.get = AsyncMock(side_effect=_get_handler)
    http.post = AsyncMock()
    ep = _build_endpoint(http)
    sid = "sess-unavailable-start"
    await _start_weekly_package_to_datetime_step(ep, sid)
    result = await ep.process_message(ChatRequest(
        session_id=sid, message="2026-12-06 lúc 10:00 chuyển khoản QR số 0901234567"))
    assert "không còn chỗ" in result.message.lower() or "không khả dụng" in result.message.lower()
    assert result.phase != ConversationPhase.CONFIRMING_ACTION
    assert http.post.call_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_time", ["08:00", "20:30", "21:30"])
async def test_rejects_time_outside_operating_hours_before_otp_and_shows_buttons(bad_time: str):
    def _get_handler(path, **kw):
        if path == "/packages/plans":
            return _weekly_plans()
        if path == "/shops":
            return _shops()
        if path == "/shops/1/courses":
            return _courses()
        if path == "/shops/1/available-slots":
            return _available_slots()
        if path == "/packages/plans/10/preview":
            return _preview_response(kw["params"]["slotTime"])
        if (extra := _addon_routes(path, kw)) is not None:
            return extra
        raise AssertionError(f"Unexpected GET {path}")

    http = MagicMock()
    http.get = AsyncMock(side_effect=_get_handler)
    http.post = AsyncMock()

    ep = _build_endpoint(http)
    sid = f"sess-bad-time-{bad_time}"
    await _start_weekly_package_to_datetime_step(ep, sid)

    r = await ep.process_message(
        ChatRequest(session_id=sid, message=f"2026-12-06 lúc {bad_time} chuyển khoản QR số 0901234567")
    )

    assert r.phase != ConversationPhase.CONFIRMING_ACTION
    assert "mã xác minh" not in r.message.lower()
    assert http.post.call_count == 0
    assert [c.type for c in r.choices] == ["time", "time", "time", "time"]
    assert [c.label for c in r.choices] == ["09:00", "10:00", "13:00", "15:00"]

    session = await ep._session_store.get_session(sid)
    assert session is not None
    draft = session.conversation_state["package_purchase_draft"]
    assert draft.get("slotTime") is None
    assert draft.get("planId") == 10
    assert draft.get("shopId") == 1
    assert draft.get("courseId") == 10
    assert draft.get("startDate") == "2026-12-06"
    assert draft.get("method") == "qr"


@pytest.mark.asyncio
async def test_change_time_phrases_after_unavailable_time_preserve_details_and_complete_with_button():
    def _get_handler(path, **kw):
        if path == "/packages/plans":
            return _weekly_plans()
        if path == "/shops":
            return _shops()
        if path == "/shops/1/courses":
            return _courses()
        if path == "/shops/1/available-slots":
            return _available_slots()
        if path == "/packages/plans/10/preview":
            return _preview_response(kw["params"]["slotTime"])
        if path == "/packages/77/payment":
            return {"success": True, "data": {"bank": {"transferContent": "PK77"}}}
        if (extra := _addon_routes(path, kw)) is not None:
            return extra
        raise AssertionError(f"Unexpected GET {path}")

    http = MagicMock()
    http.get = AsyncMock(side_effect=_get_handler)
    http.post = AsyncMock(side_effect=lambda path, **kw: {
        "/booking-access/challenges": {"success": True, "data": {"delivery": "terminal"}},
        "/booking-access/verifications": {"success": True, "data": {"accessToken": "tok-weekly"}},
        "/packages": {
            "success": True,
            "data": {
                "packageId": 77,
                "code": "PK202612060077",
                "planName": "Weekly Massage Package - 3 Months",
                "price": 2400000,
                "status": "pending",
                "paymentMethod": "qr",
                "startDate": "2026-12-06",
                "endDate": "2027-03-05",
            },
            "message": "Package created",
        },
    }[path])

    ep = _build_endpoint(http)
    sid = "sess-doi-gio"
    await _start_weekly_package_to_datetime_step(ep, sid)

    # 1. Enter 08:00 -> rejected before OTP
    r_bad = await ep.process_message(
        ChatRequest(session_id=sid, message="2026-12-06 lúc 08:00 chuyển khoản QR")
    )
    assert "08:00" in r_bad.message
    assert "mã xác minh" not in r_bad.message.lower()

    # 2. Say "đổi giờ", "muốn đổi giờ", "chọn giờ khác" -> stays in package registration, preserves details
    for phrase in ("đổi giờ", "muốn đổi giờ", "chọn giờ khác"):
        r_chg = await ep.process_message(ChatRequest(session_id=sid, message=phrase))
        assert "mã xác minh" not in r_chg.message.lower()
        assert "không hỗ trợ" not in r_chg.message.lower()
        assert [c.type for c in r_chg.choices] == ["time", "time", "time", "time"]
        session = await ep._session_store.get_session(sid)
        assert session is not None
        draft = session.conversation_state["package_purchase_draft"]
        assert draft.get("slotTime") is None
        assert draft.get("startDate") == "2026-12-06"
        assert draft.get("method") == "qr"

    # 3. Click interactive TimeChoice 10:00 -> now requests OTP (method already preserved)
    r_time = await ep.process_message(
        ChatRequest(session_id=sid, choice=TimeChoice(type="time", date="2026-12-06", startTime="10:00"))
    )
    assert "số điện thoại" in r_time.message.lower()

    r_phone = await ep.process_message(ChatRequest(session_id=sid, message="0901234567"))
    assert "mã xác minh" in r_phone.message.lower()

    r_otp = await ep.process_message(ChatRequest(session_id=sid, message="123456"))
    assert r_otp.phase == ConversationPhase.CONFIRMING_ACTION
    assert "10:00" in r_otp.message
    assert "08:00" not in r_otp.message
    assert "Weekly Massage Package - 3 Months" in r_otp.message
    assert "An Nhiên - Bến Thành" in r_otp.message
    assert "Massage toàn thân" in r_otp.message
    assert "2026-12-06" in r_otp.message
    assert "Chuyển khoản QR" in r_otp.message


@pytest.mark.asyncio
async def test_direct_change_time_after_otp_preserves_verified_identity_and_revalidates():
    def _get_handler(path, **kw):
        if path == "/packages/plans":
            return _weekly_plans()
        if path == "/shops":
            return _shops()
        if path == "/shops/1/courses":
            return _courses()
        if path == "/shops/1/available-slots":
            return _available_slots()
        if path == "/packages/plans/10/preview":
            return _preview_response(kw["params"]["slotTime"])
        if (extra := _addon_routes(path, kw)) is not None:
            return extra
        raise AssertionError(f"Unexpected GET {path}")

    http = MagicMock()
    http.get = AsyncMock(side_effect=_get_handler)
    challenge_calls = 0

    def _post_handler(path, **kw):
        nonlocal challenge_calls
        if path == "/booking-access/challenges":
            challenge_calls += 1
            return {"success": True, "data": {"delivery": "terminal"}}
        if path == "/booking-access/verifications":
            return {"success": True, "data": {"accessToken": "tok-keep"}}
        raise AssertionError(f"Unexpected POST {path}")

    http.post = AsyncMock(side_effect=_post_handler)

    ep = _build_endpoint(http)
    sid = "sess-direct-change"
    await _start_weekly_package_to_datetime_step(ep, sid)

    await ep.process_message(ChatRequest(session_id=sid, message="2026-12-06 lúc 10:00 chuyển khoản QR số 0901234567"))
    r_otp = await ep.process_message(ChatRequest(session_id=sid, message="123456"))
    assert r_otp.phase == ConversationPhase.CONFIRMING_ACTION
    assert "10:00" in r_otp.message
    assert challenge_calls == 1

    # Customer directly says "đổi sang 13:00" during confirmation -> no new OTP, summary updated
    r_switch = await ep.process_message(ChatRequest(session_id=sid, message="đổi sang 13:00"))
    assert r_switch.phase == ConversationPhase.CONFIRMING_ACTION
    assert "13:00" in r_switch.message
    assert "10:00" not in r_switch.message
    assert "Weekly Massage Package - 3 Months" in r_switch.message
    assert "2026-12-06" in r_switch.message
    assert "Chuyển khoản QR" in r_switch.message
    assert challenge_calls == 1

    # Customer says "chuyển sang 07:30" (invalid) -> rejected, 07:30 not retained
    r_bad_switch = await ep.process_message(ChatRequest(session_id=sid, message="chuyển sang 07:30"))
    assert r_bad_switch.phase != ConversationPhase.CONFIRMING_ACTION
    assert [c.type for c in r_bad_switch.choices] == ["time", "time", "time", "time"]
    session = await ep._session_store.get_session(sid)
    assert session is not None
    assert session.conversation_state["package_purchase_draft"].get("slotTime") is None


@pytest.mark.asyncio
async def test_confirmation_revalidates_before_purchase_and_blocks_stale_schedule():
    schedule_became_unavailable = False
    purchase_post_calls = 0

    def _get_handler(path, **kw):
        if path == "/packages/plans":
            return _weekly_plans()
        if path == "/shops":
            return _shops()
        if path == "/shops/1/courses":
            return _courses()
        if path == "/shops/1/available-slots":
            return _available_slots(("13:00", "15:00"))
        if path == "/packages/plans/10/preview":
            return _preview_response(
                kw["params"]["slotTime"],
                force_unavailable=schedule_became_unavailable and kw["params"]["slotTime"] == "10:00",
            )
        if path == "/packages/88/payment":
            return {"success": True, "data": {"bank": {"transferContent": "PK88"}}}
        if (extra := _addon_routes(path, kw)) is not None:
            return extra
        raise AssertionError(f"Unexpected GET {path}")

    def _post_handler(path, **kw):
        nonlocal purchase_post_calls
        if path == "/booking-access/challenges":
            return {"success": True, "data": {"delivery": "terminal"}}
        if path == "/booking-access/verifications":
            return {"success": True, "data": {"accessToken": "tok-reval"}}
        if path == "/packages":
            purchase_post_calls += 1
            return {
                "success": True,
                "data": {
                    "packageId": 88, "code": "PK88", "planName": "Weekly Massage Package - 3 Months",
                    "price": 2400000, "status": "pending", "paymentMethod": "qr",
                    "startDate": "2026-12-06", "endDate": "2027-03-05",
                },
            }
        raise AssertionError(f"Unexpected POST {path}")

    http = MagicMock()
    http.get = AsyncMock(side_effect=_get_handler)
    http.post = AsyncMock(side_effect=_post_handler)

    ep = _build_endpoint(http)
    sid = "sess-reval"
    await _start_weekly_package_to_datetime_step(ep, sid)

    await ep.process_message(ChatRequest(session_id=sid, message="2026-12-06 lúc 10:00 chuyển khoản QR số 0901234567"))
    r_otp = await ep.process_message(ChatRequest(session_id=sid, message="123456"))
    assert r_otp.phase == ConversationPhase.CONFIRMING_ACTION

    # Schedule becomes unavailable before customer clicks Confirm
    schedule_became_unavailable = True
    r_conf = await ep.process_message(
        ChatRequest(session_id=sid, choice=ConfirmationChoice(type="confirmation", action="confirm"))
    )
    assert r_conf.success is False
    assert r_conf.phase != ConversationPhase.CONFIRMING_ACTION
    assert purchase_post_calls == 0
    assert [c.label for c in r_conf.choices] == ["13:00", "15:00"]

    session = await ep._session_store.get_session(sid)
    assert session is not None
    assert session.conversation_state["package_purchase_draft"].get("slotTime") is None

    # Customer picks 13:00 -> no new OTP requested, confirms and creates package
    r_pick = await ep.process_message(ChatRequest(session_id=sid, message="đổi sang 13:00"))
    assert r_pick.phase == ConversationPhase.CONFIRMING_ACTION
    assert "13:00" in r_pick.message

    r_done = await ep.process_message(
        ChatRequest(session_id=sid, choice=ConfirmationChoice(type="confirmation", action="confirm"))
    )
    assert r_done.success is True
    assert purchase_post_calls == 1
