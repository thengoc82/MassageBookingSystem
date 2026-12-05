# Final Experimental Evaluation Report — AI Massage Booking Thesis

## 1. Executive Summary

This report summarizes the expanded, leakage-audited experimental evaluation across six subsystems of the **AI Massage Booking** platform: **NLU** (`250` samples), **Bilingual RAG** (`150` queries), **End-to-End Dialogue** (`40` scenarios), **Dialogue Workload & Latency** (`100` runs), **Booking Concurrency** (`400` competing requests on file-backed SQLite), and **Payment & SePay HMAC Security** (`81` tests).

All experiments were executed against the actual repository code without altering ground-truth labels, tuning on blind holdouts, or fabricating passing results. Where tests revealed real system limitations or edge-case defects (such as NLU rule-based intent overfitting on unseen paraphrases, RAG false-positive gating without an LLM, `503 VERIFICATION_UNAVAILABLE` in unconfigured OTP verification, and 3 SePay webhook edge-case failures), those findings are reported directly.

| Subsystem | Dataset / Workload Size | Primary Result | Key Takeaway |
| --- | --- | --- | --- |
| **NLU (Rule + Regex)** | `250` (`50` reg / `100` dev / `100` holdout) | Holdout Intent Acc: **29.0%** (F1: **27.6%**)<br>Holdout Slot Acc: **82.0%** | Keyword intent classifier overfits `v1` patterns (`86%` reg $\rightarrow$ `29%` holdout), while regex slot extraction generalizes well (`82%`). |
| **RAG (`pgvector` + Evidence Gate)** | `150` (`50` dev / `100` holdout, `66` chunks) | Holdout R@5: **80.6%**, Hit@5: **82.2%**, MRR: **0.640**<br>Coverage: **51.1%**, Abstention: **40.0%**, p50: **27.9 ms** | `BAAI/bge-m3` retrieval is strong (`80.6%` R@5), but keyword Evidence Gate limits answer coverage (`51.1%`) and causes high false positives (`49`) without an LLM. |
| **E2E Dialogue (`ChatEndpoint`)** | `40` scenarios across `8` groups | **40/40 passed**, **0** unconfirmed writes | Confirmation gate, FAQ interruption recovery, timeout idempotency-key reuse, and session lock all hold. |
| **Workload & Throughput** | `100` runs (`10` scenarios $\times$ `10` repeats) | **100/100** completed, **100/100** consistent<br>p50: **17.75 ms**, p95: **39.40 ms**, **49.25 runs/s** | Mocked Flask workload is fast and invariant-safe; real Redis+Flask test hit `503 VERIFICATION_UNAVAILABLE` when OTP secret is unset. |
| **Booking Concurrency (SQLite)** | `400` requests (`4` $\times$ `100` barrier threads) | **4/4** invariants passed (**0** duplicates, **0** overlaps) | Idempotency replay, therapist capacity, bed capacity, and create-vs-modify races all serialize cleanly on file-backed SQLite. |
| **Payment & SePay HMAC** | `81` pytest cases (`62` baseline + `19` new) | **78/81 passed**, **3 failed** (new edge cases) | Core HMAC, QR, amount, and expiry checks pass; expanded tests exposed 3 real edge-case bugs (whitespace ID, concurrent duplicate `IntegrityError`, package retry). |

---

## 2. Dataset Expansion & Leakage Audit Summary

Baseline datasets (`nlu_v1`: 45, `nlu_v2`: 32, `rag_v1`: 22, `rag_v2_holdout`: 18, `conversation_v1`: 11) were preserved untouched. New splits were constructed in `docs/experiments/expanded_evaluation/` and verified in `dataset_quality_report.md`:
- **NLU**: `nlu_regression_v2.jsonl` (`50`), `nlu_dataset_v2.jsonl` (`100` dev), `nlu_holdout_v2.jsonl` (`100` blind holdout across `vi`=30, `vi_ascii`=21, `en`=29, `mixed`=20).
- **RAG**: `rag_development_v2.jsonl` (`50`: 42 supported, 8 unsupported), `rag_holdout_v2.jsonl` (`100`: 90 supported across 7 categories, 10 unsupported).
- **E2E**: `e2e_scenarios_v2.jsonl` (`40` scenarios across 8 groups).
- **Leakage Check**: **0** exact overlaps and **0** near-duplicates (token Jaccard $\ge 0.80$) between blind holdout sets and all development/regression/baseline sets.

---

## 3. NLU Evaluation (`nlu_results.json`)

Evaluated via `chatbot.scripts.evaluate_nlu.evaluate` (deterministic `local_today = 2026-12-01`, `OPENAI_API_KEY` unset):

| Split | Samples | Intent Accuracy | Macro-F1 | Full-Turn Slot Acc | Total Errors |
| --- | :---: | :---: | :---: | :---: | :---: |
| `regression_v2` | 50 | **86.0%** | **0.851** | **96.0%** | 8 |
| `dev_v2` | 100 | **58.0%** | **0.557** | **85.0%** | 49 |
| `holdout_v2_first_pass` | 100 | **29.0%** | **0.276** | **82.0%** | 79 |

**Per-language breakdown on `holdout_v2_first_pass` (`n=100`)**:
- `en` (`n=29`): Intent Acc `31.0%`, Macro-F1 `0.240`, Slot F1 `0.937`, Full-Turn Slot Acc `86.2%`
- `mixed` (`n=20`): Intent Acc `40.0%`, Macro-F1 `0.417`, Slot F1 `0.979`, Full-Turn Slot Acc `95.0%`
- `vi` (`n=30`): Intent Acc `23.3%`, Macro-F1 `0.264`, Slot F1 `0.847`, Full-Turn Slot Acc `76.7%`
- `vi_ascii` (`n=21`): Intent Acc `23.8%`, Macro-F1 `0.238`, Slot F1 `0.776`, Full-Turn Slot Acc `71.4%`

---

## 4. RAG Evaluation (`rag_results.json`)

Evaluated against PostgreSQL `pgvector` (`66` chunks, `BAAI/bge-m3` embeddings, non-LLM `Evidence Gate` path):

- **Dev Threshold Sweep (`n=50`: 42 supported, 8 unsupported)**:
  - For `min_score` $\in \{0.20, 0.25, 0.30, 0.35, 0.40\}$: `R@5 = 0.952`, `MRR = 0.864`, `coverage = 31/42 (73.8%)`, `abstention = 6/8 (75.0%)`, `fp = 11`, `fn = 2`.
  - At `min_score = 0.45`: `R@5` drops to `0.905` (`MRR = 0.832`). Thus `min_score = 0.35` was selected from Dev.
- **Blind Holdout (`n=100`: 90 supported, 10 unsupported, `min_score = 0.35`)**:
  - **Baseline (`normalize_query=False`)**: `R@5 = 0.806`, `Hit@5 = 0.822`, `P@5 = 0.180`, `MRR = 0.640`, `coverage = 46/90 (51.1%)`, `abstention = 4/10 (40.0%)`, `fp = 49`, `fn = 1`, `p50 = 27.9 ms`, `p95 = 50.5 ms`.
  - **Normalized (`normalize_query=True`)**: `R@5 = 0.800`, `Hit@5 = 0.833`, `P@5 = 0.180`, `MRR = 0.632`, `coverage = 44/90 (48.9%)`, `abstention = 4/10 (40.0%)`, `fp = 51`, `fn = 1`, `p50 = 28.1 ms`, `p95 = 40.0 ms`.

---

## 5. End-to-End Dialogue Evaluation (`e2e_and_workload_results.json`)

All **40/40** scenarios in `e2e_scenarios_v2.jsonl` passed with **0 unconfirmed writes** across all 8 groups:
- `basic_booking` (`8/8`), `booking_cancellation` (`5/5`), `booking_modification` (`6/6`), `confirm_expire_retry` (`4/4`), `faq_interruption` (`4/4`), `invalid_unsupported` (`3/3`), `missing_clarification` (`5/5`), `multi_guest_service` (`5/5`).

---

## 6. Workload, Latency & Real Redis+Flask Integration

- **100-Run Workload (`10` scenarios $\times$ `10` repeats, mocked Flask gateway)**:
  - Completion: **100/100**, State-invariant consistency: **100/100**, Errors: **0**
  - FAQ interruption recovery: **10/10**; Timeout reconciliation (same `idempotencyKey` replay): **10/10**; Concurrent confirmation duplicate prevention: **10/10**
  - Latency: **p50 = 17.75 ms**, **p95 = 39.40 ms**, Throughput: **49.25 runs/sec** (total `2.03 s`).
- **Real Redis + Flask Integration (`TA12_REDIS_FLASK=1`)**:
  - `test_real_redis_state_matches_flask_after_confirmed_create` failed at `collecting_phone` because `POST /booking-access/challenges` returned `503 VERIFICATION_UNAVAILABLE` when phone OTP verification is unconfigured in `TestingConfig`. Additionally, the legacy `chatbot/evaluation/phase5_workload.py` script has not been updated for the newer `service_confirmation` + OTP verification turns.

---

## 7. Concurrency Evaluation (`concurrency_results.json`)

Executed `400` barrier-synchronized HTTP requests (`ThreadPoolExecutor(max_workers=100)`) against isolated **file-backed SQLite** databases:

| Scenario | Requests | HTTP Status Distribution | DB Invariant | Elapsed |
| --- | :---: | --- | --- | :---: |
| `same_idempotency_key` | 100 | `201`: 100 | `1` booking created, `0` duplicates | `0.796 s` |
| `final_qualified_therapist` | 100 | `201`: 1, `422`: 99 | `1` therapist assignment, `0` overlaps | `11.054 s` |
| `final_available_bed` | 100 | `201`: 1, `422`: 99 | `1` booking created, `0` bed overlaps | `15.259 s` |
| `create_vs_modify_race` | 100 | `201`: 1, `422`: 99 | `1` booking at `10:00`, `0` overlaps | `5.083 s` |

---

## 8. Payment & SePay HMAC Verification (`payment_results.json`)

Ran `81` pytest cases across `test_sepay_hmac.py`, `test_payments_and_loyalty.py`, `test_payment_and_holds.py`, and `test_packages.py` (SQLite, SePay Test Mode):
- **78/81 passed** (`40.55 s`), including tampered raw body rejection (`401`), malformed/expired HMAC headers (`401`), negative/zero amount rejection, late webhook after cancellation, and case-insensitive `tx_ref` matching.
- **3 failed** on newly added adversarial edge cases (see Section 9).

---

## 9. Error & Failure Analysis

1. **NLU Intent Overfitting (`86%` regression $\rightarrow$ `29%` blind holdout)**:
   - Without `CHATBOT_OPENAI_API_KEY`, intent classification relies on deterministic keyword rules tuned on `nlu_v1`. Unseen paraphrases (especially polite Vietnamese requests, indirect rescheduling/cancellation, and out-of-scope phrasings) frequently fall through to `unknown` or `book_appointment`. Meanwhile, regex/rule-based slot extraction (`date`, `time`, `people`, `duration`, `phone`) remains robust at **82.0%** full-turn accuracy on blind holdout.
2. **RAG Evidence Gate Coverage (`51.1%`) & False Positives (`49/100`)**:
   - `BAAI/bge-m3` retrieves the right section in top-5 (`80.6%` Recall@5), but the non-LLM `answerable_items` gate either rejects valid paraphrases lacking exact lexical overlap (`48.9%` missed coverage) or accepts topically adjacent chunks for unsupported queries (`6/10` unsupported not abstained).
3. **3 Real SePay Webhook Edge-Case Bugs Discovered**:
   - **Whitespace `external_id` (`'   '`)**: Not stripped/rejected; inserted a `BankTransaction` with `external_id='   '`.
   - **Concurrent Duplicate Webhook Race**: 10 simultaneous identical webhooks triggered an unhandled `IntegrityError` on `bank_transactions.external_id` instead of catching the conflict and returning `200` idempotently.
   - **Package Activation Retry Atomicity**: If `activate_package_from_attempt` fails after `BankTransaction` commits, a subsequent webhook retry is short-circuited as a duplicate `BankTransaction` (`200`), leaving `MembershipPackage.status == 'pending'`.

---

## 10. Threats to Validity & Honest Limitations

- **SQLite vs. PostgreSQL Concurrency**: All 400-request concurrency tests ran on file-backed SQLite, not PostgreSQL `SELECT ... FOR UPDATE` under multi-process load.
- **No Live LLM Calls**: NLU, RAG, and E2E evaluations measured the deterministic/fallback pipeline (`OPENAI_API_KEY` unset); LLM-assisted intent routing and synthesis remain unbenchmarked under live API variance.
- **Mocked Gateway in E2E/Workload**: The 40 E2E scenarios and 100 workload runs used mocked Flask tool responses; the real Redis+Flask integration test was blocked by unconfigured OTP verification (`503`).
- **SePay Test Mode Only**: Payment webhooks were verified using synthetic HMAC-SHA256 payloads in `PAYMENT_ENVIRONMENT='test'`, not live bank transfers.
