from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

from chatbot.app.chat_choices import (
    BranchChoice,
    ConfirmationChoice,
    PackageChoice,
    PaymentMethodChoice,
    TreatmentChoice,
)
from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.app.config import Settings
from chatbot.conversation.self_service import SelfServiceHandler, classify_self_service_intent
from chatbot.conversation.state import ConversationManager, ConversationPhase
from chatbot.gateway.errors import ChatbotError, ChatbotErrorCode
from chatbot.models.intent import IntentType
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
    registry.register("listPackagePlans", ListPackagePlansTool(http_client))
    registry.register("previewPackageSchedule", PreviewPackageScheduleTool(http_client))
    registry.register("searchAvailableSlots", SearchAvailableSlotsTool(http_client))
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


def _sample_plans():
    return {
        "success": True,
        "data": [
            {
                "planId": 1,
                "name": "Gói 30 ngày",
                "packageType": "daily",
                "days": 30,
                "discountPercent": 20,
                "bonusTickets": 1,
                "price": 7200000,
                "cancelDeadlineHours": 2,
            },
            {
                "planId": 2,
                "name": "Gói 90 ngày",
                "packageType": "daily",
                "days": 90,
                "discountPercent": 25,
                "bonusTickets": 5,
                "price": 20250000,
                "cancelDeadlineHours": 2,
            },
        ],
        "message": "Success",
    }


def _sample_shops():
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
            },
            {
                "shopId": 2,
                "shopName": "An Nhiên - Thảo Điền",
                "address": "45 Xuân Thủy",
                "phoneNumber": "0281111333",
                "status": "Open",
                "openTime": "09:00",
                "closeTime": "21:00",
            },
            {
                "shopId": 3,
                "shopName": "An Nhiên - Phú Nhuận",
                "address": "88 Phan Xích Long",
                "phoneNumber": "0281111444",
                "status": "Open",
                "openTime": "09:00",
                "closeTime": "21:00",
            },
        ],
        "message": "Success",
    }


def _sample_courses():
    return {
        "success": True,
        "data": [
            {
                "courseId": 10,
                "courseName": "Body Massage",
                "durations": [{"duration": 60, "price": 300000}],
                "courseType": "main",
            }
        ],
        "message": "Success",
    }


def _empty_package_addons():
    return {"success": True, "data": []}


def _base_package_quote():
    return {"success": True, "data": {
        "planId": 1, "basePrice": 7200000, "addOns": [], "addOnTotal": 0,
        "totalPrice": 7200000,
    }}


def test_intent_classification_for_self_service():
    assert classify_self_service_intent("Tôi muốn mua gói massage") == IntentType.PURCHASE_PACKAGE
    assert classify_self_service_intent("Xem gói đang sử dụng của tôi") == IntentType.VIEW_PACKAGES
    assert classify_self_service_intent("Tôi muốn tạm dừng gói") == IntentType.PAUSE_PACKAGE
    assert classify_self_service_intent("Xem hóa đơn của tôi") == IntentType.VIEW_INVOICES
    assert classify_self_service_intent("Xem điểm tích lũy của tôi") == IntentType.VIEW_LOYALTY


def test_chat_cors_accepts_both_local_frontend_hostnames():
    from fastapi.testclient import TestClient
    from chatbot.app.chat_endpoint import create_app

    client = TestClient(create_app())
    for origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
        response = client.options("/chat", headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        })
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin


@pytest.mark.asyncio
@pytest.mark.parametrize("plan_id", [1, 2, 5, 6])
@pytest.mark.parametrize("branch_id", [1, 2, 3])
async def test_package_branch_button_keeps_purchase_and_offers_treatments(plan_id, branch_id):
    plans = _sample_plans()
    plans["data"].extend([
        {"planId": 5, "name": "Gói tuần 3 tháng", "packageType": "weekly", "days": 90,
         "discountPercent": 20, "bonusTickets": 0, "price": 2400000,
         "durationValue": 3, "durationUnit": "months", "cancelDeadlineHours": 2},
        {"planId": 6, "name": "Gói tuần 6 tháng", "packageType": "weekly", "days": 180,
         "discountPercent": 20, "bonusTickets": 0, "price": 4500000,
         "durationValue": 6, "durationUnit": "months", "cancelDeadlineHours": 2},
    ])
    courses = {"success": True, "message": "Success", "data": [
        {"courseId": 10, "courseName": "Massage toàn thân", "courseType": "main",
         "durations": [{"duration": 60, "price": 300000}]},
        {"courseId": 11, "courseName": "Gội đầu dưỡng sinh", "courseType": "main",
         "durations": [{"duration": 60, "price": 250000}]},
    ]}
    def get(path, **kw):
        if path == "/packages/plans": return plans
        if path == "/shops": return _sample_shops()
        if path == f"/shops/{branch_id}/courses": return courses
        raise AssertionError(f"Unexpected GET {path}")
    http = MagicMock()
    http.get = AsyncMock(side_effect=get)
    ep = _build_endpoint(http)
    sid = f"package-branch-{plan_id}-{branch_id}"
    await ep.process_message(ChatRequest(session_id=sid, message="mua gói"))
    selected = await ep.process_message(ChatRequest(
        session_id=sid, choice=PackageChoice(type="package", packageId=plan_id)))
    assert {c.branchId for c in selected.choices if c.type == "branch"} == {1, 2, 3}

    branch = await ep.process_message(ChatRequest(
        session_id=sid, choice=BranchChoice(type="branch", branchId=branch_id)))
    assert {c.courseId for c in branch.choices if c.type == "treatment"} == {10, 11}
    session = await ep._session_store.get_session(sid)
    assert session.conversation_state["self_service_action"] == "purchase_package"
    assert session.conversation_state["package_purchase_draft"]["planId"] == plan_id
    assert session.conversation_state["package_purchase_draft"]["shopId"] == branch_id
    repeated = await ep.process_message(ChatRequest(
        session_id=sid, choice=BranchChoice(type="branch", branchId=branch_id)))
    assert repeated.error == "INVALID_CHOICE"
    assert {c.courseId for c in repeated.choices if c.type == "treatment"} == {10, 11}
    still_saved = await ep._session_store.get_session(sid)
    assert still_saved.conversation_state["package_purchase_draft"]["planId"] == plan_id
    assert still_saved.conversation_state["package_purchase_draft"]["shopId"] == branch_id
    name_reply = await ep.process_message(ChatRequest(
        session_id=sid, message=next(c.label for c in selected.choices if c.branchId == branch_id)))
    assert {c.courseId for c in name_reply.choices if c.type == "treatment"} == {10, 11}

    fresh = await ep.process_message(ChatRequest(session_id=f"{sid}-new", message="mua gói"))
    assert all(c.type == "package" for c in fresh.choices)
    separate = await ep._session_store.get_session(f"{sid}-new")
    assert separate.conversation_state["package_purchase_draft"].get("planId") is None


@pytest.mark.asyncio
async def test_package_branch_flask_timeout_preserves_selection_for_retry():
    courses = {"success": True, "message": "Success", "data": [
        {"courseId": 10, "courseName": "Massage toàn thân", "courseType": "main",
         "durations": [{"duration": 60, "price": 300000}]},
        {"courseId": 11, "courseName": "Gội đầu dưỡng sinh", "courseType": "main",
         "durations": [{"duration": 60, "price": 250000}]},
    ]}
    timed_out = False
    def get(path, **kw):
        nonlocal timed_out
        if path == "/packages/plans": return _sample_plans()
        if path == "/shops": return _sample_shops()
        if path == "/shops/1/courses":
            if not timed_out:
                timed_out = True
                raise ChatbotError(ChatbotErrorCode.GATEWAY_TIMEOUT, "Flask timed out", retryable=True)
            return courses
        raise AssertionError(path)
    http = MagicMock()
    http.get = AsyncMock(side_effect=get)
    ep = _build_endpoint(http)
    sid = "package-branch-flask-timeout"
    await ep.process_message(ChatRequest(session_id=sid, message="mua gói"))
    await ep.process_message(ChatRequest(session_id=sid, choice=PackageChoice(type="package", packageId=1)))
    failed = await ep.process_message(ChatRequest(
        session_id=sid, choice=BranchChoice(type="branch", branchId=1)))
    assert not failed.success
    assert "thử lại" in failed.message.lower() or "retry" in failed.message.lower()
    assert failed.error != "RECOVERY_ACTIVATED"
    saved = await ep._session_store.get_session(sid)
    assert saved.conversation_state["self_service_action"] == "purchase_package"
    assert saved.conversation_state["package_purchase_draft"]["planId"] == 1
    assert saved.conversation_state["package_purchase_draft"]["shopId"] == 1

    retried = await ep.process_message(ChatRequest(session_id=sid, message="thử lại"))
    assert {c.courseId for c in retried.choices if c.type == "treatment"} == {10, 11}


@pytest.mark.asyncio
async def test_purchase_package_success_and_decline():
    http = MagicMock()
    http.get = AsyncMock(side_effect=lambda path, **kw: {
        "/packages/plans": _sample_plans(),
        "/shops": _sample_shops(),
        "/shops/1/courses": _sample_courses(),
        "/shops/2/courses": _sample_courses(),
        "/shops/3/courses": _sample_courses(),
        "/packages/plans/1/addons": _empty_package_addons(),
        "/packages/plans/1/quote": _base_package_quote(),
        "/packages/plans/1/preview": {
            "success": True,
            "data": {
                "planId": 1, "packageType": "daily", "shopId": 1, "courseId": 10,
                "startDate": "2026-12-06", "endDate": "2027-01-04",
                "fixedTime": "10:00", "serviceDuration": 60, "totalSessions": 30,
                "allAvailable": True, "occurrences": [], "unavailableDates": [],
            },
        },
        "/packages/99/payment": {
            "success": True,
            "data": {"bank": {"transferContent": "PK202612050001"}},
        },
    }[path])
    http.post = AsyncMock(side_effect=lambda path, **kw: {
        "/booking-access/challenges": {"success": True, "data": {"delivery": "terminal"}},
        "/booking-access/verifications": {"success": True, "data": {"accessToken": "tok-1"}},
        "/packages": {
            "success": True,
            "data": {
                "packageId": 99,
                "code": "PK202612050001",
                "planName": "Gói 30 ngày",
                "price": 7200000,
                "status": "pending",
                "paymentMethod": "qr",
                "startDate": "2026-12-06",
                "endDate": "2027-01-04",
            },
            "message": "Package created",
        },
    }[path])

    ep = _build_endpoint(http)
    sid = "sess-buy-1"

    r1 = await ep.process_message(ChatRequest(session_id=sid, message="Tôi muốn mua gói massage"))
    assert len(r1.choices) == 2
    assert r1.choices[0].type == "package"
    assert r1.choices[0].packageId == 1
    assert "Gói 30 ngày" in r1.choices[0].label
    assert "7.200.000đ" in r1.choices[0].label
    assert "1." not in r1.message

    r2 = await ep.process_message(ChatRequest(session_id=sid, choice=PackageChoice(type="package", packageId=1)))
    assert len(r2.choices) == 3
    assert [c.branchId for c in r2.choices] == [1, 2, 3]
    assert [c.label for c in r2.choices] == [
        "An Nhiên - Bến Thành",
        "An Nhiên - Thảo Điền",
        "An Nhiên - Phú Nhuận",
    ]

    r2b = await ep.process_message(ChatRequest(session_id=sid, choice=BranchChoice(type="branch", branchId=1)))
    assert "ngày bắt đầu" in r2b.message
    assert "chi nhánh" not in r2b.message.lower()

    r3 = await ep.process_message(
        ChatRequest(session_id=sid, message="2026-12-06 lúc 10:00 chuyển khoản QR số 0901234567")
    )
    assert "mã xác minh" in r3.message.lower()

    r4 = await ep.process_message(ChatRequest(session_id=sid, message="123456"))
    assert r4.phase == ConversationPhase.CONFIRMING_ACTION
    assert "xác nhận" in r4.message.lower()
    assert any(c.type == "confirmation" and c.action == "confirm" for c in r4.choices)

    # Confirm purchase via button
    r5 = await ep.process_message(ChatRequest(session_id=sid, choice=ConfirmationChoice(type="confirmation", action="confirm")))
    assert r5.success is True
    assert "PK202612050001" in r5.message
    assert "chờ thanh toán" in r5.message.lower()
    assert "thanh toán ngay" in r5.message.lower()
    assert r5.data is not None
    assert r5.data["kind"] == "package"
    assert r5.data["packageId"] == 99
    assert r5.data["paymentMethod"] == "qr"
    assert r5.data["status"] == "PENDING_PAYMENT"
    assert r5.data["packageStatus"] == "pending"
    assert r5.data["invoiceUrl"] == "/packages/99/pay"

    # Repeated confirmation does not create a duplicate purchase
    pkg_calls = [c for c in http.post.call_args_list if c.args[0] == "/packages"]
    assert len(pkg_calls) == 1
    r_dup = await ep.process_message(ChatRequest(session_id=sid, message="Có"))
    pkg_calls_after = [c for c in http.post.call_args_list if c.args[0] == "/packages"]
    assert len(pkg_calls_after) == 1
    assert "PK202612050001" not in r_dup.message

    # Unsuccessful / declined purchase
    sid2 = "sess-buy-2"
    await ep.process_message(ChatRequest(session_id=sid2, message="Tôi muốn mua gói massage"))
    await ep.process_message(ChatRequest(session_id=sid2, choice=PackageChoice(type="package", packageId=1)))
    await ep.process_message(ChatRequest(session_id=sid2, choice=BranchChoice(type="branch", branchId=2)))
    await ep.process_message(
        ChatRequest(session_id=sid2, message="2026-12-06 lúc 10:00 tiền mặt số 0901234567")
    )
    await ep.process_message(ChatRequest(session_id=sid2, message="123456"))
    r_cancel = await ep.process_message(ChatRequest(session_id=sid2, message="Không"))
    assert "Đã hủy thao tác mua gói" in r_cancel.message


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "branch_text,expected_branch",
    [
        ("An Nhiên - Bến Thành", "An Nhiên - Bến Thành"),
        ("Bến Thành", "An Nhiên - Bến Thành"),
        ("bến thành", "An Nhiên - Bến Thành"),
        ("ben thanh", "An Nhiên - Bến Thành"),
        ("Thảo Điền", "An Nhiên - Thảo Điền"),
        ("phu nhuan", "An Nhiên - Phú Nhuận"),
    ],
)
async def test_purchase_package_branch_vietnamese_text_fallback(branch_text: str, expected_branch: str):
    http = MagicMock()
    http.get = AsyncMock(side_effect=lambda path, **kw: {
        "/packages/plans": _sample_plans(),
        "/shops": _sample_shops(),
        "/shops/1/courses": _sample_courses(),
        "/shops/2/courses": _sample_courses(),
        "/shops/3/courses": _sample_courses(),
        "/packages/plans/1/addons": _empty_package_addons(),
        "/packages/plans/1/quote": _base_package_quote(),
    }[path])
    ep = _build_endpoint(http)
    sid = f"sess-branch-{branch_text}"

    await ep.process_message(ChatRequest(session_id=sid, message="Tôi muốn mua gói massage"))
    r_pkg = await ep.process_message(ChatRequest(session_id=sid, choice=PackageChoice(type="package", packageId=1)))
    assert any(c.type == "branch" for c in r_pkg.choices)

    r_branch = await ep.process_message(ChatRequest(session_id=sid, message=branch_text))
    assert expected_branch in r_branch.message
    assert "ngày bắt đầu" in r_branch.message
    assert "Gói 30 ngày" in r_branch.message
    assert "chọn chi nhánh" not in r_branch.message.lower()


@pytest.mark.asyncio
async def test_purchase_package_with_treatment_and_payment_buttons_and_cash():
    def _multi_courses():
        return {
            "success": True,
            "data": [
                {"courseId": 10, "courseName": "Body Massage", "durations": [{"duration": 60, "price": 300000}], "courseType": "main"},
                {"courseId": 11, "courseName": "Aroma Therapy", "durations": [{"duration": 60, "price": 350000}], "courseType": "main"},
            ],
            "message": "Success",
        }

    http = MagicMock()
    http.get = AsyncMock(side_effect=lambda path, **kw: {
        "/packages/plans": _sample_plans(),
        "/shops": _sample_shops(),
        "/shops/1/courses": _multi_courses(),
        "/packages/plans/1/addons": _empty_package_addons(),
        "/packages/plans/1/quote": _base_package_quote(),
        "/packages/plans/1/preview": {
            "success": True,
            "data": {
                "planId": 1, "packageType": "daily", "shopId": 1, "courseId": 11,
                "startDate": "2026-12-06", "endDate": "2027-01-04",
                "fixedTime": "10:00", "serviceDuration": 60, "totalSessions": 30,
                "allAvailable": True, "occurrences": [], "unavailableDates": [],
            },
        },
    }[path])
    http.post = AsyncMock(side_effect=lambda path, **kw: {
        "/booking-access/challenges": {"success": True, "data": {"delivery": "terminal"}},
        "/booking-access/verifications": {"success": True, "data": {"accessToken": "tok-cash"}},
        "/packages": {
            "success": True,
            "data": {
                "packageId": 101, "code": "PK202612050101", "planName": "Gói 30 ngày",
                "price": 7200000, "status": "pending", "paymentMethod": "cash",
                "startDate": "2026-12-06", "endDate": "2027-01-04",
            },
            "message": "Package created",
        },
    }[path])

    ep = _build_endpoint(http)
    sid = "sess-full-buttons"

    await ep.process_message(ChatRequest(session_id=sid, message="Tôi muốn mua gói massage"))
    await ep.process_message(ChatRequest(session_id=sid, choice=PackageChoice(type="package", packageId=1)))
    r_branch = await ep.process_message(ChatRequest(session_id=sid, choice=BranchChoice(type="branch", branchId=1)))
    assert [c.type for c in r_branch.choices] == ["treatment", "treatment"]
    assert [c.courseId for c in r_branch.choices] == [10, 11]

    r_treat = await ep.process_message(ChatRequest(session_id=sid, choice=TreatmentChoice(type="treatment", courseId=11)))
    assert "ngày bắt đầu" in r_treat.message

    r_dt = await ep.process_message(ChatRequest(session_id=sid, message="2026-12-06 lúc 10:00"))
    assert [c.type for c in r_dt.choices] == ["payment_method", "payment_method"]
    assert [c.method for c in r_dt.choices] == ["qr", "cash"]

    await ep.process_message(ChatRequest(session_id=sid, choice=PaymentMethodChoice(type="payment_method", method="cash")))
    await ep.process_message(ChatRequest(session_id=sid, message="0901234567"))
    r_otp = await ep.process_message(ChatRequest(session_id=sid, message="123456"))
    assert r_otp.phase == ConversationPhase.CONFIRMING_ACTION

    r_done = await ep.process_message(ChatRequest(session_id=sid, choice=ConfirmationChoice(type="confirmation", action="confirm")))
    assert r_done.success is True
    assert "PK202612050101" in r_done.message
    assert "An Nhiên - Bến Thành" in r_done.message
    assert "tại quầy" in r_done.message.lower()
    assert "chờ thanh toán" in r_done.message.lower()
    assert "thanh toán ngay" not in r_done.message.lower()
    assert "qr" not in r_done.message.lower()
    assert r_done.data is not None
    assert r_done.data["paymentMethod"] == "cash"
    assert r_done.data["status"] == "pending"
    assert "invoiceUrl" not in r_done.data


@pytest.mark.asyncio
async def test_redis_session_store_restores_token_for_purchase_and_hold():
    from chatbot.session.store import RedisSessionStore

    class FakeRedis:
        def __init__(self):
            self.kv = {}

        async def get(self, key):
            return self.kv.get(key)

        async def setex(self, key, ttl, value):
            self.kv[key] = value

        async def delete(self, key):
            self.kv.pop(key, None)
            return 1

    store = RedisSessionStore(Settings())
    fake = FakeRedis()
    store._redis = fake  # type: ignore[attr-defined]

    import time
    session = SessionData(
        session_id="redis-pkg-1",
        conversation_state={
            "lookup_access_token": "jwt-abc",
            "lookup_access_phone": "0901234567",
            "lookup_access_verified_at": time.time(),
            "pending_action": {
                "tool_name": "purchasePackage",
                "arguments": {"phoneNumber": "0901234567", "planId": 1, "accessToken": "jwt-abc"},
                "status": "pending",
            },
        },
    )
    await store.save_session(session)
    loaded = await store.get_session("redis-pkg-1")
    assert loaded is not None
    assert loaded.conversation_state["pending_action"]["arguments"]["accessToken"] == "jwt-abc"


@pytest.mark.asyncio
async def test_expired_verification_at_confirmation_prompts_new_otp():
    http = MagicMock()
    http.get = AsyncMock(side_effect=lambda path, **kw: {
        "/packages/plans": _sample_plans(),
        "/shops": _sample_shops(),
        "/shops/1/courses": _sample_courses(),
        "/packages/plans/1/addons": _empty_package_addons(),
        "/packages/plans/1/quote": _base_package_quote(),
        "/packages/plans/1/preview": {
            "success": True,
            "data": {
                "planId": 1, "packageType": "daily", "shopId": 1, "courseId": 10,
                "startDate": "2026-12-06", "endDate": "2027-01-04",
                "fixedTime": "10:00", "serviceDuration": 60, "totalSessions": 30,
                "allAvailable": True, "occurrences": [], "unavailableDates": [],
            },
        },
    }[path])
    http.post = AsyncMock(side_effect=lambda path, **kw: {
        "/booking-access/challenges": {"success": True, "data": {"delivery": "terminal"}},
        "/booking-access/verifications": {"success": True, "data": {"accessToken": "tok-new"}},
    }[path])

    ep = _build_endpoint(http)
    sid = "sess-expired-otp"
    await ep.process_message(ChatRequest(session_id=sid, message="Tôi muốn mua gói massage"))
    await ep.process_message(ChatRequest(session_id=sid, choice=PackageChoice(type="package", packageId=1)))
    await ep.process_message(ChatRequest(session_id=sid, choice=BranchChoice(type="branch", branchId=1)))
    await ep.process_message(ChatRequest(session_id=sid, message="2026-12-06 lúc 10:00 chuyển khoản QR số 0901234567"))
    await ep.process_message(ChatRequest(session_id=sid, message="123456"))

    # Simulate token expiration in session store before user confirms
    ep._session_store._tokens.pop(sid, None)  # type: ignore[attr-defined]

    r_conf = await ep.process_message(ChatRequest(session_id=sid, choice=ConfirmationChoice(type="confirmation", action="confirm")))
    assert r_conf.success is False
    assert "hết hạn" in r_conf.message.lower()
    assert "6 chữ số" in r_conf.message.lower()


@pytest.mark.asyncio
async def test_view_active_packages_success_and_empty():
    http = MagicMock()
    http.post = AsyncMock(side_effect=lambda path, **kw: {
        "/booking-access/challenges": {"success": True, "data": {"delivery": "terminal"}},
        "/booking-access/verifications": {"success": True, "data": {"accessToken": "tok-pkg"}},
    }[path])
    http.get = AsyncMock(side_effect=lambda path, **kw: {
        "/packages": {
            "success": True,
            "data": [{
                "packageId": 5, "code": "PK005", "phoneNumber": "0901234567",
                "planName": "Gói 30 ngày", "planDays": 30, "totalSessions": 30,
                "slotTime": "10:00", "startDate": "2026-12-01", "endDate": "2026-12-30",
                "price": 7200000, "status": "active", "remainingDays": 25,
                "usedDays": 5, "bonusTicketsLeft": 1, "holdDaysLeft": 60,
            }],
        },
        "/packages/5": {
            "success": True,
            "data": {
                "packageId": 5, "code": "PK005", "phoneNumber": "0901234567",
                "planName": "Gói 30 ngày", "planDays": 30, "totalSessions": 30,
                "slotTime": "10:00", "startDate": "2026-12-01", "endDate": "2026-12-30",
                "price": 7200000, "status": "active", "remainingDays": 25,
                "usedDays": 5, "bonusTicketsLeft": 1, "holdDaysLeft": 60,
                "bookings": [{"bookingId": 1, "bookingCode": "BK1", "bookingDate": "2026-12-02", "startTime": "10:00", "status": "COMPLETED"}],
            },
        },
    }[path])

    ep = _build_endpoint(http)
    sid = "sess-view-pkg"
    await ep.process_message(ChatRequest(session_id=sid, message="Xem gói đang sử dụng 0901234567"))
    r2 = await ep.process_message(ChatRequest(session_id=sid, message="123456"))
    assert "PK005" in r2.message
    assert "25/30" in r2.message
    assert "2026-12-02" in r2.message

    # Empty packages scenario
    http.get = AsyncMock(return_value={"success": True, "data": []})
    r3 = await ep.process_message(ChatRequest(session_id=sid, message="Xem gói đang sử dụng"))
    assert "chưa có gói" in r3.message.lower()


@pytest.mark.asyncio
async def test_pause_package_success_and_ineligible():
    http = MagicMock()
    http.post = AsyncMock(side_effect=lambda path, **kw: {
        "/booking-access/challenges": {"success": True, "data": {"delivery": "terminal"}},
        "/booking-access/verifications": {"success": True, "data": {"accessToken": "tok-hold"}},
        "/packages/5/hold": {
            "success": True,
            "data": {
                "packageId": 5, "code": "PK005", "status": "active",
                "endDate": "2027-01-04", "holdDaysUsed": 5, "holdDaysLeft": 55,
            },
        },
    }[path])
    http.get = AsyncMock(side_effect=lambda path, **kw: {
        "/packages": {
            "success": True,
            "data": [{
                "packageId": 5, "code": "PK005", "phoneNumber": "0901234567",
                "planName": "Gói 30 ngày", "planDays": 30, "totalSessions": 30,
                "slotTime": "10:00", "startDate": "2026-12-01", "endDate": "2026-12-30",
                "price": 7200000, "status": "active", "remainingDays": 25,
                "usedDays": 5, "bonusTicketsLeft": 1, "holdDaysLeft": 60,
            }],
        },
        "/packages/5/hold-eligibility": {
            "success": True,
            "data": {
                "eligible": True, "packageId": 5, "code": "PK005", "planName": "Gói 30 ngày",
                "status": "active", "maxHoldDays": 60, "holdDaysUsed": 0, "holdDaysLeft": 60,
                "minStartDate": "2026-12-06", "freeCancelWindowHours": 2,
            },
        },
    }[path])

    ep = _build_endpoint(http)
    sid = "sess-pause-1"
    await ep.process_message(ChatRequest(session_id=sid, message="Tạm dừng gói từ 2026-12-06 5 ngày 0901234567"))
    r2 = await ep.process_message(ChatRequest(session_id=sid, message="123456"))
    assert r2.phase == ConversationPhase.CONFIRMING_ACTION
    assert "xác nhận" in r2.message.lower()

    r3 = await ep.process_message(ChatRequest(session_id=sid, message="Có"))
    assert r3.success is True
    assert "2027-01-04" in r3.message

    # Ineligible scenario
    http.get = AsyncMock(side_effect=lambda path, **kw: {
        "/packages": {
            "success": True,
            "data": [{
                "packageId": 5, "code": "PK005", "phoneNumber": "0901234567",
                "planName": "Gói 30 ngày", "planDays": 30, "totalSessions": 30,
                "slotTime": "10:00", "startDate": "2026-12-01", "endDate": "2026-12-30",
                "price": 7200000, "status": "pending", "remainingDays": 30,
                "usedDays": 0, "bonusTicketsLeft": 1, "holdDaysLeft": 60,
            }],
        },
        "/packages/5/hold-eligibility": {
            "success": True,
            "data": {
                "eligible": False, "packageId": 5, "code": "PK005", "planName": "Gói 30 ngày",
                "status": "pending", "maxHoldDays": 60, "holdDaysUsed": 0, "holdDaysLeft": 60,
                "minStartDate": "2026-12-06", "freeCancelWindowHours": 2,
                "errorCode": "PACKAGE_NOT_ACTIVE", "reason": "Only an active package can be held",
            },
        },
    }[path])
    r_fail = await ep.process_message(ChatRequest(session_id=sid, message="Tạm dừng gói"))
    assert r_fail.success is False
    assert "không đủ điều kiện" in r_fail.message.lower()


@pytest.mark.asyncio
async def test_view_invoices_success_and_not_found():
    http = MagicMock()
    http.post = AsyncMock(side_effect=lambda path, **kw: {
        "/booking-access/challenges": {"success": True, "data": {"delivery": "terminal"}},
        "/booking-access/verifications": {"success": True, "data": {"accessToken": "tok-inv"}},
    }[path])

    def _get(path, **kw):
        if path == "/invoices":
            return {
                "success": True,
                "data": [{
                    "invoiceNumber": "HD202612050001", "kind": "booking", "referenceCode": "BK202612050001",
                    "date": "2026-12-05T02:23:00+00:00", "shopName": "Chi nhánh Quận 1",
                    "services": ["Body Massage"], "amount": 300000,
                    "paymentMethod": "qr", "paymentStatus": "paid", "provisional": False,
                }],
            }
        if path == "/invoices/HD202612050001":
            return {
                "success": True,
                "data": {
                    "invoiceNumber": "HD202612050001", "kind": "booking", "referenceCode": "BK202612050001",
                    "date": "2026-12-05T02:23:00+00:00", "shopName": "Chi nhánh Quận 1",
                    "services": ["Body Massage"], "amount": 300000,
                    "paymentMethod": "qr", "paymentStatus": "paid", "provisional": False,
                },
            }
        raise ChatbotError(ChatbotErrorCode.NOT_FOUND, "Invoice not found")

    http.get = AsyncMock(side_effect=_get)
    ep = _build_endpoint(http)
    sid = "sess-inv"
    await ep.process_message(ChatRequest(session_id=sid, message="Xem hóa đơn của tôi 0901234567"))
    r2 = await ep.process_message(ChatRequest(session_id=sid, message="123456"))
    assert "HD202612050001" in r2.message
    assert "05/12/2026 09:23" in r2.message
    assert "300.000đ" in r2.message

    r3 = await ep.process_message(ChatRequest(session_id=sid, message="HD202612050001"))
    assert "Chi tiết hóa đơn" in r3.message

    r_miss = await ep.process_message(ChatRequest(session_id=sid, message="Xem hóa đơn HD99999999"))
    assert r_miss.success is False
    assert "Không tìm thấy hóa đơn" in r_miss.message


@pytest.mark.asyncio
async def test_view_loyalty_success_and_error():
    http = MagicMock()
    http.post = AsyncMock(side_effect=lambda path, **kw: {
        "/booking-access/challenges": {"success": True, "data": {"delivery": "terminal"}},
        "/booking-access/verifications": {"success": True, "data": {"accessToken": "tok-loy"}},
    }[path])
    http.get = AsyncMock(return_value={
        "success": True,
        "data": {
            "customerId": 1, "rank": "Silver", "discountPercent": 5, "earnMultiplier": 1.2,
            "rewardPoints": 250, "rewardPointValue": 100, "maxRedeemPercent": 30,
            "pointLifetimeDays": 365, "totalPointsEarned": 400, "totalPointsRedeemed": 150,
            "expiringSoonPoints": 20, "tierPoints": 1200, "spendLast12Months": 12000000,
            "nextRank": {"name": "Gold", "spendNeeded": 18000000},
            "tiers": [],
            "recent": [{"kind": "earn", "rewardPoints": 36, "spend": 300000, "note": "Earned from payment", "createdAt": "2026-12-05T02:23:00+00:00"}],
        },
    })

    ep = _build_endpoint(http)
    sid = "sess-loy"
    await ep.process_message(ChatRequest(session_id=sid, message="Xem điểm tích lũy 0901234567"))
    r2 = await ep.process_message(ChatRequest(session_id=sid, message="123456"))
    assert "Silver" in r2.message
    assert "250 điểm" in r2.message
    assert "400 điểm" in r2.message
    assert "150 điểm" in r2.message
    assert "30%" in r2.message

    http.get = AsyncMock(side_effect=ChatbotError(ChatbotErrorCode.GATEWAY_CONNECTION_ERROR, "Flask down"))
    r_err = await ep.process_message(ChatRequest(session_id=sid, message="Xem điểm tích lũy"))
    assert r_err.success is False
    assert "Không thể tải thông tin điểm tích lũy" in r_err.message
