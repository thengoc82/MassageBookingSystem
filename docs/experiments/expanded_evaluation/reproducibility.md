# Reproducibility Guide — Expanded Experimental Evaluation

This document specifies the exact environment, seeds, datasets, and commands to reproduce every result in `docs/experiments/expanded_evaluation/`.

## 1. Environment & Prerequisites

- **Python**: `venv/bin/python` (Python 3.14)
- **PostgreSQL + pgvector**: Running locally with `66` embedded chunks from `docs/knowledge/*.md` (`knowledge_chunks` table).
- **Embedding model**: `BAAI/bge-m3` (offline cache: `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1`).
- **Redis**: Running locally at `redis://127.0.0.1:6379/15` for real Redis + Flask integration checks.
- **LLM API key**: Unset (`CHATBOT_OPENAI_API_KEY` not set); all NLU/RAG/E2E runs test deterministic + `pgvector` + Evidence Gate paths with zero paid API calls.

## 2. Reproducing Each Benchmark

### 2.1 NLU Evaluation (250 examples across 3 splits)

```bash
PYTHONPATH=. venv/bin/python - <<'PY'
import json
from pathlib import Path
from chatbot.scripts.evaluate_nlu import evaluate

out = {
    "regression_v2": evaluate(Path("docs/experiments/expanded_evaluation/nlu_regression_v2.jsonl"), split="regression"),
    "dev_v2": evaluate(Path("docs/experiments/expanded_evaluation/nlu_dataset_v2.jsonl"), split="dev"),
    "holdout_v2_first_pass": evaluate(Path("docs/experiments/expanded_evaluation/nlu_holdout_v2.jsonl"), split="holdout"),
}
Path("docs/experiments/expanded_evaluation/nlu_results.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
PY
```

### 2.2 RAG Evaluation (50 dev + 100 blind holdout)

Evaluates `KnowledgeService.query(..., top_k=5)` and `answerable_items` Evidence Gate across `min_score` thresholds `[0.20, 0.25, 0.30, 0.35, 0.40, 0.45]` on `rag_development_v2.jsonl`, then runs baseline and query-normalized evaluation at `min_score=0.35` on `rag_holdout_v2.jsonl`. Output: `docs/experiments/expanded_evaluation/rag_results.json`.

### 2.3 E2E Dialogue (40 scenarios) & 100-Run Workload

Runs all 40 scenarios in `e2e_scenarios_v2.jsonl` across 8 groups and 10 scenarios × 10 repeats = 100 workload runs against `ChatEndpoint`, measuring P50/P95 latency, throughput, state consistency, and unconfirmed write count. Output: `docs/experiments/expanded_evaluation/e2e_and_workload_results.json`.

Real Redis + Flask integration check:

```bash
cd spa-booking-api && TA12_REDIS_FLASK=1 TA12_REDIS_URL=redis://127.0.0.1:6379/15 PYTHONPATH=.. ../venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider tests/test_chatbot_booking_contract.py -k real_redis_state_matches_flask_after_confirmed_create
```

### 2.4 Concurrency Benchmark (400 requests on file-backed SQLite)

Runs 4 × 100 concurrent barrier-synchronized requests (`ThreadPoolExecutor(max_workers=100)`) against isolated file-backed SQLite databases (`same_idempotency_key`, `final_qualified_therapist`, `final_available_bed`, `create_vs_modify_race`). Output: `docs/experiments/expanded_evaluation/concurrency_results.json`.

> [!NOTE]
> Concurrency results verify SQLite transaction/row behavior only and do not substitute for PostgreSQL `SELECT ... FOR UPDATE` load testing under production traffic.

### 2.5 Payment & SePay HMAC Test Suite (81 tests)

```bash
cd spa-booking-api && PYTHONPATH=. ../venv/bin/python -m pytest -q -p no:asyncio tests/test_sepay_hmac.py tests/test_payments_and_loyalty.py tests/test_payment_and_holds.py tests/test_packages.py
```

Output summary: `docs/experiments/expanded_evaluation/payment_results.json`.
