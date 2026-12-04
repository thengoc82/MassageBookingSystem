# Loyalty points and tiers

## Context

`member_rank` existed but was never computed. The business supplied a policy with spendable points and spend-based tiers.

## Decision

- `loyalty_entries` is an append-only ledger. `earn` and `restore_redeem` rows are point lots with `remaining` and `expires_at`; `redeem` consumes lots oldest first. Balances and rolling spend are derived, never stored on the customer.
- Tier is computed from rolling 12-month spend (`earn` plus `reverse_earn`), with thresholds 10M / 30M / 60M VND for Silver / Gold / Platinum. The stored rank is refreshed on payment and refund, and admin lists compute it live.
- Discounts do not stack: the member discount applies to the bill, points apply to what remains (cap 30%), and points are earned on the amount really paid.
- Refunds append `reverse_earn` and `restore_redeem` entries instead of editing history.
- Constants live in `loyalty_service.py`. Existing customers were reset to Bronze by migration `20261205_payments_loyalty`.
