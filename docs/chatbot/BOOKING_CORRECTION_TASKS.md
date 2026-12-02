# Conversation correction gap analysis and task tracker

Updated: 2026-12-02. This extends the existing technical audit and information assistant roadmap. The live chat endpoint and Flask HTTP tools remain the implementation seams.

| Gap | Observed cause | Incremental task | Evidence required |
| --- | --- | --- | --- |
| Information versus booking | Inquiry routing exists, but some Vietnamese service questions and branch references fall through to phase selection. | BC-01: route explicit inquiries before step replies without mutating the booking draft. | Multi-turn branch catalog, price, and interruption tests. |
| Global corrections | Revision handling is tied to English phrases and current phase; it clears a branch or course before resolving the replacement. | BC-02: classify explicit draft corrections separately, resolve against current Flask catalogs, and ask for only missing values. | Branch, course, date, time, guests, duration, and staff tests at several phases. |
| Unsafe draft confirmation | Unparsed or failed changes can leave an old pending create action available for a later “yes.” | BC-03: block confirmation after an unfulfilled correction; preserve the previous draft on failed catalog or availability checks, then show a fresh complete summary. | Failure and retry tests asserting zero incorrect create calls. |
| Language | Booking replies use a finite English-to-Vietnamese template map, with uncovered error and correction paths. | BC-04: add Vietnamese responses for correction and error paths; retain catalog names. | Vietnamese/English turn tests. |
| Regression evidence | Existing tests cover generic English corrections and read-only inquiries separately. | BC-05: add complete conversation cases and run chatbot plus relevant Flask tests. | Recorded commands, counts, and remaining limits. |

## Progress

- [x] BC-01 — Information routing and branch catalog inquiry. Vietnamese catalog questions now reach the read-only inquiry handler even when they mention a branch and price; an active booking draft is unchanged.
- [x] BC-02 — Global booking draft corrections. Explicit edits are routed before step replies for branch, service, date, time, guests, duration and therapist preference. The selected branch and service are resolved against fresh Flask responses. Missing values remain pending in the saved state.
- [x] BC-03 — Confirmation and failure safeguards. Corrections invalidate old create confirmations, recheck availability, rebuild service price options, clear single-guest therapist preferences on group changes, and retain prior details on tool failure. The latest requested field, value and outcome are persisted separately from the draft.
- [x] BC-04 — Language consistency for covered corrections. Vietnamese branch, course, date, inquiry and follow-up replies use Vietnamese while preserving catalog names; English switches are supported in the same session.
- [x] BC-05 — Multi-turn regression and verification. The endpoint suite exercises the original December 3/4 failure and the correction, inquiry, API failure and group paths. Existing idempotency and write confirmation tests remain green.

The public test seam is `ChatEndpoint.process_message` with HTTP tool responses substituted at the tool boundary. The user requested multi-turn conversation tests; this exercises routing, persisted session state, and the create confirmation gate together.

## Architecture audit and root causes

| Component | Finding |
| --- | --- |
| `ConversationPhase` and step replies | A phase describes the next expected answer; it should not decide whether a message is a global correction. Previously a Vietnamese correction could fall through to the current step's parser. |
| Intent and NLU | The live endpoint uses deterministic intent routing. `IntentExtractor` supplies bounded slot suggestions; `Planner` is initialized but does not direct these booking writes. The Vietnamese canonicalizer prepended an existing-booking intent to “Đổi giờ,” sending a draft edit to booking management. |
| Tool choice | Existing `searchShops`, `searchCourses` and `searchAvailableSlots` tools already supply the authoritative data. The correction route uses them; no second availability or booking business rules were added. |
| Redis persistence | `ConversationState` and history are saved after each turn. An unresolved correction and the latest change outcome are now saved there, separate from `InformationContext` and the selected booking fields. Session locking and create idempotency remain in the existing endpoint. |
| Confirmation | A pending create action could survive a failed or unparsed edit and later accept “yes.” The correction route now invalidates it, and a fresh availability check and complete summary precede the next create. |

The test-first loop caught two additional stale-data bugs: changing duration kept the previous course price option, and changing guest count kept a specific therapist preference. Both now clear derived selections before Flask is asked again.

## Verification

- `venv/bin/python -m pytest -q chatbot/tests --disable-warnings -p no:cacheprovider --tb=short` — **459 passed** after the final code change.
- `PYTHONPATH=.. ../venv/bin/python -m pytest -q tests --disable-warnings -p no:cacheprovider --tb=short` from `spa-booking-api` — **138 passed, 9 skipped**.

## Limits and manual checks

- These are local endpoint tests with substituted HTTP tool responses. A deployed Redis + Flask conversation and actual business catalog should be checked manually; availability remains provisional until Flask accepts the create request.
- Vietnamese localization is template based. The covered correction and inquiry paths are verified; untested error wording may still need translation.
- Branch-only input is treated as a branch change when it matches a returned name or unique location suffix. Ambiguous brand-only names ask for clarification.
- Confirmed reservation management still follows the existing Flask modification contract. This correction work handles the unsubmitted booking draft; changing a confirmed reservation's branch, service, guest count or therapist requires a separate supported Flask contract.
- Test manually: ask for Bến Thành services during a partly completed booking; change to Thảo Điền and inspect its live prices; request December 4 after December 3 was offered; change a single-guest therapist booking to a group; retry an unavailable time and confirm the final summary shows the intended details before accepting.
