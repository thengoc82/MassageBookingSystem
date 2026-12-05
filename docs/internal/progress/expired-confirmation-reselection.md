# Expired confirmation and time reselection — 2026-12-03

## Root causes

- `ConversationState.pending_confirmation_expired()` applies a five-minute limit to a pending `createBooking` confirmation. It does not expire the booking draft or Redis session. The confirmation handler previously removed the pending action and asked for a new time without clearing stale availability or checking whether the saved time remained available.
- The slot reply handler interpreted a bare “yes” as selection of the sole suggested alternative. This moved the draft to a time the customer had not chosen.
- `choices_for_state()` emitted the same same-day slot from both `suggested_slot_times` and `suggested_slots`; the latter carried a date-and-time label. The frontend rendered both labels and repeated the date inside suggestion buttons.
- The time extractor did not recognize “noon” and treated “5 giờ chiều” as 05:00. A prefixed expiration message also bypassed the Vietnamese booking-summary formatter, leaving part of the renewed confirmation in English.

## Implemented behavior

- Expiration invalidates only the pending create confirmation and availability snapshot. The saved branch, services, duration, date, guests, therapist preference, and phone remain in the draft. The chatbot checks the saved time through Flask and prepares a new confirmation with a new idempotency key if it is still free. The customer must confirm the renewed summary before creation.
- If the saved or requested time is unavailable, Flask-sourced alternatives are offered as choices. The requested time remains unselected; progress reports `stage=time`, `missing=[time]`, and `requires_confirmation=false`. Text and typed UI choices recheck Flask and update the same draft.
- Time options are deduplicated by date and start time. Buttons display only the time. The current date stays in the summary; a different date appears once above its time group. The progress summary labels saved fields as retained while awaiting a time and identifies a checked time when confirmation is ready.
- English and Vietnamese time expressions and expiration/clarification/confirmation messages follow the saved conversation language.

## Regression coverage

| Scenario | Evidence |
|---|---|
| Expired valid confirmation retains details, rechecks Flask, issues a fresh key, and requires another confirmation | `test_expired_confirmation_rechecks_valid_draft_and_requires_fresh_yes`, `test_expired_confirmation_rechecks_before_create` |
| Declining an expired confirmation keeps the draft without creating or renewing | `test_declining_expired_confirmation_keeps_draft_without_renewing` |
| Therapist preference survives expiration | `test_expiration_keeps_selected_therapist_preference` |
| Unavailable time shows alternatives without selecting them; progress and summary stay aligned | `test_expired_unavailable_slot_preserves_details_and_requires_selection`, `test_yes_does_not_choose_the_only_suggested_time` |
| Text and UI selection recheck Flask and update the draft | `test_expired_unavailable_slot_preserves_details_and_requires_selection`, `test_ui_time_choice_from_suggestions_rechecks_and_updates_shared_draft`, `test_single_suggestion_is_rechecked_before_it_is_offered` |
| `12pm`, `12 PM`, `noon`, `12 giờ trưa`, `5pm`, `5 giờ chiều` | `test_time_reply_normalizes_and_checks_flask` |
| Same-day option appears once; cross-day date appears once; button sends typed slot | `test_same_day_slot_suggestions_are_one_time_only_choice`, `ChatWindow` duplicate and cross-day tests |
| Final create uses the fresh idempotency key and the latest validated selected time | `test_expired_confirmation_rechecks_valid_draft_and_requires_fresh_yes`, `test_expired_unavailable_slot_preserves_details_and_requires_selection` |
| Vietnamese expiration, suggestions, and renewed summary | `test_expired_unavailable_slot_preserves_details_and_requires_selection`, `test_expired_confirmation_rechecks_valid_draft_and_requires_fresh_yes` |

The focused tests were added before the implementation changes and failed on the reported behaviors, including expired-confirmation recovery, premature suggestion selection, noon and Vietnamese afternoon parsing, and duplicate time options.

## Verification

- `venv/bin/python -m pytest -q chatbot/tests --tb=short --disable-warnings -p no:cacheprovider`: **562 passed**.
- From `spa-booking-api`, `PYTHONPATH=.. ../venv/bin/python -m pytest -q tests --tb=short --disable-warnings -p no:cacheprovider`: **141 passed, 9 skipped**. The chatbot booking contract subset was **9 passed, 2 skipped**.
- From `spa-booking-frontend`, `npm test -- --runInBand`: **24 suites, 120 tests passed**.
- From `spa-booking-frontend`, `npx tsc --noEmit`: **passed**.
- `git diff --check`: **passed**.

The Python test process prints a `mirakuru`/`psutil` atexit `PermissionError` under the macOS sandbox after pytest reports success; it does not change the test exit code. The skipped Flask cases retain their existing environment gates.

## Remaining limitation

No new live browser run with Redis, FastAPI, Flask, and a real browser was completed for this follow-up. The automated endpoint, Flask API, and component layers are covered; TA-27 tracks full-stack acceptance.
