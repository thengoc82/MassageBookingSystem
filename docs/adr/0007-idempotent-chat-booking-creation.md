# Idempotent chat booking creation

**Status:** Accepted on 2026-12-01

## Context

An HTTP response can be lost after Flask commits a booking. The chat already avoids automatically retrying a timed-out POST, but a later replay of the same customer intent had no database-level identity. Therapist capacity locking prevents double assignment of one therapist, not duplicate bookings when another therapist remains free. Booking codes can also collide because they contain a four-digit random suffix.

## Decision

- The chatbot generates a UUID `idempotencyKey` when it prepares the final booking confirmation and keeps it in the persisted pending action. The same pending request can be replayed with the same key after a lost response or chatbot restart.
- Flask accepts the optional key to preserve existing web requests. It stores the key, a SHA-256 fingerprint of the normalized request, and the original creation response on the Booking row in the same transaction as the booking and therapist assignments. The key is unique in the database.
- A replay with the same key and fingerprint returns the original creation response without rechecking current availability or repeating the POS call. Reuse with different details returns 409 `IDEMPOTENCY_CONFLICT`.
- A booking-code uniqueness collision causes a bounded retry of the creation transaction. The unique database constraint remains authoritative.

## Consequences and limits

- This protects a replay of the **same keyed create request**. It does not infer that two requests with different keys are the same customer intent.
- TA-02 subsequently added durable write checkpoints and same-key replay for create, modify, and cancel. An unknown result remains uncertain until that replay reaches a conclusive Flask outcome; management replays may require renewed phone verification.
- A web caller that omits the key receives legacy non-idempotent semantics.
- The database migration adds nullable columns so existing bookings and clients remain valid. A deployment must apply that migration before serving keyed chat requests.
