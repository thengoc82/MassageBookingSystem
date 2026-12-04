# Booking draft modification state — 2026-12-03

## Scope and causes

This follow-up covers edits to an unfinished chat booking after **Change details**. A phone-verified edit of an already created Flask booking is a separate flow with a narrower PATCH contract.

| Reported symptom | Cause found | Change |
| --- | --- | --- |
| Staff choice sometimes jumped to confirmation without an explicit applied edit | The draft handler cleared `awaiting_draft_change` as soon as it opened staff choices. The next answer used the ordinary staff flow, which could immediately prepare confirmation because the phone was already saved. | Retain the therapist target through the answer, save the new preference, recheck Flask slots, then prepare a fresh summary only when the current time is compatible. |
| “Nhân viên nữ” and similar replies were not understood | The staff parser accepted short gender words but not the displayed Vietnamese field plus gender phrase. | Parse field-prefixed gender and any-staff phrases; resolve names against therapist records from the Flask slot response. |
| “nhân viên” routed toward time availability | A bare field label was not treated as a modification target. The generic classifier's staff and availability rules could then take the turn. | Resolve field labels within draft edit mode before generic intent routing. |
| “dịch vụ” returned the old summary | The bare label did not reopen the service selection step, and the saved phone could trigger confirmation on the normal continuation path. | Reopen Flask-derived service choices, hold the pending create, and apply the chosen catalog option before rechecking dependent availability. |
| Vietnamese and English replies mixed | Progress controls sent English commands even while the site was in Vietnamese, allowing language detection to switch the chat session. Some new error texts had no Vietnamese mapping. | Send commands in the interface locale and translate new edit and stale-state responses. |
| Stale or incomplete edits could be submitted | The create gate checked phase and a pending action, without comparing the pending payload against the latest draft. | Reject a pending create that differs from saved shop, service, add-ons, date, time, guest count, staff preference, contact, duration, or price. Flask still validates the actual create. |

The deterministic chat endpoint owns routing and draft state. The planner does not perform this booking flow, and the tool orchestrator still executes only an explicitly confirmed pending write. Flask catalog, slot, and booking endpoints remain the sources of business facts and final validation.

## Automated evidence

- `venv/bin/python -m pytest -q chatbot/tests --disable-warnings -p no:cacheprovider` — **550 passed**. The new modification module has **18 passing cases**, including staff gender, any staff, named staff, incompatible time, failed availability checks, service choice and repricing, dependent staff revalidation, sequential edits, Vietnamese replies, incomplete confirmation, cancellation, and stale pending payloads.
- `PYTHONPATH=.. ../venv/bin/python -m pytest -q tests/test_chatbot_booking_contract.py tests/test_booking_create_validation.py tests/test_booking_update.py --disable-warnings -p no:cacheprovider` from `spa-booking-api` — **54 passed, 2 skipped**. The added chat-to-Flask test changes service and staff before creating exactly one booking with the new course, duration, price, and female preference. The skipped cases require an isolated Redis server.
- `npm test -- --runInBand components/chatbot/__tests__/ChatWindow.test.tsx` from `spa-booking-frontend` — **16 passed**.
- `./node_modules/.bin/tsc --noEmit` from `spa-booking-frontend` — passed.

Pytest exits successfully but the local `mirakuru` atexit hook prints a `psutil` macOS sandbox `PermissionError` after results are reported. It did not change the pytest exit status.

## Manual full-stack scenarios

1. Start a Vietnamese one-person booking, choose a branch, service, date, time, any staff, and phone. At the summary, choose **Đổi thông tin**, then **nhân viên**, then **Nhân viên nữ**. Verify the same time and phone remain, the refreshed summary says female staff in Vietnamese, and no booking exists before final confirmation.
2. Repeat with **Nhân viên nam**, **Bất kỳ nhân viên nào**, and a listed staff name. Verify each preference appears in the latest summary and the final booking reflects it.
3. Make the current time unavailable for the chosen gender or staff member. Verify the chatbot offers Flask-returned times; select one and review the new summary before confirming.
4. From the summary, choose **Đổi thông tin** then **dịch vụ**. Select another main service and duration card. Verify its published price, date, branch, guest count, and phone in progress; verify time and staff compatibility are rechecked.
5. Change service, then staff, then date, guest count, time, and contact in one draft. Attempt to confirm during each unfinished choice. Verify no POST occurs until a complete new summary is explicitly confirmed; verify the single POST contains only the latest details.
6. Repeat the flow in English and test both typed answers and cards. Keep the browser language in Vietnamese during the Vietnamese run and confirm that prompts and errors remain Vietnamese.

## Remaining constraints

- No new live browser plus Redis run was completed for this follow-up; TA-23 tracks it. Endpoint and chat-to-Flask integration tests cover the backend behavior, while component tests cover localized UI commands.
- Flask's public slot response is provisional. Final booking creation rechecks capacity, shifts, beds, course options, and therapist compatibility. A concurrent reservation can still force a new time choice.
- Phone-verified edits of an already created booking cannot change branch, guest count, or phone through Flask PATCH. The broader seven-field flow here edits the unfinished draft.
