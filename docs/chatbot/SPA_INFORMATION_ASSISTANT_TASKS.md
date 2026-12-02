# Spa information assistant: implementation and evidence

Updated: 2026-12-02. This is a new extension of the completed [technical audit tasks](TECHNICAL_AUDIT_TASKS.md), not a replacement for their booking guarantees. The five phases below are separate reviewable tasks. Checked tasks have local implementation and verification; the limits at the end remain open business or deployment questions.

## Architecture gap analysis

| Area | Existing capability | Gap found | Change |
| --- | --- | --- | --- |
| Intent and dialogue | Live `ChatEndpoint` uses deterministic classification and booking state; `IntentExtractor`, `Planner`, and `ToolOrchestrator` remain available. | Information questions could enter booking selection phases. Staff and detailed follow-ups had no dedicated read route. | Add a read-only inquiry classifier and handler before booking reply handling. Keep the existing confirmation gate and planner/orchestrator. |
| Flask data | Public shops, shop courses, public therapist profiles, available therapists, and available slots already exist. | The chatbot used only some of these; courses had no description field. | Add public profile tools and an optional, admin-authored course description. Reuse all other public endpoints. |
| Session | Redis stores `ConversationState`, booking draft, and history. | No separate references to the entities listed in information answers. | Store `InformationContext` with selected branch, course, therapist, date, ordered displayed IDs, and FAQ topic. Reset it with the conversation. |
| FAQ/RAG | pgvector retrieval, normalized query, evidence gate, citations, and abstention already exist. | Payment, late arrival, walk-in, preparation, and explicit refund-policy uncertainty were missing. | Add sourced FAQ sections and vocabulary; use saved FAQ topic for a generic follow-up. Re-index the document. |
| Reliability | Booking writes require confirmation; tests and tool spans already exist. | No end-to-end inquiry regression set or new-topic retrieval evidence. | Add inquiry flow tests and a versioned FAQ holdout; retain the existing write tests. |

## Five implementation phases

| Phase/task | Scope and affected areas | Dependency | Acceptance and status |
| --- | --- | --- | --- |
| **1. IA-01: retrieval tools** | `chatbot/tools/search_tools.py`, `chatbot/models/__init__.py`; Flask course model, public/admin routes, migration. Use shop/course endpoints; add typed public therapist list/profile tools. | Existing Flask public contracts. | [x] Prices, hours, profiles, and branch services come from Flask. Private therapist fields are absent from chatbot response models. Missing descriptions are stated as unpublished. Fresh SQLite migration succeeds. |
| **2. IA-02: intent and tool choice** | `chatbot/conversation/inquiries.py`, `chatbot/models/intent.py`, `chatbot/app/chat_endpoint.py`. Distinguish store, course, staff, staff availability, schedule, booking information, policy FAQ, and existing booking actions. | IA-01. | [x] English/Vietnamese intent matrix passes. Information requests use read tools; existing booking corrections and write confirmation pass their regression tests. |
| **3. IA-03: contextual turns** | `chatbot/conversation/state.py`, `inquiries.py`. Resolve branch pronouns, course ordinals, omitted branch and date, staff follow-ups; keep booking draft separate. | IA-02. | [x] Message-to-response tests cover “second one,” “its opening hours,” and therapist availability tomorrow. Reset and branch changes clear stale references. |
| **4. IA-04: FAQ coverage** | `docs/knowledge/faq.md`, `chatbot/knowledge/query_normalization.py`, FAQ route. Add only documented behavior and explicit unknown-policy answers. | IA-02 for routing. | [x] New FAQ indexed locally; citations and fallback remain in use. Eight-query holdout selects the expected evidence for 7 supported cases and abstains for 1 unsupported case. |
| **5. IA-05: evaluation and reliability** | `chatbot/tests/test_information_assistant.py`, Flask catalog test, `chatbot/evaluation/rag_business_v1.jsonl` and results. | IA-01–IA-04. | [x] Local suites pass; intent matrix and complete chat flows exercise both languages, missing data, API failure, and read-only availability. Performance is recorded below. Live deployment and policy-authoring limits remain. |

## Database and API contract

- Migration `20261202_course_descriptions` adds nullable `courses.description`. Admin course create/update accepts it. Public and admin catalog responses include it only when authored, preserving prior responses for courses without descriptions. No generated course description is stored.
- Existing public shop and therapist endpoints supply the needed names, addresses, hours, public profiles, and availability. No private staff schedule or customer booking data is exposed through the new tools.
- Staff date-wide answers use Flask's public available-slot results for a specified duration, defaulting to an explicitly labeled 60-minute check. Exact-time answers use the public available-therapists route. These are provisional availability snapshots.

## Verification record

Commands run from the repository root unless stated otherwise:

- `venv/bin/python -m pytest -q chatbot/tests --disable-warnings -p no:cacheprovider` — **439 passed**.
- `PYTHONPATH=.. ../venv/bin/python -m pytest -q tests --disable-warnings -p no:cacheprovider` from `spa-booking-api` — **138 passed, 9 skipped**.
- `DATABASE_URL=sqlite:////private/tmp/spa_info_migration_check.db FLASK_ENV=development ../venv/bin/python -m flask --app run:app db upgrade` from `spa-booking-api` — all migrations through `20261202_course_descriptions` succeeded.
- Offline-model knowledge indexing — **1 changed document** indexed into local pgvector.
- [FAQ holdout](../../chatbot/evaluation/rag_business_v1.jsonl) and [raw results](../../chatbot/evaluation/rag_business_results_v1.json): **8/8 selected-evidence judgments correct**, **7/7 supported answered**, **1/1 unsupported abstained**. Retrieval p50 **32.937 ms**, p95 **1156.642 ms** with one repeat per query; the p95 includes cold-start work and is not a production latency claim. Generated-answer faithfulness was not measured.

## Remaining data and deployment limits

- Business staff must author course descriptions and approve any concrete payment, late-arrival, walk-in, preparation, fee, or refund policy. Until then, the assistant explicitly says these policies are unpublished.
- Exact therapist shift calendars are not presented publicly. The chatbot reports available starts instead. A public shift policy and API contract are needed if full working schedules should be shown.
- Addresses support location questions. Distance or nearest-branch answers require authoritative coordinates and a user location.
- The intent matrix and FAQ holdout are small, curated local evaluations. Broader paraphrase and production traffic measurement should precede a general accuracy or latency claim.
