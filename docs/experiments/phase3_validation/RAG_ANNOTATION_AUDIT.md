# RAG Annotation Audit (`RAG_ANNOTATION_AUDIT.md`)

## 1. Purpose & Scope

In Phase 2, `docs/experiments/accuracy_optimization_v2/rag_holdout_v3.jsonl` (`n=30`: `20` supported, `10` unsupported) yielded an anomalously low `Recall@5 = 25.0%` despite `Hit@5 = 50.0%`. This audit exported all `66` active chunks directly from PostgreSQL (`knowledge_chunks` via `PgVectorStore.fetch_active_chunks()`, saved to `indexed_chunks_export.json`) and validated every ground-truth annotation independently using `validate_rag_annotations.py`.

## 2. Root Cause of Annotation Errors

The original `rag_holdout_v3.jsonl` contained **21 invalid heading references** across **13 of 20 supported queries** (`valid=False`), caused by authoring expected `relevant_headings` from paraphrased memory instead of exact Markdown headings indexed in `knowledge_chunks`:
- `rag_development_v2.jsonl` (`n=50`): `valid=True`, `0` errors.
- `rag_holdout_v2.jsonl` (`n=100`): `valid=True`, `0` errors.
- `rag_holdout_v3.jsonl` (`n=30`): `valid=False`, **`21` invalid headings** (e.g., `"Đặt nhóm / Nhiều khách"` instead of `"Tôi có thể đặt lịch cho nhóm hoặc cặp đôi không?"`; `"Thanh toán giữ chỗ hoạt động như thế nào?"` instead of `"Chính sách thanh toán và hoàn tiền như thế nào?"`; `"Can I pause or transfer a package?"` instead of `"Can I pause (hold) or transfer my package?"`).

## 3. Corrected Dataset & Validation

- Original `docs/experiments/accuracy_optimization_v2/rag_holdout_v3.jsonl` and its Phase 2 results were **preserved untouched**.
- Corrected annotations were written to `docs/experiments/phase3_validation/rag_holdout_v3_corrected.jsonl`, mapping each of the 20 supported queries to its exact indexed Vietnamese and English headings, and leaving all 10 unsupported queries with `relevant_headings = []`.
- Independent verification via `validate_rag_annotations.py` confirmed:
  `rag_holdout_v3_corrected.jsonl: total=30 sup=20 unsup=10 valid=True errors=0`.

## 4. Reproducibility

```bash
venv/bin/python docs/experiments/phase3_validation/validate_rag_annotations.py \
  docs/experiments/expanded_evaluation/rag_development_v2.jsonl \
  docs/experiments/expanded_evaluation/rag_holdout_v2.jsonl \
  docs/experiments/phase3_validation/rag_holdout_v3_corrected.jsonl
```
