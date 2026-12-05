"""Regression and safety tests for Phase 2 NLU, slot extraction, and RAG Evidence Gate."""

from datetime import date
from unittest.mock import patch

import pytest

from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.conversation.booking_details import extract_booking_details
from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.gateway.errors import GatewayTimeoutError
from chatbot.knowledge.answering import answerable_items
from chatbot.models import CreateBookingResponse, FAQCitation, FAQItem
from chatbot.tests.test_customer_experience import send, setup_journey


def test_conflicting_intent_prefixes_and_booking_vs_modify():
    ep = ChatEndpoint()
    assert ep._classify_intent("What branches do you operate?").intent.value == "search_shops"
    assert ep._classify_intent("Can we shift my booking from today to tomorrow at 3pm?").intent.value == "modify_booking"
    assert ep._classify_intent("Tôi muốn đổi giờ đặt lịch.").intent.value == "modify_booking"
    assert ep._classify_intent("Đổi lịch hẹn của mình từ 15h sang 17h30 ngày mai giúp nhé").intent.value == "modify_booking"


def test_vietnamese_no_diacritics_and_mixed_intents():
    ep = ChatEndpoint()
    assert ep._classify_intent("dat lich cho hai vo chong luc 7 gio toi ngay mai 60 phut").intent.value == "book_massage"
    assert ep._classify_intent("Schedule giup minh 2 khach massage chan luc 12 gio trua nay").intent.value == "book_massage"
    assert ep._classify_intent("cho xem danh sach chi nhanh spa").intent.value == "search_shops"
    assert ep._classify_intent("xin huy lich hen da dat chieu nay").intent.value == "cancel_booking"


def test_time_date_number_word_and_duration_extraction():
    with patch("chatbot.conversation.booking_details.local_today", return_value=date(2026, 12, 1)):
        s1 = extract_booking_details("Đặt cho hai vợ chồng lúc 9 rưỡi sáng mai 90 phút")
        assert s1["number_of_people"] == 2
        assert s1["start_time"] == "09:30"
        assert s1["date"] == "2026-12-02"
        assert s1["duration"] == 90

        s2 = extract_booking_details("11:00 trưa mai nửa tiếng một mình")
        assert s2["start_time"] == "11:00"
        assert s2["date"] == "2026-12-02"
        assert s2["duration"] == 30
        assert s2["number_of_people"] == 1

        s3 = extract_booking_details("Lịch hẹn ngày 15 tháng 12 lúc 7 giờ tối một tiếng rưỡi cả gia đình")
        assert s3["date"] == "2026-12-15"
        assert s3["start_time"] == "19:00"
        assert s3["duration"] == 90
        assert s3["number_of_people"] == 4

        s4 = extract_booking_details("Book next Monday around 3pm, 15/12")
        assert s4["date"] == "2026-12-15"
        assert s4["time_preference"] == "around:15:00"

        s5 = extract_booking_details("Cuối tuần này 12 giờ trưa")
        assert s5["date"] == "2026-12-05"
        assert s5["start_time"] == "12:00"


def test_phone_otp_protection_and_low_confidence_fallback():
    ep = ChatEndpoint()
    assert ep._classify_intent("0901234567").intent.value == "unknown"
    assert ep._classify_intent("123456").intent.value == "unknown"
    assert ep._classify_intent("asdf qwerty gibberish").intent.value == "unknown"

    phone_slots = extract_booking_details("Số của mình là 0901234567")
    assert phone_slots == {"phone_number": "0901234567"}
    otp_slots = extract_booking_details("123456")
    assert "number_of_people" not in otp_slots
    assert "start_time" not in otp_slots


def test_rag_unsupported_abstention_and_false_positive_prevention():
    items = [
        FAQItem(
            content="Spa chấp nhận thanh toán tiền mặt và VietQR tại chi nhánh.",
            score=0.52,
            citation=FAQCitation(source_file="faq.md", document_title="FAQ", heading="Thanh toán"),
        ),
        FAQItem(
            content="Mỗi chi nhánh đều có phòng cặp đôi và phòng VIP riêng tư.",
            score=0.55,
            citation=FAQCitation(source_file="faq.md", document_title="FAQ", heading="Phòng riêng"),
        ),
    ]
    assert answerable_items("Can I pay using Bitcoin cryptocurrency?", items) == []
    assert answerable_items("Tôi có thể mang thú cưng vào phòng trị liệu được không?", items) == []


@pytest.mark.asyncio
async def test_multiturn_state_pending_action_invalidation_and_idempotency():
    # 1. Draft edit invalidates prior PendingAction without writing
    ep, sessions, _, create = setup_journey([("17:00", 3)])
    for msg in ("Book a massage for 2 people tomorrow at 5pm for 15m", "Shinjuku Store", "Full Body Massage", "yes", "0901234567"):
        await send(ep, msg)
    assert create.execute.await_count == 0
    state1 = ConversationState(**sessions["s1"].conversation_state)
    assert state1.pending_action is not None
    key1 = state1.pending_action.arguments["idempotencyKey"]

    await ep.process_message(ChatRequest(message="Actually make it 3 people", session_id="s1"))
    assert create.execute.await_count == 0
    await ep.process_message(ChatRequest(message="yes", session_id="s1"))
    state2 = ConversationState(**sessions["s1"].conversation_state)
    assert state2.pending_action is not None
    assert state2.pending_action.arguments["idempotencyKey"] != key1

    # 2. Timeout + retry reuses identical idempotencyKey in a fresh session
    ep2, sessions2, _, create2 = setup_journey([("17:00", 2)])
    for msg in ("Book a massage for 2 people tomorrow at 5pm for 15m", "Shinjuku Store", "Full Body Massage", "yes", "0901234567"):
        await send(ep2, msg)
    key_idem = ConversationState(**sessions2["s1"].conversation_state).pending_action.arguments["idempotencyKey"]
    create2.execute.side_effect = [
        GatewayTimeoutError(),
        CreateBookingResponse(success=True, bookingId=99, bookingCode="BK202612050099"),
    ]
    uncertain = await ep2.process_message(ChatRequest(message="yes", session_id="s1"))
    assert uncertain.phase == ConversationPhase.BOOKING_UNCERTAIN
    done = await ep2.process_message(ChatRequest(message="check result", session_id="s1"))
    assert done.phase == ConversationPhase.BOOKING_COMPLETE
    assert [str(c.args[0].idempotencyKey) for c in create2.execute.await_args_list] == [key_idem, key_idem]
