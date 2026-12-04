"""Tests for chatbot OTP verification and loyalty discount integration."""

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from chatbot.app.chat_endpoint import ChatRequest
from chatbot.conversation.booking_details import local_today
from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.gateway.errors import ChatbotError, ChatbotErrorCode
from chatbot.models import CreateBookingRequest, CreateBookingResponse
from chatbot.tests.test_customer_experience import setup_journey


@pytest.mark.asyncio
async def test_chatbot_requires_otp_preserves_context_and_applies_loyalty_quote():
    endpoint, sessions, _, create_tool = setup_journey([("17:00", 2)])

    def _quote_post(path, json=None, headers=None):
        if path.endswith("/challenges"):
            return {"success": True, "data": {"delivery": "terminal"}}
        if path.endswith("/verifications"):
            if (json or {}).get("code") != "654321":
                raise ChatbotError(ChatbotErrorCode.UNAUTHORIZED, "Invalid or expired verification code")
            return {"success": True, "data": {"accessToken": "jwt-gold-token"}}
        if path.endswith("/bookings/quote"):
            assert headers == {"Authorization": "Bearer jwt-gold-token"}
            return {
                "success": True,
                "data": {
                    "originalAmount": 500000,
                    "loyaltyRank": "Gold",
                    "discountPercent": 10,
                    "discountAmount": 50000,
                    "finalAmount": 450000,
                    "currency": "VND",
                },
            }
        raise AssertionError(f"Unexpected path {path}")

    endpoint._http_client.post = AsyncMock(side_effect=_quote_post)
    create_tool.execute = AsyncMock(return_value=CreateBookingResponse(
        success=True,
        bookingId=101,
        bookingCode="BK202612040001",
        status="CONFIRMED",
        originalAmount=500000,
        loyaltyRank="Gold",
        discountPercent=10,
        discountAmount=50000,
        finalAmount=450000,
        totalAmount=450000,
        currency="VND",
    ))

    # FAQ before verification works without OTP
    faq_resp = await endpoint.process_message(ChatRequest(message="Can couples book together?", session_id="s1"))
    assert faq_resp.success

    # Provide booking details using setup_journey's catalog (Full Body Massage 15m at Shinjuku Store)
    await endpoint.process_message(ChatRequest(message="Book a massage for 1 person tomorrow at 17:00 for 15m", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="Shinjuku Store", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="Full Body Massage", session_id="s1"))
    await endpoint.process_message(ChatRequest(choice={"type": "service_confirmation"}, session_id="s1"))
    await endpoint.process_message(ChatRequest(message="yes", session_id="s1"))

    # Enter phone -> triggers OTP challenge, preserves booking context
    otp_prompt = await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    assert "6-digit verification code" in otp_prompt.message
    assert create_tool.execute.call_count == 0
    state = ConversationState.model_validate(sessions["s1"].conversation_state)
    assert state.awaiting_booking_verification is True
    assert state.booking_context.shop_id == 1
    assert state.booking_context.start_time == "17:00"

    # Invalid OTP is rejected and context is still preserved
    bad_otp = await endpoint.process_message(ChatRequest(message="000000", session_id="s1"))
    assert not bad_otp.success
    assert create_tool.execute.call_count == 0

    # Valid OTP automatically resumes booking flow, quotes from Flask, and displays Gold 10% discount
    resumed = await endpoint.process_message(ChatRequest(message="654321", session_id="s1"))
    assert resumed.phase == ConversationPhase.CONFIRMING_ACTION
    assert "Gold" in resumed.message
    assert "10%" in resumed.message
    assert "450,000" in resumed.message
    assert "500,000" in resumed.message

    # Confirm booking -> CreateBookingTool receives accessToken
    confirmed = await endpoint.process_message(ChatRequest(message="yes", session_id="s1"))
    assert confirmed.phase == ConversationPhase.BOOKING_COMPLETE
    req_sent = create_tool.execute.call_args.args[0]
    assert isinstance(req_sent, CreateBookingRequest)
    assert req_sent.accessToken == "jwt-gold-token"
    assert "450,000" in confirmed.message


@pytest.mark.asyncio
async def test_chatbot_reuses_verified_session_and_rechecks_when_phone_changes():
    endpoint, sessions, _, _ = setup_journey([("17:00", 2)])
    challenges_sent = []

    def _post(path, json=None, headers=None):
        if path.endswith("/challenges"):
            challenges_sent.append((json or {}).get("phoneNumber"))
            return {"success": True, "data": {"delivery": "terminal"}}
        if path.endswith("/verifications"):
            return {"success": True, "data": {"accessToken": f"tok-{(json or {}).get('phoneNumber')}"}}
        if path.endswith("/bookings/quote"):
            return {
                "success": True,
                "data": {
                    "originalAmount": 500000,
                    "loyaltyRank": "Silver",
                    "discountPercent": 5,
                    "discountAmount": 25000,
                    "finalAmount": 475000,
                    "currency": "VND",
                },
            }
        raise AssertionError(f"Unexpected path {path}")

    endpoint._http_client.post = AsyncMock(side_effect=_post)
    await endpoint.process_message(ChatRequest(message="Book a massage for 1 person tomorrow at 17:00 for 15m", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="Shinjuku Store", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="Full Body Massage", session_id="s1"))
    await endpoint.process_message(ChatRequest(choice={"type": "service_confirmation"}, session_id="s1"))
    await endpoint.process_message(ChatRequest(message="yes", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="0901234567", session_id="s1"))
    await endpoint.process_message(ChatRequest(message="123456", session_id="s1"))
    assert challenges_sent == ["0901234567"]

    # Change phone number -> must trigger a new OTP challenge
    changed = await endpoint.process_message(ChatRequest(message="change phone to 0909998888", session_id="s1"))
    assert "0909998888" in changed.message
    assert challenges_sent == ["0901234567", "0909998888"]
