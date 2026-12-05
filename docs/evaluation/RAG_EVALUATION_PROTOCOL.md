# RAG Evaluation Protocol (`docs/evaluation/RAG_EVALUATION_PROTOCOL.md`)

## 1. Pipeline & Index Verification

- **Embedding Model (Index & Query)**: `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions), matching `Settings.embedding_model` and `PgVectorStore` (`knowledge_chunks`).
- **Indexed Corpus**: `66` active chunks (`34` EN, `32` VI) from `docs/knowledge/*.md` (`66` unique `chunk_id`s, `66` unique contents, `0` empty headings/contents, exported in `docs/experiments/phase3_validation/indexed_chunks_export.json`, SHA-256 `628602d662f1684a07b3ddc044898ebc08e7477a61a5e6360f3f569b920a07b2`).
- **Deterministic Re-indexing**: `chatbot/knowledge/ingestion.py` computes a SHA-256 fingerprint over `(title, normalized_content, category, shop_id, language, source, active, chunk_size=500, chunk_overlap=50, embedding_model)`. Unchanged documents are skipped (`store.document_hash == fingerprint`); changed documents atomically replace prior chunks (`store.replace_document`).

## 2. Datasets, Versions & SHA-256 Hashes

| Dataset | Role | Queries ($N$) | Supported / Unsupported | SHA-256 |
| --- | --- | :---: | :---: | --- |
| `docs/experiments/expanded_evaluation/rag_development_v2.jsonl` | Dev / Gate Tuning | 50 | 42 / 8 | `bc68c8ff1fc58f9300fc6b427efa5f4f97fc0459e804e104f7629a0c4e94a013` |
| `docs/experiments/expanded_evaluation/rag_holdout_v2.jsonl` | Historical Holdout | 100 | 90 / 10 | `d44037c1fd3d77fa6a77a26f5c6e23ef780338242da5872b2e0a35c3768e6100` |
| `docs/experiments/phase3_validation/rag_holdout_v3_corrected.jsonl` | Audited Holdout v3 | 30 | 20 / 10 | `59f29d6a5223cb95d4726d5403f8d9d0372352bc229e9b7ea99e23f4e974b443` |
| `docs/experiments/phase3_validation/rag_final_holdout_v1.jsonl` | **Untouched Final Holdout** | 100 | 70 / 30 | `d7a825253dc1b0c3ffefef3bf4395e3c6771b40785732cfe03a97dcfe2ee84c` |

## 3. Gold Annotation Rules & Validation Procedure

- Every supported query must list $\ge 1$ exact `heading` verbatim from `indexed_chunks_export.json`; every unsupported query must have `relevant_headings = []`.
- Validation script: `docs/experiments/phase3_validation/validate_rag_annotations.py` (enforces `0` duplicate IDs, `0` duplicate queries, `0` invalid headings, `0` missing gold headings).
- All holdouts are verified for `0` exact overlaps and `0` token-Jaccard $\ge 0.80$ near-duplicates against `rag_development_v2.jsonl`.

## 4. Metric Definitions & Denominators

- **Query-level Hit@5**: $\frac{\#\{\text{supported queries with } \ge 1 \text{ gold heading in top-5}\}}{N_{\text{sup}}}$.
- **Gold-chunk Recall@k ($k \in \{1, 3, 5\}$)**: Mean over $N_{\text{sup}}$ of $\frac{|\text{top-}k\text{ headings} \cap \text{gold headings}|}{|\text{gold headings}|}$.
  - *Important*: When a bilingual query annotates **both** Vietnamese and English headings ($|\text{gold}| = 2$) while retrieval prioritizes the query's own language, retrieving the single matching-language gold chunk yields `Hit@5 = 1.0` and `Recall@5 = 0.50`. Therefore Hit@5 and Recall@5 must be reported together.
- **MRR**: Mean over $N_{\text{sup}}$ of $\frac{1}{\text{rank of first gold heading in top-5}}$ (`0` if absent).
- **Supported-Query Coverage**: $\frac{\#\{\text{supported queries with } \ge 1 \text{ gold heading passing Evidence Gate}\}}{N_{\text{sup}}}$.
- **Unsupported-Query Abstention Rate**: $\frac{\#\{\text{unsupported queries returning } []\}}{N_{\text{unsup}}}$.
- **False-Accept Rate**: $\frac{\#\{\text{unsupported queries returning } \ge 1 \text{ chunk}\}}{N_{\text{unsup}}} = 1 - \text{Abstention Rate}$.
- **False-Reject Rate (Gate FN Rate)**: $\frac{\#\{\text{supported queries with Hit@5}=1 \text{ but Evidence Gate returns } []\}}{N_{\text{sup}}}$.
- **Retrieval Latency (P50 / P95)**: Wall-clock milliseconds for `KnowledgeService.query(top_k=5)` (separate from full chatbot turn latency).
