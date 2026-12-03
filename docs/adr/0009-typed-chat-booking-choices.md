# ADR 0009: Typed chat booking choices

Date: 2026-12-03

## Decision

The chat endpoint accepts either natural text or one discriminated choice in each request. Choice identifiers are existing Flask IDs and date/time values. The endpoint validates the choice against the current saved step and fresh Flask data, then passes a verified answer through the existing conversation and confirmation path. Responses carry optional, server-derived choices for the active step.

## Reasons and consequences

This keeps one booking draft, one slot validation path, and one idempotent create path. It avoids parallel frontend booking logic and new identifiers for calculated availability or catalog price pairs. Choice lists are short-lived: a stale choice can be rejected and refreshed. The public API has no date suggestion endpoint for a free-standing date picker, so date buttons are limited to Flask-suggested alternatives. A customer-picked date from the chat calendar is submitted as a normal text answer or correction; it is validated by the existing conversation path and does not claim a free slot until Flask availability is checked.

One-person staff selection also uses typed choices from the available staff in the selected Flask slot. Buttons for no preference, available genders, and specific staff resolve to the existing therapist reply path, which checks slot availability again. Group bookings retain automatic assignment. The selected staff name or preference is shown in booking progress; stale buttons refresh from Flask before the customer tries again.
