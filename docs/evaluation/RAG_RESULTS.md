# RAG Experimental Results (`docs/evaluation/RAG_RESULTS.md`)

Evaluated via `docs/experiments/phase3_validation/run_rag_phase3_eval.py` against live PostgreSQL `pgvector` (`66` chunks, `all-MiniLM-L6-v2`, `CHATBOT_OPENAI_API_KEY` unset). Raw output: `docs/experiments/phase3_validation/rag_phase3_results.json`.

## 1. Baseline vs. Ablation vs. Frozen Integrated Comparison

### A. Untouched Final Holdout: `rag_final_holdout_v1.jsonl` ($N=100$: $70$ supported, $30$ unsupported)

| Configuration | Recall@1 | Recall@3 | Recall@5 | Hit@5 | MRR | Supported Coverage | Unsupported Abstention | False-Accept Rate | P50 / P95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **A. Dense-only (`all-MiniLM-L6-v2`)** | 26.4% | 43.6% | 45.7% | 88.6% (`62/70`) | 0.681 | 50.0% (`35/70`) | 90.0% (`27/30`) | 10.0% (`3/30`) | 12.01 / 30.22 |
| **B. BM25-only (Okapi BM25)** | 34.3% | 53.6% | **65.7%** | 95.7% (`67/70`) | 0.801 | **71.4%** (`50/70`) | 56.7% (`17/30`) | 43.3% (`13/30`) | 0.29 / 1.34 |
| **C. Hybrid (Dense + BM25, no rerank)** | **36.4%** | 51.4% | 55.0% | **97.1%** (`68/70`) | **0.836** | 68.6% (`48/70`) | 66.7% (`20/30`) | 33.3% (`10/30`) | 12.20 / 14.68 |
| **D. Frozen Integrated (Hybrid + Rerank + Gate)** | 35.0% | **55.0%** | 57.9% | **97.1%** (`68/70`) | 0.819 | 64.3% (`45/70`) | **83.3%** (`25/30`) | **16.7%** (`5/30`) | 26.92 / 61.00 |

*(Standalone latency shown for `A`, `C`, `D` from isolated run `task-1012`; `B` from `task-1150`. Under parallel CPU contention with pytest in `task-1150`, `D` P50/P95 measured 77.38/153.26 ms.)*

### B. Historical & Audited Holdouts (`rag_holdout_v2` & `rag_holdout_v3_corrected`)

| Dataset ($N_{\text{sup}}/N_{\text{unsup}}$) | Config | Recall@5 | Hit@5 | MRR | Supported Coverage | Unsupported Abstention | False-Accept Rate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `rag_holdout_v2` (`90/10`) | Dense-only | 60.6% | 64.4% | 0.459 | 46.7% (`42/90`) | 90.0% (`9/10`) | 10.0% (`1/10`) |
| `rag_holdout_v2` (`90/10`) | BM25-only | **90.6%** | **93.3%** | 0.687 | **67.8%** (`61/90`) | 50.0% (`5/10`) | 50.0% (`5/10`) |
| `rag_holdout_v2` (`90/10`) | Hybrid (no rerank) | 83.3% | 86.7% | 0.678 | **67.8%** (`61/90`) | **60.0%** (`6/10`) | **40.0%** (`4/10`) |
| `rag_holdout_v2` (`90/10`) | **Frozen Integrated** | 85.6% | 87.8% | **0.698** | **67.8%** (`61/90`) | 50.0% (`5/10`) | 50.0% (`5/10`) |
| `rag_holdout_v3_corrected` (`20/10`) | Dense-only | 40.0% | 80.0% | 0.568 | 55.0% (`11/20`) | **100.0%** (`10/10`) | **0.0%** (`0/10`) |
| `rag_holdout_v3_corrected` (`20/10`) | **Frozen Integrated** | 47.5% | **90.0%** | **0.750** | **70.0%** (`14/20`) | **90.0%** (`9/10`) | 10.0% (`1/10`) |

## 2. Key Scientific Takeaways & Limitations

1. **Why Hybrid + Evidence Gate is needed over BM25-only**: BM25-only achieves high lexical recall (`95.7%` Hit@5) but suffers a **43.3% false-accept rate** (`13/30` unsupported queries accepted) on `rag_final_holdout_v1`. Adding Dense + Reranking + Evidence Gate cuts false acceptance by **2.6×** (`43.3% -> 16.7%`, `83.3%` abstention) while keeping **`97.1%` Hit@5**.
2. **Dense-only English bias**: `all-MiniLM-L6-v2` (384-dim) misses Vietnamese paraphrases (`64.4%` Hit@5 on `rag_holdout_v2` vs `87.8%` Hybrid).
3. **Non-LLM Fallback Scope**: Coverage (`64.3%` on `rag_final_holdout_v1`) reflects deterministic Evidence Gate filtering without an LLM verifier/generator.
4. **Hit@5 vs. Recall@5 on Bilingual Gold Sets**: On `rag_final_holdout_v1` and `v3_corrected`, each supported query lists both `vi` and `en` gold headings (`|gold|=2`), so single-language top-5 retrieval caps `Recall@5` near `50%–58%` even at `97.1%` Hit@5.
