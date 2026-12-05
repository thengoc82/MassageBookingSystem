# Reproducibility Guide — NLU & RAG Improvement Experiments

## 1. Deliverables Index (`docs/experiments/nlu_rag_improvement/`)

- `nlu_train_dev_v3.jsonl`: 200 diverse bilingual training/dev examples (leakage-checked: 0 overlaps with holdouts).
- `nlu_final_holdout_v3.jsonl`: 100 fresh blind holdout examples across 10 intents and 4 language variants.
- `nlu_benchmark.py`: 5-fold Stratified CV hyperparameter tuning + evaluation of Baseline, TF-IDF + LogisticRegression, and TF-IDF + Calibrated LinearSVM.
- `nlu_benchmark_results.json`: Full raw metrics, per-intent P/R/F1, confusion matrices, per-language scores, and error lists.
- `nlu_model_config.json`: Winning model selection and CV hyperparameters (`C=8.0`, `threshold=0.26` in CV, `0.35` runtime safety floor).
- `rag_benchmark.py`: Evaluates Baseline, Pure Dense (`all-MiniLM-L6-v2`), Hybrid (Dense + Okapi BM25), and Hybrid + Reranker + Dev-Tuned Evidence Gate.
- `rag_benchmark_results.json`: Full dev tuning and blind holdout (`n=100`) metrics.
- `comparison_report.md`: Side-by-side experimental comparison, error analysis, and limitations.

## 2. Commands

```bash
# 1. Run NLU Benchmark & train/save chatbot/conversation/nlu_intent_model.joblib
PYTHONPATH=. venv/bin/python docs/experiments/nlu_rag_improvement/nlu_benchmark.py

# 2. Run RAG Benchmark (requires local PostgreSQL + pgvector & offline HF cache)
PYTHONPATH=. HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 venv/bin/python docs/experiments/nlu_rag_improvement/rag_benchmark.py

# 3. Verify core unit tests (NLU, RAG, Language)
PYTHONPATH=. venv/bin/python -m pytest -q chatbot/tests/test_chat_endpoint.py chatbot/tests/test_rag_answers.py
```
