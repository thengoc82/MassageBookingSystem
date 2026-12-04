# ADR 0010: Simulated QR Payment with Atomic Appointment Holds

**Status:** Accepted on 2026-12-04

## Context

Bookings previously transitioned directly to `Booked` on `POST /api/bookings` without a payment step. To demonstrate a realistic booking and payment workflow for the thesis prototype without processing real money or integrating external payment gateways, the system needs temporary appointment holds before displaying an invoice and simulated QR payment page, with PostgreSQL row-level concurrency control and separate booking, hold, and payment state machines.

## Decision

- **Reserve before payment:** `POST /api/bookings` atomically validates availability, computes authoritative pricing from the Flask catalog, assigns therapists and beds, creates a `Booking` in `PENDING_PAYMENT`, creates an `AppointmentHold` in `ACTIVE` (default 10 minutes, configurable via `APPOINTMENT_HOLD_MINUTES`), and creates `PaymentAttempt` #1 in `PENDING` with a demonstration QR payload (`SIMULATED PAYMENT - NOT A REAL TRANSACTION`).
- **PostgreSQL concurrency serialization:** `BookingService.create`, `BookingService.update`, `BookingService.cancel`, and `PaymentService.process_simulated_payment` acquire a row-level lock on the `Shop` row (`SELECT ... FOR UPDATE` on PostgreSQL; `BEGIN IMMEDIATE` on SQLite) before reading or mutating capacity. Inside the locked transaction, overdue `ACTIVE` holds (`expires_at <= utc_now()`) are expired immediately before checking overlapping intervals.
- **Separate state machines:**
  - `Booking.status`: `PENDING_PAYMENT`, `CONFIRMED`, `CHECKED_IN`, `IN_SERVICE`, `COMPLETED`, `CANCELLED`, `NO_SHOW`, `EXPIRED` (legacy `Booked`, `CheckedIn`, `CheckedOut`, `Cancelled` remain supported for existing records).
  - `AppointmentHold.status`: `ACTIVE`, `CONVERTED`, `RELEASED`, `EXPIRED`.
  - `PaymentAttempt.status`: `PENDING`, `PAID`, `FAILED`, `EXPIRED`, `REFUND_PENDING`, `REFUNDED`.
- **Payment simulation & idempotency:** Payment verification, retries, and expiration checks happen solely on the Flask backend (`GET /api/bookings/<id>/payment`, `POST /api/bookings/<id>/payment/attempts`, `POST /api/bookings/<id>/payment/simulate`), authorized via a booking-scoped `paymentToken`, verified customer JWT, or admin JWT. Failed attempts keep the hold `ACTIVE` until its deadline; successful payment revalidates capacity, converts the hold to `CONVERTED`, marks the payment `PAID`, and transitions the booking to `CONFIRMED`.
- **Attendance & analytics compatibility:** `NO_SHOW` is an attendance status on `Booking`; paid no-show bookings retain `PAID` payment records. Admin analytics (`GET /api/admin/payments/analytics`) report simulated payment counts, completed service revenue, and paid no-shows separately with explicit simulated-data labeling.

## Consequences

- Competing customers requesting the same therapist or overlapping intervals serialize at the `Shop` lock; only one obtains the `ACTIVE` hold while the other receives `422 SLOT_UNAVAILABLE` / `INSUFFICIENT_THERAPISTS`.
- No real bank credentials, VietQR APIs, or external payment gateways are used.
- Availability queries ignore `PENDING_PAYMENT` bookings whose holds have passed `expires_at`, so capacity is freed immediately on expiration without relying solely on a background scheduler.
