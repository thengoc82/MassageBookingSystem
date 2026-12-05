# Chatbot technical audit — Phase 2 evidence

**Date:** 2026-12-01
**Scope:** TA-02 (required by TA-07), TA-06, TA-07, TA-15, TA-16, TA-18. These are local results against fixed labels and mocked catalog/availability responses, plus SQLite API tests. They are not production or live PostgreSQL claims.

## Changes and write recovery

- Flask stores keyed modify/cancel outcomes in `booking_write_operations` in the same transaction as the booking change. Same-key replay returns the original response; changed payloads return 409. Creation keeps the Phase 1 idempotency key.
- The chatbot saves the exact keyed pending action with `not_started`/`in_progress` status before calling Flask. It records `committed` or `rejected` after a conclusive result. An uncertain create, modify, or cancel keeps its key and replays that same request on the next turn. A failed prewrite checkpoint does not call Flask. Phone access tokens are stored under their short-lived Redis key, including when an action is pending; an expired management token can be verified again before replay.
- Draft corrections invalidate the pending create and availability-derived options. State invariants are checked before every saved turn. Ordinal and pronoun references resolve only against the latest Flask options; a conflicting name/ordinal or ambiguous value prompts clarification without replacing a valid draft. Catalog names can be matched without Vietnamese accents, but IDs still come only from Flask results.

## Fixed dialogue evaluation

Command from the repository root:

```sh
venv/bin/python -m chatbot.scripts.evaluate_dialogue --dataset chatbot/evaluation/conversation_v2_holdout.jsonl
```

The runner uses the checked-in dialogue code at commit `38819636e54a6d885ca0d39df815b020014b3c7c` as a frozen baseline, with the same mocked Flask shop, course, and slot responses for both versions. Its router and detail parser are the TA-05 deterministic baseline. That commit predates the local Phase 1 write/session changes, so this comparison isolates dialogue behavior; it is not a before/after comparison of the full Phase 1 service. Its first run on this fixed holdout set produced the counts below. The 11-case `conversation_v1.jsonl` set was used during development. A case is correct only when its final phase, labeled draft fields, and any labeled clarification match.

| Measure | Frozen dialogue baseline | Phase 2 |
|---|---:|---:|
| Complete trace accuracy | 1/8 | 8/8 |
| Reference resolution | 0/3 | 3/3 |
| Correction handling | 1/3 | 3/3 |
| Reordered multi-entity full draft | 0/2 | 2/2 |
| Labeled accumulated entity pairs | 18 TP / 21 predicted / 26 gold (F1 76.60%) | 26 / 26 / 26 (F1 100%) |
| Unnecessary final clarification on complete multi-entity requests | 2/2 | 0/2 |
| Unsupported shop/course IDs | 0 | 0 |
| Invalid availability requests in these traces | 0 | 0 |
| Booking writes in these read-only traces | 0 | 0 |

The full-draft integration test additionally goes through slot confirmation and sends one typed create request with a Flask-listed shop and service, 15-minute catalog option, and two guests. These small scenarios do not measure a real-world invalid-booking rate.

## Multilingual NLU evaluation

Commands:

```sh
venv/bin/python -m chatbot.scripts.evaluate_nlu --split test
venv/bin/python -m chatbot.scripts.evaluate_nlu --dataset chatbot/evaluation/nlu_v2.jsonl --split test
venv/bin/python -m chatbot.scripts.evaluate_nlu --dataset chatbot/evaluation/nlu_v2.jsonl --split holdout
```

The runner fixes the local date to 2026-12-01, disables paid LLM calls, and reports exact `(field, value)` pairs and accumulated-slot equality. `nlu_v2.jsonl` adds mixed-language and informal turns using the TA-05 labels and runner. The original v1 test set was examined during TA-06, so its final rate is a regression result rather than a new blind estimate.

| Dataset/split | Earlier result | Final result |
|---|---:|---:|
| v1 test intent | 21/30; macro F1 64.58% | 30/30; macro F1 100% |
| v1 test entities | 29 TP / 30 predicted / 33 gold; F1 92.06% | 33 / 33 / 33; F1 100% |
| v1 test full-turn slots | 25/30 | 30/30 |
| v2 test intent | 11/12 before targeted fixes | 12/12 |
| v2 test entities | 24 TP / 25 predicted / 25 gold | 25 / 25 / 25 |
| v2 test accumulated slots | 10/12 | 12/12 |
| v2 holdout first pass intent | 15/16; mixed 3/4, English 4/4, accented Vietnamese 4/4, unaccented Vietnamese 4/4 | 16/16 after fixing the exposed mixed cancellation phrase; 4/4 in each language group |
| v2 holdout entities and accumulated slots | 24/24 pairs and 16/16 drafts on first pass | 24/24 and 16/16 |

The final holdout intent score was measured after using its one first-pass failure for a targeted fix; it is no longer a blind estimate. There were no unsupported entity values in the final fixed sets. The datasets remain small and intentionally focused; a larger independently labeled set is needed for population-level claims.

## Verification

- `PYTHONPATH=.. ../venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider tests` from `spa-booking-api`: **112 passed, 7 skipped**. The skipped tests require opt-in live Task 12 services. Keyed modify/cancel tests check replay after a later edit, changed-key payload rejection, and cancel replay.
- `venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider chatbot/tests` from the repository root: **356 passed**. Trace tests inject a failed checkpoint, a timeout, a lost Redis save after Flask commit, a deterministic rejection, a restart, and an expired management token. They also check that expired confirmations never reach Flask, and assert state invariants and key reuse.
- `FLASK_ENV=development DATABASE_URL=sqlite:////private/tmp/phase2_migration.db ../venv/bin/python -m flask --app run:app db upgrade` from `spa-booking-api`: passed through `20261201_booking_write_operations` on a fresh SQLite database.
- `git diff --check`: passed.

The local `mirakuru`/`psutil` permission traceback appears during interpreter shutdown in this sandbox; pytest exits successfully. The write tests use SQLite and mocked gateway failures. No production deployment, live non-SQLite concurrency test, paid LLM call, or live Flask-to-Redis fault injection was run.
