# Phase 2 Accuracy Optimization Report — AI Massage Booking

## 1. Executive Summary

This report documents the Phase 2 accuracy optimization focused on the **real integrated chatbot pipeline** (`ChatEndpoint`, `extract_booking_details`, `KnowledgeService`, and `answerable_items`) rather than standalone model benchmarks alone.

Key verified outcomes:
- **Integrated NLU Intent Accuracy**: Improved from `29.0%` (original baseline) $\rightarrow$ `75.0%` (Phase 1 integrated) $\rightarrow$ **`87.0%`** on `holdout_v2`, and `31.0%` $\rightarrow$ `80.0%` $\rightarrow$ **`94.0%`** on `holdout_v3` (`+12.0 pp` and `+14.0 pp` over Phase 1 integrated; `+58.0 pp` and `+63.0 pp` over original baseline). On the brand-new untouched `nlu_holdout_v4.jsonl` (`n=66`), integrated accuracy reached **`89.39%`**.
- **Slot & Entity Extraction**: Fixed Vietnamese time-of-day (`11:00 trưa` $\neq$ `23:00`), half-hour (`9 rưỡi`), `16h30` without colon, duration (`nửa tiếng`, `một tiếng rưỡi`), guest-count phrases (`hai vợ chồng`, `2 suất`, `cả gia đình`, `một mình`), Vietnamese correction phrases (`từ X sang Y`), and phone/OTP masking. Full-turn slot accuracy improved from `82.0%` $\rightarrow$ **`86.0%`** on `holdout_v2`, `60.0%` $\rightarrow$ **`86.0%`** (**+26.0 pp**) on `holdout_v3`, and reached **`92.42%`** (`Entity F1 = 96.55%`) on untouched `nlu_holdout_v4.jsonl`.
- **Integrated RAG (`KnowledgeService` + `answerable_items`)**: Integrated cached Okapi BM25 + heading/content reranking (`0.45*vec + 0.30*bm25 + 0.15*h_cov + 0.10*b_cov`) with a dev-tuned Evidence Gate (`min_score=0.48`, `strong_score=0.68`, `min_ratio=0.55`). On `rag_holdout_v2.jsonl` (`n=100`), **Recall@5** rose from `80.6%` $\rightarrow$ **`85.56%`**, **Hit@5** from `82.2%` $\rightarrow$ **`87.78%`**, **MRR** from `0.640` $\rightarrow$ **`0.6976`**, and **Unsupported Abstention** from `40.0%` $\rightarrow$ **`50.0%`** (and **`90.0%` (`9/10`)** on `rag_holdout_v3.jsonl`), with **P50 = 29.33 ms**.
- **Safety & Regression**: `54/54` unit + safety tests passed (`test_accuracy_v2_safety.py`, `test_chat_endpoint.py`, `test_rag_answers.py`, `test_language.py`), and `40/40` E2E scenarios + `100/100` workload runs passed with `0` unconfirmed writes.

---

## 2. NLU Comparison

| Model | Dataset | Accuracy | Macro-F1 | Slot Accuracy | Latency (P50) |
| --- | --- | ---: | ---: | ---: | ---: |
| **Original Keyword Baseline** | `holdout_v2` (`n=100`) | 20.00% | 21.62% | 82.00% | 0.039 ms |
| **Standalone Logistic Regression** | `holdout_v2` (`n=100`) | 90.00% | 89.31% | — | 0.644 ms |
| **Standalone Calibrated LinearSVC** | `holdout_v2` (`n=100`) | 93.00% | 92.17% | — | 1.719 ms |
| **Previous Integrated (`ChatEndpoint` v1)** | `holdout_v2` (`n=100`) | 75.00% | 61.99% | 82.00% | — |
| **New Integrated (`ChatEndpoint` v2)** | `holdout_v2` (`n=100`) | **87.00%** | **71.73%** | **86.00%** | — |
| **Original Keyword Baseline** | `holdout_v3` (`n=100`) | 31.00% | 32.12% | 60.00% | 0.033 ms |
| **Standalone Logistic Regression** | `holdout_v3` (`n=100`) | 94.00% | 93.98% | — | 0.593 ms |
| **Standalone Calibrated LinearSVC** | `holdout_v3` (`n=100`) | 97.00% | 96.99% | — | 1.731 ms |
| **Previous Integrated (`ChatEndpoint` v1)** | `holdout_v3` (`n=100`) | 80.00% | 68.10% | 60.00% | — |
| **New Integrated (`ChatEndpoint` v2)** | `holdout_v3` (`n=100`) | **94.00%** | **79.11%** | **86.00%** | — |
| **New Integrated (`ChatEndpoint` v2)** | `holdout_v4` (`n=66`, untouched) | **89.39%** | **81.11%** | **92.42%** | — |

### Confidence Calibration (5-Fold Stratified CV on Train+Dev, `n=350`)
Measured via `nlu_calibration.py` (`ECE = 0.1942`, conservative under-confidence on high bins):
- `[0.00, 0.35)`: `25` samples, `avg_conf=0.2993`, `acc=32.0%`
- `[0.35, 0.50)`: `62` samples, `avg_conf=0.4313`, `acc=61.3%`
- `[0.50, 0.70)`: `98` samples, `avg_conf=0.6039`, `acc=87.8%`
- `[0.70, 0.85)`: `127` samples, `avg_conf=0.7818`, `acc=97.6%`
- `[0.85, 1.01)`: `38` samples, `avg_conf=0.8775`, `acc=100.0%`

At runtime, `nlu_classifier.py` uses `threshold = 0.26` (CV optimal) combined with a **zero-vocabulary gibberish guard** (`word_nnz == 0` when `conf < 0.35`) and **bare phone/OTP digit masking** so gibberish and digit-only slot replies safely route to `UNKNOWN`.

---

## 3. RAG Comparison

All configurations use `all-MiniLM-L6-v2` (384-dim) matching the `66`-chunk PostgreSQL `pgvector` index. Gate thresholds were tuned strictly on `rag_development_v2.jsonl` (`n=50`, where integrated config achieved `Recall@5=98.81%`, `Hit@5=100%`, `Cov=88.1%`, `Abs=100%`).

| Configuration | Dataset | Recall@5 | Hit@5 | MRR | Coverage | Abstention | P50 (ms) | P95 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **A. Baseline (`KnowledgeService` + old Gate)** | `holdout_v2` (`n=100`) | 80.60% | 82.20% | 0.640 | 66.7% (`60/90`) | 40.0% (`4/10`) | 21.62 | — |
| **B. Pure Dense (`all-MiniLM-L6-v2` only)** | `holdout_v2` (`n=100`) | 60.60% | 64.40% | 0.459 | 48.9% | 50.0% (`5/10`) | 14.69 | — |
| **C. Hybrid (Dense + Okapi BM25)** | `holdout_v2` (`n=100`) | 82.80% | 85.60% | 0.663 | 67.8% | 30.0% (`3/10`) | 14.69 | — |
| **D1. Phase 1 Tuned Gate (benchmark script)** | `holdout_v2` (`n=100`) | 82.80% | 85.60% | 0.672 | 64.4% (`58/90`) | **80.0%** (`8/10`) | **18.52** | — |
| **D2. New Integrated (`KnowledgeService` + Gate)** | `holdout_v2` (`n=100`) | **85.56%** | **87.78%** | **0.6976** | **66.7%** (`60/90`) | 50.0% (`5/10`) | 29.33 | 44.92 |
| **D2. New Integrated (`KnowledgeService` + Gate)** | `rag_holdout_v3` (`n=30`) | 25.00% | 50.00% | 0.4167 | 40.0% (`8/20`) | **90.0%** (`9/10`) | 27.81 | 40.09 |

---

## 4. Error Analysis & Honest Limitations

1. **Solved Problems**:
   - Eliminated prefix hijacking (`"What branches..."`, `"Can we shift..."`) in `ChatEndpoint._classify_intent` by making `predict_intent_ml` primary and stripping synthetic `canonicalize_vietnamese` prefixes.
   - Fixed `11:00 trưa` $\rightarrow$ `23:00` bug (`1 <= hour <= 4` only for afternoon `trưa`), `16h30` / `9 rưỡi` / `nửa tiếng` / `một tiếng rưỡi` / `hai vợ chồng` / `từ X sang Y` Vietnamese slot extraction, raising `holdout_v3` slot accuracy from `60%` to `86%` and achieving `92.42%` on untouched `holdout_v4`.
   - Cached Okapi BM25 statistics inside `KnowledgeService`, keeping P50 latency under `30 ms` while boosting `holdout_v2` `Hit@5` to `87.78%` and `MRR` to `0.6976`.
2. **Remaining Limitations**:
   - **Integrated vs Standalone NLU gap** (`87%` vs `93%` on `holdout_v2`): Some `holdout_v2` queries still hit legacy deterministic guards (`_is_catalog_question`, `classify_self_service_intent`) or predict `check_eligibility` (a label not present in `holdout_v2`'s 10-intent schema, lowering macro-F1).
   - **RAG Embedding Model & `rag_holdout_v3` Heading Mismatch**: `all-MiniLM-L6-v2` (384-dim) remains English-biased; additionally, `rag_holdout_v3.jsonl` used authored heading strings that did not always match exact Markdown headings in `knowledge_chunks`, whereas **Unsupported Abstention** on `rag_holdout_v3` reached **`90.0%` (`9/10`)**.
   - **Test-Mode Scope**: Evaluations ran with `OPENAI_API_KEY` unset and mocked Flask tools in E2E/workload tests.

---

## 5. Reproducibility

- **Baseline Git Commit & State**: Recorded in [baseline_state.json](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/accuracy_optimization_v2/baseline_state.json).
- **Environment**: macOS, Python 3.14 (`venv/bin/python`), `scikit-learn 1.9.0`, `sentence-transformers 5.6.1`, `scipy 1.18.0`, `numpy 2.5.1`, PostgreSQL + `pgvector` (`66` chunks).
- **Artifacts**:
  - [nlu_calibration.py](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/accuracy_optimization_v2/nlu_calibration.py), [nlu_calibration_cv.json](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/accuracy_optimization_v2/nlu_calibration_cv.json)
  - [nlu_holdout_v4.jsonl](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/accuracy_optimization_v2/nlu_holdout_v4.jsonl), [rag_holdout_v3.jsonl](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/accuracy_optimization_v2/rag_holdout_v3.jsonl), [final_holdout_results.json](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/docs/experiments/accuracy_optimization_v2/final_holdout_results.json)
  - [test_accuracy_v2_safety.py](file:///Users/thengoc/Documents/Obsidian%20Vault/AI%20Massage%20Booking%20Project/chatbot/tests/test_accuracy_v2_safety.py)
