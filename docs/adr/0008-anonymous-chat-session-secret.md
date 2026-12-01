# Anonymous chat session bearer secret

**Status:** Accepted on 2026-12-01

## Context

The public chatbot had no authenticated account boundary. Any caller could choose a short `session_id`, and the browser generated a new ID when the chat hook remounted, making existing Redis state difficult to resume. The supplied `user_id` is browser input and cannot authorize access to a session.

## Decision

- The public `/chat` route accepts only a canonical UUIDv4 `session_id`. The random ID is the anonymous bearer secret; a caller must possess it to continue that conversation. It is not logged in plaintext.
- The browser keeps the ID in tab-scoped session storage, keyed by the current browser user context, so a remount in the same tab resumes the session. Closing the tab removes that local copy.
- Phone-scoped booking access tokens are separated from the conversation JSON in Redis and have an absolute lifetime of at most 30 minutes. Chat state discards them after expiry or session reset; a customer may use the still-valid token for another verified management action.

## Consequences and limits

- Anyone who obtains a session ID can act as that anonymous session until its Redis expiry; it must be handled as a secret. `user_id` remains a hint for display/session metadata, not authentication.
- Anonymous sessions are not synchronized across devices. An authenticated account-bound chat session would require a verified identity boundary that the current public chat does not have.
- Legacy direct `ChatEndpoint` callers used in unit tests can still provide simple IDs; the public FastAPI route enforces UUIDv4.
