# Testing & Integration Report (`TESTING_AND_INTEGRATION_REPORT.md`)

## 1. Test Classification & Full-Suite Results

We strictly distinguish **Unit Tests**, **Mocked Integration Tests**, **Real Service Integration Tests**, and **End-to-End (E2E) / Concurrency Tests**.

| Layer / Suite | Test Type | Command | Result | Notes & Failures |
| --- | --- | --- | --- | --- |
| **Flask Backend (`spa-booking-api/tests/`)** | Unit + SQLite DB Integration | `cd spa-booking-api && PYTHONPATH=..:. ../venv/bin/python -m pytest -q -p no:asyncio tests/` | **257 passed, 5 failed, 22 skipped** (284 total) | 3 failures are newly added adversarial SePay edge cases (`'   '` whitespace `external_id`, 10-thread duplicate `IntegrityError`, package activation retry); 2 failures in `test_observability.py` (`401` / missing auth header in pre-existing trace test); 22 skipped require `TA12_REDIS_FLASK` or Postgres. |
| **FastAPI Chatbot (`chatbot/tests/`)** | Unit + Mocked Integration | `PYTHONPATH=. venv/bin/python -m pytest -q chatbot/tests/` | **621 passed, 47 failed** (668 total) | Focused NLU/RAG/Safety suites (`test_accuracy_v2_safety.py`, `test_chat_endpoint.py`, `test_rag_answers.py`, `test_language.py`, `test_rag_e2e_scenarios.py`) pass. Remaining 47 failures are pre-existing async/OTP state tests (`test_confirmation_gate.py`, `test_booking_corrections.py`, `test_phase2_conversation.py`) plus short branch-name fallbacks in `test_self_service.py` (`"Bến Thành"`, `"Thảo Điền"`). |
| **Frontend (`spa-booking-frontend`)** | Unit + Component (Jest) | `cd spa-booking-frontend && npm test -- --watchAll=false` | **37/39 suites passed; 146/150 tests passed** | `app/packages/page.test.tsx` (2 tests, missing `useRouter` mock) and `messages/messages.test.ts` (2 tests, pre-existing i18n key/string mismatch in `BookingForm.tsx` and `PackagePaymentView.tsx`). |
| **Real Redis + Flask (`TA12_REDIS_FLASK=1`)** | **Real Service Integration** | `TA12_REDIS_FLASK=1 TA12_REDIS_URL=redis://127.0.0.1:6379/15 ... -k real_redis_state_matches_flask` | **0/1 passed (1 failed)** | Failed at `collecting_phone` because `POST /booking-access/challenges` returned `503 VERIFICATION_UNAVAILABLE` (phone OTP verification is unconfigured in `TestingConfig`). |
| **Real PostgreSQL + pgvector** | **Real Service Integration** | `run_rag_phase3_eval.py` | **230/230 queries executed** | Verified against live `66`-chunk `knowledge_chunks` table (`all-MiniLM-L6-v2`). |
| **E2E Dialogue (`e2e_scenarios_v2.jsonl`)** | Mocked E2E (`ChatEndpoint`) | `run_e2e_and_workload.py` | **40/40 passed, 0 unconfirmed writes** | Covers booking, modify, cancel, FAQ interruption, timeout retry, missing info, multi-guest, invalid inputs. |
| **Workload (`10×10` repeats)** | Mocked Load & Invariant | `run_e2e_and_workload.py` | **100/100 completed, 100/100 consistent** | Separate from semantic accuracy; measures latency & state invariants. |
| **Concurrency (`4×100` barrier threads)** | File-backed SQLite Race | `run_concurrency_benchmark.py` | **400/400 requests, 4/4 invariants passed** | `0` duplicate bookings, `0` therapist overlaps, `0` bed overlaps, `0` create/modify overlaps on SQLite (not PostgreSQL). |

## 2. Booking Safety Verification

Across `test_accuracy_v2_safety.py`, `e2e_scenarios_v2.jsonl`, and `run_concurrency_benchmark.py`:
- **Explicit confirmation gate**: `0` unconfirmed writes before explicit user confirmation.
- **Draft-edit invalidation**: Editing guest count/details invalidates prior `PendingAction` and rotates `idempotencyKey`.
- **Idempotent retry**: `GatewayTimeoutError` recovery reuses the exact `idempotencyKey` (`2` calls $\rightarrow$ `1` booking).
- **Phone/OTP isolation**: `0901234567` and `123456` are masked before numeric slot parsing and routed to `UNKNOWN` in `_classify_intent`.
- **Therapist & Bed constraints**: Preserved in Flask `BookingService` and verified under 100-thread SQLite contention.
