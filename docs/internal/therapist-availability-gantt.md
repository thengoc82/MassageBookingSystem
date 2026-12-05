# Therapist Availability Gantt — Implementation Summary

Feature: a dashboard grid showing each therapist as a row (name on the left) and time slots as
columns, where a green cell means that therapist is available at that time. Clicking a green cell
opens the booking form; the therapist is selected only when the dashboard preference is specific.

## Backend (spa-booking-api)

### `app/services/slot_service.py`
- `SlotService.get_available_slots(...)` gained a `show_therapists: bool` parameter (default `False`).
- When `show_therapists=True` it loads all `active` therapists for the shop once, then for every
  shop time slot (15-min steps) computes which therapists are free at that exact time via
  `TherapistService.is_available(...)`.
- Returns a dict `{ "therapists": [...], "slots": [...] }` instead of a flat slot list. Each slot
  carries `availableTherapistIds: number[]`.
- **All** shop slots are always returned (not just those meeting `number_of_people`), so the grid
  stays stable after a booking — a booked slot simply drops the therapist's id from the list.
- When `show_therapists=False` the response is unchanged (backward compatible).

### `app/blueprints/public/slots.py`
- `/shops/<id>/available-slots` now reads `show_therapists` query flag.
- If true, responds with both top-level `data` (slots) and `therapists` arrays:
  ```json
  { "success": true, "data": [...slots], "therapists": [...], "message": "Success" }
  ```
- If false, original `success_response(slots)` shape preserved.

### Tests (`tests/test_booking_flow.py`)
- Added `test_get_available_slots_with_therapists` asserting all slots returned, each with
  `availableTherapistIds` referencing valid therapist ids.

## Frontend (spa-booking-frontend)

### `types/index.ts`
- `TimeSlot.availableTherapistIds?: number[]` added.
- New `TherapistInfo { therapistId, name, gender }`.

### `components/TherapistGantt.tsx` (new)
- Client component. Fetches `/available-slots?show_therapists=true`.
- Renders: sticky left column of therapist names + horizontally scrollable grid of time-slot
  columns. Green = available, white = unavailable.
- Cell click fires `onSelectSlot(startTime, therapistId)`.

### `app/dashboard/page.tsx`
- Replaced the old single-row 24h grid with `<TherapistGantt>`.
- `handleSlotClick(time, therapistId)` routes to `/reservation` with the shop,
  date, time, duration, and guest count. It includes `therapistId` only for
  the specific-therapist preference and a gender parameter only for a
  single-guest gender preference.

### `app/reservation/page.tsx`
- Reads `therapistId` from query. If present, sets `therapistPref='specific'` and injects
  `therapistPreferenceType='specific'` + `therapistPreferenceValue=<id>` into the booking payload
  (backend locks that exact therapist). Shows a "Locked to selected therapist" badge.

## Flow
Dashboard cell click → `/reservation` with the selected slot → booking form.
For a specific-therapist preference, the therapist ID is also passed and
validated at booking creation.

## Notes / not yet done
- The dashboard now derives duration choices from the shop catalog.
- Group booking still cannot request one specific therapist.
- Removed the temporary `/debug` test page; dashboard is now the home for the Gantt.
