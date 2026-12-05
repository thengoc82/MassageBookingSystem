import logging
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

import redis.asyncio as redis
from pydantic import BaseModel, Field

from chatbot.app.config import Settings

logger = logging.getLogger(__name__)


class SessionData(BaseModel):
    """Session data model."""
    session_id: str
    user_id: str | None = None
    conversation_state: dict = Field(default_factory=dict)
    conversation_history: list[list[str]] = Field(default_factory=list)
    context: dict = Field(default_factory=dict)
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)


class RedisSessionStore:
    """Redis-backed session storage."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or Settings()
        self._redis: redis.Redis | None = None

    async def _get_redis(self) -> redis.Redis:
        if self._redis is None:
            self._redis = redis.from_url(
                self._settings.redis_url,
                encoding="utf-8",
                decode_responses=True,
            )
        return self._redis

    async def close(self) -> None:
        if self._redis:
            await self._redis.aclose()
            self._redis = None

    @asynccontextmanager
    async def session_lock(self, session_id: str) -> AsyncIterator[None]:
        """Serialize turns for one session across chatbot workers."""
        redis_client = await self._get_redis()
        lock = redis_client.lock(
            f"chatbot:session-lock:{session_id}", timeout=180, blocking_timeout=10
        )
        acquired = await lock.acquire()
        if not acquired:
            raise TimeoutError("Conversation is busy")
        try:
            yield
        finally:
            await lock.release()

    async def __aenter__(self) -> "RedisSessionStore":
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    def _session_key(self, session_id: str) -> str:
        return f"chatbot:session:{session_id}"

    def _booking_access_key(self, session_id: str) -> str:
        return f"chatbot:booking-access:{session_id}"

    async def create_session(self, session_id: str, user_id: str | None = None) -> SessionData:
        """Create a new session."""
        session = SessionData(
            session_id=session_id,
            user_id=user_id,
            created_at=time.time(),
            updated_at=time.time(),
        )
        await self.save_session(session)
        return session

    async def get_session(self, session_id: str) -> SessionData | None:
        """Get session by ID."""
        redis_client = await self._get_redis()
        key = self._session_key(session_id)
        data = await redis_client.get(key)
        if data is None:
            return None
        session = SessionData.model_validate_json(data)
        # Older sessions may still carry a token inside the JSON blob. Force
        # re-verification instead of extending an unbounded legacy token.
        session.conversation_state.pop('lookup_access_token', None)
        if session.conversation_state.get('lookup_access_verified_at') is not None:
            token = await redis_client.get(self._booking_access_key(session_id))
            if token:
                session.conversation_state['lookup_access_token'] = token
            else:
                session.conversation_state['lookup_access_verified_at'] = None
        pending = session.conversation_state.get('pending_action')
        if isinstance(pending, dict) and isinstance(pending.get('arguments'), dict):
            if pending['tool_name'] in {
                'createBooking', 'modifyBooking', 'cancelBooking',
                'purchasePackage', 'holdPackage',
            }:
                pending['arguments']['accessToken'] = session.conversation_state.get('lookup_access_token')
        return session

    async def save_session(self, session: SessionData) -> None:
        """Save session to Redis."""
        session.updated_at = time.time()
        redis_client = await self._get_redis()
        key = self._session_key(session.session_id)
        ttl = self._settings.session_expiration_seconds
        stored = session.model_copy(deep=True)
        token = stored.conversation_state.pop('lookup_access_token', None)
        pending = stored.conversation_state.get('pending_action')
        if isinstance(pending, dict) and isinstance(pending.get('arguments'), dict):
            pending['arguments'].pop('accessToken', None)
        await redis_client.setex(key, ttl, stored.model_dump_json())
        token_key = self._booking_access_key(session.session_id)
        issued_at = stored.conversation_state.get('lookup_access_verified_at')
        remaining = int(issued_at + 1800 - time.time()) if isinstance(issued_at, (int, float)) else 0
        if token and remaining > 0:
            await redis_client.setex(token_key, remaining, token)
        else:
            await redis_client.delete(token_key)

    async def delete_session(self, session_id: str) -> bool:
        """Delete session."""
        redis_client = await self._get_redis()
        key = self._session_key(session_id)
        result = await redis_client.delete(key)
        await redis_client.delete(self._booking_access_key(session_id))
        return result > 0

    async def update_context(self, session_id: str, context: dict) -> SessionData | None:
        """Update session context."""
        session = await self.get_session(session_id)
        if session is None:
            return None
        session.context.update(context)
        await self.save_session(session)
        return session

    async def update_conversation_state(
        self, session_id: str, state: dict
    ) -> SessionData | None:
        """Update conversation state."""
        session = await self.get_session(session_id)
        if session is None:
            return None
        session.conversation_state.update(state)
        await self.save_session(session)
        return session
