# Payments and bills

## Context

Bookings had no price or payment record. The business takes payment after the service in cash, and wants QR and bank transfer too, without integrating a payment gateway yet.

## Decision

- `bookings.total_amount` snapshots the price at booking time, taken from the course option the guest chose (`preferences.selectedCourses`), with the catalog as fallback (`pricing_service`).
- `payments` rows hold method, status (`pending`, `paid`, `refunded`, `cancelled`), amounts, tier discount, points used, and a unique bill number once paid. A partial unique index allows one pending-or-paid payment per booking.
- Online methods are manual: the customer sees a VietQR image and bank details with the booking code as transfer note, and an admin confirms receipt. `POST /api/payments/webhook`, guarded by `PAYMENT_WEBHOOK_SECRET`, simulates a bank callback and confirms by reference and exact amount.
- Only admins can confirm money received; customers can only start a payment.
- Cancelling refunds a paid booking in full. A price change cancels a pending payment and is refused on a paid booking.
- Bank details come from `PAYMENT_BANK_*` settings; the demo defaults must be replaced with the real account.
- The VietQR image is loaded from `img.vietqr.io` by the browser.
