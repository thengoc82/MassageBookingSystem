# Chat booking lifecycle verification

Date: 2026-12-02.

## Root cause and change

The successful create path left the full draft and booking code in `booking_context`, set phase `booking_complete`, then returned `booking_progress.active: true`. Redis saved that state. The chat widget remains mounted while hidden, and the hook also retained the last progress value if a response omitted one. A later FAQ or service inquiry could therefore leave the confirmed booking in the active progress card.

The create and uncertain-write reconciliation paths now store a small `completed_booking` reference and clear the active draft only after Flask confirms the booking. Old completed session payloads migrate on read without deleting conversation history. Explicit prior-booking lookup and modification go through phone verification and Flask lookup. The browser replaces its progress value on every successful response and renders only active progress. Unfinished drafts remain resumable.

## Verification

- Red reproduction: `venv/bin/python -m pytest -q chatbot/tests/test_customer_experience.py -k completed_booking_is_not_active_during_later_faq` failed on `booking_progress.active is True` before the fix and passed after it.
- `venv/bin/python -m pytest -q chatbot/tests --disable-warnings -p no:cacheprovider` — **484 passed**.
- `PYTHONPATH=.. ../venv/bin/python -m pytest -q tests/test_booking_idempotency.py tests/test_booking_access.py tests/test_chatbot_booking_contract.py --disable-warnings -p no:cacheprovider` in `spa-booking-api` — **26 passed, 2 skipped** (live Redis cases require explicit opt-in).
- `TA12_REDIS_FLASK=1 PYTHONPATH=.. ../venv/bin/python -m pytest -q tests/test_chatbot_booking_contract.py -k 'real_redis_state or exact_shinjuku' --disable-warnings -p no:cacheprovider` in `spa-booking-api` — **3 passed** against local Redis and Flask. The real Redis case was rerun after adding a check that deleting the chat session leaves the Flask booking intact — **1 passed**.
- `npm test -- --runInBand` in `spa-booking-frontend` — **106 passed** across 24 suites.
- `./node_modules/.bin/tsc --noEmit` in `spa-booking-frontend` — passed.

The backend tests cover FAQ and recommendation after confirmation, reopen of completed and unfinished sessions, a clean new draft, phone-verified previous-booking lookup and modification, legacy completed-session migration, and no second create from a repeated confirmation. Frontend tests cover clearing progress from inactive or absent server state, preserving mounted chat state on close and reopen, and hiding the completed booking card while retaining the confirmation message.

The sandboxed pytest process emits a `mirakuru`/`psutil` `PermissionError` during interpreter shutdown after test results are reported; test exit status is zero. The live contract tests confirm Redis persistence and Flask records, while the frontend checks run in Jest. A full browser-to-Flask deployment run was not performed.
