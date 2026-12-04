# Interactive booking choices: audit and implementation

Updated: 2026-12-03.

## Existing contracts and gap

`POST /chat` accepted `{session_id, user_id?, locale?, message}` and returned `{success, message, session_id, phase, data?, error?, booking_progress?}`. `useChat.ts` sent only text. The time suggestion and confirmation buttons also sent text. The booking draft, pending write, and pending inquiry already lived in Redis `ConversationState`; Flask remained the source of shops, branch courses, prices, slots, and final booking validation. The missing part was a typed way to select an offered option and display choices beyond those two buttons.

The public shop result has `shopId`, name, address, status, and opening hours. The branch course result has `courseId`, `courseType` (`main` or `addon`), description, status, and actual `(duration, price)` pairs. Availability has a `date` in the request and `startTime` in each result. There is no persisted availability slot or pricing option entity. The booking API accepts `shopId`, selected course IDs, duration, date, start time, positive guest count, and a request UUID. It checks catalog membership and pricing, shop hours, therapist/bed capacity, available time, and staff assignment before committing. The chatbot already rechecks a selected slot and checkpoints a final create with a stable idempotency key.

Existing structured steps were shop and course search responses in `data`, nearby slot suggestions in `data.suggestions`, `booking_progress`, and the pending action. No new Flask API or database column was needed. The public API has no customer name field; the final summary therefore shows the existing phone contact (masked in the UI).

## Choice contract

`POST /chat` now requires exactly one of `message` or `choice`. A choice is a discriminated object:

| Type | Submitted fields | Existing source |
| --- | --- | --- |
| `branch` | `branchId` | `shopId` |
| `service` | `courseId`, `duration` | branch catalog |
| `date` | `date` | dates in Flask suggested slots |
| `time` | `date`, `startTime` | Flask availability |
| `guests` | `numberOfPeople` | positive guest-count rule |
| `confirmation` | `action`: `confirm`, `change`, `cancel` | pending create action |

Responses add optional `choices` with the type, display label, relevant IDs, descriptions, published prices, hours, and selected state. Branch IDs and service IDs are resolved against a fresh Flask read before the answer enters the existing dialogue router. A clicked time is rechecked against Flask for the current shop, courses, duration, date, guests, and staff preference. The normal slot and final confirmation paths perform their existing checks again. Invalid choices leave the booking draft and phase in place; stale current-day times refresh the offered options. A click at the wrong step is rejected. Information-only branch clarification resumes the pending read intent.

Service cards show only main services at the selected branch and their published duration/price pairs; add-ons remain available through the existing text flow. Guest buttons show 1–4, while text supports any positive count permitted by the backend. When guest count is selected before time, the UI can show available times for that group. Suggested future dates appear only when Flask returned suitable suggested slots. Date and time remain provisional until final confirmation.

The frontend disables controls while a request runs, guards against repeated click submissions, preserves text entry, and focuses the new choice group for keyboard use. Confirmation choices appear only for a pending create action; existing modify/cancel confirmation buttons keep their prior path. The final progress card uses the server's branch, service, duration, date, time, guest count, total price, and phone.

## Verification and limits

The local test suites include typed schema validation, branch and service IDs, stale prices and times, wrong-step choices, guest-before-time availability, bilingual mixed text/click booking journeys, duplicate confirmation rejection, an information-only branch inquiry, and frontend rendering and keyboard interaction. The local browser test forwards chat requests to the updated chatbot instance because another development process was already serving the configured `localhost:8001`; all choices, Redis state, Flask reads, and booking writes remained live. It used a copy of `demo_vi.db` at `/private/tmp/interactive_choices.db` and Redis database 12.

Results on 2026-12-03: `chatbot/tests` **515 passed**; frontend Jest **110 passed**; affected Flask tests **41 passed, 2 skipped**; TypeScript and targeted ESLint **passed**; live Chromium **3 passed** (Vietnamese booking, English booking, information-only branch). The live suite asserted exactly one new SQLite booking row per confirmed journey and zero rows for the inquiry. No new Flask API or database migration was required. Live deployment behavior beyond this local environment remains unmeasured.
