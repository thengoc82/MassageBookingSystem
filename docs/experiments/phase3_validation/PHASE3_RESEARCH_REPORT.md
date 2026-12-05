# Phase 3 Research-Grade Validation Report (`PHASE3_RESEARCH_REPORT.md`)

## 1. Executive Summary

Phase 3 audited the evaluation methodology, repaired broken RAG ground-truth annotations, created a new untouched 100-question RAG blind holdout (`rag_final_holdout_v1.jsonl`), resolved the NLU `check_eligibility` Macro-F1 schema discrepancy, compared four probability calibration methods, and executed full backend, chatbot, frontend, concurrency, and real-service integration suites.

All Phase 3 code (`KnowledgeService`, `answerable_items`, `ChatEndpoint`, `nlu_classifier.py`, `booking_details.py`) was frozen prior to running final holdout evaluations (`nlu_holdout_v4.jsonl` and `rag_final_holdout_v1.jsonl`).

## 2. Changes Implemented in Phase 3

1. **RAG Annotation Audit & Validator** ([validate_rag_annotations.py](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/phase3_validation/validate_rag_annotations.py)):
   - Exported all `66` active chunks from PostgreSQL `pgvector` ([indexed_chunks_export.json](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/phase3_validation/indexed_chunks_export.json)).
   - Audited `rag_holdout_v3.jsonl` (`21` invalid heading annotations across `13` queries) and produced `rag_holdout_v3_corrected.jsonl` (`errors=0`).
2. **Evidence Gate Refinement on Dev (`rag_development_v2.jsonl`, `n=50`)**:
   - Expanded bilingual stopwords/synonyms (`xong -> sauna`, `require -> required`, Vietnamese filler words) in [answering.py](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/chatbot/knowledge/answering.py), achieving `85.7%` (`36/42`) dev coverage and `100%` (`8/8`) dev abstention before freezing.
3. **Active-Flow Slot Reply Guard** ([nlu_classifier.py](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/chatbot/conversation/nlu_classifier.py#L51-L65)):
   - Guarded short slot-filling and confirmation replies (`15`, `15 minutes`, `có`, `vâng`, `nữ`, `nam`, `12 giờ trưa`, `the first one`, `An Nhiên - Bến Thành`) from triggering out-of-turn ML intent switches during active booking flows, lifting full `chatbot/tests/` pass count from `576` $\rightarrow$ **`621`** while keeping `nlu_holdout_v4` untouched at **`89.39%`**.
4. **Policy FAQ Prefix Guard** ([chat_endpoint.py](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/chatbot/app/chat_endpoint.py#L3549-L3554)):
   - Routed `"what happens if..."` and `"do you provide..."` policy inquiries to `FAQ` rather than `CANCEL_BOOKING`/`UNKNOWN`.

## 3. NLU, Calibration & RAG Evaluations

See [THESIS_METRICS_SUMMARY.md](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/phase3_validation/THESIS_METRICS_SUMMARY.md) and [FINAL_EVALUATION_METHODOLOGY.md](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/phase3_validation/FINAL_EVALUATION_METHODOLOGY.md) for complete metric tables, denominators, and reproducibility commands.

- **NLU Schema Consistency**: Reporting Macro-F1 over the official 10-intent taxonomy (`INTENTS_10`) yields **`89.26%`** on `nlu_holdout_v4.jsonl` (vs `81.14%` when `evaluate_nlu.py` includes 0-support `check_eligibility`).
- **Calibration (5-fold CV, `n=350`)**: Temperature-scaled sigmoid (`T` fitted on OOF CV) reduces 5-bin ECE from `0.1942` (Platt) / `0.5306` (uncalibrated softmax) down to **`0.0282`** (`Brier = 0.2301`), while preserving `84.0%` CV accuracy at threshold `0.26`.
- **Untouched `rag_final_holdout_v1.jsonl` (`n=100`: `70` sup, `30` unsup)**: Frozen Integrated achieves **`97.1%` Hit@5 (`68/70`)**, **`0.819` MRR**, **`64.3%` (`45/70`) coverage**, **`83.3%` (`25/30`) abstention** (`16.7%` false acceptance), **`p50 = 26.92 ms`**, **`p95 = 61.00 ms`**.

## 4. Testing, Performance & Limitations

See [TESTING_AND_INTEGRATION_REPORT.md](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/phase3_validation/TESTING_AND_INTEGRATION_REPORT.md).

**Honest Limitations**:
1. **Real Redis + Flask (`TA12_REDIS_FLASK=1`)**: Blocked at `collecting_phone` by `503 VERIFICATION_UNAVAILABLE` in `TestingConfig`.
2. **Pre-existing & New Test Failures**: `47/668` chatbot tests (mostly async/OTP state tests and short branch-name fallbacks in `test_self_service.py`), `5/284` Flask tests (3 new SePay edge-case bugs + 2 `test_observability.py` auth failures), and `4/150` Jest tests (`useRouter` mock + i18n string drift).
3. **Dense Embedding Language Bias**: `all-MiniLM-L6-v2` (384-dim) favors English over Vietnamese; `Recall@5` on bilingual (`VI+EN` dual-heading) gold sets is `0.475`–`0.579` even when `Hit@5` is `90.0%`–`97.1%`.
4. **Concurrency Scope**: `400/400` concurrency invariants are verified on file-backed SQLite, not PostgreSQL `SELECT ... FOR UPDATE`.
