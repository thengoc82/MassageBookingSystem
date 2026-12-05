# Task 01 — Validate booking creation

**Status:** Completed on 2026-11-26

**Code commit:** `5d9a027` (`fix(booking): validate booking creation against shop and courses`), pushed to `origin/main`

## What was implemented

`POST /api/bookings` now validates booking data in `BookingService.create` before it creates a customer or booking. It requires a JSON object and a nonempty phone number; checks positive integer shop ID, duration, and guest count; parses the date and time; rejects past dates using the backend's UTC date; and requires an open shop and an appointment that ends within the same day's opening hours.

Course validation requires every guest to receive the same sequence of at least one main course and the same add-ons. Each course must exist, be active, belong to the selected shop, and have the correct `main` or `addon` type. Selected durations must sum to the reserved duration. Supplied `selectedCourses` duration and price pairs must match the current catalog. The existing `courseId` fallback remains available when `services` is absent or empty. A single selected course can use the reserved duration to identify its catalog option; courses with one option need no explicit `selectedCourses` entry.

Single-guest assignment now checks shift coverage for a specifically requested therapist. The existing gender and automatic selectors inspect candidates until they find one with a covering shift and no overlapping booking; automatic assignment fails with `SLOT_UNAVAILABLE` when none qualifies. Group bookings reject specific or gender therapist preferences. Group assignment still uses `random.sample` over available therapists.

## Files changed in the code commit

| File | Change |
| --- | --- |
| `spa-booking-api/app/services/booking_service.py` | Added create-time request, shop, course, and preference validation; checked shift coverage across assignment paths; kept the existing booking response. |
| `spa-booking-api/app/models/course.py` | Made legacy `get_durations()` retain a catalog option priced at zero. |
| `spa-booking-api/tests/test_booking_create_validation.py` | Added request-level tests for invalid fields, shop hours, shifts, course ownership/type/status, stale price, the `courseId` fallback, and multi-main/group/add-on creation. |
| `spa-booking-api/tests/test_booking_flow.py` | Replaced fixed past dates with future dates so existing booking and availability tests remain meaningful. |
| `docs/CONTEXT.md` | Recorded the preserved multi-main-course rule, create-time constraints, and the outstanding concurrency guarantee. |
| `docs/REST_API_Specification.md` | Corrected the create-booking field rules and documented current validation and error codes. |

No route, database schema, migration, frontend, or chatbot file changed in Task 1.

## Architectural decisions

- Booking creation rules stay in `BookingService` so the existing web and chatbot callers share one authoritative check. The public route still delegates to that service.
- Preserve the existing behavior of one or more main courses per guest. The thesis report's “exactly one main course” statement conflicts with the implemented flow and the canonical domain document; Task 1 follows the implemented flow.
- Preserve optimistic availability and the existing `POST /api/bookings` request and success-response shapes. Task 1 checks availability at creation but does not claim atomic protection against concurrent requests.
- Use the existing course catalog as the source for selected duration and price validation. Keep `selectedCourses` optional when the catalog option is unambiguous.

## API behavior

The endpoint remains `POST /api/bookings`, and successful requests still return HTTP 201 with the existing `success`, `data.bookingId`, `data.bookingCode`, `data.status`, and therapist assignment fields. `numberOfPeople` still defaults to one; `courseId` still supplies the main course when `services` is omitted or empty.

The endpoint now rejects invalid fields, service selections, and group preferences with HTTP 400 `VALIDATION_ERROR`; a missing shop or course with HTTP 404 `RESOURCE_NOT_FOUND`; a closed shop or out-of-hours booking with HTTP 422 `SHOP_CLOSED`; and an unavailable therapist with HTTP 422 `SLOT_UNAVAILABLE` or `INSUFFICIENT_THERAPISTS`. The existing NG List rejection remains HTTP 422 `CUSTOMER_BLOCKED`. These stricter checks can reject payloads the old service accepted despite violating booking rules.

## Verification

Ran `venv/bin/python -m pytest -q -p no:cacheprovider tests` from `spa-booking-api`: **27 passed, 3 warnings**. The warnings were an environment LibreSSL warning and existing SQLAlchemy `Query.get()` warnings in `slot_service.py`. `git diff --check` also passed before the code commit. No concurrent-request test or live deployment test was run.

## Remaining issues

- **Task 2:** SQLite does not provide the row-level `FOR UPDATE SKIP LOCKED` guarantee described by ADR 0002. Group selection does not lock assigned therapist rows and is random rather than least-loaded. A concurrent booking test and a database-appropriate transaction strategy are still needed.
- **Task 2:** `TherapistService.count_available_capacity` subtracts overlapping booking rows rather than counting occupied therapist assignments, and `_count_active_therapists` counts shift rows. Group bookings and multiple shifts can therefore overstate capacity.
- The backend compares booking dates to the UTC date. Shop-local timezone rules are not represented in the current model; this was not changed in Task 1.
- Booking modification and customer access control remain separate later tasks.
