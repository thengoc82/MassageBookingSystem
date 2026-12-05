# Test Baseline & Audit (`docs/testing/TEST_BASELINE.md`)

Recorded prior to Phase 2 fixes at Git commit `965d06794b4cc420f251ed3fc6ab4c52f80b1319`.

## 1. Baseline Suite Summary

| Suite | Command | Total | Passed | Failed | Skipped | Duration | Failure Classification |
| --- | --- | :---: | :---: | :---: | :---: | :---: | --- |
| **Flask Backend** | `cd spa-booking-api && PYTHONPATH=..:. ../venv/bin/python -m pytest -q -p no:asyncio tests/` | 284 | 257 | 5 | 22 | 33.55s | **3 Production defects** in `sepay_webhook` (`'   '` `external_id`, concurrent `IntegrityError` HTTP 500, package retry skipped after `BankTransaction` commit); **2 Obsolete test expectations** in `test_observability.py` (missing JWT auth headers on `POST /api/bookings`); 22 skipped optional Redis/Postgres tests. |
| **FastAPI Chatbot** | `PYTHONPATH=. venv/bin/python -m pytest -q chatbot/tests/` | 668 | 621 | 47 | 0 | 13.52s | **Test fixture / obsolete expectations & short-reply leaks**: pre-existing async/OTP state tests (`test_confirmation_gate.py`, `test_booking_corrections.py`, `test_phase2_conversation.py`, `test_customer_experience.py`), plus short branch-name fallbacks in `test_self_service.py` (`"Bến Thành"`, `"Thảo Điền"`, `"Phú Nhuận"`) and `12 giờ trưa` in `test_preference_slot_flow.py`. |
| **Frontend (Jest)** | `cd spa-booking-frontend && npm test -- --watchAll=false` | 150 | 146 | 4 | 0 | 15.81s | **2 Test fixture defects** (`app/packages/page.test.tsx` missing `next/navigation` `useRouter` mock); **2 Production/i18n drift defects** (`messages/messages.test.ts` missing key in `PackagePaymentView.tsx` and mismatched string in `BookingForm.tsx`). |
| **Real Redis + Flask** | `TA12_REDIS_FLASK=1 TA12_REDIS_URL=redis://127.0.0.1:6379/15 ... -k real_redis_state_matches_flask` | 1 | 0 | 1 | 0 | 6.81s | **Environment / fixture config issue**: `TestingConfig` leaves `BOOKING_ACCESS_DELIVERY_PROVIDER='disabled'`, returning `503 VERIFICATION_UNAVAILABLE` on `POST /booking-access/challenges`. |
| **SQLite Concurrency** | `cd spa-booking-api && PYTHONPATH=. ../venv/bin/python .../run_concurrency_benchmark.py` | 400 req | 400 | 0 | 0 | 24.59s | `4/4` invariants passed on file-backed SQLite (not PostgreSQL). |

## 2. RAG Pipeline Audit Findings

- **Indexed Chunks**: `66` active chunks in PostgreSQL `pgvector` (`34` EN, `32` VI), `66` unique `chunk_id`s, `66` unique contents, `0` empty headings, `0` empty contents (`indexed_chunks_export.json`).
- **Deterministic Re-indexing**: `chatbot/knowledge/ingestion.py` computes a canonical SHA-256 fingerprint over normalized content, metadata, chunk config, and `embedding_model`, skipping unchanged documents (`store.document_hash(document_id) == fingerprint`) and atomically replacing changed documents (`store.replace_document`).
- **Embedding Consistency**: Both indexing (`Settings.embedding_model`) and querying (`SentenceTransformerEmbeddingService`) use `all-MiniLM-L6-v2` (384-dim).
