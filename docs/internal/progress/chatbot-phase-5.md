# Chatbot technical audit — Phase 5 evidence

**Date:** 2026-12-01. **Tasks:** TA-09, TA-12, TA-13, TA-14. These are local development results, not production estimates.

## TA-09: measured FAQ change

The Phase 1 `rag_v1.jsonl` test set has 18 questions: 15 with labeled FAQ evidence and 3 without it. The indexed English `general-faq` fingerprint was `dc4758fc8e5413cab098d92200908ce60b2ad364632c0dd45b68e94e18c1ed43`; FAQ SHA-256 was `a15b5efd0c6c675e931bda9656b0ddaab328e874468dacb8775fc408fa8bdd86`. All runs used the same `all-MiniLM-L6-v2` index, seven 500-character-limit section chunks, top K 5, and no LLM. The evaluator rejects a stale index. Raw per-question headings, choices, and timings are saved in [`rag_phase5_results_v1.json`](../../chatbot/evaluation/rag_phase5_results_v1.json).

The measured weaknesses were English booking paraphrases lost by the lexical evidence gate and Vietnamese questions embedded directly against English FAQ chunks. A score-threshold experiment lowered the minimum cosine score from 0.35 to 0.20 without changing the gate. It retrieved more gold chunks but did not answer another supported question. The chosen change normalizes a small, explicit booking vocabulary before embedding and uses the same normalized terms in evidence selection. It preserves clinical wording for retrieval and continues to require a matching cited excerpt. It changes no booking data or Flask IDs. The fixed FAQ has one chunk per heading at 500 characters; a 700-character limit also gives seven chunks, while 300 gives nine. No chunking change was justified by the observed gate and language failures. A second embedding model was not installed or indexed locally, so this record does not claim a model comparison or an improved generated-answer faithfulness rate.

| Test set result | Baseline | Score 0.20 only | Chosen normalization |
|---|---:|---:|---:|
| Relevant returned chunks / 75 possible top-5 slots (mean Precision@5) | 11/75 (0.1467) | 13/75 (0.1733) | 15/75 (0.2000) |
| Mean Recall@5 | 0.6667 | 0.8000 | 0.9333 |
| MRR | 0.6667 | 0.8000 | 0.9333 |
| Supported questions answered | 7/15 | 7/15 | 14/15 |
| Correct selected-evidence outcome | 10/18 | 10/18 | 17/18 |
| Unsupported questions abstained | 3/3 | 3/3 | 3/3 |
| Relevant first evidence among answered | 7/7 | 7/7 | 14/14 |

The sole remaining supported miss is `rag06`, an English paraphrase about immediate confirmation. The normalized method answered `rag05`, `rag07`, `rag09`, `rag15`, and three Vietnamese questions that the baseline missed, while preserving the baseline's seven answered questions. Every fallback answer is copied from its selected FAQ excerpt; this tests provenance, not clinical or business correctness of arbitrary generated text. The final test split was inspected during tuning, including one regression in `rag16`; it is **not a blind holdout**. A larger independently labeled set is needed before extrapolating these rates.

After freezing the code, a separate manually labeled [`rag_v2_holdout.jsonl`](../../chatbot/evaluation/rag_v2_holdout.jsonl) was run once with no subsequent tuning. It has **15 supported and 3 unsupported** questions, including new English paraphrases, Vietnamese, and unaccented Vietnamese. Raw per-question judgments are in [`rag_phase5_holdout_results_v1.json`](../../chatbot/evaluation/rag_phase5_holdout_results_v1.json). Baseline → normalized: **6/15 → 9/15** supported questions answered, **8/18 → 12/18** correct evidence outcomes, **0.7333 → 0.8667** mean Recall@5, and **3/3 → 3/3** unsupported abstentions. The first cited heading was relevant in **5/6 → 9/9** answered cases. This first-pass gain satisfies the held-out criterion, but six supported questions remain unanswered and the set is too small for a population estimate.

For latency, the baseline and chosen mode each repeated every query three times in one process and used its median; p50/p95 across the 18 per-query medians were **13.943/22.646 ms** and **14.595/28.475 ms**, respectively. Observed cost: **+0.652 ms p50, +5.829 ms p95**. These are local embedding plus pgvector query times after model loading, not end-to-end chat or load-test latency. The one-pass threshold timing is in the raw artifact but is not directly comparable to the repeated measurements. A separate multilingual model would require downloading and reindexing and was not warranted for this small measured gap.

Reproduce from the repository root with the configured local `CHATBOT_PG_DSN` and indexed FAQ:

```sh
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 venv/bin/python -m chatbot.scripts.evaluate_rag --split test --mode baseline --latency-repeats 3
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 venv/bin/python -m chatbot.scripts.evaluate_rag --split test --mode threshold
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 venv/bin/python -m chatbot.scripts.evaluate_rag --split test --mode normalized --latency-repeats 3
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 venv/bin/python -m chatbot.scripts.evaluate_rag --dataset chatbot/evaluation/rag_v2_holdout.jsonl --split test --mode baseline
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 venv/bin/python -m chatbot.scripts.evaluate_rag --dataset chatbot/evaluation/rag_v2_holdout.jsonl --split test --mode normalized
```

## TA-12: fixed dialogue and SQLite booking workload

`phase5_dialogue_v1` in [`phase5_workload.py`](../../chatbot/evaluation/phase5_workload.py) runs five named conversations through the real chat endpoint with a fixed mock Flask catalog/availability/write response and fresh in-memory session per case. It scores completion, turns, FAQ interruption, correction, uncertain-write recovery, concurrent confirmation, and final state invariants. The booking write is a test double here, so the separate Flask/SQLite suite below establishes persistence, authorization, modification, cancellation, and keyed replay. The workload does not measure real Redis persistence or end-to-end HTTP latency.

Command: `venv/bin/python -m chatbot.evaluation.phase5_workload --repeats 3`.

| Measure | Repeat 1 | Repeat 2 | Repeat 3 |
|---|---:|---:|---:|
| Completed tasks | 5/5 | 5/5 | 5/5 |
| Final state invariants and completed phase | 5/5 | 5/5 | 5/5 |
| Turns to completion, in scenario order | 6, 7, 8, 7, 7 | 6, 7, 8, 7, 7 | 6, 7, 8, 7, 7 |
| FAQ interruption recovered | 1/1 | 1/1 | 1/1 |
| Uncertain create replayed with the same key | 1/1 | 1/1 | 1/1 |
| Concurrent confirmations issued one write call | 1/1 | 1/1 | 1/1 |

The five cases are straight booking, FAQ interruption, draft correction, timeout reconciliation, and concurrent confirmation. Each normally issues one create call; the timeout case issues two calls with the **same operation key**. Across three repeats: **15/15 completed**, **15/15 consistent final states**, **3/3 interruption recoveries**, **3/3 uncertain-write recoveries**, and **3/3 duplicate-call preventions**. The correction case's final create request had three guests in all three runs. The runner produces raw per-case results in JSON; all conversations are deterministic fixtures, so these are regression measurements rather than a population success rate.

The SQLite-backed Flask selection includes `test_booking_idempotency.py`, `test_booking_update.py`, and `test_chatbot_booking_contract.py`. Run twice from `spa-booking-api`:

```sh
PYTHONPATH=.. ../venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider tests/test_booking_idempotency.py tests/test_booking_update.py tests/test_chatbot_booking_contract.py
```

Both selected runs returned **30 passed / 30 collected** before the additional opt-in Redis test was added. Within these, the file-backed SQLite concurrent keyed replay test asserted **2 HTTP 201 responses, 1 booking row, and the same ID/code**; the concurrent create/modify test asserted the slot cannot be taken twice; modification and cancellation tests checked changed state, rejection rollback, owner authorization, and same-key replay. The checked-in [earlier live Task 12 record](task-12.md) separately reports seven real HTTP and two Chromium scenarios through isolated Flask/FastAPI/Redis/SQLite services. The present fixed workload did not rerun those live services. There is no live non-SQLite race test; no deployment concurrency claim is made.

An additional opt-in test joins the real `RedisSessionStore` (isolated Redis DB 15) with Flask's SQLite test client and reads the saved conversation before and after the confirmed booking. On **both of two runs**, it observed **zero Flask rows before final confirmation**, a pending Redis action, then **one Flask row**, the same booking code in Redis, no pending action, and `committed` status. Each run returned **1 passed / 1 selected** and deleted only its unique Redis session keys. Run from `spa-booking-api` with a reachable Redis service:

```sh
TA12_REDIS_FLASK=1 TA12_REDIS_URL=redis://127.0.0.1:6379/15 PYTHONPATH=.. ../venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider tests/test_chatbot_booking_contract.py -k real_redis_state_matches_flask
```

## TA-13: thesis claims

The [thesis report](../BaoCao_KLTN_WebsiteDatLichMassageAI_1.md) now describes the actual live path: rule-based routing and saved dialogue in `chatbot/app/chat_endpoint.py`, bounded optional slot extraction, optional FAQ retrieval, SQLite as the default Flask persistence, and `BookingService._call_pos_api` as a stub. Its results section cites the versioned NLU, dialogue, RAG, and booking records with denominators and their limits. The unused planner class and untested external LLM answer path are identified explicitly; production and POS integration claims were removed from the technical description.

## TA-14: advanced method decision

No advanced method is justified by the current labels. Phase 2's small fixed dialogue set reached 8/8 after simpler state and parsing fixes; the measured FAQ gap improved from 7/15 to 14/15 on the development-exposed set and 6/15 to 9/15 on the one-pass holdout with a small vocabulary change at the measured latency cost above. The six unanswered holdout questions warrant more labels and targeted simpler error analysis before concluding that a reranker or model swap is needed. Thus TA-14 is **unnecessary for this phase**; there is no claimed controlled comparison with an advanced method.

## Verification

Focused knowledge/tool tests: **61 passed** before the two normalization regression checks were added; the full chatbot suite including them passed **376 tests**. The two selected SQLite runs each passed **30 tests**; the final full Flask suite passed **116 tests, 8 skipped** (seven historical live scenarios plus the new opt-in Redis check). The opt-in Redis/Flask check passed twice separately. `git diff --check` passed. The local Python environment printed a nonfatal `mirakuru`/`psutil` sandbox permission traceback during interpreter shutdown after pytest returned code 0.
