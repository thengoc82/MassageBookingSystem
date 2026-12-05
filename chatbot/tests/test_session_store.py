"""Tests for session — Redis session storage"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from chatbot.app.config import Settings
from chatbot.session.store import RedisSessionStore, SessionData
from pydantic import ValidationError


@pytest.fixture
def store() -> RedisSessionStore:
    settings = Settings(redis_url="redis://test:6379/0", session_expiration_seconds=60)
    return RedisSessionStore(settings)


def test_session_data_defaults() -> None:
    session = SessionData(session_id="test-1")
    assert session.session_id == "test-1"
    assert session.user_id is None
    assert session.conversation_state == {}
    assert session.context == {}
    assert session.created_at > 0


def test_session_data_validation() -> None:
    with pytest.raises(ValidationError):
        SessionData()  # missing session_id


@pytest.mark.asyncio
async def test_create_session(store: RedisSessionStore) -> None:
    mock_redis = AsyncMock()
    mock_redis.setex = AsyncMock()
    with patch.object(store, "_get_redis", return_value=mock_redis):
        session = await store.create_session("test-1", "user-1")
        assert session.session_id == "test-1"
        assert session.user_id == "user-1"
        mock_redis.setex.assert_called_once()


@pytest.mark.asyncio
async def test_get_session_exists(store: RedisSessionStore) -> None:
    mock_redis = AsyncMock()
    session_data = SessionData(session_id="test-1")
    mock_redis.get = AsyncMock(return_value=session_data.model_dump_json())
    with patch.object(store, "_get_redis", return_value=mock_redis):
        result = await store.get_session("test-1")
        assert result is not None
        assert result.session_id == "test-1"


@pytest.mark.asyncio
async def test_package_purchase_state_round_trips_through_redis(store: RedisSessionStore) -> None:
    saved = {}
    mock_redis = AsyncMock()
    async def setex(key, ttl, value):
        saved[key] = value
    async def get(key):
        return saved.get(key)
    mock_redis.setex.side_effect = setex
    mock_redis.get.side_effect = get
    with patch.object(store, "_get_redis", return_value=mock_redis):
        session = SessionData(session_id="pkg-redis", conversation_state={
            "self_service_action": "purchase_package",
            "package_purchase_draft": {"planId": 1, "shopId": 2, "shopName": "An Nhiên - Thảo Điền"},
        })
        await store.save_session(session)
        restored = await store.get_session("pkg-redis")
    assert restored is not None
    assert restored.conversation_state["self_service_action"] == "purchase_package"
    assert restored.conversation_state["package_purchase_draft"] == {
        "planId": 1, "shopId": 2, "shopName": "An Nhiên - Thảo Điền",
    }


@pytest.mark.asyncio
async def test_get_session_not_exists(store: RedisSessionStore) -> None:
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(return_value=None)
    with patch.object(store, "_get_redis", return_value=mock_redis):
        result = await store.get_session("nonexistent")
        assert result is None


@pytest.mark.asyncio
async def test_save_session(store: RedisSessionStore) -> None:
    mock_redis = AsyncMock()
    mock_redis.setex = AsyncMock()
    with patch.object(store, "_get_redis", return_value=mock_redis):
        session = SessionData(session_id="test-1")
        await store.save_session(session)
        mock_redis.setex.assert_called_once()
        # Check TTL is set
        call_args = mock_redis.setex.call_args
        assert call_args[0][1] == 60  # TTL


@pytest.mark.asyncio
async def test_delete_session(store: RedisSessionStore) -> None:
    mock_redis = AsyncMock()
    mock_redis.delete = AsyncMock(return_value=1)
    with patch.object(store, "_get_redis", return_value=mock_redis):
        result = await store.delete_session("test-1")
        assert result is True
        assert mock_redis.delete.await_count == 2


@pytest.mark.asyncio
async def test_delete_session_not_exists(store: RedisSessionStore) -> None:
    mock_redis = AsyncMock()
    mock_redis.delete = AsyncMock(return_value=0)
    with patch.object(store, "_get_redis", return_value=mock_redis):
        result = await store.delete_session("nonexistent")
        assert result is False


@pytest.mark.asyncio
async def test_booking_access_token_has_separate_short_ttl(store: RedisSessionStore) -> None:
    import json
    import time

    issued_at = time.time()
    session = SessionData(session_id='test-1', conversation_state={
        'lookup_access_token': 'phone-token',
        'lookup_access_verified_at': issued_at,
    })
    mock_redis = AsyncMock()
    with patch.object(store, '_get_redis', return_value=mock_redis):
        await store.save_session(session)
        assert mock_redis.setex.await_count == 2
        saved_json = mock_redis.setex.await_args_list[0].args[2]
        assert 'phone-token' not in saved_json
        assert json.loads(saved_json)['conversation_state']['lookup_access_verified_at'] == issued_at
        token_call = mock_redis.setex.await_args_list[1].args
        assert token_call[0] == 'chatbot:booking-access:test-1'
        assert 1 <= token_call[1] <= 1800
        assert token_call[2] == 'phone-token'

        mock_redis.get = AsyncMock(side_effect=[saved_json, 'phone-token'])
        restored = await store.get_session('test-1')
        assert restored.conversation_state['lookup_access_token'] == 'phone-token'

        mock_redis.get = AsyncMock(side_effect=[saved_json, None])
        expired = await store.get_session('test-1')
        assert expired.conversation_state.get('lookup_access_token') is None

        session.conversation_state = {'lookup_access_verified_at': None}
        mock_redis.delete = AsyncMock()
        await store.save_session(session)
        mock_redis.delete.assert_awaited_with('chatbot:booking-access:test-1')


@pytest.mark.asyncio
async def test_pending_management_write_does_not_store_access_token_in_session_json(store):
    import time
    session = SessionData(session_id='test-1', conversation_state={
        'lookup_access_token': 'private-token',
        'lookup_access_verified_at': time.time(),
        'pending_action': {
            'tool_name': 'cancelBooking',
            'arguments': {'bookingId': 3, 'idempotencyKey': 'operation-id', 'accessToken': 'private-token'},
            'status': 'in_progress',
        },
    })
    mock_redis = AsyncMock()
    with patch.object(store, '_get_redis', return_value=mock_redis):
        await store.save_session(session)
        saved_json = mock_redis.setex.await_args_list[0].args[2]
        assert 'private-token' not in saved_json
        assert 'operation-id' in saved_json
        mock_redis.get = AsyncMock(side_effect=[saved_json, 'private-token'])
        restored = await store.get_session('test-1')
        assert restored.conversation_state['pending_action']['arguments']['accessToken'] == 'private-token'


@pytest.mark.asyncio
async def test_update_context(store: RedisSessionStore) -> None:
    session_data = SessionData(session_id="test-1")
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(return_value=session_data.model_dump_json())
    mock_redis.setex = AsyncMock()
    with patch.object(store, "_get_redis", return_value=mock_redis):
        result = await store.update_context("test-1", {"key": "value"})
        assert result is not None
        assert result.context.get("key") == "value"


@pytest.mark.asyncio
async def test_update_context_session_not_exists(store: RedisSessionStore) -> None:
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(return_value=None)
    with patch.object(store, "_get_redis", return_value=mock_redis):
        result = await store.update_context("nonexistent", {"key": "value"})
        assert result is None


@pytest.mark.asyncio
async def test_update_conversation_state(store: RedisSessionStore) -> None:
    session_data = SessionData(session_id="test-1")
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(return_value=session_data.model_dump_json())
    mock_redis.setex = AsyncMock()
    with patch.object(store, "_get_redis", return_value=mock_redis):
        result = await store.update_conversation_state("test-1", {"phase": "greeting"})
        assert result is not None
        assert result.conversation_state.get("phase") == "greeting"


@pytest.mark.asyncio
async def test_close(store: RedisSessionStore) -> None:
    mock_redis = AsyncMock()
    mock_redis.aclose = AsyncMock()
    store._redis = mock_redis
    await store.close()
    assert store._redis is None
    mock_redis.aclose.assert_called_once()


@pytest.mark.asyncio
async def test_close_when_none(store: RedisSessionStore) -> None:
    store._redis = None
    await store.close()
    assert store._redis is None


def test_session_key_format(store: RedisSessionStore) -> None:
    key = store._session_key("abc-123")
    assert key == "chatbot:session:abc-123"


@pytest.mark.asyncio
async def test_session_lock_acquires_and_releases_redis_lock(store: RedisSessionStore) -> None:
    lock = MagicMock()
    lock.acquire = AsyncMock(return_value=True)
    lock.release = AsyncMock()
    redis_client = MagicMock()
    redis_client.lock.return_value = lock
    with patch.object(store, "_get_redis", AsyncMock(return_value=redis_client)):
        async with store.session_lock("s1"):
            lock.acquire.assert_awaited_once()
    lock.release.assert_awaited_once()
    redis_client.lock.assert_called_once_with(
        "chatbot:session-lock:s1", timeout=180, blocking_timeout=10
    )


@pytest.mark.asyncio
async def test_async_context_manager() -> None:
    settings = Settings(redis_url="redis://test:6379/0")
    async with RedisSessionStore(settings) as store:
        assert store is not None
    assert store._redis is None
