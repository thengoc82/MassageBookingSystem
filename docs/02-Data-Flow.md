# Chatbot Data Flow

This document describes the primary data flows within the FastAPI chatbot service (`chatbot/`).

## 1. Booking & Inquiry Request Flow

1. **User Sends Message**: The frontend chat widget (or client) sends a request to `POST /chat` in `chatbot/app/chat_endpoint.py` (with optional `Authorization: Bearer <session_secret>`).
2. **State Retrieval**: `RedisSessionStore` (`chatbot/session/store.py`) loads the `ConversationState` (`chatbot/conversation/state.py`) for the `session_id` from Redis.
3. **Language & Inquiry Routing**:
   - `chatbot/conversation/language.py` detects/tracks the conversation language (`vi` or `en`).
   - `chatbot/conversation/inquiries.py` checks whether the turn is a read-only spa/catalog/policy inquiry and handles it without mutating any active booking draft.
4. **Intent & Detail Extraction**:
   - `chatbot/conversation/intent_extractor.py` and `chatbot/conversation/booking_details.py` extract user intent and booking parameters (shop, date, time, guest count, courses, therapist preference, phone number), using `chatbot/prompts/intent.py` when an LLM key is configured.
   - `chatbot/conversation/draft_changes.py` handles explicit mid-flow corrections to an existing draft.
5. **Planning**: `chatbot/conversation/planner.py` (with `chatbot/prompts/plan.py`) determines the next step: ask for missing details, run read-only discovery tools, present alternatives (`chatbot/conversation/alternatives.py`), or request explicit user confirmation.
6. **Tool Execution & Flask Gateway**:
   - `chatbot/conversation/tool_orchestrator.py` executes read tools (shops, courses, available slots, therapists, eligibility, verified booking lookup) or write tools (create, modify, cancel booking) via `chatbot/gateway/client.py` against the Flask REST API.
   - Write operations are strictly gated behind a pending confirmation state (`PendingAction`) and use idempotency keys (`X-Idempotency-Key` / `idempotency_key`).
7. **Response Generation**: `chatbot/conversation/response_generator.py` (with `chatbot/prompts/response.py` and `chatbot/app/chat_choices.py`) formats the reply and typed UI choices (`ChatResponse`).
8. **State Persistence**: The updated `ConversationState` is saved back to Redis via `RedisSessionStore`.

## 2. FAQ / RAG Retrieval Flow

1. **Knowledge Indexing (Offline)**: `chatbot/scripts/index_knowledge_base.py` loads Markdown files from `docs/knowledge/` (`document_loader.py`), splits them into chunks (`chunking.py`), generates 384-dimensional embeddings via `all-MiniLM-L6-v2` (`embedding_service.py`), and upserts them into PostgreSQL `pgvector` (`pgvector_store.py`).
2. **Query Normalization & Search**: When a user asks a policy/FAQ question, `chatbot/knowledge/query_normalization.py` normalizes the query and `KnowledgeService` (`chatbot/knowledge/knowledge_service.py`) retrieves top-k chunks above the minimum similarity threshold from `pgvector`.
3. **Evidence Gate & Grounded Answering**: `chatbot/knowledge/answering.py` verifies that retrieved chunks directly address the question. If `CHATBOT_OPENAI_API_KEY` is configured, it generates a concise grounded answer with citations; otherwise, it returns the cited Markdown excerpt. If no sufficient evidence exists, the chatbot abstains rather than fabricating an answer.
