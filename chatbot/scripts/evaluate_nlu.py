"""Score the deterministic, pre-improvement chat NLU against labeled turns.

Run from the repository root:
    venv/bin/python -m chatbot.scripts.evaluate_nlu --split test
This evaluator does not call the LLM or modify the application database.
"""

import argparse
from collections import Counter, defaultdict
from datetime import date
import json
from pathlib import Path
from unittest.mock import patch

from chatbot.app.chat_endpoint import ChatEndpoint
from chatbot.conversation.booking_details import extract_booking_details
from chatbot.conversation.language import canonicalize_vietnamese, detect_language


DATASET = Path(__file__).resolve().parents[1] / 'evaluation' / 'nlu_v1.jsonl'


def _rates(true_positive: int, predicted: int, actual: int) -> dict[str, float]:
    precision = true_positive / predicted if predicted else 0.0
    recall = true_positive / actual if actual else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {'precision': precision, 'recall': recall, 'f1': f1}


def evaluate(dataset: Path = DATASET, split: str = 'test') -> dict:
    examples = [json.loads(line) for line in dataset.read_text(encoding='utf-8').splitlines() if line.strip()]
    ids = [item['id'] for item in examples]
    if len(ids) != len(set(ids)):
        raise ValueError('NLU dataset has duplicate IDs')
    selected = [item for item in examples if split == 'all' or item['split'] == split]
    if not selected:
        raise ValueError(f'No NLU examples for split {split}')

    endpoint = ChatEndpoint()
    confusion: Counter[tuple[str, str]] = Counter()
    by_language: dict[str, Counter] = defaultdict(Counter)
    entity_tp = entity_predicted = entity_actual = exact_slots = exact_drafts = 0
    errors = []
    with patch('chatbot.conversation.booking_details.local_today', return_value=date(2026, 12, 1)):
        for item in selected:
            message = (canonicalize_vietnamese(item['text'])
                       if detect_language(item['text']) == 'vi' else item['text'])
            predicted_intent = endpoint._classify_intent(message).intent.value
            predicted_slots = extract_booking_details(message)
            gold_slots = item['slots']
            predicted_pairs = set(predicted_slots.items())
            gold_pairs = set(gold_slots.items())
            entity_tp += len(predicted_pairs & gold_pairs)
            entity_predicted += len(predicted_pairs)
            entity_actual += len(gold_pairs)
            exact_slots += predicted_slots == gold_slots
            prior = item.get('prior_slots', {})
            predicted_draft = {**prior, **predicted_slots}
            gold_draft = item.get('draft_slots', {**prior, **gold_slots})
            exact_drafts += predicted_draft == gold_draft
            confusion[(item['intent'], predicted_intent)] += 1
            language = by_language[item['language']]
            language['total'] += 1
            language['intent_correct'] += predicted_intent == item['intent']
            language['slots_exact'] += predicted_slots == gold_slots
            language['drafts_exact'] += predicted_draft == gold_draft
            language['entity_tp'] += len(predicted_pairs & gold_pairs)
            language['entity_predicted'] += len(predicted_pairs)
            language['entity_actual'] += len(gold_pairs)
            language[(item['intent'], predicted_intent)] += 1
            if predicted_intent != item['intent'] or predicted_slots != gold_slots:
                errors.append({
                    'id': item['id'], 'language': item['language'],
                    'intent': [item['intent'], predicted_intent],
                    'slots': [gold_slots, predicted_slots],
                    'draft': [gold_draft, predicted_draft],
                })

    labels = sorted({gold for gold, _ in confusion} | {prediction for _, prediction in confusion})
    class_scores = {}
    for label in labels:
        tp = confusion[(label, label)]
        predicted = sum(count for (_, prediction), count in confusion.items() if prediction == label)
        actual = sum(count for (gold, _), count in confusion.items() if gold == label)
        class_scores[label] = {'support': actual, **_rates(tp, predicted, actual)}
    return {
        'dataset': dataset.name, 'split': split, 'fixed_local_date': '2026-12-01',
        'sample_count': len(selected),
        'intent_accuracy': sum(count for (gold, pred), count in confusion.items() if gold == pred) / len(selected),
        'macro_f1': sum(score['f1'] for score in class_scores.values()) / len(class_scores),
        'per_intent': class_scores,
        'confusion': [{'gold': gold, 'predicted': pred, 'count': count}
                      for (gold, pred), count in sorted(confusion.items())],
        'entity_exact_pairs': {'true_positive': entity_tp, 'predicted': entity_predicted,
                               'actual': entity_actual, **_rates(entity_tp, entity_predicted, entity_actual)},
        'full_turn_slot_accuracy': exact_slots / len(selected),
        'accumulated_slot_accuracy': exact_drafts / len(selected),
        'per_language': {name: {'count': counts['total'],
                                'intent_accuracy': counts['intent_correct'] / counts['total'],
                                'intent_macro_f1': sum(
                                    _rates(counts[(label, label)],
                                           sum(counts[(gold, label)] for gold in labels),
                                           sum(counts[(label, pred)] for pred in labels))['f1']
                                    for label in labels if sum(counts[(label, pred)] for pred in labels)
                                ) / max(1, sum(bool(sum(counts[(label, pred)] for pred in labels)) for label in labels)),
                                'entity_exact_pairs': {
                                    'true_positive': counts['entity_tp'],
                                    'predicted': counts['entity_predicted'],
                                    'actual': counts['entity_actual'],
                                    **_rates(counts['entity_tp'], counts['entity_predicted'], counts['entity_actual']),
                                },
                                'full_turn_slot_accuracy': counts['slots_exact'] / counts['total'],
                                'accumulated_slot_accuracy': counts['drafts_exact'] / counts['total']}
                         for name, counts in sorted(by_language.items())},
        'errors': errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, default=DATASET)
    parser.add_argument('--split', choices=('dev', 'test', 'holdout', 'all'), default='test')
    args = parser.parse_args()
    print(json.dumps(evaluate(args.dataset, args.split), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
