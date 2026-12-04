# AI Massage Booking API

Flask 3 REST API for the AI Massage Booking System.

## Quick Start

### Prerequisites
- Python 3.11+
- Redis 7+ (required for customer phone-verification challenges and rate limits)

### Installation & Local Run

1. Create and activate a virtual environment (or use the repository root `venv` as shown in [RUNNING.md](../RUNNING.md)):
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

2. Configure environment variables:
   ```bash
   cp -n .env.example .env
   ```

3. Apply database migrations and optionally seed an empty local database:
   ```bash
   flask --app run:app db upgrade
   python seed_dev.py
   ```
   *(For the Vietnamese demo dataset, set `DATABASE_URL=sqlite:///demo_vi.db` before running `db upgrade` and `python seed_vi_demo.py`.)*

4. Start the development server:
   ```bash
   python run.py
   ```
   API available at `http://localhost:5000/api`.

## Phone Verification & Payment Notes

- **Customer Access**: Viewing, modifying, or cancelling bookings requires a 6-digit verification code (`POST /api/booking-access/challenges` and `/verifications`). In `FLASK_ENV=development`, the code is printed in the Flask terminal and hashed in Redis with a 5-minute TTL. Production mode returns `503 VERIFICATION_UNAVAILABLE` until an SMS/OTP provider is integrated.
- **Payments**: Supports cash collection (`POST /api/admin/bookings/<id>/collect-cash`), real SePay VietQR webhook reconciliation (`POST /api/payments/sepay` when `SEPAY_API_KEY` is set), and local simulated QR endpoints (`/payment/simulate`, `/payments/webhook`) for testing.
- **Voice Blueprint**: `app/blueprints/voice_booking/` is an unimplemented Twilio scaffold and is not part of the active booking flow.

## Project Structure

```text
spa-booking-api/
├── app/
│   ├── blueprints/
│   │   ├── admin/          # Admin JWT endpoints (shops, beds, courses, shifts, bookings, packages, bank transactions, etc.)
│   │   ├── auth/           # Staff login (POST /api/auth/login)
│   │   ├── bookings/       # Booking CRUD, holds, bills, payments, status transitions
│   │   ├── public/         # Public catalog, slots, eligibility, phone access, packages, loyalty, profile, SePay webhook
│   │   ├── therapist/      # Therapist JWT endpoints (assigned bookings, schedule, profile)
│   │   └── voice_booking/  # Unimplemented Twilio voice scaffold
│   ├── models/             # 16 SQLAlchemy model modules (22 tables)
│   ├── services/           # Business logic (booking, slot, bed, hold, payment, qr_payment, loyalty, package, etc.)
│   ├── utils/              # Validation, errors, clock, pagination, decorators
│   ├── config.py           # Environment configuration
│   └── extensions.py       # SQLAlchemy, Migrate, JWT, CORS, SocketIO, Redis
├── migrations/             # Alembic migrations
├── tests/                  # Pytest suite
├── run.py                  # Development entry point
└── docker-compose.yml
```

## Documentation & Tests

- **API Contract**: [docs/REST_API_Specification.md](../docs/REST_API_Specification.md)
- **Database Schema**: [docs/Database_Schema.md](../docs/Database_Schema.md)
- **Test Commands**: [RUNNING.md](../RUNNING.md)
