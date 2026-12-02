from logging import Logger
from hashlib import sha256

from chatbot.conversation.state import ConversationManager, ConversationState
from chatbot.observability.logging import get_logger
from chatbot.observability.metrics import get_metrics
from chatbot.session.store import SessionData


class RecoveryHandler:
    """Handles conversation recovery from various failure modes."""

    def __init__(
        self,
        manager: ConversationManager | None = None,
        logger: Logger | None = None,
    ) -> None:
        self._manager = manager or ConversationManager()
        self._logger = logger or get_logger(__name__)

    def handle_failure(
        self,
        error: Exception,
        state: ConversationState,
        session: SessionData,
    ) -> tuple[ConversationState, str]:
        """Recovers from an error, returning a safe state and user message."""
        get_metrics().incr("recovery_triggered", labels={"error_type": type(error).__name__})

        self._logger.error(
            "Conversation failure",
            exc_info=error,
            extra={
                "session_ref": sha256(session.session_id.encode()).hexdigest()[:12],
                "user_id": session.user_id,
                "current_phase": state.phase.value,
            },
        )

        new_state = self._manager.recover_error_state(state)
        if new_state.phase.value == "booking_uncertain":
            message = "I couldn't verify the booking result. Please ask me to check it before trying again."
        else:
            message = ("I ran into an issue. Your booking details are saved. "
                       "Please retry to check the shop and service again, or say 'start over'.")

        return new_state, message
