# Final Test & Reliability Results (`docs/testing/TEST_RESULTS.md`)

## 1. Before-and-After Suite Comparison

| Suite | Type | Baseline (Before) | Final (After) | Command |
| --- | --- | --- | --- | --- |
| **Flask Backend (`spa-booking-api/tests/`)** | Unit + SQLite Integration | `257 passed, 5 failed, 22 skipped` | **`265 passed, 0 failed, 22 skipped`** | `cd spa-booking-api && PYTHONPATH=..:. ../venv/bin/python -m pytest -q -p no:asyncio tests/` |
| **Payment, SePay HMAC & Observability** | Unit + SQLite Race | `78 passed, 3 failed` (+2 obs 401) | **`84 passed, 0 failed`** | `cd spa-booking-api && PYTHONPATH=..:. ../venv/bin/python -m pytest -q -p no:asyncio tests/test_sepay_hmac.py tests/test_observability.py tests/test_payments_and_loyalty.py tests/test_payment_and_holds.py tests/test_packages.py` |
| **Frontend (`spa-booking-frontend`)** | Unit + Component (Jest) | `146 passed, 4 failed` (`37/39` suites) | **`150 passed, 0 failed` (`39/39` suites)** | `cd spa-booking-frontend && npm test -- --watchAll=false` |
| **Real Redis + Flask OTP (`TA12_REDIS_FLASK=1`)** | **Real Service Integration** | `0/1 passed` (`503 VERIFICATION_UNAVAILABLE`) | **`1/1 passed`** | `cd spa-booking-api && TA12_REDIS_FLASK=1 TA12_REDIS_URL=redis://127.0.0.1:6379/15 PYTHONPATH=..:. ../venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider tests/test_chatbot_booking_contract.py -k real_redis_state_matches_flask` |
| **FastAPI Chatbot (`chatbot/tests/`)** | Unit + Mocked Integration | `621 passed, 47 failed` (`668` total) | **`633 passed, 38 failed`** (`671` total) | `PYTHONPATH=. venv/bin/python -m pytest -q chatbot/tests/` |
| **E2E Dialogue (`e2e_scenarios_v2.jsonl`)** | Mocked E2E | `40/40 passed, 0 unconfirmed writes` | **`40/40 passed, 0 unconfirmed writes`** | `PYTHONPATH=. venv/bin/python .../run_e2e_and_workload.py` |
| **Workload (`10×10` repeats)** | Mocked Load & Invariant | `100/100 completed, 100/100 consistent` | **`100/100 completed, 100/100 consistent`** (`p50=23.39 ms`, `p95=48.90 ms`) | `PYTHONPATH=. venv/bin/python .../run_e2e_and_workload.py` |
| **SQLite Concurrency (`4×100` threads)** | File-backed SQLite Race | `400/400 requests, 4/4 invariants` | **`400/400 requests, 4/4 invariants`** | `cd spa-booking-api && PYTHONPATH=. ../venv/bin/python .../run_concurrency_benchmark.py` |

## 2. Defects Fixed & Regression Coverage

1. **SePay Whitespace `external_id` (`payments.py:168`)**: Added `.strip()` so whitespace-only IDs raise `ValidationError` instead of inserting `BankTransaction(external_id='   ')`.
2. **Concurrent Duplicate Webhook HTTP 500 (`payments.py:206-211`)**: Caught `sqlalchemy.exc.IntegrityError`, rolled back cleanly, and returned `200 {'success': True}` idempotently (`test_sepay_hmac_concurrent_duplicate_webhook_race`).
3. **Package Activation Retry After Transient Failure (`payments.py:171-176`)**: On duplicate `external_id` retry, if `existing.result == 'matched'` and `MembershipPackage.status == 'pending'`, re-runs `PackageService.confirm` idempotently (`test_sepay_hmac_package_activation_retried_after_transient_error`).
4. **Observability Auth Headers (`test_observability.py`)**: Supplied `admin_headers()` JWT auth on protected `POST /api/bookings` calls.
5. **Frontend `useRouter` Mock & i18n Keys (`app/packages/page.test.tsx`, `en.json`, `vi.json`)**: Added `next/navigation` mock, `shopName`, and missing translation keys.
6. **Real Redis + Flask OTP Configuration (`test_chatbot_booking_contract.py:167-205`)**: Enabled `terminal` dev OTP delivery on Redis DB 15, verified bad OTP rejection (`000000`) + valid OTP confirmation + real Flask booking write + Redis session deletion preserving DB state.
7. **Chatbot Short Branch-Name Slot Replies (`nlu_classifier.py:51-65`)**: Guarded short branch names (`Bến Thành`, `Thảo Điền`, `Phú Nhuận`, `Shinjuku`), fixing all `test_self_service.py` (`29/29`).

## 3. Unresolved Failures & Scope Separation

- **Chatbot (`38/671` failing)**: Pre-existing async/OTP state-machine tests (`test_confirmation_gate.py`, `test_booking_corrections.py`, `test_phase2_conversation.py`, `test_information_assistant.py`, `test_chat_choices.py`, `test_booking_modification_flow.py`, `test_customer_experience.py`) plus `12 giờ trưa` in `test_preference_slot_flow.py`.
- **SQLite vs. PostgreSQL**: All `400`-request concurrency tests ran on file-backed SQLite (`BEGIN IMMEDIATE`); `22` Flask tests requiring external Postgres/Redis env flags were skipped in the main Flask run (`1` real Redis+Flask test was executed separately and passed).
