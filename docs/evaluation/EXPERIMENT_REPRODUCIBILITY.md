# Experiment Reproducibility Guide (`docs/evaluation/EXPERIMENT_REPRODUCIBILITY.md`)

## 1. Environment & Versions

- **OS / Hardware**: macOS (Apple Silicon / Darwin), local Python 3.14 (`venv/bin/python`)
- **Key Python Packages**: `scikit-learn==1.9.0`, `scipy==1.18.0`, `numpy==2.5.1`, `sentence-transformers==5.6.1`, `joblib==1.5.3`
- **Services**: PostgreSQL + `pgvector` (`66` chunks in `knowledge_chunks`), Redis (`redis://127.0.0.1:6379/15`), `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1`, `CHATBOT_OPENAI_API_KEY` unset.

## 2. Exact Reproduction Commands

```bash
# 1. Validate RAG annotations against exported 66 pgvector chunks
venv/bin/python docs/experiments/phase3_validation/validate_rag_annotations.py \
  docs/experiments/expanded_evaluation/rag_development_v2.jsonl \
  docs/experiments/expanded_evaluation/rag_holdout_v2.jsonl \
  docs/experiments/phase3_validation/rag_holdout_v3_corrected.jsonl \
  docs/experiments/phase3_validation/rag_final_holdout_v1.jsonl

# 2. Run 4-way RAG evaluation (Dense-only, BM25-only, Hybrid, Frozen Integrated)
PYTHONPATH=. HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 venv/bin/python \
  docs/experiments/phase3_validation/run_rag_phase3_eval.py

# 3. Run NLU calibration (5-fold CV, random_state=42) + frozen holdout_v4 evaluation
PYTHONPATH=. venv/bin/python docs/experiments/phase3_validation/nlu_calibration_and_schema.py

# 4. Run full Flask backend tests
cd spa-booking-api && PYTHONPATH=..:. ../venv/bin/python -m pytest -q -p no:asyncio tests/

# 5. Run real Redis + Flask OTP integration test
cd spa-booking-api && TA12_REDIS_FLASK=1 TA12_REDIS_URL=redis://127.0.0.1:6379/15 \
  PYTHONPATH=..:. ../venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider \
  tests/test_chatbot_booking_contract.py -k real_redis_state_matches_flask

# 6. Run full FastAPI chatbot tests
PYTHONPATH=. venv/bin/python -m pytest -q chatbot/tests/

# 7. Run full Frontend Jest tests
cd spa-booking-frontend && npm test -- --watchAll=false
```
