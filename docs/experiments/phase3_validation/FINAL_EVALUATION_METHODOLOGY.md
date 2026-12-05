# Final Evaluation Methodology (`FINAL_EVALUATION_METHODOLOGY.md`)

## 1. Dataset Separation & Anti-Leakage Protocol

| Subsystem | Split | Role | Size | Leakage Verification |
| --- | --- | --- | :---: | --- |
| **NLU** | `nlu_regression_v2.jsonl` | Regression | 50 | Inherited baseline + edge cases |
| **NLU** | `nlu_dataset_v2.jsonl` + `nlu_train_dev_v3.jsonl` | Train / 5-Fold CV Dev | 300 | Used for TF-IDF + SVM training, CV, calibration |
| **NLU** | `nlu_holdout_v2.jsonl` | Historical Blind Holdout | 100 | `0` exact / `0` near-dup (Jaccard $\ge 0.80$) vs Train+Dev |
| **NLU** | `nlu_final_holdout_v3.jsonl` | Extended Blind Holdout | 100 | `0` exact / `0` near-dup vs Train+Dev |
| **NLU** | `nlu_holdout_v4.jsonl` | **Untouched Final Holdout** | 66 | `0` exact / `0` near-dup vs all prior NLU sets |
| **RAG** | `rag_development_v2.jsonl` | Dev / Threshold Tuning | 50 (`42` sup, `8` unsup) | `valid=True` (`0` invalid headings) |
| **RAG** | `rag_holdout_v2.jsonl` | Historical Holdout | 100 (`90` sup, `10` unsup) | `valid=True` (`0` invalid headings) |
| **RAG** | `rag_holdout_v3_corrected.jsonl` | Audited Holdout v3 | 30 (`20` sup, `10` unsup) | `valid=True` (`0` invalid headings) |
| **RAG** | `rag_final_holdout_v1.jsonl` | **Untouched Final Holdout** | 100 (`70` sup, `30` unsup) | `valid=True` (`0` errors); `0` exact / `0` near-dup vs all prior RAG sets |

**Rule**: `nlu_holdout_v4.jsonl` and `rag_final_holdout_v1.jsonl` were evaluated **once** after all code, model weights, and Evidence Gate thresholds were frozen. Repeated workload runs (`10×10`) measure system latency and state invariants, never semantic accuracy.

## 2. Explicit Metric Definitions & Denominators

### NLU & Slot Extraction
- **Intent Accuracy**: $\frac{\text{correct intent predictions}}{N}$.
- **Macro-F1 (10-intent taxonomy)**: Arithmetic mean of per-class F1 across the 10 official NLU intents (`book_massage`, `modify_booking`, `cancel_booking`, `lookup_booking`, `search_shops`, `search_courses`, `search_slots`, `faq`, `greeting`, `unknown`). We also report `macro_f1_all_observed` when `evaluate_nlu.py` includes `check_eligibility`.
- **Full-Turn Slot Accuracy**: Fraction of turns where the predicted slot dict equals the gold slot dict exactly.
- **Entity Precision / Recall / F1**: Exact `(key, value)` pair matching over all extracted slots.
- **ECE (5-bin)** & **Multiclass Brier Score**: Computed on out-of-fold 5-fold Stratified CV predictions (`n=350`) using bins `[0, 0.35), [0.35, 0.50), [0.50, 0.70), [0.70, 0.85), [0.85, 1.01)`.

### RAG Retrieval & Evidence Gate
- **Recall@k ($k \in \{1, 3, 5\}$)**: Mean over supported queries ($N_{\text{sup}}$) of $\frac{|\text{top-}k\text{ headings} \cap \text{gold headings}|}{|\text{gold headings}|}$. *(Note: when $|\text{gold headings}| = 2$ for bilingual VI+EN pairs, retrieving 1 language yields $0.50$ Recall@5 even when Hit@5 $= 1.0$.)*
- **Hit@5**: Fraction of $N_{\text{sup}}$ where at least one gold heading appears in top-5.
- **MRR**: Mean reciprocal rank of the first gold heading in top-5 over $N_{\text{sup}}$.
- **Precision@5**: Mean over $N_{\text{sup}}$ of $\frac{\text{count of gold headings in top-5}}{\min(5, |\text{results}|)}$.
- **Supported Answer Coverage**: $\frac{\text{supported queries with } \ge 1 \text{ gold heading passing Evidence Gate}}{N_{\text{sup}}}$.
- **Unsupported-Question Abstention Rate**: $\frac{\text{unsupported queries returning } []}{N_{\text{unsup}}}$.
- **False Acceptance Rate (Unsupported FP Rate)**: $\frac{\text{unsupported queries returning } \ge 1 \text{ chunk}}{N_{\text{unsup}}} = 1 - \text{Abstention Rate}$.
- **Latency (P50 / P95)**: Retrieval + reranking wall-clock time per query (`KnowledgeService.query()`), reported separately from full chatbot turn processing (`ChatEndpoint.process_message()`).

## 3. Reproducibility Commands

```bash
# 1. Validate RAG annotations against exported pgvector chunks
venv/bin/python docs/experiments/phase3_validation/validate_rag_annotations.py \
  docs/experiments/expanded_evaluation/rag_development_v2.jsonl \
  docs/experiments/expanded_evaluation/rag_holdout_v2.jsonl \
  docs/experiments/phase3_validation/rag_holdout_v3_corrected.jsonl \
  docs/experiments/phase3_validation/rag_final_holdout_v1.jsonl

# 2. Run RAG Phase 3 evaluation (requires PostgreSQL + pgvector & offline HF cache)
PYTHONPATH=. HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 venv/bin/python docs/experiments/phase3_validation/run_rag_phase3_eval.py

# 3. Run NLU calibration comparison & frozen holdout_v4 evaluation
PYTHONPATH=. venv/bin/python docs/experiments/phase3_validation/nlu_calibration_and_schema.py
```
