"""End-to-end verification of the 10 RAG & live-API routing scenarios."""

from datetime import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from chatbot.app.chat_endpoint import ChatRequest
from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.models import (
    CourseInfo,
    FAQCitation,
    FAQItem,
    FAQSearchResponse,
    SearchCoursesResponse,
    SearchShopsResponse,
    ShopInfo,
)
from chatbot.session.store import SessionData
from chatbot.tests.test_chat_endpoint import make_endpoint


def _make_faq_tool(items: list[FAQItem]) -> MagicMock:
    tool = MagicMock()
    tool.execute = AsyncMock(
        return_value=FAQSearchResponse(success=True, message="Found", data=items)
    )
    return tool


@pytest.mark.asyncio
async def test_scenario_1_general_faq_uses_rag() -> None:
    endpoint = make_endpoint()
    faq = _make_faq_tool([
        FAQItem(
            content="How can I book a massage?\n\nYou can make a booking through this website or chatbot.",
            score=0.85,
            citation=FAQCitation(source_file="docs/knowledge/faq.md", document_title="Frequently Asked Questions", heading="How can I book a massage?"),
        )
    ])
    endpoint._tool_registry.has.side_effect = lambda name: name == "faqSearch"
    endpoint._tool_registry.get.side_effect = lambda name: faq if name == "faqSearch" else MagicMock()

    resp = await endpoint.process_message(ChatRequest(message="How can I book a massage?", session_id="s1"))
    assert resp.success
    assert "website or chatbot" in resp.message
    assert "Source:" in resp.message
    faq.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_scenario_2_specific_service_routes_to_flask_catalog() -> None:
    endpoint = make_endpoint()
    state = ConversationState(phase=ConversationPhase.GREETING)
    state.information_context.shop_id = 1
    endpoint._session_store.get_session = AsyncMock(
        return_value=SessionData(session_id="s2", conversation_state=state.model_dump())
    )
    shops = MagicMock()
    shops.execute = AsyncMock(return_value=SearchShopsResponse(
        success=True, message="OK",
        data=[ShopInfo(shopId=1, shopName="District 1 Spa", address="123 Le Loi", phoneNumber="0901", status="Open", openTime=time(9), closeTime=time(21))],
    ))
    courses = MagicMock()
    courses.execute = AsyncMock(return_value=SearchCoursesResponse(
        success=True, message="OK",
        data=[CourseInfo(courseId=5, courseName="Massage Chân", duration=60, price=350000, courseType="main", status="Active")],
    ))
    endpoint._tool_registry.get.side_effect = lambda name: {"searchShops": shops, "searchCourses": courses}[name]

    resp = await endpoint.process_message(ChatRequest(message="Bên mình có massage chân không?", session_id="s2"))
    assert resp.success
    assert "District 1 Spa" in resp.message or "Massage Chân" in resp.message
    shops.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_scenario_3_recurring_package_uses_rag() -> None:
    endpoint = make_endpoint()
    faq = _make_faq_tool([
        FAQItem(
            content="Gói massage hàng tuần hoạt động như thế nào?\n\nGói hàng tuần đặt lịch định kỳ vào một thứ cố định trong tuần và một khung giờ cố định.",
            score=0.88,
            citation=FAQCitation(source_file="docs/knowledge/packages_vi.md", document_title="Hướng dẫn Gói Massage Định kỳ", heading="Gói massage hàng tuần hoạt động như thế nào?"),
        )
    ])
    endpoint._tool_registry.has.side_effect = lambda name: name == "faqSearch"
    endpoint._tool_registry.get.side_effect = lambda name: faq if name == "faqSearch" else MagicMock()

    resp = await endpoint.process_message(ChatRequest(message="Gói massage hàng tuần hoạt động như thế nào?", session_id="s3"))
    assert resp.success
    assert "thứ cố định trong tuần" in resp.message
    assert "Nguồn:" in resp.message


@pytest.mark.asyncio
async def test_scenario_4_followup_without_repeating_subject() -> None:
    endpoint = make_endpoint()
    state = ConversationState(phase=ConversationPhase.GREETING)
    state.information_context.faq_topic = "goi hang tuan"
    endpoint._session_store.get_session = AsyncMock(
        return_value=SessionData(session_id="s4", conversation_state=state.model_dump())
    )
    faq = _make_faq_tool([
        FAQItem(
            content="Tôi có thể tạm dừng (bảo lưu) hoặc chuyển nhượng gói không?\n\nGói hàng ngày có thể tạm dừng (hold) tối đa tổng cộng 60 ngày.",
            score=0.72,
            citation=FAQCitation(source_file="docs/knowledge/packages_vi.md", document_title="Hướng dẫn Gói Massage Định kỳ", heading="Tôi có thể tạm dừng (bảo lưu) hoặc chuyển nhượng gói không?"),
        )
    ])
    endpoint._tool_registry.has.side_effect = lambda name: name == "faqSearch"
    endpoint._tool_registry.get.side_effect = lambda name: faq if name == "faqSearch" else MagicMock()

    resp = await endpoint.process_message(ChatRequest(message="Còn bảo lưu nó thì sao?", session_id="s4"))
    assert resp.success
    called_req = faq.execute.await_args.args[0]
    assert "goi hang tuan" in called_req.query
    assert "60 ngày" in resp.message


@pytest.mark.asyncio
async def test_scenario_5_unaccented_vietnamese_uses_rag() -> None:
    endpoint = make_endpoint()
    faq = _make_faq_tool([
        FAQItem(
            content="Tôi muốn hủy lịch hoặc đổi giờ đặt lịch thì làm thế nào?\n\nKhách hàng có thể xem, thay đổi hoặc hủy lịch sau khi xác thực mã OTP.",
            score=0.82,
            citation=FAQCitation(source_file="docs/knowledge/faq_vi.md", document_title="Câu hỏi thường gặp", heading="Tôi muốn hủy lịch hoặc đổi giờ đặt lịch thì làm thế nào?"),
        )
    ])
    endpoint._tool_registry.has.side_effect = lambda name: name == "faqSearch"
    endpoint._tool_registry.get.side_effect = lambda name: faq if name == "faqSearch" else MagicMock()

    resp = await endpoint.process_message(ChatRequest(message="Toi muon huy lich thi lam the nao?", session_id="s5"))
    assert resp.success
    assert "OTP" in resp.message


@pytest.mark.asyncio
async def test_scenario_6_english_loyalty_query_uses_rag() -> None:
    endpoint = make_endpoint()
    faq = _make_faq_tool([
        FAQItem(
            content="How do loyalty tiers and Reward Points work?\n\nMembership tiers are Bronze, Silver, Gold, and Platinum based on rolling 12-month spend.",
            score=0.86,
            citation=FAQCitation(source_file="docs/knowledge/policies.md", document_title="Spa Policies and Loyalty Rules", heading="How do loyalty tiers and Reward Points work?"),
        )
    ])
    endpoint._tool_registry.has.side_effect = lambda name: name == "faqSearch"
    endpoint._tool_registry.get.side_effect = lambda name: faq if name == "faqSearch" else MagicMock()

    resp = await endpoint.process_message(ChatRequest(message="How do loyalty points and membership tiers work?", session_id="s6"))
    assert resp.success
    assert "Platinum" in resp.message


@pytest.mark.asyncio
async def test_scenario_7_policy_question_uses_rag() -> None:
    endpoint = make_endpoint()
    faq = _make_faq_tool([
        FAQItem(
            content="What is the cancellation deadline and late-cancellation policy?\n\nCancelling less than 2 hours before start is a late cancellation; 3 within 90 days trigger restriction.",
            score=0.84,
            citation=FAQCitation(source_file="docs/knowledge/policies.md", document_title="Spa Policies and Loyalty Rules", heading="What is the cancellation deadline and late-cancellation policy?"),
        )
    ])
    endpoint._tool_registry.has.side_effect = lambda name: name == "faqSearch"
    endpoint._tool_registry.get.side_effect = lambda name: faq if name == "faqSearch" else MagicMock()

    resp = await endpoint.process_message(ChatRequest(message="What happens if I cancel less than 2 hours before my booking?", session_id="s7"))
    assert resp.success
    assert "late cancellation" in resp.message


@pytest.mark.asyncio
async def test_scenario_8_unsupported_question_abstains() -> None:
    endpoint = make_endpoint()
    faq = _make_faq_tool([
        FAQItem(
            content="How can I book a massage?\n\nBook through this website or chatbot.",
            score=0.40,
            citation=FAQCitation(source_file="docs/knowledge/faq.md", document_title="Frequently Asked Questions", heading="How can I book a massage?"),
        )
    ])
    endpoint._tool_registry.has.side_effect = lambda name: name == "faqSearch"
    endpoint._tool_registry.get.side_effect = lambda name: faq if name == "faqSearch" else MagicMock()

    resp = await endpoint.process_message(ChatRequest(message="Do you provide airport pickup?", session_id="s8"))
    assert resp.success
    assert resp.data == []
    assert "Source:" not in resp.message
    assert "couldn't find a reliable answer" in resp.message


@pytest.mark.asyncio
async def test_scenario_9_live_availability_does_not_use_rag() -> None:
    endpoint = make_endpoint()
    faq = _make_faq_tool([])
    shops = MagicMock()
    shops.execute = AsyncMock(return_value=SearchShopsResponse(
        success=True, message="OK",
        data=[ShopInfo(shopId=1, shopName="District 1 Spa", address="123 Le Loi", phoneNumber="0901", status="Open", openTime=time(9), closeTime=time(21))],
    ))
    endpoint._tool_registry.has.side_effect = lambda name: name == "faqSearch"
    endpoint._tool_registry.get.side_effect = lambda name: {"faqSearch": faq, "searchShops": shops}.get(name, MagicMock())

    # "Còn giờ trống lúc 13:00 không?" is an availability inquiry, not a static FAQ.
    resp = await endpoint.process_message(ChatRequest(message="Còn giờ trống lúc 13:00 không?", session_id="s9"))
    assert resp.success
    faq.execute.assert_not_awaited()
    shops.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_scenario_10_personal_booking_lookup_does_not_use_rag() -> None:
    endpoint = make_endpoint()
    faq = _make_faq_tool([])
    endpoint._tool_registry.has.side_effect = lambda name: name == "faqSearch"
    endpoint._tool_registry.get.side_effect = lambda name: faq if name == "faqSearch" else MagicMock()
    endpoint._http_client.post = AsyncMock(return_value={"challengeSent": True, "expiresInSeconds": 300})

    resp = await endpoint.process_message(ChatRequest(message="Check my booking status for 0901234567", session_id="s10"))
    assert resp.success
    faq.execute.assert_not_awaited()
    endpoint._http_client.post.assert_awaited_once()
