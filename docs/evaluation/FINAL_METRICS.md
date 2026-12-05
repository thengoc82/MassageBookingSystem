# Canonical Metrics Registry (`docs/evaluation/FINAL_METRICS.md`)

**Single authoritative source of truth** for all thesis and presentation metrics.

## 1. Canonical Metrics Table

| Metric | Value | Numerator | Denominator | Dataset | Dataset SHA-256 (prefix) | Model / Config | Evaluation Script | Run ID | Status | Limitations |
| --- | ---: | ---: | ---: | --- | --- | --- | --- | --- | --- | --- |
| **NLU Intent Accuracy (`v4`)** | **89.39%** | 59 | 66 | `nlu_holdout_v4.jsonl` | `899f9c68` | `ChatEndpoint` + `LinearSVC` (`C=8.0`, `th=0.26`) | `nlu_calibration_and_schema.py` | `p3-nlu-v4` | **Final Holdout** | Non-LLM path; `10` official intents |
| **NLU Macro-F1 (`v4`, 10-intent)** | **89.26%** | — | 10 classes | `nlu_holdout_v4.jsonl` | `899f9c68` | Same | `nlu_calibration_and_schema.py` | `p3-nlu-v4` | **Final Holdout** | Mean F1 over official 10-intent taxonomy |
| **NLU Slot Accuracy (`v4`)** | **92.42%** | 61 | 66 | `nlu_holdout_v4.jsonl` | `899f9c68` | `extract_booking_details` | `nlu_calibration_and_schema.py` | `p3-nlu-v4` | **Final Holdout** | Deterministic `local_today=2026-12-01` |
| **NLU Entity F1 (`v4`)** | **96.55%** | 70 TP | 75 pred / 70 gold | `nlu_holdout_v4.jsonl` | `899f9c68` | `extract_booking_details` | `nlu_calibration_and_schema.py` | `p3-nlu-v4` | **Final Holdout** | P=`93.33%`, R=`100.0%` |
| **NLU Calibration ECE (5-bin)** | **0.0282** | — | 350 | Train+Dev 5-fold CV | — | Temp-scaled Sigmoid (`T` on OOF) | `nlu_calibration_and_schema.py` | `p3-cal-cv` | Development CV | Platt runtime unscaled ECE=`0.1942` |
| **NLU Intent Accuracy (`v2`)** | **87.00%** | 87 | 100 | `nlu_holdout_v2.jsonl` | — | `ChatEndpoint` + `LinearSVC` | `evaluate_nlu.py` | `p2-nlu-v2` | Historical Holdout | Legacy `v2` benchmark (`29%` baseline) |
| **NLU Intent Accuracy (`v3`)** | **94.00%** | 94 | 100 | `nlu_final_holdout_v3.jsonl` | — | `ChatEndpoint` + `LinearSVC` | `evaluate_nlu.py` | `p2-nlu-v3` | Historical Holdout | Legacy `v3` benchmark (`31%` baseline) |
| **RAG Hit@5 (`final_v1`)** | **97.1%** | 68 | 70 | `rag_final_holdout_v1.jsonl` | `d7a82525` | `all-MiniLM-L6-v2` + BM25 + Rerank | `run_rag_phase3_eval.py` | `task-1012` | **Final Holdout** | `66` chunks in `pgvector` |
| **RAG Recall@5 (`final_v1`)** | **57.9%** | — | 70 (`|gold|=2`) | `rag_final_holdout_v1.jsonl` | `d7a82525` | Same | `run_rag_phase3_eval.py` | `task-1012` | **Final Holdout** | Bilingual dual-heading gold (`VI+EN`) |
| **RAG MRR (`final_v1`)** | **0.819** | — | 70 | `rag_final_holdout_v1.jsonl` | `d7a82525` | Same | `run_rag_phase3_eval.py` | `task-1012` | **Final Holdout** | Top-5 reciprocal rank |
| **RAG Supported Coverage (`final_v1`)** | **64.3%** | 45 | 70 | `rag_final_holdout_v1.jsonl` | `d7a82525` | `answering.py` (`min_score=0.48`) | `run_rag_phase3_eval.py` | `task-1012` | **Final Holdout** | Non-LLM Evidence Gate |
| **RAG Abstention (`final_v1`)** | **83.3%** | 25 | 30 | `rag_final_holdout_v1.jsonl` | `d7a82525` | Same | `run_rag_phase3_eval.py` | `task-1012` | **Final Holdout** | False-accept rate = `16.7%` (`5/30`) |
| **RAG Retrieval Latency P50/P95** | **26.92 / 61.00 ms** | — | 100 | `rag_final_holdout_v1.jsonl` | `d7a82525` | Same (isolated run) | `run_rag_phase3_eval.py` | `task-1012` | **Final Holdout** | CPU contention raises P50 to `77.38 ms` |
| **E2E Dialogue Safety** | **100%** | 40 | 40 | `e2e_scenarios_v2.jsonl` | — | `ChatEndpoint` (mocked Flask) | `run_e2e_and_workload.py` | `task-1055` | Mocked E2E | `0` unconfirmed writes |
| **Workload Invariants (`10×10`)** | **100%** | 100 | 100 | 10 scenarios × 10 | — | `ChatEndpoint` (mocked Flask) | `run_e2e_and_workload.py` | `task-1055` | Mocked Load | P50=`23.39 ms`, P95=`48.90 ms`, `36.87/s` |
| **SQLite Concurrency** | **100%** | 4 | 4 scenarios | `4 × 100` barrier threads | — | File-backed SQLite `BEGIN IMMEDIATE` | `run_concurrency_benchmark.py` | `task-1054` | SQLite Race | Does not prove PostgreSQL concurrency |
| **Real Redis + Flask OTP** | **100%** | 1 | 1 | `test_real_redis_state_matches_flask` | — | Redis db15 + Flask `terminal` OTP | `pytest` (`TA12_REDIS_FLASK=1`) | `task-1128` | Real Integration | OTP delivery uses `terminal` dev mode |
| **Frontend Jest Suite** | **100%** | 150 | 150 | `39` test suites | — | Jest + React Testing Library | `npm test -- --watchAll=false` | `task-1129` | Unit/Component | All mocks & i18n keys verified |
| **Flask Backend Suite** | **100%** *(of ran)* | 265 | 265 *(22 skipped)* | `tests/` | — | Flask + SQLite (`TestingConfig`) | `pytest -q -p no:asyncio tests/` | `task-1151` | Unit/SQLite Int | 22 optional Redis/Postgres skipped |
| **FastAPI Chatbot Suite** | **94.3%** | 633 | 671 | `chatbot/tests/` | — | `ChatEndpoint` + `LinearSVC` + BM25 | `pytest -q chatbot/tests/` | `task-1152` | Unit/Mocked Int | 38 pre-existing async/OTP failures |

---

## 2. Resolution of All 12 Known Inconsistencies

1. **NLU `v4` Macro-F1 (`81.11%` vs `89.26%`)**: `81.14%` included `check_eligibility` (a 0-support admin guard outside the 10-intent NLU taxonomy); over the canonical 10-intent taxonomy, Macro-F1 is **`89.26%`**.
2. **NLU `v2`/`v3` vs `v4`**: `v2` (`87.00%`) and `v3` (`94.00%`) are historical benchmarks from Phase 2; `nlu_holdout_v4.jsonl` (`89.39%`, `n=66`) is the frozen final holdout.
3. **Calibration (`ECE=0.1942` vs `0.0282`)**: Runtime `CalibratedClassifierCV(method='sigmoid')` has `ECE=0.1942` (`Brier=0.2801`); post-hoc **Temperature-Scaled Sigmoid** (fitting scalar $T$ on OOF CV logits) achieves `ECE=0.0282` (`Brier=0.2301`). Both are reported explicitly without conflation.
4. **RAG Embedding Model (`BAAI/bge-m3` vs `all-MiniLM-L6-v2`)**: Earlier thesis drafts erroneously named `BAAI/bge-m3`. Inspection proved the actual `pgvector` index and `Settings.embedding_model` use **`all-MiniLM-L6-v2` (384-dim)**. All `BAAI/bge-m3` claims are removed.
5. **Cosine Threshold (`0.35` vs Evidence Gate `0.48`)**: `KnowledgeService` uses `min_score=0.35` as the retrieval candidate floor, while `answering.py` Evidence Gate enforces `item.score >= 0.48` and `ratio >= 0.55` before accepting an answer.
6. **RAG `v2` & `v3_corrected` vs `final_holdout_v1`**: `rag_holdout_v2` was reused during development; `rag_holdout_v3` had `21` invalid headings (fixed in `rag_holdout_v3_corrected`); **`rag_final_holdout_v1.jsonl`** (`n=100`, `97.1%` Hit@5, `64.3%` coverage, `83.3%` abstention) is the sole untouched final holdout.
7. **Workload Latency (`17.75/39.40 ms` vs `23.39/48.90 ms`)**: Earlier `17.75/39.40 ms` was measured before adding the ML classifier + BM25 cache; **`23.39 / 48.90 ms`** (`task-1055`) is the canonical measurement on the final frozen code.
8. **Concurrency Benchmark Durations**: `0.796s/12.7s/15.2s/5.1s` vs `0.386s/6.61s/10.33s/7.25s` varied by CPU load across runs; canonical timings are from `task-1054` (`0.386s`, `6.613s`, `10.333s`, `7.254s`).
9. **Slide 13 Bed Concurrency vs Appendix A5**: Appendix A5 had an outdated note saying no independent bed race test existed; `run_concurrency_benchmark.py` (`final_available_bed`, `100` barrier threads, `0` bed overlaps) resolved this, and Appendix A5 was updated.
10. **Slide 16 Duplicate Contributions**: Consolidated cleanly into 2 Primary Contributions + 1 Supporting Component (`CONTRIBUTIONS_AND_LIMITATIONS.md`).
11. **Duplicate E2E and Testing Descriptions**: Separated mocked E2E (`40/40`), workload (`100/100`), SQLite concurrency (`400/400`), real Redis+Flask (`1/1`), and unit/integration suites (`TESTING_AND_RESULTS.md`).
12. **SePay HMAC Contract**: `payments.py` implements custom `X-SePay-Timestamp` (300s replay window) + `X-SePay-Signature` (`sha256=HMAC(secret, timestamp + "." + raw_body)`) in `PAYMENT_ENVIRONMENT='test'` (academic simulation, not live bank settlement).
