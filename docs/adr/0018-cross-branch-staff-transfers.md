# Cross-branch staff transfers

> **Status: Removed / Superseded.** The `transfer_service.py` module, `/api/admin/staff-transfers` endpoints, and `/admin/transfers` UI have been removed from the active implementation. Only the `StaffTransfer` model (`staff_transfers` table) remains in the database migrations.

## Context

A branch can have free beds but no free therapist while another branch has idle staff. Therapists belong to one branch, and availability was computed per branch only.

## Decision

- A `staff_transfers` row lends one therapist to another branch for one service window on one date. Status is `pending`, `approved`, `rejected` or `cancelled`; `expired` is derived.
- The system suggests therapists from other branches who are active, qualified for the course, on shift for the service **plus 45 minutes of travel before and after**, free of bookings in that padded window at any branch, and not already lent out then.
- A manager (admin) requests a transfer, which **holds** the therapist for 30 minutes: the home branch stops offering them for the padded window, but the destination does not offer them yet. The manager then approves or rejects. An unanswered hold lapses on its own (`hold_expires_at`), nothing needs a clean-up job. Approving after a lapse re-checks that the therapist is still free.
- Once approved, `TherapistService._available_therapist_ids` treats the visitor as a normal therapist at the destination for the lent window, and as unavailable at home for the padded window. Booking, slot counts and bed checks then work unchanged.
- An approved transfer cannot be cancelled while a booking at the destination uses the therapist (`TRANSFER_IN_USE`).
- Staff do not get their own accounts for this; everything is done in `/admin/transfers`. The 45 minute travel time and 30 minute hold are constants in `transfer_service.py`.
