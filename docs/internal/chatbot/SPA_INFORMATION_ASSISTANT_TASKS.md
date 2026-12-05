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

- Vietnamese demo course descriptions now have seed copy; business staff should review it before production use. They must also approve any concrete payment, late-arrival, walk-in, preparation, fee, or refund policy. Until then, the assistant explicitly says these policies are unpublished.
- Exact therapist shift calendars are not presented publicly. The chatbot reports available starts instead. A public shift policy and API contract are needed if full working schedules should be shown.
- Addresses support location questions. Distance or nearest-branch answers require authoritative coordinates and a user location.
- The intent matrix and FAQ holdout are small, curated local evaluations. Broader paraphrase and production traffic measurement should precede a general accuracy or latency claim.

## Follow-up: concise prices and grounded recommendations (2026-12-02)

| Task | Result | Status |
| --- | --- | --- |
| **IA-06 — Intent-sized service answers** | The read-only catalog route now renders service names, branch-level starting prices, a selected service's durations, an exact duration price, descriptions, add-ons, or a comparison table according to the question. Starting prices use the public Flask options and share the booking route's option validator. An unknown branch is clarified. The chat widget styles and scrolls Markdown tables. | [x] Verified by six literal Vietnamese questions, follow-up tests, and frontend checks. |
| **IA-07 — Branch paraphrases and context** | Vietnamese and English branch synonyms route to the same inquiry. Listed service names and recommendation results can be selected on later turns. An optional LLM classifier handles otherwise unknown read-only inquiries when configured; its result is restricted to inquiry intents. | [x] Verified with endpoint and classifier tests; no live LLM accuracy claim. |
| **IA-08 — Grounded suggestions and fallback** | Suggestions use only the active branch's public catalog, matching preferences against published names and descriptions. Missing descriptions are disclosed, medical claims are excluded, and ambiguous preferences trigger a clarification. An explicit “book it” after a single suggestion rechecks the branch and service through the existing booking flow; ambiguous service choices are clarified. Unknown requests receive a context-specific question while preserving the booking draft. | [x] Verified with branch, missing-description, medical-claim, recommendation-to-booking, and booking-state tests. |

**Data audit before IA-09:** The local `spa-booking-api/instance/demo_vi.db` had **21 courses across 3 branches (7 each), with 0 authored course descriptions**. The public `/shops/<shop_id>/courses` API exposed `description` only when authored; the admin course API accepted it. Until descriptions existed, the assistant could match an explicit service name and clarify unsupported comfort preferences.

**Verification:** `venv/bin/python -m pytest -q chatbot/tests --disable-warnings -p no:cacheprovider` from the repository root — **476 passed**; `PYTHONPATH=.. ../venv/bin/python -m pytest -q tests/test_service_discovery.py tests/test_chatbot_booking_contract.py --disable-warnings -p no:cacheprovider` from `spa-booking-api` — **12 passed, 2 skipped**; `npm test -- --runInBand components/chatbot/__tests__/ChatMessage.test.tsx` — **3 passed**; `./node_modules/.bin/tsc --noEmit` — **passed**. A direct `react-markdown` + `remark-gfm` server render confirmed that the emitted pricing format produces a `<table>`. Frontend commands ran from `spa-booking-frontend`. Tests use the branch-specific in-memory catalog in `test_information_assistant.py`, including missing-description and unsafe-description variants. The semantic fallback is tested with a mocked classifier; its live model accuracy and latency remain unmeasured.

## IA-09 — Service descriptions and contextual recommendations (2026-12-02)

| Task | Result | Status |
| --- | --- | --- |
| Audit data and API | Existing nullable `courses.description` and public Flask endpoint are the source of truth. RAG is not involved in service recommendations. The demo database had 21 blank descriptions; the older development database had five courses at one branch and needed the existing migration. | [x] |
| Populate seed data | Added Vietnamese copy for all nine demo service names and all five legacy development service names. Seeds fill missing descriptions and preserve edited copy and service IDs. Migrated and seeded local databases: demo **21/21** described across three branches; development **10/10** described across two branches. | [x] |
| Recommendation behavior | Match customer preferences against branch catalog names and descriptions, prefer a full-body service for broad relaxation, narrow massage requests to massage services, retain the request when asking for a branch, and advise professional care for persistent or severe pain. Recommendations remain read-only and include Flask duration and price options. | [x] |
| Contract and tests | Added optional `description` to the chatbot JSON schema. Added seed, API, six bilingual recommendation example, branch follow-up, and severe-pain tests. | [x] `chatbot/tests`: **492 passed**; API `tests`: **140 passed, 9 skipped**. |

The Vietnamese copy is conservative demo content and needs business review before being presented as approved production catalog text. No new schema migration was needed for this task; the existing `20261202_course_descriptions` migration was applied to the local development database.

## IA-10 — Multi-turn inquiry context (2026-12-03)

| Task | Result | Status |
| --- | --- | --- |
| Reproduce | Endpoint regressions caught the lost leg preference after “Đề xuất dịch vụ”, the misrouted “Bến Thành” reply, and the missed “Mở cửa mấy giờ?” intent. | [x] |
| Pending inquiry state | `InformationContext` now stores a pending read intent, missing shop slot, original question, last requested detail, and the earlier recommendation need. Selecting a branch resumes that read intent; a new booking or unrelated read intent clears the pending clarification. | [x] |
| Branch and language context | Unique short branch names such as “Bến Thành” resolve against the current Flask shop list. The selected shop remains in information state for hours, address, services, prices, pronouns, and branch changes. Short answers inherit the session language; explicit English or Vietnamese questions can switch it. | [x] |
| Persistence and booking safety | Tests cover the reported conversations, short branch replies, pending hours and prices, language changes, unrelated requests, a Redis JSON save and restore across endpoint instances, and an active booking draft remaining unchanged by information questions. | [x] Chatbot suite: **501 passed** after final verification. |

Read-only information requests are handled by `ChatEndpoint` and `InformationAssistant` before the booking planner or write orchestrator. The planner and orchestrator required no change; the defect was in inquiry classification and state resolution at that boundary.

## Interactive booking choices (2026-12-03)

Audit, contract, identifiers, validation, and limitations: [interactive booking choices](../progress/interactive-booking-choices.md). The choice contract decision is [ADR 0009](../adr/0009-typed-chat-booking-choices.md).

| Task | Result | Status |
| --- | --- | --- |
| Audit chat and Flask contracts | Recorded existing request/response shapes, branch/course/duration/slot identifiers, structured responses, Flask validation, and missing capabilities. | [x] |
| Typed choice request/response | Discriminated, mutually exclusive `choice` and `message` requests; optional server-derived response choices. | [x] |
| Branch and service controls | Branch IDs resume booking or a pending inquiry; main-service cards use branch catalog IDs and published duration/price pairs. | [x] |
| Date, time, and guest controls | Flask-suggested dates, validated time options, and guest count buttons; text remains available. | [x] |
| Validation and Redis state | Fresh branch/course/slot reads, wrong-step and stale rejection, saved draft only after validation. | [x] |
| Final confirmation | Complete server-derived progress summary and confirm/change/cancel choices; existing checkpoint and Flask idempotency guard the write. | [x] |
| Accessibility and regression tests | Responsive cards, selected/loading/error states, keyboard focus, bilingual mocked end-to-end chat journeys and an information-only inquiry. | [x] |
| Live browser-to-Redis-to-Flask acceptance | Chromium passed Vietnamese and English mixed-turn bookings and an information-only branch inquiry against a disposable SQLite database. Row counts increased by exactly one for each confirmed booking and zero for the inquiry. | [x] |

## Compact service selection and add-ons (2026-12-04)

| Task | Result | Status |
| --- | --- | --- |
| Compact service picker | Primary and add-on options use short one-line summaries, small duration-price buttons, and expandable full descriptions. Add-ons are visible but disabled until a primary service is chosen. Mobile and desktop browser measurements check card height and horizontal overflow. | [x] |
| Shared add-on selection | Typed add/remove choices and Vietnamese/English text update the saved conversation draft; selected add-ons and totals return in booking progress. | [x] |
| Booking validation | Combined duration and all course IDs are sent to Flask availability; final `services`, `addOns`, and `selectedCourses` include every guest and selected option. Flask rejects duration mismatches and checks course qualifications. | [x] |
| Regression coverage | Chat choice, text, payload, Flask create/availability, hook synchronization, component interaction, and responsive browser tests added. | [x] |

Verification: `venv/bin/python -m pytest chatbot/tests -q --disable-warnings -p no:cacheprovider` — 569 passed; `PYTHONPATH=.. ../venv/bin/python -m pytest tests -q --disable-warnings -p no:cacheprovider` in `spa-booking-api` — 142 passed, 9 skipped; `npm test -- --runInBand` in `spa-booking-frontend` — 123 passed; `npx tsc --noEmit` and targeted ESLint — passed; `npx playwright test e2e/service-selection-compact.spec.ts --reporter=line` against the local Next.js server with mocked chat choices — 2 passed at 390px and 1280px. The browser test does not exercise a live Redis-backed chatbot session.

## Unified service confirmation and detail rendering (2026-12-04)

| Task | Result | Status |
| --- | --- | --- |
| Service step | The saved booking draft keeps the progress indicator on service while the customer changes the primary or optional add-ons. A typed or text confirmation rechecks Flask catalog options before asking for a date. | [x] |
| Shared state | Service buttons and text update the same `selected_course_options`; the new confirmation choice is a control over that draft. No browser-side service selection state was added. | [x] |
| Detail layout | Compact cards render the authored full catalog description in an expanding block, or the catalog short description when no full description exists. The expanded text now flows below the title with natural wrapping and spacing. | [x] |
| Backend review | Flask already supports zero to many add-ons per guest, identical group selections, summed duration, therapist qualification and availability for all selected course IDs, and catalog-validated options. No Flask contract change was needed. | [x] |
| Regression checks | Chat choice, stale catalog, Flask booking contract, React, and responsive browser checks cover service confirmation, optional add-ons, pricing, duration, payload, and description layout. | [x] |

Verification: `venv/bin/python -m pytest chatbot/tests -q --disable-warnings -p no:cacheprovider` — **573 passed**; `PYTHONPATH=.. ../venv/bin/python -m pytest tests -q --disable-warnings -p no:cacheprovider` in `spa-booking-api` — **142 passed, 9 skipped**; `npm test -- --runInBand` in `spa-booking-frontend` — **123 passed**; `./node_modules/.bin/tsc --noEmit` and targeted ESLint — **passed**; `PLAYWRIGHT_BASE_URL=http://127.0.0.1:3000 ./node_modules/.bin/playwright test e2e/service-selection-compact.spec.ts --reporter=line` — **4 passed** at 390px and 1280px. Browser responses were mocked; the Flask booking contract was tested separately. Nine Flask tests require optional external services or environment configuration and remained skipped.

## Service catalog visibility after confirmation (2026-12-04)

| Check | Result | Status |
|---|---|---|
| Workflow visibility | The saved service step is the sole condition for offering and rendering primary services, add-ons, and the service confirmation action. Date, time, therapist, contact, and booking confirmation steps do not expose those controls; selected services remain in the progress summary. | [x] |
| Reopen and reconfirm | “Đổi” in the service summary and chat commands such as “change service” and “đổi dịch vụ” reopen the same selected draft and current Flask catalog. Confirming again closes the picker and advances to the next step. A prior requested time and therapist preference remain provisional and are rechecked against Flask. | [x] |
| Regression coverage | Server choice and session tests cover all later phases, text and UI reopen paths, retained add-ons, and reconfirmation. React tests reject stale catalog choices in later progress stages; responsive browser tests cover close, reopen, summary retention, and close again. | [x] |

Verification: chatbot **580 passed**; Flask **142 passed, 9 skipped**; frontend Jest **129 passed**; `npx tsc --noEmit --pretty false` and targeted ESLint **passed**; responsive Playwright **4 passed** at 390px and 1280px. The browser test uses mocked chat responses; backend session behavior and Flask booking contracts were exercised separately.
