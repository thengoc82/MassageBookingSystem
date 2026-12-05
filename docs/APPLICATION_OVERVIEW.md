# Application Overview

This document describes the architecture, service boundaries, and implemented user flows of the AI Massage Booking System. Canonical business rules are in [CONTEXT.md](CONTEXT.md), the database schema is in [Database_Schema.md](Database_Schema.md), and the registered endpoints are in [REST_API_Specification.md](REST_API_Specification.md).

## Services and Data Stores

| Service | Responsibility | Local Origin |
| --- | --- | --- |
| **Next.js 16 / React 19 Frontend** | Shop catalog, availability Gantt, booking wizard, customer lookup/edits, QR/package payment views, admin & therapist portals, chat widget with browser voice input (`useVoice`) | `http://localhost:3000` |
| **Flask 3 Booking API** | Catalog, therapists, shifts, beds, NG List restrictions, optimistic availability & atomic holds, bookings, SePay/cash payments, loyalty, packages, phone-verified access, role JWT auth | `http://localhost:5000/api` |
| **FastAPI Chatbot** | Multi-turn intent extraction, planning, Flask tool orchestration, confirmation gate, Redis session state, pgvector RAG FAQ retrieval | `http://localhost:8001` |

### Data Stores
- **Booking Database (SQLite locally / PostgreSQL in deployment)**: Stores shops, beds, courses, therapists, shifts, customers, bookings, holds, payments, bank transactions, loyalty entries, and membership packages. Booking writes use `BEGIN IMMEDIATE` on SQLite (or shop row locks on other dialects; non-SQLite concurrency has not been live-tested).
- **Redis**: Stores short-lived phone verification challenges/tokens and FastAPI chatbot `ConversationState` sessions.
- **PostgreSQL + `pgvector`**: Stores indexed Markdown chunks and 384-dimensional embeddings (`all-MiniLM-L6-v2`) from `docs/knowledge/`.

## Implemented User Flows

### 1. Customer Booking & Verification
1. Browse open shops and active, bookable main courses and add-ons (`/shops`, `/dashboard`).
2. Select shop, local date, guest count, catalog-backed duration, optional therapist/gender preference (for 1 guest), and an available time slot.
3. Submit booking (`POST /api/bookings`). Flask rechecks shop hours, courses, NG List restrictions, therapist shifts, bed capacity, and customer overlap atomically before returning a `bookingCode`.
4. To view, modify, or cancel an existing `Booked` booking (`/my-bookings`, `/bookings/[id]`), customers request a 6-digit phone verification code (`POST /api/booking-access/challenges` and `/verifications`). In local development, the code is printed in the Flask terminal; production SMS/OTP delivery is not yet configured.

### 2. Payments, Loyalty & Membership Packages
- **Booking & Package Payments**: Customers can pay via VietQR bank transfer (verified by `POST /api/payments/sepay` webhook with `BankTransaction` matching) or cash collected by staff (`POST /api/admin/bookings/<id>/collect-cash`). Temporary `AppointmentHold` and `PaymentAttempt` records protect slots during QR checkout, and `/payment/simulate` endpoints support local testing without live bank transfers.
- **Loyalty**: Completed payments credit spend and Reward Points (`LoyaltyEntry`) and update customer tiers (`Silver`, `Gold`, `Platinum`). Points can be redeemed for discounts on subsequent bookings.
- **Membership Packages**: Customers can purchase daily or weekly `MembershipPackage` plans (`/packages`), manage holds/skips/makeup sessions/tickets, and pay via QR or staff confirmation.
- **Linked Phone Profiles**: Customers with multiple phone numbers can link profiles (`/api/profile/links`, managed via `/admin/profiles`) to share loyalty points and view bookings across numbers.

### 3. AI Chatbot & Voice Input
- The Next.js chat widget communicates with FastAPI `POST /chat`, supporting Vietnamese and English as well as browser speech-to-text input (`useVoice.ts`).
- The chatbot extracts intents and entities, orchestrates read-only Flask lookups (shops, courses, slots, therapists), answers spa policy/FAQ questions using pgvector RAG with citations, and enforces an explicit user confirmation gate before executing booking creation, modification, or cancellation writes.
- *Boundary*: A standalone Twilio/GPT-4o phone voice agent (`spa-booking-api/app/blueprints/voice_booking/`) exists only as an unimplemented route scaffold.

### 4. Staff & Admin Operations
- Staff authenticate via `POST /api/auth/login` with role-scoped JWTs (`admin` or `therapist`).
- **Admin Portal (`/admin/*`)**: Manages shops, beds, courses, therapists & qualifications, weekly shifts, bookings (check-in, start-service, check-out, no-show, cancel, cash collection), NG List restrictions, customers, package plans/purchases, profile links, and bank transactions.
- **Therapist Portal (`/therapist/*`)**: View personal schedule and assigned bookings, check bookings in/out, and update profile details.
- *Removed Feature*: Cross-branch staff transfers (`/admin/transfers`, `transfer_service.py`) have been removed from the active system.
