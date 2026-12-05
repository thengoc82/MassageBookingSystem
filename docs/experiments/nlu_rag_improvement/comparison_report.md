# NLU & RAG Experimental Comparison Report

## 1. Executive Summary

We audited and improved both the **bilingual NLU intent classifier** and the **RAG retrieval + Evidence Gate** pipeline without introducing any paid LLM dependency or breaking the `PendingAction` confirmation gate, Redis session state, or Flask source-of-truth architecture.

- **NLU**: Replacing keyword fallbacks with a **dual-representation (raw + accent-folded) Word+Char TF-IDF + Calibrated LinearSVC** classifier (tuned strictly via 5-fold Stratified CV on `n=350` Train+Dev samples) improved blind holdout accuracy from **20.0% $\rightarrow$ 93.0%** (+73.0 pp standalone) on `holdout_v2` (`n=100`) and **31.0% $\rightarrow$ 97.0%** (+66.0 pp standalone) on `holdout_v3` (`n=100`). Integrated inside `ChatEndpoint._classify_intent` (preserving legacy safety guards and `canonicalize_vietnamese`), accuracy improved from **29.0% $\rightarrow$ 75.0%** (+46.0 pp) on `holdout_v2` and **31.0% $\rightarrow$ 80.0%** (+49.0 pp) on `holdout_v3`.
- **RAG**: Combining **Dense (`all-MiniLM-L6-v2` matching the `pgvector` index) + Okapi BM25 + Heading/Content Reranking + Dev-Tuned Evidence Gate** improved `holdout_v2` (`n=100`) **Recall@5** from **80.6% $\rightarrow$ 82.8%** (+2.2 pp), **Hit@5** from **82.2% $\rightarrow$ 85.6%** (+3.4 pp), **MRR** from **0.640 $\rightarrow$ 0.672** (+3.2 pp), and **Unsupported-Question Abstention** from **40.0% $\rightarrow$ 80.0%** (**+40.0 pp**), while cutting P50 latency from **21.62 ms $\rightarrow$ 18.52 ms**.

---

## 2. NLU Comparison Table

All models were trained/tuned strictly on `350` Train+Dev samples (`nlu_regression_v2` 50 + `nlu_dataset_v2` 100 + `nlu_train_dev_v3` 200) and evaluated on two leakage-audited blind holdouts (`0` exact overlaps, `0` Jaccard $\ge 0.80$ near-duplicates).

| Model | Dataset | Accuracy | Macro-F1 | Precision | Recall | P50 Latency |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| **A. Keyword Baseline (`_classify_intent`)** | `holdout_v2` (`n=100`) | 20.00% | 21.62% | 43.64% | 25.00% | 0.039 ms |
| **B. TF-IDF (Word+Char) + Logistic Regression** | `holdout_v2` (`n=100`) | 90.00% | 89.31% | 91.04% | 88.50% | 0.644 ms |
| **C. TF-IDF (Word+Char) + Calibrated LinearSVM (Best)** | `holdout_v2` (`n=100`) | **93.00%** | **92.17%** | **94.45%** | **91.00%** | 1.719 ms |
| **Integrated `ChatEndpoint` (Guards + LinearSVM)** | `holdout_v2` (`n=100`) | **75.00%** | **61.99%** | — | — | — |
| **A. Keyword Baseline (`_classify_intent`)** | `holdout_v3` (`n=100`) | 31.00% | 32.12% | 53.94% | 31.00% | 0.033 ms |
| **B. TF-IDF (Word+Char) + Logistic Regression** | `holdout_v3` (`n=100`) | 94.00% | 93.98% | 94.33% | 94.00% | 0.593 ms |
| **C. TF-IDF (Word+Char) + Calibrated LinearSVM (Best)** | `holdout_v3` (`n=100`) | **97.00%** | **96.99%** | **97.18%** | **97.00%** | 1.731 ms |
| **Integrated `ChatEndpoint` (Guards + LinearSVM)** | `holdout_v3` (`n=100`) | **80.00%** | **68.10%** | — | — | — |

**Independent Entity / Slot Extraction (`extract_booking_details`)**:
- `holdout_v2` (`n=100`): Full-turn slot accuracy **82.0%**, Entity F1 **91.7%** (`0.9167`).
- `holdout_v3` (`n=100`): Full-turn slot accuracy **60.0%** (reflecting harder colloquial/written Vietnamese number & time paraphrases in `v3`).

---

## 3. RAG Comparison Table (`rag_holdout_v2.jsonl`, `n=100`: 90 supported, 10 unsupported)

All Evidence Gate thresholds (`min_score=0.45`, `strong_score=0.64`, `min_ratio=0.50`) and bilingual synonym expansions were tuned strictly on `rag_development_v2.jsonl` (`n=50`), never on `rag_holdout_v2.jsonl`. Index and query embeddings both use `all-MiniLM-L6-v2` (384-dim, `66` chunks in PostgreSQL `pgvector`).

| Configuration | Recall@5 | Hit@5 | MRR | Prec@5 | Supported Coverage | Unsupported Abstention | FP Rate | FN Rate | P50 / P95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **A. Baseline (`KnowledgeService` + old Gate)** | 80.6% | 82.2% | 0.640 | 0.180 | 66.7% (`60/90`) | 40.0% (`4/10`) | 35.0% | 15.6% | 21.62 / — |
| **B. Pure Dense (`all-MiniLM-L6-v2` only)** | 60.6% | 64.4% | 0.459 | — | 48.9% | 50.0% (`5/10`) | 50.0% | — | 14.69 / — |
| **C. Hybrid (Dense + Okapi BM25)** | 82.8% | 85.6% | 0.663 | — | 67.8% | 30.0% (`3/10`) | 36.0% | — | 14.69 / — |
| **D. Hybrid + Rerank + Tuned Gate (Best)** | **82.8%** | **85.6%** | **0.672** | — | **64.4%** (`58/90`) | **80.0%** (`8/10`) | **32.0%** | — | **18.52** / — |

*(Note: In the earlier `expanded_evaluation` report, `A. Baseline` with `expand=False` had `51.1%` coverage and `49` FPs; with `expand=True` it had `66.7%` coverage and `35` FPs. Configuration D lifts abstention by **+40.0 pp** (`40% -> 80%`) and Hit@5 by **+3.4 pp** while reducing FP count to `32`.)*

---

## 4. Integration Safety & Regression Verification

After integrating `chatbot/conversation/nlu_classifier.py`, `chatbot/app/chat_endpoint.py`, and `chatbot/knowledge/answering.py`:
- **E2E Dialogue (`e2e_scenarios_v2.jsonl`, `40` scenarios)**: **40 / 40 passed**, **0 unconfirmed writes**.
- **Workload (`10` scenarios $\times$ `10` repeats = `100` runs)**: **100 / 100 completed**, **100 / 100 state-invariant consistent**, **p50 = 19.43 ms**, **p95 = 29.22 ms**, **52.43 runs/s**.
- **Phone/OTP Slot-Filling Guard**: Bare digit strings (`0901234567`, `123456`) and low-confidence inputs (`< 0.35`, e.g., gibberish) are explicitly routed to `IntentType.UNKNOWN` so they never hijack active slot-filling or trigger arbitrary actions.

---

## 5. Error Analysis & Honest Limitations

1. **Gap between Standalone ML (`93%`–`97%`) and Integrated `ChatEndpoint` (`75%`–`80%`)**:
   - `canonicalize_vietnamese()` and legacy prefix rules (`"what..."/"how..." -> FAQ`, `_is_booking_intent`) run before `predict_intent_ml`, intercepting some queries (e.g., `"Tôi muốn đổi giờ..."` prepended with `"I want to book a massage"`). Removing legacy overrides without breaking legacy unit tests requires gradual test migration.
2. **Embedding Model Language Mismatch (`all-MiniLM-L6-v2` vs `BAAI/bge-m3`)**:
   - The live PostgreSQL `knowledge_chunks` table stores 384-dim `all-MiniLM-L6-v2` vectors, and `BAAI/bge-m3` (1024-dim, ~2.3 GB) is not present in the offline HuggingFace cache. Adding Okapi BM25 + bilingual synonym normalization compensated for `all-MiniLM-L6-v2`'s English bias (+22.2 pp Recall@5 over pure dense), but switching to a cached multilingual dense model (`BAAI/bge-m3` or `multilingual-e5`) would further improve semantic recall.
3. **Abstention vs. Coverage Tradeoff**:
   - Raising Evidence Gate thresholds to achieve **80.0%** unsupported abstention slightly reduced supported coverage (`66.7% -> 64.4%`) in the non-LLM path; an LLM-based answerability verifier remains the cleanest next step when `CHATBOT_OPENAI_API_KEY` is enabled.
