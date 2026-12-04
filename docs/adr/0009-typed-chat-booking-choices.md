# ADR 0009: Typed chat booking choices

Date: 2026-12-03

## Decision

The chat endpoint accepts either natural text or one discriminated choice in each request. Choice identifiers are existing Flask IDs and date/time values. The endpoint validates the choice against the current saved step and fresh Flask data, then passes a verified answer through the existing conversation and confirmation path. Responses carry optional, server-derived choices for the active step.

## Reasons and consequences

This keeps one booking draft, one slot validation path, and one idempotent create path. It avoids parallel frontend booking logic and new identifiers for calculated availability or catalog price pairs. Choice lists are short-lived: a stale choice can be rejected and refreshed. The public API has no date suggestion endpoint for a free-standing date picker, so date buttons are limited to Flask-suggested alternatives. A customer-picked date from the chat calendar is submitted as a normal text answer or correction; it is validated by the existing conversation path and does not claim a free slot until Flask availability is checked.

One-person staff selection also uses typed choices from the available staff in the selected Flask slot. Buttons for no preference, available genders, and specific staff resolve to the existing therapist reply path, which checks slot availability again. Group bookings retain automatic assignment. The selected staff name or preference is shown in booking progress; stale buttons refresh from Flask before the customer tries again.

## Add-on choice extension (2026-12-04)

The server now offers a separate `addon` choice with an existing course ID, exact duration-price pair, and `add` or `remove` action. Add-ons are displayed but disabled until a primary service is chosen. The client renders primary and add-on options from these choices and never stores its own booking selection. The server rechecks added options against the current Flask catalog; removing a previously saved add-on remains possible after its catalog price changes. A primary choice made later replaces the primary while retaining still-valid add-ons. Course changes discard the previous time and staff choice, so Flask availability is checked again for the combined duration and all course IDs. The existing `services`, `addOns`, and `selectedCourses` booking request format remains unchanged.
