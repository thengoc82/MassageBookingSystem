# Admin package plans, dated staff assignments, and completed-service points

## Context

The public package catalog was compiled from constants while purchases were already stored as price snapshots. Staff transfers covered one date. Legacy payments credited Reward Points at payment, but simulated QR payments never credited them, although the booking reached `COMPLETED`.

## Decision

- Store saleable package definitions in `package_plans`. Seed the four existing offers in a migration. A purchase continues to snapshot days, price, discount, tickets, branch, course, and daily time in `membership_packages`; later plan edits and deactivation affect new purchases only. Pending purchases can change their schedule; active reservations stay intact.
- Extend `staff_transfers` with an inclusive end date, reason, and optional required course. One row defines the same daily hours for up to 31 dates. Availability and approval check each date; approved transfers alone add destination capacity. The therapist's home branch does not change.
- Credit Reward Points after payment **and** service completion, once per paid `Payment` or `PaymentAttempt`. Use partial unique ledger indexes for database enforced idempotency. Legacy redemption still occurs at payment. Package purchases and covered visits remain ineligible for points under the existing package policy.

## Consequences

Existing unserved paid bookings receive points at checkout. Previously accrued points remain in the ledger. Existing package purchases retain their original financial terms, and old one-day transfers are backfilled with their original date as the end date.
