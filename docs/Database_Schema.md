# Database Schema

**Development Default:** SQLite (`spa-booking-api/instance/dev.db` or `demo_vi.db` via `DATABASE_URL`)
**Deployment:** Configurable via `DATABASE_URL` (e.g., PostgreSQL). The FastAPI chatbot uses a separate PostgreSQL + `pgvector` database (`CHATBOT_PG_DSN`) for FAQ embeddings.

---

## 1. Core Entities (Auth, Customers, Branches, Staff, Services)

### `users`
Staff authentication accounts (`admin`, `therapist`).

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| username | VARCHAR(50) | UNIQUE, NOT NULL |
| password | VARCHAR(255) | NOT NULL |
| role | VARCHAR(20) | NOT NULL (`admin` / `therapist`) |
| ref_id | INTEGER | FK → `therapists.id` (nullable) |
| is_active | BOOLEAN | DEFAULT true |
| created_at | DATETIME | |

### `customers`
Customer profiles identified by phone number, with optional profile linking.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| phone_number | VARCHAR(20) | UNIQUE, NOT NULL |
| member_rank | VARCHAR(20) | NOT NULL (`Silver`, `Gold`, `Platinum`) |
| visit_count | INTEGER | NOT NULL |
| is_blocked | BOOLEAN | NOT NULL |
| profile_id | INTEGER | FK → `customers.id` (self-referencing primary profile for linked phones) |
| created_at | DATETIME | |

### `customer_restrictions`
NG List blocking history and active restrictions.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| customer_id | INTEGER | FK → `customers.id`, NOT NULL |
| phone_number | VARCHAR(20) | NOT NULL |
| reason | TEXT | NOT NULL |
| is_active | BOOLEAN | NOT NULL |
| blocked_by | VARCHAR(100) | NOT NULL |
| blocked_at | DATETIME | |
| updated_at | DATETIME | |

### `shops`
Spa branch locations and operating hours.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| name | VARCHAR(100) | NOT NULL |
| address | VARCHAR(255) | NOT NULL |
| phone_number | VARCHAR(20) | UNIQUE, NOT NULL |
| status | VARCHAR(10) | NOT NULL (`Open` / `Closed`) |
| open_time | TIME | NOT NULL |
| close_time | TIME | NOT NULL |
| image_url | VARCHAR(255) | |
| description | TEXT | |
| created_at | DATETIME | |

### `beds`
Physical treatment beds per branch (caps concurrent capacity alongside therapists).

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| shop_id | INTEGER | FK → `shops.id`, NOT NULL |
| name | VARCHAR(50) | NOT NULL |
| status | VARCHAR(10) | NOT NULL (`active` / `inactive`) |
| created_at | DATETIME | |

### `courses`
Main services and add-ons per shop, with multi-duration pricing options.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| shop_id | INTEGER | FK → `shops.id`, NOT NULL |
| name | VARCHAR(100) | NOT NULL |
| description | TEXT | |
| duration | INTEGER | Legacy single-option duration (minutes) |
| price | INTEGER | Legacy single-option price (VND) |
| durations_json | TEXT | JSON list of `{duration, price}` options |
| course_type | VARCHAR(10) | NOT NULL (`main` / `addon`) |
| status | VARCHAR(10) | NOT NULL (`active` / `inactive`) |
| created_at | DATETIME | |

### `therapists`
Therapist profiles, credentials, and branch assignment.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| shop_id | INTEGER | FK → `shops.id`, NOT NULL |
| name | VARCHAR(100) | NOT NULL |
| gender | VARCHAR(10) | NOT NULL (`Male` / `Female`) |
| phone_number | VARCHAR(20) | UNIQUE |
| username | VARCHAR(50) | |
| password | VARCHAR(255) | |
| status | VARCHAR(10) | NOT NULL (`active` / `inactive`) |
| experience_years | INTEGER | |
| specialties | VARCHAR(500) | |
| employee_code | VARCHAR(20) | |
| photo_url | VARCHAR(255) | |
| languages | VARCHAR(200) | |
| bio | TEXT | |
| created_at | DATETIME | |

### `therapist_courses`
Many-to-many qualification mapping between therapists and courses.

| Column | Type | Constraints |
| --- | --- | --- |
| therapist_id | INTEGER | PK, FK → `therapists.id`, NOT NULL |
| course_id | INTEGER | PK, FK → `courses.id`, NOT NULL |

### `therapist_shifts`
Weekly recurring shift schedules with effective start dates.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| therapist_id | INTEGER | FK → `therapists.id`, NOT NULL |
| day_of_week | VARCHAR(10) | NOT NULL |
| start_time | TIME | NOT NULL |
| end_time | TIME | NOT NULL |
| effective_from | DATE | NOT NULL |
| created_at | DATETIME | |

---

## 2. Bookings, Assignments & Atomic Holds

### `bookings`
Master booking records, pricing breakdown, and lifecycle state.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| booking_code | VARCHAR(20) | UNIQUE, NOT NULL |
| idempotency_key | VARCHAR(36) | |
| idempotency_fingerprint | VARCHAR(64) | |
| creation_response_json | TEXT | |
| shop_id | INTEGER | FK → `shops.id`, NOT NULL |
| customer_id | INTEGER | FK → `customers.id`, NOT NULL |
| phone_number | VARCHAR(20) | NOT NULL |
| booking_date | DATE | NOT NULL |
| start_time | TIME | NOT NULL |
| end_time | TIME | NOT NULL |
| number_of_people | INTEGER | NOT NULL |
| therapist_id | INTEGER | FK → `therapists.id` (legacy pointer) |
| therapist_gender | VARCHAR(10) | |
| status | VARCHAR(20) | NOT NULL |
| original_amount | INTEGER | |
| loyalty_rank | VARCHAR(20) | |
| discount_percent | INTEGER | |
| discount_amount | INTEGER | |
| total_amount | INTEGER | |
| currency | VARCHAR(10) | NOT NULL (`VND`) |
| payment_method | VARCHAR(30) | |
| internal_notes | TEXT | |
| cancelled_at | DATETIME | |
| late_cancel | BOOLEAN | NOT NULL |
| package_id | INTEGER | FK → `membership_packages.id` |
| package_kind | VARCHAR(10) | |
| preferences_json | TEXT | |
| created_by | VARCHAR(20) | |
| created_at | DATETIME | |
| updated_at | DATETIME | |

### `booking_services` & `booking_addons`
Per-guest selected main courses (`booking_services`) and add-ons (`booking_addons`).

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| booking_id | INTEGER | FK → `bookings.id`, NOT NULL |
| person_index | INTEGER | NOT NULL |
| course_id | INTEGER | FK → `courses.id`, NOT NULL |

### `booking_therapists`
Per-guest therapist and bed assignments.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| booking_id | INTEGER | FK → `bookings.id`, NOT NULL |
| person_index | INTEGER | NOT NULL |
| therapist_id | INTEGER | FK → `therapists.id`, NOT NULL |
| bed_id | INTEGER | FK → `beds.id` |

### `booking_write_operations`
Idempotency cache for booking modification/cancellation operations.

| Column | Type | Constraints |
| --- | --- | --- |
| operation_id | VARCHAR(36) | PK, NOT NULL |
| booking_id | INTEGER | FK → `bookings.id`, NOT NULL |
| action | VARCHAR(10) | NOT NULL |
| fingerprint | VARCHAR(64) | NOT NULL |
| response_json | TEXT | NOT NULL |
| created_at | DATETIME | NOT NULL |

### `appointment_holds`
Temporary atomic slot holds created during QR payment checkout to prevent double booking before payment confirmation.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| hold_uid | VARCHAR(36) | NOT NULL |
| booking_id | INTEGER | FK → `bookings.id`, NOT NULL |
| shop_id | INTEGER | FK → `shops.id`, NOT NULL |
| booking_date | DATE | NOT NULL |
| start_at | DATETIME | NOT NULL |
| end_at | DATETIME | NOT NULL |
| therapist_ids_json | TEXT | |
| bed_ids_json | TEXT | |
| number_of_people | INTEGER | NOT NULL |
| status | VARCHAR(20) | NOT NULL |
| created_at | DATETIME | NOT NULL |
| expires_at | DATETIME | NOT NULL |
| converted_at | DATETIME | |
| released_at | DATETIME | |

---

## 3. Payments, Bank Reconciliation & Loyalty

### `payments`
Completed or pending payment records for bookings and membership packages.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| booking_id | INTEGER | FK → `bookings.id` |
| package_id | INTEGER | FK → `membership_packages.id` |
| customer_id | INTEGER | FK → `customers.id`, NOT NULL |
| method | VARCHAR(20) | NOT NULL (`cash`, `qr`, `sepay`) |
| status | VARCHAR(12) | NOT NULL |
| subtotal | INTEGER | NOT NULL |
| tier_name | VARCHAR(20) | NOT NULL |
| tier_discount | INTEGER | NOT NULL |
| points_used | INTEGER | NOT NULL |
| points_discount | INTEGER | NOT NULL |
| amount | INTEGER | NOT NULL |
| reference | VARCHAR(40) | NOT NULL |
| bill_number | VARCHAR(24) | |
| idempotency_key | VARCHAR(36) | |
| confirmed_by | VARCHAR(100) | |
| paid_at | DATETIME | |
| refunded_at | DATETIME | |
| created_at | DATETIME | |
| updated_at | DATETIME | |

### `payment_attempts`
Individual QR payment checkout attempts linked to `bookings`, `membership_packages`, and `appointment_holds`.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| booking_id | INTEGER | FK → `bookings.id` |
| package_id | INTEGER | FK → `membership_packages.id` |
| hold_id | INTEGER | FK → `appointment_holds.id` |
| transaction_ref | VARCHAR(64) | NOT NULL |
| idempotency_key | VARCHAR(36) | |
| amount | INTEGER | NOT NULL |
| currency | VARCHAR(10) | NOT NULL |
| status | VARCHAR(20) | NOT NULL |
| attempt_number | INTEGER | NOT NULL |
| qr_payload | TEXT | NOT NULL |
| failure_reason | VARCHAR(255) | |
| created_at | DATETIME | NOT NULL |
| processed_at | DATETIME | |
| expires_at | DATETIME | NOT NULL |

### `bank_transactions`
Incoming SePay bank transfer notifications for automatic matching and admin reconciliation.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| provider | VARCHAR(20) | NOT NULL (`sepay`) |
| external_id | VARCHAR(64) | NOT NULL |
| amount | INTEGER | NOT NULL |
| content | VARCHAR(500) | |
| bank_reference | VARCHAR(64) | |
| account_number | VARCHAR(30) | |
| transaction_time | VARCHAR(30) | |
| result | VARCHAR(20) | NOT NULL (`matched`, `unmatched`, `amount_mismatch`) |
| payment_id | INTEGER | FK → `payments.id` |
| package_id | INTEGER | FK → `membership_packages.id` |
| resolved_by | VARCHAR(100) | |
| created_at | DATETIME | |

### `loyalty_entries`
Reward Points and spend ledger per customer.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| customer_id | INTEGER | FK → `customers.id`, NOT NULL |
| payment_id | INTEGER | FK → `payments.id` |
| payment_attempt_id | INTEGER | FK → `payment_attempts.id` |
| kind | VARCHAR(20) | NOT NULL |
| reward_points | INTEGER | NOT NULL |
| spend | INTEGER | NOT NULL |
| remaining | INTEGER | NOT NULL |
| expires_at | DATETIME | |
| note | VARCHAR(200) | |
| created_at | DATETIME | |

---

## 4. Membership Packages

### `package_plans`
Admin-configured daily or weekly membership package templates.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| name | VARCHAR(100) | NOT NULL |
| description | VARCHAR(500) | NOT NULL |
| package_type | VARCHAR(20) | NOT NULL |
| days | INTEGER | NOT NULL |
| base_day_price | INTEGER | NOT NULL |
| discount_percent | INTEGER | NOT NULL |
| price | INTEGER | NOT NULL |
| bonus_tickets | INTEGER | NOT NULL |
| session_minutes | INTEGER | NOT NULL |
| sessions_per_week | INTEGER | |
| fixed_weekday | INTEGER | |
| fixed_time | TIME | |
| duration_value | INTEGER | |
| duration_unit | VARCHAR(10) | |
| shop_id | INTEGER | FK → `shops.id` |
| course_id | INTEGER | FK → `courses.id` |
| service_duration | INTEGER | NOT NULL |
| cancel_deadline_hours | INTEGER | NOT NULL |
| allow_makeup | BOOLEAN | NOT NULL |
| max_makeup_sessions | INTEGER | NOT NULL |
| expire_unused_sessions | BOOLEAN | NOT NULL |
| is_active | BOOLEAN | NOT NULL |
| created_at | DATETIME | |
| updated_at | DATETIME | |

### `membership_packages`
Purchased customer membership packages with hold/skip/makeup/ticket state.

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | PK, NOT NULL |
| code | VARCHAR(20) | UNIQUE, NOT NULL |
| customer_id | INTEGER | FK → `customers.id`, NOT NULL |
| plan_id | INTEGER | FK → `package_plans.id` |
| package_type | VARCHAR(20) | NOT NULL |
| phone_number | VARCHAR(20) | NOT NULL |
| shop_id | INTEGER | FK → `shops.id`, NOT NULL |
| course_id | INTEGER | FK → `courses.id`, NOT NULL |
| plan_days | INTEGER | NOT NULL |
| total_sessions | INTEGER | NOT NULL |
| slot_time | TIME | NOT NULL |
| fixed_weekday | INTEGER | |
| duration_value | INTEGER | |
| duration_unit | VARCHAR(10) | |
| service_duration | INTEGER | NOT NULL |
| therapist_id | INTEGER | FK → `therapists.id` |
| therapist_gender | VARCHAR(10) | |
| start_date | DATE | NOT NULL |
| end_date | DATE | NOT NULL |
| base_day_price | INTEGER | NOT NULL |
| discount_percent | INTEGER | NOT NULL |
| price | INTEGER | NOT NULL |
| status | VARCHAR(12) | NOT NULL |
| bonus_tickets_total | INTEGER | NOT NULL |
| bonus_tickets_used | INTEGER | NOT NULL |
| hold_days_used | INTEGER | NOT NULL |
| cancel_deadline_hours | INTEGER | NOT NULL |
| allow_makeup | BOOLEAN | NOT NULL |
| max_makeup_sessions | INTEGER | NOT NULL |
| makeup_sessions_used | INTEGER | NOT NULL |
| makeup_credits | INTEGER | NOT NULL |
| expire_unused_sessions | BOOLEAN | NOT NULL |
| skip_dates_json | TEXT | NOT NULL |
| transfer_count | INTEGER | NOT NULL |
| original_phone | VARCHAR(20) | |
| payment_method | VARCHAR(20) | |
| paid_at | DATETIME | |
| activated_at | DATETIME | |
| confirmed_by | VARCHAR(100) | |
| cancelled_at | DATETIME | |
| refund_amount | INTEGER | |
| created_at | DATETIME | |
| updated_at | DATETIME | |

---

## 5. Legacy / Unused Tables

- `staff_transfers`: Table exists in migrations (`StaffTransfer` model), but the cross-branch transfer endpoints, service, and UI have been removed.
- `time_slots` & `reservations`: Created in the initial migration and deprecated by ADR 0002 (availability is computed dynamically from `therapist_shifts`, `beds`, and active `bookings`/`appointment_holds`).
