# Chatbot technical audit — Phase 4 evidence

**Date:** 2026-12-01
**Tasks:** TA-02 (completed in phase 2), TA-10, TA-11.

## TA-11: correlated, durable telemetry

The chatbot now records content-free SQLite events for `/chat` requests, tool calls, FAQ retrieval, OpenAI calls, Flask API calls, write checkpoints and outcomes, and reconciliation. The gateway forwards UUID request and operation IDs; Flask records its route duration and outcome under the same IDs. The SQLite ledger uses WAL and persists across chatbot worker restarts when `CHATBOT_TELEMETRY_DB_PATH` points to a persistent local/shared volume. Both services must use the same path for one-file end-to-end traces. If telemetry storage is unavailable, the booking request continues and an error is logged.

The ledger schema contains only timestamp, UUID IDs, service, fixed event kind/name/outcome, and duration. It contains no request or response bodies, prompt text, phone number, or access token. Incoming IDs must parse as UUIDs. A focused test sends a real booking through the chatbot gateway into Flask and follows its write checkpoint, API span, Flask route event, committed outcome, and request under one ID; gateway tests verify both headers. A separate reader computes aggregates from the persisted file.

Inspect a request with `venv/bin/python -m chatbot.observability.events --trace REQUEST_UUID`, or follow a write across reconciliation requests with `--operation OPERATION_UUID`; omit both flags for aggregate metrics. `/metrics` also exposes `durable`. `requests` counts recorded `/chat` requests, `errors` and `error_rate` use logical chat results when present, and p50/p95 use request duration. `confirmed_attempts` counts distinct checkpointed operation IDs; `committed` and `uncertain` count those IDs with a recorded committed or uncertain outcome. A recovered operation can appear in both counts; `confirmed_attempt_success_rate` and `uncertain_write_rate` use confirmed attempts as their denominator. These are recorded-event metrics, so telemetry loss can undercount them.

## TA-10: FAQ work off the event loop

`FAQSearchTool` now runs the entire synchronous embedding and pgvector query in `asyncio.to_thread`. Model loading also runs off the loop. `KnowledgeService` serializes queries because `PgVectorStore` shares a psycopg2 connection. A focused test holds a FAQ query for 150 ms and observes an unrelated async task complete within 100 ms.

Fixed synthetic workload version: `phase4_mixed_v1` in `chatbot/evaluation/phase4_load.py`. Each run schedules **12 FAQ chat requests** with an **80 ms blocking query** and **24 booking chat requests** with a 5 ms asynchronous Flask stub. The baseline uses the previous synchronous FAQ call; the new path uses `FAQSearchTool.execute`. Latency is measured from concurrent launch to each chat response. Command: `venv/bin/python -m chatbot.evaluation.phase4_load`.

| Run | Booking p50 before | Booking p95 before | Booking p50 after | Booking p95 after |
|---|---:|---:|---:|---:|
| 1 | 1027.2 ms | 1030.9 ms | 17.5 ms | 20.5 ms |
| 2 | 1030.2 ms | 1034.6 ms | 10.7 ms | 13.9 ms |
| 3 | 1025.3 ms | 1030.0 ms | 9.8 ms | 12.8 ms |

The 12 FAQ and 24 booking chat requests completed in each run; unrelated booking requests stayed responsive in the threaded path. This isolates event-loop blocking. It does not measure a live sentence-transformer model, pgvector server, Flask server, or production load.

## Regression commands and counts

```sh
venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider chatbot/tests
# from spa-booking-api:
PYTHONPATH=.. ../venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider tests
git diff --check
```

Results at implementation: **374 chatbot tests passed**; **116 Flask tests passed, 7 skipped**. The seven skipped tests require opt-in live services. `git diff --check` passed. Local `mirakuru`/`psutil` emits a sandbox permission traceback at interpreter shutdown after pytest exits; the pytest commands returned code 0.
