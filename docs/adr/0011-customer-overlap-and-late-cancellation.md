# Customer overlap check and late-cancellation tracking

## Context

Beds and therapists were already protected from double booking (ADR 0003, 0007), but nothing stopped one person from holding two overlapping bookings under the same phone, including the `+84` and `84` spellings of one number. Cancelling a booking minutes before the start looked identical to cancelling days ahead, so a no-show pattern was invisible.

## Decision

- Before assigning staff and beds, creation and edits reject a single-guest booking that overlaps another active single-guest booking on the same phone, at any branch (`CUSTOMER_OVERLAP`, HTTP 422, `details.conflictingBookingCode`). Group bookings are exempt because each guest has a separate bed.
- Cancelling stays allowed in every `Booked` state. A cancellation less than 2 hours before the start sets `bookings.late_cancel` and always sets `bookings.cancelled_at`.
- Three late cancellations by one phone within 90 days create a Customer Restriction through the existing service (`blocked_by = system`). Admins lift it through the existing restriction screens.
- The thresholds (2 hours, 3 cancellations, 90 days) are constants in `booking_service.py`.

## Consequences

- A customer who genuinely wants two single-guest appointments at the same time must book them as a group.
- The late-cancellation block is account-wide; it uses the existing NG-list behaviour rather than a softer, booking-only limit.
- Refund handling for paid bookings is out of scope here and arrives with payments.
