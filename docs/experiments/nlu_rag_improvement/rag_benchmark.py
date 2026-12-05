"""RAG Retrieval & Evidence Gate Benchmark.

Compares:
  A. Baseline: Existing KnowledgeService (vector + _lexical_score) + existing answerable_items
  B. Pure Dense: all-MiniLM-L6-v2 pgvector cosine similarity only
  C. Hybrid (Dense + Okapi BM25 fusion with expanded bilingual normalization)
  D. Hybrid + Multi-Signal Reranker + Improved Evidence Gate (tuned strictly on Dev n=50)

Evaluates on:
  - rag_development_v2.jsonl (n=50, used for tuning)
  - rag_holdout_v2.jsonl (n=100, untouched blind holdout)
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from pathlib import Path

from chatbot.app.config import Settings
from chatbot.knowledge.answering import answerable_items as baseline_answerable_items
from chatbot.knowledge.embedding_service import SentenceTransformerEmbeddingService
from chatbot.knowledge.knowledge_service import KnowledgeService
from chatbot.knowledge.pgvector_store import PgVectorStore
from chatbot.knowledge.query_normalization import fold_accents, normalized_terms
from chatbot.models import FAQCitation, FAQItem

WORKSPACE = Path(__file__).resolve().parents[3]
OLD_EVAL = WORKSPACE / "docs/experiments/expanded_evaluation"
OUT_DIR = WORKSPACE / "docs/experiments/nlu_rag_improvement"

# Expanded bilingual synonyms & domain stopwords (derived from Dev n=50 failures only)
EXTRA_STOPWORDS = {
    "a", "about", "an", "and", "are", "at", "be", "by", "can", "could", "do", "does",
    "for", "from", "have", "how", "i", "if", "in", "is", "it", "may", "me", "my",
    "of", "on", "or", "our", "please", "that", "the", "their", "there", "these", "this",
    "to", "us", "we", "what", "when", "where", "which", "who", "why", "will", "with",
    "would", "you", "your", "spa", "massage", "service", "services", "offer", "need",
    "tell", "come", "go", "get", "make", "take", "use", "using",
    # Vietnamese stopwords
    "toi", "minh", "ban", "ben", "co", "the", "khong", "duoc", "cho", "ve", "la",
    "mot", "nhung", "nao", "sao", "thi", "lam", "nhu", "vay", "va", "cua", "o", "tai",
    "trong", "neu", "khi", "ma", "hay", "hoac", "gi", "voi", "qua", "ho", "tro",
    "cau", "yeu", "vao", "ra", "len", "xuong", "truoc", "sau", "day", "nay",
    "kia", "anh", "chi", "em", "shop", "nha", "nhe", "cac", "nhieu",
    "so", "trang", "thai", "bi", "mat", "con", "het", "tu", "den", "bao",
}

EXTRA_SYNONYMS = {
    "tre": "late", "muon": "late", "delay": "late", "delayed": "late",
    "advance": "walkin", "without": "walkin", "walk-in": "walkin", "walkin": "walkin",
    "vang": "noshow", "noshow": "noshow", "no-show": "noshow", "miss": "noshow", "missed": "noshow",
    "chuyen": "therapist", "nhan": "therapist", "ktv": "therapist", "therapists": "therapist",
    "giuong": "bed", "beds": "bed", "phong": "room", "rooms": "room",
    "huy": "cancel", "cancel": "cancel", "cancelled": "cancel", "cancelling": "cancel", "cancellation": "cancel",
    "doi": "modify", "reschedule": "modify", "change": "modify",
    "hoan": "refund", "refund": "refund", "refunds": "refund",
    "tien": "payment", "thanh": "payment", "toan": "payment", "pay": "payment", "payment": "payment",
    "the": "card", "tin": "card", "dung": "card", "card": "card", "cards": "card",
    "vietqr": "qr", "qr": "qr", "chuyenkhoan": "transfer",
    "goi": "package", "packages": "package", "thanhvien": "membership", "membership": "membership",
    "diem": "point", "points": "point", "thuong": "reward", "loyalty": "reward",
    "cap": "couple", "couple": "couple", "couples": "couple",
    "bau": "pregnant", "thai": "pregnant", "pregnant": "pregnant", "pregnancy": "pregnant",
    "xe": "parking", "dau": "parking", "parking": "parking", "car": "parking",
    "gia": "price", "prices": "price", "pricing": "price", "cost": "price", "phi": "fee",
    "chi": "branch", "nhanh": "branch", "branch": "branch", "branches": "branch", "shop": "branch",
    "dat": "book", "lich": "book", "book": "book", "booking": "book", "reservation": "book",
    "release": "cancel", "released": "cancel", "free": "available",
}


def rich_tokens(text: str) -> list[str]:
    folded = fold_accents(text)
    raw_words = re.findall(r"[a-z0-9]+", folded)
    norm_words = normalized_terms(text)
    out = []
    for w in raw_words + list(norm_words):
        if len(w) < 2 or w in EXTRA_STOPWORDS:
            continue
        mapped = EXTRA_SYNONYMS.get(w, w)
        if mapped not in EXTRA_STOPWORDS:
            out.append(mapped)
    return out


class BM25Index:
    def __init__(self, chunks, k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self.docs = []
        df = Counter()
        for ch in chunks:
            toks = rich_tokens(ch.heading or "") * 2 + rich_tokens(ch.content or "")
            self.docs.append(Counter(toks))
            for t in set(toks):
                df[t] += 1
        self.N = len(chunks)
        self.avgdl = sum(sum(d.values()) for d in self.docs) / max(1, self.N)
        self.idf = {t: math.log(1 + (self.N - n + 0.5) / (n + 0.5)) for t, n in df.items()}

    def score_all(self, query: str) -> dict[str, float]:
        q_toks = rich_tokens(query)
        scores = {}
        max_s = 0.0
        for ch, doc in zip(self.chunks, self.docs):
            dl = sum(doc.values())
            s = 0.0
            for t in q_toks:
                if t not in doc:
                    continue
                tf = doc[t]
                idf = self.idf.get(t, 0.0)
                s += idf * (tf * (self.k1 + 1)) / (tf + self.k1 * (1 - self.b + self.b * dl / max(1.0, self.avgdl)))
            scores[ch.chunk_id] = s
            if s > max_s:
                max_s = s
        if max_s > 0:
            for k in scores:
                scores[k] /= max_s
        return scores


def improved_answerable_items(
    question: str,
    items: list[FAQItem],
    limit: int = 2,
    min_score: float = 0.35,
    strong_score: float = 0.52,
    min_ratio: float = 0.34,
) -> list[FAQItem]:
    q_terms = set(rich_tokens(question))
    if not q_terms:
        return []
    selected: list[FAQItem] = []
    for item in items:
        if item.score < min_score:
            continue
        ev_terms = set(rich_tokens(f"{item.citation.heading or ''} {item.content}"))
        matches = len(q_terms & ev_terms)
        if matches == 0:
            continue
        ratio = matches / len(q_terms)
        if (matches >= min(2, len(q_terms)) and ratio >= min_ratio) or (
            item.score >= strong_score and matches >= 1 and ratio >= 0.20
        ):
            selected.append(item)
        if len(selected) == limit:
            break
    return selected


def evaluate_config(rows: list[dict], retrieve_fn, evidence_gate) -> dict:
    recall_sum = prec_sum = hit_sum = mrr_sum = 0.0
    sup_cnt = unsup_cnt = sup_ans = unsup_abs = gate_fp = gate_fn = 0
    latencies = []

    for r in rows:
        t0 = time.perf_counter()
        results = retrieve_fn(r["query"])
        lat_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(lat_ms)

        retrieved_headings = [hit.heading for hit in results]
        faq_items = [
            FAQItem(
                content=hit.content,
                score=hit.score,
                citation=FAQCitation(source_file=hit.source_file, document_title=hit.title, heading=hit.heading),
            )
            for hit in results
        ]
        selected = evidence_gate(r["query"], faq_items)
        gold = set(r["relevant_headings"])

        if r["supported_answer"]:
            sup_cnt += 1
            matched = [h for h in retrieved_headings if h in gold]
            recall_sum += len(set(matched)) / len(gold)
            prec_sum += len(matched) / max(1, len(retrieved_headings))
            hit = bool(set(retrieved_headings) & gold)
            hit_sum += int(hit)
            rr = 0.0
            for idx, h in enumerate(retrieved_headings, start=1):
                if h in gold:
                    rr = 1.0 / idx
                    break
            mrr_sum += rr

            sel_headings = {a.citation.heading for a in selected}
            if selected and (sel_headings & gold):
                sup_ans += 1
            elif hit and not selected:
                gate_fn += 1
            if selected and not (sel_headings & gold):
                gate_fp += 1
        else:
            unsup_cnt += 1
            if not selected:
                unsup_abs += 1
            else:
                gate_fp += 1

    lats = sorted(latencies)
    return {
        "recall_at_5": round(recall_sum / max(1, sup_cnt), 4),
        "hit_at_5": round(hit_sum / max(1, sup_cnt), 4),
        "precision_at_5": round(prec_sum / max(1, sup_cnt), 4),
        "mrr": round(mrr_sum / max(1, sup_cnt), 4),
        "supported_coverage": round(sup_ans / max(1, sup_cnt), 4),
        "supported_answered_count": f"{sup_ans}/{sup_cnt}",
        "unsupported_abstention": round(unsup_abs / max(1, unsup_cnt), 4),
        "unsupported_abstained_count": f"{unsup_abs}/{unsup_cnt}",
        "fp_count": gate_fp,
        "fp_rate": round(gate_fp / len(rows), 4),
        "fn_count": gate_fn,
        "fn_rate": round(gate_fn / max(1, sup_cnt), 4),
        "p50_ms": round(lats[int(0.50 * len(lats))], 2),
        "p95_ms": round(lats[int(0.95 * len(lats))], 2),
    }


def main():
    settings = Settings()
    emb = SentenceTransformerEmbeddingService(settings.embedding_model, settings.embedding_dim)
    store = PgVectorStore(settings.pg_dsn, settings.embedding_dim, emb, ensure_schema=False)
    chunks = store.fetch_active_chunks()
    bm25 = BM25Index(chunks)
    chunk_by_id = {c.chunk_id: c for c in chunks}

    baseline_ks = KnowledgeService(store, emb, min_score=0.35)

    def retrieve_baseline(q: str):
        return baseline_ks.query(q, top_k=5, normalize_query=False)

    def retrieve_dense_only(q: str):
        q_vec = emb.embed_texts([q])[0].tolist()
        hits = store.search(q_vec, 15)
        seen, out = set(), []
        class R:
            def __init__(self, ch, sc):
                self.heading = ch.heading
                self.content = ch.content
                self.score = float(sc)
                self.source_file = ch.source_file
                self.title = ch.title
        for ch, sc in hits:
            sec = (ch.document_id or ch.source_file, ch.heading)
            if sec in seen:
                continue
            seen.add(sec)
            out.append(R(ch, sc))
            if len(out) == 5:
                break
        return out

    def retrieve_hybrid(q: str, rerank: bool = False):
        q_vec = emb.embed_texts([q])[0].tolist()
        vec_hits = {ch.chunk_id: float(sc) for ch, sc in store.search(q_vec, 25)}
        bm25_scores = bm25.score_all(q)
        q_terms = set(rich_tokens(q))

        scored = []
        for cid, ch in chunk_by_id.items():
            v = vec_hits.get(cid, 0.0)
            b = bm25_scores.get(cid, 0.0)
            if v == 0.0 and b == 0.0:
                continue
            score = 0.55 * v + 0.45 * b
            if rerank:
                h_terms = set(rich_tokens(ch.heading or ""))
                c_terms = set(rich_tokens(ch.content or ""))
                h_cov = len(q_terms & h_terms) / max(1, len(q_terms))
                c_cov = len(q_terms & c_terms) / max(1, len(q_terms))
                score = min(1.0, 0.45 * v + 0.30 * b + 0.15 * h_cov + 0.10 * c_cov)
            scored.append((ch, score))

        scored.sort(key=lambda x: x[1], reverse=True)
        seen, out = set(), []
        class R:
            def __init__(self, ch, sc):
                self.heading = ch.heading
                self.content = ch.content
                self.score = sc
                self.source_file = ch.source_file
                self.title = ch.title
        for ch, sc in scored:
            sec = (ch.document_id or ch.source_file, ch.heading)
            if sec in seen:
                continue
            seen.add(sec)
            out.append(R(ch, sc))
            if len(out) == 5:
                break
        return out

    dev_rows = [json.loads(l) for l in (OLD_EVAL / "rag_development_v2.jsonl").read_text().splitlines() if l.strip()]
    holdout_rows = [json.loads(l) for l in (OLD_EVAL / "rag_holdout_v2.jsonl").read_text().splitlines() if l.strip()]

    best_cfg = None
    best_dev_score = -1.0
    for min_sc in (0.35, 0.40, 0.45):
        for strong_sc in (0.52, 0.58, 0.64):
            for min_rat in (0.34, 0.42, 0.50):
                res = evaluate_config(
                    dev_rows,
                    lambda q: retrieve_hybrid(q, rerank=True),
                    lambda q, items, ms=min_sc, ss=strong_sc, mr=min_rat: improved_answerable_items(
                        q, items, min_score=ms, strong_score=ss, min_ratio=mr
                    ),
                )
                obj = 0.45 * res["supported_coverage"] + 0.55 * res["unsupported_abstention"] - 0.25 * res["fp_rate"]
                if obj > best_dev_score:
                    best_dev_score = obj
                    best_cfg = {"min_score": min_sc, "strong_score": strong_sc, "min_ratio": min_rat, "dev_metrics": res}

    print("Best Dev Gate Config:", json.dumps(best_cfg, indent=2))

    configs = {
        "A_baseline": (retrieve_baseline, lambda q, items: baseline_answerable_items(q, items, expand=True)),
        "B_dense_minilm": (retrieve_dense_only, lambda q, items: baseline_answerable_items(q, items, expand=True)),
        "C_hybrid_bm25": (lambda q: retrieve_hybrid(q, rerank=False), lambda q, items: baseline_answerable_items(q, items, expand=True)),
        "D_hybrid_rerank_tuned_gate": (
            lambda q: retrieve_hybrid(q, rerank=True),
            lambda q, items: improved_answerable_items(
                q,
                items,
                min_score=best_cfg["min_score"],
                strong_score=best_cfg["strong_score"],
                min_ratio=best_cfg["min_ratio"],
            ),
        ),
    }

    final = {
        "embedding_model": settings.embedding_model,
        "embedding_dim": settings.embedding_dim,
        "chunks_count": len(chunks),
        "dev_best_gate_config": best_cfg,
        "dev_results": {},
        "holdout_results": {},
    }

    for name, (ret_fn, gate_fn) in configs.items():
        final["dev_results"][name] = evaluate_config(dev_rows, ret_fn, gate_fn)
        final["holdout_results"][name] = evaluate_config(holdout_rows, ret_fn, gate_fn)

    (OUT_DIR / "rag_benchmark_results.json").write_text(json.dumps(final, indent=2), encoding="utf-8")
    print("\n=== HOLDOUT (n=100) ===")
    for name, m in final["holdout_results"].items():
        print(
            f"  {name:28s}: R@5={m['recall_at_5']:.3f} Hit@5={m['hit_at_5']:.3f} MRR={m['mrr']:.3f} "
            f"Cov={m['supported_coverage']:.3f} Abs={m['unsupported_abstention']:.3f} FP={m['fp_count']} p50={m['p50_ms']}ms"
        )


if __name__ == "__main__":
    main()
