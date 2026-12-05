# Contributions & Limitations (`docs/thesis/CONTRIBUTIONS_AND_LIMITATIONS.md`)

## 1. Primary Contribution 1: Multi-Resource Scheduling & Booking Consistency

- **Problem**: Massage booking requires simultaneous satisfaction of shop hours, therapist qualification (`therapist_courses`), therapist shift schedules (`therapist_shifts`), physical room/bed capacity (`beds`), and concurrent customer requests.
- **Simple Baseline**: Checking availability without locking or ignoring physical beds allows double-booking under concurrent requests.
- **Proposed Method**: Flask `BookingService` enforces `BEGIN IMMEDIATE` serialization on SQLite, `AppointmentHold` (10-minute TTL), `idempotency_key` deduplication (`BookingWriteOperation`), and joint therapist + bed availability checks before commit.
- **Capacity Note**: `min(available qualified therapists, available beds)` is an **upper bound** on slot capacity, not a claim of general bipartite maximum matching; actual feasible capacity depends on per-guest service/therapist compatibility and contiguous time intervals.
- **Evidence**: `400/400` concurrent barrier-synchronized HTTP requests on file-backed SQLite (`100` same idempotency key, `100` final therapist, `100` final bed, `100` create-vs-modify) maintained `0` duplicate bookings and `0` resource overlaps.
- **Limitations**: Oversubscription tests (`1` winner, `99` `422` rejections) prove correctness under contention rather than high write throughput, and **SQLite `BEGIN IMMEDIATE` results do not prove PostgreSQL concurrency behavior** under `READ COMMITTED` / `SELECT ... FOR UPDATE`.

## 2. Primary Contribution 2: Constrained Conversational Booking & Evidence-Grounded RAG

- **Problem**: Unconstrained LLM chatbots hallucinate prices/policies or trigger premature/duplicate writes without user confirmation.
- **Simple Baseline**: Keyword-only intent routing (`29.0%` holdout intent accuracy) and dense-only `all-MiniLM-L6-v2` retrieval (`64.4%` Hit@5 on `rag_holdout_v2`).
- **Proposed Method**: Three-layer separation (`TF-IDF + Calibrated LinearSVC` + `extract_booking_details` $\rightarrow$ `PendingAction` confirmation gate in Redis $\rightarrow$ Flask source-of-truth validation), paired with Hybrid Dense + Okapi BM25 + Reranking + Evidence Gate (`answering.py`) for static FAQ.
- **Evidence**:
  - Untouched `nlu_holdout_v4.jsonl` (`n=66`): `89.39%` intent accuracy, `89.26%` 10-class Macro-F1, `92.42%` slot accuracy, `96.55%` entity F1.
  - Untouched `rag_final_holdout_v1.jsonl` (`n=100`): `97.1%` Hit@5 (`68/70`), `64.3%` supported coverage (`45/70`), `83.3%` unsupported abstention (`25/30`).
  - Mocked E2E (`40/40`, `0` unconfirmed writes) and real Redis + Flask OTP integration (`1/1` passed).
- **Limitations**: `all-MiniLM-L6-v2` has English bias; non-LLM Evidence Gate trades coverage (`64.3%`) to avoid false acceptance (`16.7%`); `chatbot/tests/` still has pre-existing async/OTP unit test failures outside the core safety suite.

## 3. Supporting Component: Simulated Payment Workflow & Webhook Idempotency

- **Scope**: Strictly an **academic simulation** (`SePay Test Mode` / VietQR URL generation) without real bank credentials or live money movement.
- **Implementation**: HMAC-SHA256 verification (`X-SePay-Timestamp` 300s window + `X-SePay-Signature` over `timestamp + "." + raw_body` via `hmac.compare_digest`), `subAccount` VA matching, `AppointmentHold` expiry check, `UNIQUE(external_id)` on `bank_transactions`, `IntegrityError` rollback for concurrent duplicate webhooks, and idempotent package confirmation retry.
- **Evidence**: `84/84` payment, hold, package, SePay HMAC, and observability tests passed after fixing whitespace `external_id`, concurrent duplicate `IntegrityError`, and package retry defects.
