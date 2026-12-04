# Beds limit capacity next to therapists

## Context

Capacity used to be the number of free qualified therapists. A branch with more staff than beds could therefore show times it could not serve, and the schedule board could not tell a customer why a time was unavailable.

## Decision

- Add a `Bed` per Shop and store the bed each guest occupies on `BookingTherapist.bed_id`.
- A guest needs a free qualified therapist and a free bed for the whole appointment; slot capacity is `min(free therapists, free beds)`.
- A Shop with no active beds does not enforce the limit, so existing data keeps working until an admin sets beds up.
- Creation and edits assign the lowest free bed IDs inside the same per-shop lock as therapist assignment (ADR 0003).
- Busy failures (`SLOT_UNAVAILABLE`, `INSUFFICIENT_THERAPISTS`, `NO_BED_AVAILABLE`) include `details.suggestedSlots`, computed by `SlotService.suggest_slots`, which `GET /shops/{id}/suggest-slots` also exposes. The chatbot consumes this endpoint instead of computing availability.
- Public availability exposes anonymous busy intervals (no codes, phones, or courses) so the customer board can colour booked cells.

## Consequences

- Admins must maintain beds; forgetting to add them leaves the limit off.
- Slot queries do one extra bed lookup per slot; acceptable at this scale.
