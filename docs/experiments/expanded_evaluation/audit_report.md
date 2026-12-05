# Phase 1: Repository & Existing Experiment Audit Report

**Audit Date:** 2026-12-05  
**Environment Verified:** Python 3.14 (`venv`), Redis (`PONG`), PostgreSQL + `pgvector` (`knowledge_chunks`: 66 chunks from `docs/knowledge/*.md`), SQLite (Flask booking DB). `CHATBOT_OPENAI_API_KEY` is unset (non-LLM deterministic + pgvector fallback path).

---

## 1. Existing Experiment Inventory & Identified Gaps

| Component | Existing Dataset / Tests | Verified Sample Size | Dataset Type | Identified Problems & Gaps |
| --- | --- | ---: | --- | --- |
| **NLU** | `chatbot/evaluation/nlu_v1.jsonl`<br>`chatbot/evaluation/nlu_v2.jsonl` | `45` (15 dev, 30 test)<br>`32` (4 dev, 12 test, 16 holdout) | Regression (`v1`)<br>Small holdout (`v2`) | Small holdout (`16`); `v1` exposed during tuning; 1 `v2` sample exposed for mixed-phrase fix; severe class imbalance in `v2` (`cancel_booking=1`, `search_slots=1`); missing negation, invalid/unsupported, and ambiguous turns. |
| **RAG** | `rag_v1.jsonl`<br>`rag_v2_holdout.jsonl`<br>`rag_v3_bilingual.jsonl`<br>`rag_business_v1.jsonl` | `22` (4 dev, 18 test)<br>`18` (18 test)<br>`20` (20 test)<br>`8` (8 test) | Development (`v1`)<br>Blind holdout (`v2`)<br>Bilingual (`v3`)<br>Business (`v1`) | Small holdout (`18`: 15 supported, 3 unsupported); 6/15 supported queries unanswered (`4` rejected by Evidence Gate, `2` missed retrieval `<0.35`); `v1`/`v2` skewed toward English (`13/18` EN in `v2`). |
| **E2E Dialogue** | `conversation_v1.jsonl`<br>`conversation_v2_holdout.jsonl` | `11` traces<br>`8` traces | Development (`v1`)<br>Holdout (`v2`) | `v2` only covers `reference` (3), `correction` (3), `multi_entity` (2); missing cancellation, FAQ interruption/recovery, confirmation rejection, expiration, slot loss, timeout/retry, and invalid input. |
| **Workload** | `phase5_workload.py`<br>`real_redis_state_matches_flask` | `15` runs (5 × 3)<br>`2` runs | Mocked Flask<br>Real Redis + Flask | Insufficient repetitions (`15` vs. `100` target); no P50/P95 latency or throughput metrics across 10×10 runs. |
| **Concurrency** | `test_booking_idempotency.py`<br>`test_therapist_capacity.py`<br>`test_booking_update.py`<br>`test_beds_and_suggestions.py` | `5` tests (1 race)<br>`6` tests (1 race)<br>`16` tests (1 race)<br>`15` tests (0 race) | SQLite file-backed race tests | Low concurrency (`2` threads vs. `100` competing requests target); **no independent final-bed contention race test**; SQLite only (no PostgreSQL concurrency test). |
| **Payment & HMAC** | `test_sepay_hmac.py`<br>`test_payments_and_loyalty.py`<br>`test_payment_and_holds.py`<br>`test_packages.py` | `7` tests<br>`20` tests<br>`9` tests<br>`26` tests | Unit / integration (61–62 total) | Below `80` test case target; missing 10-thread concurrent duplicate webhook race test, mandatory non-empty `external_id` validation edge cases, and package-activation retry/atomicity edge cases. |

---

## 2. Key Technical Observations from Source Inspection

1. **NLU (`evaluate_nlu.py`)**: Scores deterministic `_classify_intent()` + `extract_booking_details()` with `local_today` fixed to `2026-12-01` (no paid LLM calls). Currently tracks 27 `IntentType` enum values, though booking/FAQ flows primarily exercise ~10–12 intents.
2. **RAG (`evaluate_rag.py` & `knowledge_service.py`)**: Uses `all-MiniLM-L6-v2` (384-dim) in PostgreSQL `pgvector` with `top_k=5` and `minimum_cosine_score=0.35`. The `0.35` threshold is a configuration default (`Settings.vector_store_min_score`), not the result of a systematic sweep on a large dev set. All 10 Markdown files in `docs/knowledge/` are currently indexed (`66` chunks).
3. **Booking Concurrency (`BookingService.create`)**: Acquires `BEGIN IMMEDIATE` on SQLite *before* checking NG List, therapist availability/qualifications, and `BedService.free_beds`.
4. **Webhook Idempotency (`BankTransaction`)**: `external_id` is `unique=True, nullable=False`; `sepay_webhook()` rejects empty `external_id` with `ValidationError` and checks existing `external_id` before processing.
