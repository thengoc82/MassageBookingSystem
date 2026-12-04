# Linked phone profiles

## Context

Customers are identified by phone number, so someone with two numbers had two memberships: split Reward Points, split spend towards a rank, and bookings that were invisible to each other.

## Decision

- `customers.profile_id` points a linked phone's row at the profile owner's row. There are no accounts; a profile is just the owner plus the rows that point at it. Chains are not allowed: a phone that already owns or belongs to a profile cannot be linked into another one, and a profile holds at most 5 phones.
- Linking needs a verified customer token for one phone **and** the one-time code sent to the other (the existing booking-access challenge, so there is no second OTP system). The code is simulated in development, like booking access. `POST /api/profile/links` consumes the code and links.
- Loyalty queries use every customer id in the profile (`profile_service.profile_ids`), so balances, spend, rank and FIFO redemption are shared. Ledger rows stay under the phone that earned them, and every phone in the profile shows the profile's rank.
- Bookings keep the phone they were made with. A token verified for any phone in a profile can list, read and pay bookings and packages of the other phones (`require_customer_phone`, `require_booking_access`, package ownership). The overlap rule (ADR 0010) still works per phone spelling.
- There is no unlink yet; a mistaken link needs an admin to clear `profile_id`.
- Blocked customers cannot be linked in, so a restriction cannot be dodged by linking.
