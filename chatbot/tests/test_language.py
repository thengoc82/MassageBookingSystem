"""Language routing keeps booking values canonical and conversation state intact."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.conversation.language import canonicalize_vietnamese, detect_language, localize_reply
from chatbot.models.intent import IntentType
from chatbot.models import SearchShopsResponse
from chatbot.session.store import RedisSessionStore, SessionData


@pytest.mark.parametrize("message", [
    "Tôi muốn đặt lịch massage.",
    "Có nhân viên nào rảnh vào ngày mai không?",
    "Toi muon dat lich massage.",
    "Co nhan vien nao ranh vao ngay mai khong?",
])
def test_detects_vietnamese_with_and_without_accents(message: str) -> None:
    assert detect_language(message) == "vi"


@pytest.mark.parametrize("message, expected", [
    ("Tôi muốn đặt lịch massage.", IntentType.BOOK_MASSAGE),
    ("Toi muon dat lich massage.", IntentType.BOOK_MASSAGE),
    ("Có nhân viên nào rảnh vào ngày mai không?", IntentType.SEARCH_SLOTS),
    ("Tôi muốn đổi giờ đặt lịch.", IntentType.MODIFY_BOOKING),
    ("Chi nhánh nào còn chỗ?", IntentType.SEARCH_SHOPS),
    ("Tôi muốn đặt cho hai người.", IntentType.BOOK_MASSAGE),
    ("I want to book for two people.", IntentType.BOOK_MASSAGE),
])
def test_example_intents_use_existing_canonical_actions(message: str, expected: IntentType) -> None:
    endpoint = ChatEndpoint()
    canonical = canonicalize_vietnamese(message) if detect_language(message) == "vi" else message
    assert endpoint._classify_intent(canonical).intent == expected


def test_localized_booking_reply_preserves_booking_values() -> None:
    english = "Please confirm booking: Full Body 60 min at Sakura on 2026-12-10 at 10:00 for 2 people, 60 minutes, total 800,000 VND, phone 0901234567. Shall I book it?"
    vietnamese = localize_reply(english, "vi")
    assert "Vui lòng xác nhận" in vietnamese
    assert "2026-12-10" in vietnamese
    assert "800,000 VND" in vietnamese
    assert "0901234567" in vietnamese
    assert localize_reply(english, "en") == english


def test_backend_validation_reason_is_localized_without_exposing_raw_error() -> None:
    english = "The booking was not created: A valid phone number is required Please correct the details before confirming again."
    vietnamese = localize_reply(english, "vi")
    assert "Số điện thoại không hợp lệ" in vietnamese
    assert "valid phone number" not in vietnamese


@pytest.mark.asyncio
async def test_session_preserves_customer_language_for_ambiguous_followup() -> None:
    session = SessionData(session_id="language-session")
    store = MagicMock(spec=RedisSessionStore)
    store.get_session = AsyncMock(side_effect=[None, session])
    store.create_session = AsyncMock(return_value=session)
    store.save_session = AsyncMock()
    endpoint = ChatEndpoint(session_store=store)
    endpoint._initialized = True

    first = await endpoint.process_message(ChatRequest(message="Xin chào", session_id=session.session_id, locale="en"))
    second = await endpoint.process_message(ChatRequest(message="start over", session_id=session.session_id, locale="en"))

    assert "Xin chào" in first.message
    assert "Xin chào" in second.message
    assert session.context["locale"] == "vi"
    assert localize_reply("What date would you like?", "vi") == "Bạn muốn đặt vào ngày nào?"


@pytest.mark.asyncio
async def test_vietnamese_booking_uses_existing_shop_tool_and_localized_reply() -> None:
    session = SessionData(session_id="vi-booking")
    store = MagicMock(spec=RedisSessionStore)
    store.get_session = AsyncMock(return_value=None)
    store.create_session = AsyncMock(return_value=session)
    store.save_session = AsyncMock()
    tool = MagicMock()
    tool.execute = AsyncMock(return_value=SearchShopsResponse(success=True, data=[], message="Success"))
    registry = MagicMock()
    registry.get.return_value = tool
    endpoint = ChatEndpoint(session_store=store, tool_registry=registry)
    endpoint._initialized = True

    result = await endpoint.process_message(ChatRequest(message="Toi muon dat lich massage.", session_id=session.session_id))

    registry.get.assert_called_with("searchShops")
    assert "chi nhánh" in result.message
    assert session.context["locale"] == "vi"


def test_spoken_vietnamese_numbers_become_digits_before_a_time_or_count():
    from chatbot.conversation.language import spoken_numbers_to_digits as convert

    assert convert("đặt lịch lúc mười ba giờ") == "đặt lịch lúc 13 giờ"
    assert convert("mười ba giờ rưỡi") == "13:30 giờ"
    assert convert("hai người lúc mười lăm giờ ba mươi") == "2 người lúc 15:30 giờ"
    assert convert("hai mươi mốt giờ") == "21 giờ"
    assert convert("tôi muốn một chút thôi") == "tôi muốn một chút thôi"
