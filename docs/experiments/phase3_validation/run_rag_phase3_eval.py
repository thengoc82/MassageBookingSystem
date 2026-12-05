"""Reproducible Phase 3 RAG Evaluation Script.

Evaluates the frozen RAG architectures on:
  - rag_holdout_v2.jsonl (n=100)
  - rag_holdout_v3_corrected.jsonl (n=30)
  - rag_final_holdout_v1.jsonl (n=100, untouched final holdout)
"""

from __future__ import annotations

import json
import math
import time
from collections import Counter
from pathlib import Path

from chatbot.app.config import Settings
from chatbot.knowledge.answering import answerable_items
from chatbot.knowledge.embedding_service import SentenceTransformerEmbeddingService
from chatbot.knowledge.knowledge_service import KnowledgeService, _meaningful_terms
from chatbot.knowledge.pgvector_store import PgVectorStore
from chatbot.models import FAQCitation, FAQItem

WORKSPACE = Path(__file__).resolve().parents[3]
OLD_EVAL = WORKSPACE / "docs/experiments/expanded_evaluation"
P3_DIR = WORKSPACE / "docs/experiments/phase3_validation"


def score_dataset(rows: list[dict], retrieve_fn) -> dict:
    sup = unsup = sup_ans = unsup_abs = unsup_fp = sup_wrong = fn = 0
    r1_sum = r3_sum = r5_sum = h5_sum = mrr_sum = p5_sum = 0.0
    lats = []

    for r in rows:
        t0 = time.perf_counter()
        res = retrieve_fn(r["query"])
        lats.append((time.perf_counter() - t0) * 1000.0)
        heads = [x.heading for x in res]
        faq_items = [
            FAQItem(
                content=x.content,
                score=x.score,
                citation=FAQCitation(source_file=x.source_file, document_title=x.title, heading=x.heading),
            )
            for x in res
        ]
        sel = answerable_items(r["query"], faq_items, expand=True)
        gold = set(r["relevant_headings"])

        if r["supported_answer"]:
            sup += 1
            r1_sum += len(set(heads[:1]) & gold) / len(gold)
            r3_sum += len(set(heads[:3]) & gold) / len(gold)
            r5_sum += len(set(heads[:5]) & gold) / len(gold)
            matched = [h for h in heads[:5] if h in gold]
            p5_sum += len(matched) / max(1, len(heads[:5]))
            hit5 = bool(set(heads[:5]) & gold)
            h5_sum += int(hit5)
            mrr_sum += next((1.0 / i for i, h in enumerate(heads[:5], 1) if h in gold), 0.0)

            sel_h = {a.citation.heading for a in sel}
            if sel and (sel_h & gold):
                sup_ans += 1
            elif hit5 and not sel:
                fn += 1
            if sel and not (sel_h & gold):
                sup_wrong += 1
        else:
            unsup += 1
            if not sel:
                unsup_abs += 1
            else:
                unsup_fp += 1

    lats.sort()
    return {
        "total": len(rows),
        "supported_total": sup,
        "unsupported_total": unsup,
        "recall_at_1": round(r1_sum / max(1, sup), 4),
        "recall_at_3": round(r3_sum / max(1, sup), 4),
        "recall_at_5": round(r5_sum / max(1, sup), 4),
        "hit_at_5": round(h5_sum / max(1, sup), 4),
        "mrr": round(mrr_sum / max(1, sup), 4),
        "precision_at_5": round(p5_sum / max(1, sup), 4),
        "supported_coverage": round(sup_ans / max(1, sup), 4),
        "supported_answered": f"{sup_ans}/{sup}",
        "unsupported_abstention": round(unsup_abs / max(1, unsup), 4),
        "unsupported_abstained": f"{unsup_abs}/{unsup}",
        "unsupported_false_accept": f"{unsup_fp}/{unsup}",
        "unsupported_false_accept_rate": round(unsup_fp / max(1, unsup), 4),
        "supported_wrong_chunk_count": sup_wrong,
        "gate_fn_count": fn,
        "p50_ms": round(lats[len(lats) // 2], 2),
        "p95_ms": round(lats[int(0.95 * len(lats))], 2),
    }


def main():
    settings = Settings()
    emb = SentenceTransformerEmbeddingService(settings.embedding_model, settings.embedding_dim)
    store = PgVectorStore(settings.pg_dsn, settings.embedding_dim, emb, ensure_schema=False)
    chunks = store.fetch_active_chunks()
    chunk_by_id = {c.chunk_id: c for c in chunks}
    ks_frozen = KnowledgeService(store, emb, min_score=0.35)

    docs = {c.chunk_id: Counter(list(_meaningful_terms(c.heading or "")) * 2 + list(_meaningful_terms(c.content or ""))) for c in chunks}
    df = Counter()
    for cnt in docs.values():
        for t in cnt:
            df[t] += 1
    avgdl = sum(sum(d.values()) for d in docs.values()) / max(1, len(docs))

    class R:
        def __init__(self, ch, sc):
            self.heading = ch.heading
            self.content = ch.content
            self.score = float(sc)
            self.source_file = ch.source_file
            self.title = ch.title

    def retrieve_dense_only(q: str):
        q_vec = emb.embed_texts([q])[0].tolist()
        hits = store.search(q_vec, 15)
        seen, out = set(), []
        for ch, sc in hits:
            sec = (ch.document_id or ch.source_file, ch.heading)
            if sec in seen:
                continue
            seen.add(sec)
            out.append(R(ch, sc))
            if len(out) == 5:
                break
        return out

    def retrieve_hybrid_no_rerank(q: str):
        q_vec = emb.embed_texts([q])[0].tolist()
        vec_hits = {ch.chunk_id: float(sc) for ch, sc in store.search(q_vec, 25)}
        q_terms = _meaningful_terms(q)
        bm25_raw = {}
        max_b = 0.0
        for cid, cnt in docs.items():
            dl = sum(cnt.values())
            s = 0.0
            for t in q_terms:
                tf = cnt.get(t, 0)
                if tf:
                    idf = math.log(1.0 + (len(docs) - df[t] + 0.5) / (df[t] + 0.5))
                    s += idf * (tf * 2.5) / (tf + 1.5 * (0.25 + 0.75 * dl / avgdl))
            bm25_raw[cid] = s
            if s > max_b:
                max_b = s
        scored = []
        for cid, ch in chunk_by_id.items():
            v = vec_hits.get(cid, 0.0)
            b = (bm25_raw[cid] / max_b) if max_b > 0 else 0.0
            if v == 0.0 and b == 0.0:
                continue
            scored.append((ch, 0.55 * v + 0.45 * b))
        scored.sort(key=lambda x: x[1], reverse=True)
        seen, out = set(), []
        for ch, sc in scored:
            sec = (ch.document_id or ch.source_file, ch.heading)
            if sec in seen:
                continue
            seen.add(sec)
            out.append(R(ch, sc))
            if len(out) == 5:
                break
        return out

    def retrieve_bm25_only(q: str):
        q_terms = _meaningful_terms(q)
        bm25_raw = {}
        max_b = 0.0
        for cid, cnt in docs.items():
            dl = sum(cnt.values())
            s = 0.0
            for t in q_terms:
                tf = cnt.get(t, 0)
                if tf:
                    idf = math.log(1.0 + (len(docs) - df[t] + 0.5) / (df[t] + 0.5))
                    s += idf * (tf * 2.5) / (tf + 1.5 * (0.25 + 0.75 * dl / avgdl))
            bm25_raw[cid] = s
            if s > max_b:
                max_b = s
        scored = []
        for cid, ch in chunk_by_id.items():
            b = (bm25_raw[cid] / max_b) if max_b > 0 else 0.0
            if b > 0.0:
                scored.append((ch, b))
        scored.sort(key=lambda x: x[1], reverse=True)
        seen, out = set(), []
        for ch, sc in scored:
            sec = (ch.document_id or ch.source_file, ch.heading)
            if sec in seen:
                continue
            seen.add(sec)
            out.append(R(ch, sc))
            if len(out) == 5:
                break
        return out

    datasets = {
        "rag_holdout_v2": [json.loads(l) for l in (OLD_EVAL / "rag_holdout_v2.jsonl").read_text().splitlines() if l.strip()],
        "rag_holdout_v3_corrected": [json.loads(l) for l in (P3_DIR / "rag_holdout_v3_corrected.jsonl").read_text().splitlines() if l.strip()],
        "rag_final_holdout_v1": [json.loads(l) for l in (P3_DIR / "rag_final_holdout_v1.jsonl").read_text().splitlines() if l.strip()],
    }

    configs = {
        "A_dense_only": retrieve_dense_only,
        "B_bm25_only": retrieve_bm25_only,
        "C_hybrid_bm25": retrieve_hybrid_no_rerank,
        "D_frozen_integrated": lambda q: ks_frozen.query(q, top_k=5, normalize_query=True),
    }

    out = {"embedding_model": settings.embedding_model, "embedding_dim": settings.embedding_dim, "chunks": len(chunks), "results": {}}
    for ds_name, rows in datasets.items():
        out["results"][ds_name] = {}
        print(f"\n=== {ds_name} (n={len(rows)}) ===")
        for cfg_name, fn in configs.items():
            m = score_dataset(rows, fn)
            out["results"][ds_name][cfg_name] = m
            print(
                f"  {cfg_name:22s}: R@1={m['recall_at_1']:.3f} R@3={m['recall_at_3']:.3f} R@5={m['recall_at_5']:.3f} "
                f"Hit@5={m['hit_at_5']:.3f} MRR={m['mrr']:.3f} Cov={m['supported_answered']} ({m['supported_coverage']:.3f}) "
                f"Abs={m['unsupported_abstained']} ({m['unsupported_abstention']:.3f}) p50={m['p50_ms']}ms p95={m['p95_ms']}ms"
            )

    (P3_DIR / "rag_phase3_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
