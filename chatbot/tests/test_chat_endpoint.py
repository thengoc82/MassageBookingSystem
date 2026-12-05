"""Tests for chat endpoint — web chat with deterministic flow"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest, create_app
from chatbot.conversation.state import ConversationPhase
from chatbot.models import SearchShopsResponse
from chatbot.models import FAQCitation, FAQItem, FAQSearchResponse
from chatbot.conversation.state import ConversationState
from chatbot.models.conversation import Conversation
from chatbot.session.store import RedisSessionStore, SessionData
from chatbot.tools.registry import ToolRegistry


def make_session_store_mock() -> RedisSessionStore:
    store = MagicMock(spec=RedisSessionStore)
    store.get_session = AsyncMock(return_value=None)
    store.create_session = AsyncMock(return_value=SessionData(session_id="test-1"))
    store.save_session = AsyncMock()
    return store


def make_tool_registry_mock() -> ToolRegistry:
    registry = MagicMock(spec=ToolRegistry)
    mock_tool = AsyncMock()
    mock_tool.name = "test"
    mock_tool.execute = AsyncMock()
    registry.get = MagicMock(return_value=mock_tool)
    registry.list = MagicMock(return_value=["test"])
    return registry


def make_endpoint() -> ChatEndpoint:
    endpoint = ChatEndpoint()
    endpoint._session_store = make_session_store_mock()
    endpoint._tool_registry = make_tool_registry_mock()
    endpoint._http_client = MagicMock()
    endpoint._initialized = True
    return endpoint


def test_conversation_history_round_trip() -> None:
    conversation = Conversation()
    assert conversation.is_empty()
    conversation.add_message("user", "Hello")
    conversation.add_message("assistant", "Welcome")
    saved = SessionData(session_id="test-1", conversation_history=conversation.history)
    restored = Conversation(history=saved.conversation_history)
    assert restored.history == [["user", "Hello"], ["assistant", "Welcome"]]
    assert restored.format() == "user: Hello\nassistant: Welcome"


# --- Basic process_message flow ---


@pytest.mark.asyncio
async def test_process_message_creates_new_session() -> None:
    endpoint = make_endpoint()
    request = ChatRequest(message="Hello", session_id="test-1")
    response = await endpoint.process_message(request)
    assert response.session_id == "test-1"
    assert response.phase == ConversationPhase.GREETING
    assert "welcome" in response.message.lower()


@pytest.mark.asyncio
async def test_process_message_search_shops() -> None:
    endpoint = make_endpoint()
    mock_tool = AsyncMock()
    mock_tool.name = "searchShops"
    mock_tool.execute = AsyncMock(
        return_value=SearchShopsResponse(success=True, data=[], message="Success")
    )
    with patch.object(endpoint._tool_registry, "get", return_value=mock_tool):
        request = ChatRequest(message="show me shops", session_id="test-1")
        response = await endpoint.process_message(request)
        assert response.success is True
        assert "couldn't find any shops" in response.message.lower()


# --- Reset / start over / go back ---


@pytest.mark.asyncio
async def test_reset_intent() -> None:
    endpoint = make_endpoint()
    request = ChatRequest(message="reset", session_id="test-1")
    response = await endpoint.process_message(request)
    assert response.success is True
    assert "start over" in response.message.lower()


# --- Intent classifier tests ---


@pytest.mark.asyncio
async def test_parse_intent_reset() -> None:
    endpoint = ChatEndpoint()
    assert endpoint._is_start_over("reset")
    assert endpoint._is_start_over("start over")


@pytest.mark.asyncio
async def test_parse_intent_unknown() -> None:
    endpoint = ChatEndpoint()
    assert endpoint._classify_intent("xyz random text").intent.value == "unknown"


@pytest.mark.asyncio
async def test_parse_intent_search_shops_in_greeting() -> None:
    endpoint = ChatEndpoint()
    assert endpoint._classify_intent("show me shops").intent.value == "search_shops"
    assert endpoint._classify_intent("branch locations").intent.value == "search_shops"


@pytest.mark.asyncio
async def test_parse_intent_search_courses() -> None:
    endpoint = ChatEndpoint()
    assert endpoint._classify_intent("what courses do you have").intent.value == "search_courses"
    assert endpoint._classify_intent("show me massage services").intent.value == "search_courses"


@pytest.mark.asyncio
async def test_parse_intent_faq_search() -> None:
    endpoint = ChatEndpoint()
    assert endpoint._classify_intent("I have a question").intent.value == "faq"
    assert endpoint._classify_intent("faq").intent.value == "faq"
    assert endpoint._classify_intent("What is Full Body Massage?").intent.value == "faq"
    assert endpoint._classify_intent("How do I cancel my booking?").intent.value == "faq"
    assert endpoint._classify_intent("Cancel my booking").intent.value == "cancel_booking"


@pytest.mark.asyncio
async def test_faq_during_course_selection_keeps_booking_context() -> None:
    endpoint = make_endpoint()
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES)
    state.booking_context.shop_id = 2
    state.last_tool_result = {"courses": ["Full Body Massage"]}
    session = SessionData(session_id="test-1", conversation_state=state.model_dump())
    endpoint._session_store.get_session = AsyncMock(return_value=session)
    endpoint._tool_registry.has = MagicMock(return_value=True)
    tool = AsyncMock()
    tool.execute.return_value = FAQSearchResponse(
        success=True, message="Found 1 relevant chunk", data=[FAQItem(
            content="Full Body Massage\n\nProvides a full body treatment.", score=0.9,
            citation=FAQCitation(source_file="/service.md", document_title="Full Body Massage",
                                 heading="Service", document_id="service-full-body"),
        )],
    )
    endpoint._tool_registry.get = MagicMock(return_value=tool)

    response = await endpoint.process_message(ChatRequest(
        message="What is Full Body Massage?", session_id="test-1"
    ))
    assert response.phase == ConversationPhase.SEARCHING_COURSES
    assert "Provides a full body treatment" in response.message
    assert response.data[0]["citation"]["document_id"] == "service-full-body"
    assert session.conversation_state["booking_context"]["shop_id"] == 2
    assert session.conversation_state["last_tool_result"] == state.last_tool_result
    assert tool.execute.call_args.args[0].shopId == 2


@pytest.mark.asyncio
async def test_parse_intent_lookup_booking() -> None:
    endpoint = ChatEndpoint()
    assert endpoint._classify_intent("I want to check my booking").intent.value == "lookup_booking"
    assert endpoint._classify_intent("lookup my booking").intent.value == "lookup_booking"


# --- FastAPI app & health ---


def test_create_app() -> None:
    app = create_app()
    assert app.title == "Chatbot Service"
    assert app.version == "1.0.0"


def test_health_endpoint() -> None:
    app = create_app()
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_public_chat_rejects_guessable_session_id() -> None:
    app = create_app()
    client = TestClient(app)
    response = client.post('/chat', json={'message': 'hello', 'session_id': 's1'})
    assert response.status_code == 422
    assert 'UUIDv4' in response.json()['detail']


def test_transcribe_route_rejects_missing_session_id() -> None:
    client = TestClient(create_app())
    response = client.post('/transcribe', content=b'audio', headers={'Content-Type': 'audio/webm'})
    assert response.status_code == 422
    assert 'X-Session-Id' in response.json()['detail']


# --- Conversational intents (greeting, goodbye, help) ---


@pytest.mark.asyncio
async def test_greeting_intent() -> None:
    endpoint = make_endpoint()
    for msg in ["hello", "hi", "good morning"]:
        request = ChatRequest(message=msg, session_id="test-1")
        response = await endpoint.process_message(request)
        assert response.success is True
        assert "welcome" in response.message.lower()


@pytest.mark.asyncio
async def test_goodbye_intent() -> None:
    endpoint = make_endpoint()
    request = ChatRequest(message="goodbye", session_id="test-1")
    response = await endpoint.process_message(request)
    assert response.success is True
    assert "goodbye" in response.message.lower()


@pytest.mark.asyncio
async def test_help_intent() -> None:
    endpoint = make_endpoint()
    request = ChatRequest(message="help", session_id="test-1")
    response = await endpoint.process_message(request)
    assert response.success is True
    assert "what i can do" in response.message.lower()


# --- Unknown intent with helpful suggestions ---


@pytest.mark.asyncio
async def test_unknown_intent_returns_help() -> None:
    endpoint = make_endpoint()
    request = ChatRequest(message="asdf qwerty gibberish", session_id="test-1")
    response = await endpoint.process_message(request)
    assert response.success is True
    assert "would you like" in response.message.lower()
    assert "branch details" in response.message.lower()


@pytest.mark.asyncio
async def test_unknown_intent_provides_helpful_suggestions() -> None:
    endpoint = make_endpoint()
    request = ChatRequest(message="gibberish xyz", session_id="test-1")
    response = await endpoint.process_message(request)
    assert response.success is True
    assert "a booking" in response.message.lower()
    assert "how much is foot massage" in response.message.lower()


# --- Slot-filling booking flow ---


@pytest.mark.asyncio
async def test_book_massage_with_slot_filling() -> None:
    endpoint = make_endpoint()
    mock_tool = AsyncMock()
    mock_tool.name = "searchShops"
    mock_tool.execute = AsyncMock(
        return_value=SearchShopsResponse(success=True, data=[], message="Success")
    )
    with patch.object(endpoint._tool_registry, "get", return_value=mock_tool):
        request = ChatRequest(message="I want a massage tomorrow", session_id="test-1")
        response = await endpoint.process_message(request)
        assert response.success is True
        assert "shops" in response.message.lower()
        assert response.phase == ConversationPhase.SEARCHING_SHOPS


@pytest.mark.asyncio
async def test_book_me_a_massage_slot_filling() -> None:
    endpoint = make_endpoint()
    mock_tool = AsyncMock()
    mock_tool.name = "searchShops"
    mock_tool.execute = AsyncMock(
        return_value=SearchShopsResponse(success=True, data=[], message="Success")
    )
    with patch.object(endpoint._tool_registry, "get", return_value=mock_tool):
        request = ChatRequest(message="Book me a massage", session_id="test-1")
        response = await endpoint.process_message(request)
        assert response.success is True
        assert response.phase == ConversationPhase.SEARCHING_SHOPS


# --- Initialize / close / idempotent ---


@pytest.mark.asyncio
async def test_initialize_and_close() -> None:
    with patch("chatbot.app.chat_endpoint.create_client", new_callable=AsyncMock), \
             patch("chatbot.app.chat_endpoint.RedisSessionStore") as mock_store, \
         patch("chatbot.app.chat_endpoint.OpenAILLMService") as mock_llm, \
         patch("chatbot.app.chat_endpoint.PgVectorStore"), \
         patch("chatbot.app.chat_endpoint.SentenceTransformerEmbeddingService"):
        mock_llm_instance = MagicMock()
        mock_llm.return_value = mock_llm_instance
        mock_store.return_value.close = AsyncMock()
        endpoint = ChatEndpoint(llm_service=mock_llm_instance)
        await endpoint.initialize()
        assert endpoint._initialized
        await endpoint.close()
        assert not endpoint._initialized


@pytest.mark.asyncio
async def test_initialize_idempotent() -> None:
    endpoint = ChatEndpoint()
    endpoint._initialized = True
    await endpoint.initialize()
    assert endpoint._initialized is True


@pytest.mark.asyncio
async def test_close_when_not_initialized() -> None:
    endpoint = ChatEndpoint()
    await endpoint.close()
    assert endpoint._initialized is False


def test_pending_payment_message_uses_sepay_flow_without_simulated_wording() -> None:
    from chatbot.conversation.language import localize_reply

    payment = {"transactionRef": "SPBK00901ABCD", "status": "PENDING"}
    data = ChatEndpoint._build_pending_payment_data(
        booking_id=9,
        booking_code="BK009",
        status="PENDING_PAYMENT",
        total_amount=500000,
        currency="VND",
        hold={"expiresAt": "2026-12-05T03:00:00Z"},
        payment=payment,
        payment_token="tok-123",
        invoice_url=None,
    )
    assert data["invoiceUrl"] == "/bookings/9/pay"
    assert data["paymentToken"] == "tok-123"
    assert data["payment"] == payment

    en_msg = ChatEndpoint._format_pending_payment_message(
        booking_code="BK009",
        status_text=" Status: PENDING_PAYMENT.",
        booking_id_text=" Booking ID: 9.",
        price_text=" Total: 500,000 VND.",
        assigned="",
        payment=payment,
        invoice_url=data["invoiceUrl"],
    )
    assert "simulated" not in en_msg.lower()
    assert "/bookings/9/pay" in en_msg
    assert "SPBK00901ABCD" in en_msg
    assert "bank transfer" in en_msg.lower()

    vi_msg = localize_reply(en_msg, "vi")
    assert "mô phỏng" not in vi_msg.lower()
    assert "simulated" not in vi_msg.lower()
    assert "/bookings/9/pay" in vi_msg
    assert "SPBK00901ABCD" in vi_msg
    assert "chuyển khoản ngân hàng" in vi_msg.lower()
