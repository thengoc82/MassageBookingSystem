# Thesis Metrics Summary (`THESIS_METRICS_SUMMARY.md`)

Presentation-ready summary of verified Phase 3 metrics with explicit denominators and limitations.

## 1. NLU & Slot Extraction (Integrated `ChatEndpoint` + `extract_booking_details`)

| Benchmark | Sample Size ($N$) | Baseline Intent Acc | Final Intent Acc | Final Macro-F1 (10-intent) | Baseline Slot Acc | Final Slot Acc | Final Entity F1 |
| --- | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`nlu_holdout_v2.jsonl`** | 100 | 29.00% (`29/100`) | **87.00%** (`87/100`) | 71.73% *(all observed)* | 82.00% (`82/100`) | **86.00%** (`86/100`) | 90.83% |
| **`nlu_final_holdout_v3.jsonl`** | 100 | 31.00% (`31/100`) | **94.00%** (`94/100`) | 79.11% *(all observed)* | 60.00% (`60/100`) | **86.00%** (`86/100`) | 86.96% |
| **`nlu_holdout_v4.jsonl`** *(untouched)* | 66 | — | **89.39%** (`59/66`) | **89.26%** | — | **92.42%** (`61/66`) | **96.55%** (`70/75` P, `70/70` R) |

- **Confidence Calibration (5-fold CV, `n=350`)**: Platt Sigmoid `ECE=0.1942, Brier=0.2801` $\rightarrow$ Isotonic `ECE=0.0674, Brier=0.2634` $\rightarrow$ Temperature-Scaled Sigmoid `ECE=0.0282, Brier=0.2301`.

## 2. RAG Retrieval & Evidence Gate (`all-MiniLM-L6-v2`, `66` `pgvector` chunks)

| Dataset | Config | $N_{\text{sup}}$ / $N_{\text{unsup}}$ | Recall@1 | Recall@3 | Recall@5 | Hit@5 | MRR | Supported Coverage | Unsupported Abstention | False Accept Rate | P50 / P95 (ms) |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **`rag_holdout_v2`** | Dense-only | 90 / 10 | 31.7% | 52.2% | 60.6% | 64.4% | 0.459 | 46.7% (`42/90`) | 90.0% (`9/10`) | 10.0% (`1/10`) | 17.01 / 36.53 |
| **`rag_holdout_v2`** | Hybrid BM25 | 90 / 10 | 48.9% | 77.8% | 83.3% | 86.7% | 0.678 | 67.8% (`61/90`) | 60.0% (`6/10`) | 40.0% (`4/10`) | 12.42 / 22.30 |
| **`rag_holdout_v2`** | **Frozen Integrated** | 90 / 10 | **50.0%** | **81.7%** | **85.6%** | **87.8%** | **0.698** | **67.8%** (`61/90`) | 50.0% (`5/10`) | 50.0% (`5/10`) | 22.85 / 37.19 |
| **`rag_holdout_v3_corrected`** | **Frozen Integrated** | 20 / 10 | 30.0% | 47.5% | 47.5% | **90.0%** | **0.750** | **70.0%** (`14/20`) | **90.0%** (`9/10`) | 10.0% (`1/10`) | 21.74 / 25.42 |
| **`rag_final_holdout_v1`** *(untouched)* | Dense-only | 70 / 30 | 26.4% | 43.6% | 45.7% | 88.6% | 0.681 | 50.0% (`35/70`) | **90.0%** (`27/30`) | 10.0% (`3/30`) | 12.01 / 30.22 |
| **`rag_final_holdout_v1`** *(untouched)* | Hybrid BM25 | 70 / 30 | 36.4% | 51.4% | 55.0% | **97.1%** | **0.836** | **68.6%** (`48/70`) | 66.7% (`20/30`) | 33.3% (`10/30`) | 12.20 / 14.68 |
| **`rag_final_holdout_v1`** *(untouched)* | **Frozen Integrated** | 70 / 30 | 35.0% | 55.0% | **57.9%** | **97.1%** | 0.819 | 64.3% (`45/70`) | **83.3%** (`25/30`) | 16.7% (`5/30`) | 26.92 / 61.00 |

## 3. System Validation, Concurrency & Safety

| Verification Suite | Scope / Type | Result | Explicit Limitation |
| --- | --- | --- | --- |
| **Flask Backend (`tests/`)** | Unit + SQLite Integration | **257 passed, 5 failed, 22 skipped** | 3 new SePay edge-case failures + 2 pre-existing `test_observability.py` failures. |
| **Chatbot (`chatbot/tests/`)** | Unit + Mocked Integration | **621 passed, 47 failed** | 47 failures are pre-existing async/OTP state tests + short branch-name fallbacks in `self_service`. |
| **Frontend (Jest)** | Unit + Component | **146/150 passed** (`37/39` suites) | Missing `useRouter` mock (`2`) + i18n dictionary drift (`2`). |
| **Real Redis + Flask (`TA12_REDIS_FLASK=1`)** | Real Service Integration | **0/1 passed** (`503 VERIFICATION_UNAVAILABLE`) | Phone OTP secret/provider unconfigured in `TestingConfig`. |
| **E2E & Workload (`10×10`)** | Mocked Chatbot E2E | **40/40 E2E**, **100/100 Workload** (`p50=23.39 ms`, `36.87/s`) | Uses mocked Flask tools; `0` unconfirmed writes. |
| **Concurrency (`4×100` threads)** | File-backed SQLite Race | **400/400 requests, 4/4 invariants passed** | SQLite only; does not prove PostgreSQL `SELECT ... FOR UPDATE` under load. |
