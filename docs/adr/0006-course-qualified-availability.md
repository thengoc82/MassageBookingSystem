# Course-qualified availability

**Status:** Accepted on 2026-12-01

## Context

The customer dashboard showed open times before the customer selected a course. The slot API accepted `courseIds` but ignored them, and therapists had no course qualification records. A slot could therefore appear open for a service the eventual therapist could not perform.

## Decision

- Record explicit therapist-to-course qualifications in `therapist_courses`, including both main courses and add-ons. A new migration assigns all existing therapists to existing courses at their shop so reactivated records keep their prior behavior. Admins can narrow qualifications in the therapist screen.
- Select a main course, duration, and add-ons before querying slots. The sum of chosen option durations is the appointment duration. The booking review receives the exact catalog options chosen before the slot.
- Use the same qualification filter in the slot service and in booking creation and modification. Shift coverage and booking overlap still use the existing full appointment interval. A group needs one distinct qualified therapist for each guest.
- Keep optimistic slot responses and the existing transactional assignment described in ADR 0003. The final create rechecks qualifications and availability inside that transaction.
- Public profiles expose name, gender, optional experience, specialties, and qualified course IDs. They do not expose contact or login information.

## Consequences

New courses have no qualified therapists until an admin assigns them. Existing therapists receive qualifications through the migration. Direct database inserts used by tests must assign qualifications explicitly.
