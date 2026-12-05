# AI Massage Booking System

A three-service spa and massage booking application built with a **Next.js 16** frontend, a **Flask 3** REST API, and a **FastAPI** AI chatbot.

- **Booking & Operations Database**: SQLite in local development (`instance/dev.db` or `demo_vi.db`); configurable via `DATABASE_URL` (e.g., PostgreSQL) for deployment.
- **Session & Verification Store**: Redis for phone-code verification challenges and chatbot conversation sessions.
- **Knowledge Base (RAG)**: PostgreSQL with `pgvector` for indexed FAQ and spa policy retrieval.

## Local Quick Start

Prerequisites: Node.js 20.9+, Python 3.11+, Redis, and PostgreSQL with the `vector` extension. See [RUNNING.md](RUNNING.md) for full configuration, environment separation, and test commands.

From the repository root, create the Python environment, install dependencies, and copy example configs:

```sh
python3 -m venv venv
venv/bin/python -m pip install -r spa-booking-api/requirements.txt -r chatbot/requirements.txt
cp -n spa-booking-api/.env.example spa-booking-api/.env
cp -n chatbot/.env.example chatbot/.env
cp -n spa-booking-frontend/.env.local.example spa-booking-frontend/.env.local
(cd spa-booking-frontend && npm ci)
```

Set `CHATBOT_PG_DSN` in `chatbot/.env` to a working PostgreSQL database with `pgvector`. On an empty local booking database, apply migrations, seed development data, and index the knowledge base:

```sh
(cd spa-booking-api && ../venv/bin/python -m flask --app run:app db upgrade)
(cd spa-booking-api && ../venv/bin/python seed_dev.py)
venv/bin/python -m chatbot.scripts.index_knowledge_base
```

Start the three services in separate terminals:

```sh
(cd spa-booking-api && ../venv/bin/python run.py)
venv/bin/python -m chatbot.main
(cd spa-booking-frontend && npm run dev)
```

- Frontend: `http://localhost:3000/shops`
- Flask API: `http://localhost:5000/api`
- Chatbot API: `http://localhost:8001`

> **Development vs. Production Note:** `seed_dev.py` and the terminal phone-code provider (`FLASK_ENV=development`) are for local development only. Do not use development seeds or terminal OTP delivery in a public deployment.

## Implemented Capabilities

- **Customer Booking Flow**: Browse open shops, active main courses and add-ons, real-time therapist/bed availability, single or group bookings, and optimistic availability rechecked atomically at write time.
- **Phone-Verified Customer Access**: View, edit, or cancel `Booked` bookings using a 5-minute phone verification code (printed in the Flask terminal in development; production SMS/OTP delivery is not yet configured). Linked phone profiles allow consolidating bookings and loyalty across numbers.
- **Payments & Atomic Holds**: Cash collection by admin, VietQR/SePay bank transfer webhook (`POST /api/payments/sepay`) with `BankTransaction` reconciliation, and local simulated QR payment attempts (`AppointmentHold` + `PaymentAttempt`) for testing without live bank transfers.
- **Loyalty & Membership Packages**: Spend-based membership tiers (`Silver`, `Gold`, `Platinum`), Reward Points earning/redemption, and prepaid daily/weekly membership packages with hold, makeup, and ticket features.
- **Admin & Therapist Portals**: Role-JWT-protected `/admin/*` pages (shops, courses, beds, therapists, shifts, bookings, NG List restrictions, customers, package plans, bank transactions) and `/therapist/*` pages (schedule, bookings, check-in/check-out, profile).
- **AI Chatbot & RAG**: Multi-turn booking, modification, cancellation, and spa FAQ assistant with explicit confirmation gates before writes, Flask tool orchestration, pgvector RAG citations, and browser speech input (`useVoice`) in the chat widget. (A standalone Twilio/GPT-4o phone voice agent remains an unimplemented scaffold.)

## Documentation Map

- **Setup & Operations**: [RUNNING.md](RUNNING.md)
- **Technical Documentation (`docs/`)**:
  - [Application Overview](docs/APPLICATION_OVERVIEW.md) — Service boundaries and user flows
  - [Domain Glossary & Rules](docs/CONTEXT.md) — Canonical entities, states, and business rules
  - [Database Schema](docs/Database_Schema.md) — Active tables, columns, and relationships
  - [REST API Specification](docs/REST_API_Specification.md) — Registered Flask endpoints and contracts
  - [Chatbot Data Flow](docs/02-Data-Flow.md) — Conversation pipeline, state, and RAG flow
  - [Architecture Decision Records](docs/adr/) — ADRs `0002`–`0019`
- **Thesis Documentation (`thesis/`)**:
  - Formal Vietnamese graduation thesis chapters and UML/ERD diagrams in [thesis/](thesis/).
- **Internal Notes & Archive (`docs/internal/`)**:
  - Historical snapshots, task progress logs, and known boundaries in [docs/internal/README.md](docs/internal/README.md).
