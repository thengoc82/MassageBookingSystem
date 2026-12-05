# Dataset Quality & Leakage Audit Report

**Audit Date:** 2026-12-05  
**Scope:** `nlu_regression_v2.jsonl`, `nlu_dataset_v2.jsonl`, `nlu_holdout_v2.jsonl`, `rag_development_v2.jsonl`, `rag_holdout_v2.jsonl`, `e2e_scenarios_v2.jsonl`.

---

## 1. Automated Leakage & Duplicate Checks

| Check | Scope | Result |
| --- | --- | --- |
| **NLU Exact Duplicates** | `nlu_holdout_v2` vs. (`nlu_regression_v2` + `nlu_dataset_v2`) | **0 overlaps** |
| **NLU Near-Duplicates** (Token Jaccard $\ge 0.80$) | `nlu_holdout_v2` vs. (`nlu_regression_v2` + `nlu_dataset_v2`) | **0 near-duplicates** |
| **RAG Exact Duplicates** | `rag_holdout_v2` vs. (`rag_development_v2` + `rag_v1` + `rag_v2_holdout`) | **0 overlaps** |
| **RAG Near-Duplicates** (Token Jaccard $\ge 0.80$) | `rag_holdout_v2` vs. (`rag_development_v2` + `rag_v1` + `rag_v2_holdout`) | **0 near-duplicates** |

---

## 2. Class & Language Distributions

### NLU Blind Holdout (`nlu_holdout_v2.jsonl`, $n = 100$)
- **Intents (10 classes)**: `book_massage` (20), `modify_booking` (12), `cancel_booking` (10), `lookup_booking` (10), `search_shops` (10), `search_courses` (10), `search_slots` (10), `faq` (10), `greeting` (4), `unknown` (4).
- **Languages**: `vi` (30), `en` (29), `vi_ascii` (21), `mixed` (20).

### RAG Blind Holdout (`rag_holdout_v2.jsonl`, $n = 100$)
- **Categories (8 groups)**: `booking_policies` (15), `cancellation` (15), `services` (15), `packages` (15), `payment` (10), `english` (10), `vi_ascii_mixed` (10), `unsupported` (10).
- **Languages**: `vi` (74), `en` (14), `vi_ascii` (6), `mixed` (6).
- **Support Balance**: `90` supported (`should_answer=true`) + `10` unsupported (`should_answer=false`).

### E2E Dialogue Scenarios (`e2e_scenarios_v2.jsonl`, $n = 40$)
- **Groups (8 groups)**: `basic_booking` (8), `booking_modification` (6), `booking_cancellation` (5), `multi_guest_service` (5), `missing_clarification` (5), `faq_interruption` (4), `confirm_expire_retry` (4), `invalid_unsupported` (3).
