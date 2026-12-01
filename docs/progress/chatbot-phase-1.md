# Chatbot technical audit — Phase 1 evidence

**Date:** 2026-12-01
**Scope:** TA-01, TA-03, TA-04, TA-05, TA-08. These are local implementation and baseline results, not production claims.

## Implementation and acceptance checks

| Task | Result | Evidence |
|---|---|---|
| TA-01 — idempotent creation | A confirmed chat draft carries a UUID `idempotencyKey`. Flask stores its fingerprint and original response in the booking transaction. Same-key replay returns the original result; changed details return 409. | `test_booking_idempotency.py` covers a simulated timeout after commit, replay after shop state changes, changed-payload rejection, and concurrent same-key requests against file-backed SQLite. Chat tests check that the ID survives a timeout and a chatbot endpoint restart. |
| TA-03 — chat sessions | The public route requires a canonical UUIDv4 anonymous bearer session ID. The browser stores it for the current tab and resumes it after hook remount. Booking access tokens use a separate Redis key with at most 30 minutes remaining from verification; the conversation JSON omits them. The untrusted `user_id` no longer selects a rate-limit bucket. | Public-route rejection, independent-session, Redis token lifetime/rehydration, and browser-remount tests pass. A caller who obtains the bearer ID can still act as that anonymous session until expiry. |
| TA-04 — booking-code collisions | A unique-code collision retries the creation transaction up to eight times. | Forced collision test returns a distinct code and two valid rows; SQLite migration and full Flask suite pass. |
| TA-05 — multilingual NLU baseline | Added versioned, hand-labeled `nlu_v1.jsonl` and a deterministic evaluation command. | 15 development and 30 held-out test utterances across English, Vietnamese with diacritics, and Vietnamese without diacritics. Metrics below. |
| TA-08 — RAG baseline | Added versioned query/chunk judgments and a read-only evaluator against the configured local pgvector index. The evaluator verifies that the indexed document fingerprint matches the checked-in FAQ and embedding/chunk settings. | 4 development and 18 held-out test questions. Metrics and seven fallback-answer reviews below. |

## NLU baseline

Command from the repository root:

```sh
venv/bin/python -m chatbot.scripts.evaluate_nlu --split test
```

The evaluator fixes the local date to 2026-12-01, disables paid LLM calls, and scores the current deterministic intent router and detail parser. It reports exact normalized `(field, value)` pairs and full-turn slot equality. The labels are in `chatbot/evaluation/nlu_v1.jsonl`.

| Measure | Raw counts | Result |
|---|---:|---:|
| Intent accuracy | 21 / 30 | 70.0% |
| Macro intent F1 across observed gold/predicted classes | 8 classes | 64.58% |
| Entity exact-pair precision | 29 / 30 | 96.67% |
| Entity exact-pair recall | 29 / 33 | 87.88% |
| Entity exact-pair F1 | 29 TP, 30 predicted, 33 gold | 92.06% |
| Full-turn slot accuracy | 25 / 30 | 83.33% |
| English intent accuracy | 9 / 10 | 90% |
| Accented Vietnamese intent accuracy | 6 / 10 | 60% |
| Unaccented Vietnamese intent accuracy | 6 / 10 | 60% |

Observed failure classes include Vietnamese shop/availability/FAQ intents, a missing Vietnamese duration/time in some forms, and an English FAQ phrase interpreted as a guest count. These are targets for TA-06 and TA-18. The dataset is deliberately small; these rates describe this fixed set only. The entity metric tests the parser in isolation, including questions that the live endpoint may route away from booking extraction.

## RAG baseline

Command from the repository root, against the configured local PostgreSQL/pgvector index:

```sh
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 venv/bin/python -m chatbot.scripts.evaluate_rag --split test
```

The indexed `general-faq` fingerprint matched the current source/configuration (`dc4758fc8e5413cab098d92200908ce60b2ad364632c0dd45b68e94e18c1ed43`). The dataset is `chatbot/evaluation/rag_v1.jsonl`. This evaluation targets the one checked-in English FAQ document; 15 test queries have relevant FAQ chunks and 3 have none. Search used the configured `all-MiniLM-L6-v2` model, 384 dimensions, top K = 5, and minimum cosine score 0.35.

| Measure | Raw counts or denominator | Result |
|---|---:|---:|
| Mean Precision@5 | 15 queries with gold evidence | 0.1467 |
| Mean Recall@5 | 15 queries with gold evidence | 0.6667 |
| MRR | 15 queries with gold evidence | 0.6667 |
| Correct selected-evidence outcome | 10 / 18 | 55.56% |
| Supported-query answer coverage | 7 / 15 | 46.67% |
| First evidence relevant when answered | 7 / 7 | 100% |
| Unsupported-query abstention | 3 / 3 | 100% |
| Fallback answer copied from selected evidence | 7 / 7 | 100% |

Manual review of the seven returned fallback answers (`rag08`, `rag10`, `rag11`, `rag12`, `rag13`, `rag14`, `rag16`) found that all seven addressed their labeled questions and made no claim absent from the copied FAQ excerpt. Eight supported questions received no answer. The observed Vietnamese retrieval failures and lexical-gate abstentions are candidates for TA-09 after error analysis.

The current local chatbot has no `CHATBOT_OPENAI_API_KEY`, so this run evaluates the **non-LLM FAQ fallback**, not generated-answer faithfulness. Re-run claim-level human review on actual generated answers before citing an LLM faithfulness rate. Precision@5 uses five as the denominator even when the score threshold returns fewer than five chunks. With one FAQ document and 18 test questions, none of these values establish broad retrieval quality.

## Verification run

- `PYTHONPATH=.. ../venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider tests` from `spa-booking-api`: **110 passed, 7 skipped**. The seven skipped tests require opt-in live Task 12 services.
- `venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider chatbot/tests` from the repository root: **340 passed** after the independent-session and pending-create restart regressions were added.
- `npm test -- --runInBand` from `spa-booking-frontend`: **20 suites, 64 tests passed**.
- `./node_modules/.bin/tsc --noEmit` from `spa-booking-frontend`: passed.
- `npm run build` from `spa-booking-frontend`: passed, including production compilation, TypeScript, and static page generation.
- A fresh SQLite database upgraded through `20261201_booking_idempotency` successfully.

The Python test process prints a nonfatal `mirakuru`/`psutil` permission error during interpreter shutdown in this sandbox; pytest itself exits successfully. No paid LLM call, production deployment, or live non-SQLite booking race was run.
