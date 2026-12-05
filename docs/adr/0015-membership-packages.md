# Membership packages

## Context

Regular customers wanted to prepay for a block of massages at a fixed daily time. The business set the plans: 30 / 90 / 180 / 365 days of a 60-minute full-body massage, 300,000 VND per day before discount, discounts of 20 / 25 / 30 / 35%, and 1 / 5 / 15 / 40 bonus tickets.

## Decision

- A package is a `membership_packages` row bought `pending` and `active` once an admin confirms the money (manual QR/transfer/cash confirmation, like bookings, ADR 0011). Packages are always prepaid, and they do not earn Reward Points or use the member discount: the package price already is the discount.
- Each covered day is a real `Booking` with `package_id` and `package_kind = 'daily'`, created for the next 14 days when the package starts and whenever a day is released or the customer refreshes the schedule. Beds, therapists and the customer's own diary are protected by the existing booking rules; a day that cannot be booked is reported as a conflict (`CUSTOMER_OVERLAP`, `SLOT_UNAVAILABLE`) and does not fail the package. Its price is 0 and its bill shows "Covered by package".
- `skip_dates_json` lists days that do not use a session (held days and days returned by an early cancel). The end date is computed so the plan length is always the number of non-skipped days.
- A day cancelled 2 hours or more ahead is returned to the end of the term; a late cancel or a no-show uses the day. A bonus-ticket visit cancelled in time gives the ticket back.
- Used days = attended, no-show (date passed) or cancelled late. Cancelling a paid package refunds `price − used days × per-day price` (per-day price = package price / plan days), 100% if nothing was used. Bonus tickets are gifts: they never reduce the refund and are lost on cancel. Refunds go back to the original method within 7–15 working days.
- Hold: up to 60 days in total, starting after today; booked days in the range are released and the term moves out by the same number of days. A day starting within 2 hours blocks the whole hold.
- Transfer: once, to another phone number; future booked days move with it.
- Bonus tickets: one flexible 60-minute visit each, bookable on any day up to the package end date.
- Deterministic idempotency keys (`uuid5` of package, kind, date and phone) make retrying a sync safe.
