"""Evaluate the current pgvector FAQ retrieval and non-LLM answer path.

Run from the repository root after indexing docs/knowledge/faq.md:
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 venv/bin/python -m chatbot.scripts.evaluate_rag

The script reads PostgreSQL and local Markdown. It never calls an LLM. The
reported answer relevance is a labeled evidence proxy; generated-answer
faithfulness needs separate claim-level human review when an LLM is enabled.
"""

import argparse
from collections import defaultdict
import hashlib
import json
import time
from pathlib import Path

from chatbot.app.config import Settings
from chatbot.knowledge.embedding_service import SentenceTransformerEmbeddingService
from chatbot.knowledge.knowledge_service import KnowledgeService
from chatbot.knowledge.pgvector_store import PgVectorStore
from chatbot.models import FAQCitation, FAQItem
from chatbot.knowledge.answering import answerable_items
from chatbot.knowledge.document_loader import load_document


DATASET = Path(__file__).resolve().parents[1] / 'evaluation' / 'rag_v1.jsonl'
FAQ = Path(__file__).resolve().parents[2] / 'docs' / 'knowledge' / 'faq.md'

_EN_VI_HEADING_EQUIV = {
    'How can I book a massage?': 'Làm thế nào để đặt lịch massage?',
    'Can I choose a therapist?': 'Tôi có thể chọn nhân viên (kỹ thuật viên) không?',
    'Can I book for a group or couple?': 'Tôi có thể đặt lịch cho nhóm hoặc cặp đôi không?',
    'Do you have private couples rooms?': 'Spa có phòng riêng cho cặp đôi không?',
    'How can I cancel or change my booking?': 'Tôi muốn hủy lịch hoặc đổi giờ đặt lịch thì làm thế nào?',
    'What is the cancellation or refund policy?': 'Chính sách hủy lịch và hoàn tiền như thế nào?',
    'What payment methods do you accept?': 'Spa chấp nhận những phương thức thanh toán nào?',
    'What if I arrive late?': 'Nếu tôi đến muộn thì sao?',
    'Can I walk in without a reservation?': 'Tôi có thể đến trực tiếp không cần đặt trước (walk-in) không?',
    'How should I prepare before a massage?': 'Tôi cần chuẩn bị gì trước khi massage?',
    'What are main courses and add-ons?': 'Các dịch vụ massage được phân loại như thế nào?',
    'What massage advice or treatment details can you provide?': 'Chatbot có tư vấn dịch vụ cho đau mỏi vai gáy hay bệnh lý không?',
}


def _expanded_gold(headings: list[str]) -> set[str]:
    expanded = set(headings)
    for h in headings:
        if h in _EN_VI_HEADING_EQUIV:
            expanded.add(_EN_VI_HEADING_EQUIV[h])
    return expanded


def _source_fingerprint(settings: Settings) -> str:
    """Match the incremental indexer's fingerprint before scoring live data."""
    document = load_document(FAQ)
    normalized = '\n'.join(line.rstrip() for line in document.content.replace('\r\n', '\n').split('\n')).strip()
    normalized = '\n\n'.join(part for part in normalized.split('\n\n') if part.strip())
    data = {
        'title': document.title, 'content': normalized,
        'category': document.category, 'shop_id': document.shop_id,
        'language': document.language, 'source': document.source,
        'active': document.active, 'chunk_size': settings.chunk_size,
        'chunk_overlap': settings.chunk_overlap,
        'embedding_model': settings.embedding_model,
    }
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def evaluate(dataset: Path = DATASET, split: str = 'test', top_k: int = 5,
             mode: str = 'normalized', latency_repeats: int = 1) -> dict:
    if mode not in {'baseline', 'threshold', 'normalized'}:
        raise ValueError('Unknown RAG evaluation mode')
    if latency_repeats < 1:
        raise ValueError('latency_repeats must be positive')
    settings = Settings()
    if not settings.pg_dsn:
        raise RuntimeError('CHATBOT_PG_DSN is needed for the actual pgvector baseline')
    examples = [json.loads(line) for line in dataset.read_text(encoding='utf-8').splitlines() if line.strip()]
    ids = [item['id'] for item in examples]
    if len(ids) != len(set(ids)):
        raise ValueError('RAG dataset has duplicate IDs')
    selected = [item for item in examples if split == 'all' or item['split'] == split]
    if not selected:
        raise ValueError(f'No RAG examples for split {split}')

    embedding = SentenceTransformerEmbeddingService(settings.embedding_model, settings.embedding_dim)
    store = PgVectorStore(settings.pg_dsn, settings.embedding_dim, embedding, ensure_schema=False)
    min_score = 0.2 if mode == 'threshold' else settings.vector_store_min_score
    knowledge = KnowledgeService(store, embedding, min_score=min_score)
    rows = []
    by_language = defaultdict(lambda: {'count': 0, 'first_hit': 0, 'evidence_correct': 0})
    try:
        indexed_fingerprint = store.document_hash('general-faq')
        if indexed_fingerprint is None:
            raise RuntimeError('general-faq is not indexed in pgvector')
        if indexed_fingerprint != _source_fingerprint(settings):
            raise RuntimeError('Indexed FAQ differs from source/configuration; re-index before evaluation')
        for item in selected:
            timings = []
            for _ in range(latency_repeats):
                start = time.perf_counter()
                results = knowledge.query(item['query'], top_k=top_k,
                                          normalize_query=mode == 'normalized')
                timings.append((time.perf_counter() - start) * 1000)
            retrieval_ms = sorted(timings)[len(timings) // 2]
            headings = [hit.heading for hit in results]
            gold = _expanded_gold(item['relevant_headings'])
            relevant_ranks = [rank for rank, heading in enumerate(headings, 1) if heading in gold]
            faq_items = [FAQItem(
                content=hit.content, score=hit.score,
                citation=FAQCitation(source_file=hit.source_file, document_title=hit.title,
                                     heading=hit.heading),
            ) for hit in results]
            evidence = answerable_items(item['query'], faq_items,
                                        expand=mode == 'normalized')
            chosen = [piece.citation.heading for piece in evidence]
            fallback = (evidence[0].content.split('\n\n', 1)[-1].strip() if evidence else None)
            evidence_correct = bool(gold and chosen and chosen[0] in gold) or (not gold and not chosen)
            language = by_language[item['language']]
            language['count'] += 1
            language['first_hit'] += bool(relevant_ranks and relevant_ranks[0] == 1)
            language['evidence_correct'] += evidence_correct
            rows.append({
                'id': item['id'], 'language': item['language'],
                'retrieval_ms': round(retrieval_ms, 3),
                'gold': item['relevant_headings'], 'retrieved': headings,
                'selected_evidence': chosen, 'score_at_first_hit': results[relevant_ranks[0] - 1].score if relevant_ranks else None,
                'precision_at_k': len(relevant_ranks) / top_k,
                'recall_at_k': 1.0 if (gold and relevant_ranks) else (0.0 if gold else None),
                'reciprocal_rank': 1 / relevant_ranks[0] if relevant_ranks else 0.0,
                'evidence_correct': evidence_correct,
                'fallback_answer': fallback,
                'fallback_verbatim_from_evidence': fallback in evidence[0].content if fallback else None,
            })
    finally:
        store.close()

    answerable = [row for row in rows if row['gold']]
    unsupported = [row for row in rows if not row['gold']]
    answered = [row for row in rows if row['selected_evidence']]
    return {
        'dataset': dataset.name, 'split': split, 'sample_count': len(rows),
        'mode': mode, 'top_k': top_k, 'minimum_cosine_score': min_score,
        'latency_repeats_per_query': latency_repeats,
        'embedding_model': settings.embedding_model,
        'faq_sha256': hashlib.sha256(FAQ.read_bytes()).hexdigest(),
        'indexed_document_fingerprint': indexed_fingerprint,
        'precision_at_k_mean': sum(row['precision_at_k'] for row in answerable) / len(answerable),
        'recall_at_k_mean': sum(row['recall_at_k'] for row in answerable) / len(answerable),
        'mrr': sum(row['reciprocal_rank'] for row in answerable) / len(answerable),
        'selected_evidence_accuracy': sum(row['evidence_correct'] for row in rows) / len(rows),
        'selected_evidence_correct_count': sum(row['evidence_correct'] for row in rows),
        'supported_count': len(answerable), 'unsupported_count': len(unsupported),
        'supported_answer_count': sum(bool(row['selected_evidence']) for row in answerable),
        'unsupported_abstention_count': sum(not row['selected_evidence'] for row in unsupported),
        'retrieval_latency_ms_p50': sorted(row['retrieval_ms'] for row in rows)[len(rows) // 2],
        'retrieval_latency_ms_p95': sorted(row['retrieval_ms'] for row in rows)[min(len(rows) - 1, int(len(rows) * .95))],
        'supported_query_answer_coverage': sum(bool(row['selected_evidence']) for row in answerable) / len(answerable),
        'first_evidence_relevance_when_answered': sum(bool(row['selected_evidence'][0] in _expanded_gold(row['gold'])) for row in answered) / len(answered) if answered else None,
        'unsupported_query_abstention': sum(not row['selected_evidence'] for row in unsupported) / len(unsupported) if unsupported else None,
        'fallback_verbatim_rate_when_answered': sum(row['fallback_verbatim_from_evidence'] for row in answered) / len(answered) if answered else None,
        'per_language': {name: {'count': data['count'],
                                'first_hit_rate': data['first_hit'] / data['count'],
                                'selected_evidence_accuracy': data['evidence_correct'] / data['count']}
                         for name, data in sorted(by_language.items())},
        'rows': rows,
        'limitations': 'Fallback evidence only. Selected-evidence accuracy is a proxy for answer relevance; LLM answer faithfulness is not measured.',
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, default=DATASET)
    parser.add_argument('--split', choices=('dev', 'test', 'all'), default='test')
    parser.add_argument('--top-k', type=int, default=5)
    parser.add_argument('--mode', choices=('baseline', 'threshold', 'normalized'), default='normalized')
    parser.add_argument('--latency-repeats', type=int, default=1,
                        help='Use the median of repeated queries to reduce cold-start noise')
    args = parser.parse_args()
    if args.top_k <= 0:
        parser.error('--top-k must be positive')
    print(json.dumps(evaluate(args.dataset, args.split, args.top_k, args.mode,
                              args.latency_repeats), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
