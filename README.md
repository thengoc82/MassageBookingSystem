# AI Massage Booking System

A three-service booking application: Next.js 16 frontend, Flask booking API,
and FastAPI chatbot. SQLite stores bookings in local development. Redis
supports phone-code verification and chatbot sessions. PostgreSQL with
pgvector stores indexed FAQ evidence.

## Local quick start

Use Node.js 20.9 or newer, Python 3.11 or newer, Redis, and PostgreSQL with
the `vector` extension available. The current local test environment uses
Python 3.14. See [RUNNING.md](RUNNING.md) for configuration details and
test commands.

From the repository root, create local configuration and install dependencies:

```sh
python3 -m venv venv
venv/bin/python -m pip install -r spa-booking-api/requirements.txt -r chatbot/requirements.txt
cp -n spa-booking-api/.env.example spa-booking-api/.env
cp -n chatbot/.env.example chatbot/.env
cp -n spa-booking-frontend/.env.local.example spa-booking-frontend/.env.local
(cd spa-booking-frontend && npm ci)
```

Set `CHATBOT_PG_DSN` in `chatbot/.env` to a working PostgreSQL database. On an
empty local booking database, apply migrations, seed development data, and
index the FAQ:

```sh
(cd spa-booking-api && ../venv/bin/python -m flask --app run:app db upgrade)
(cd spa-booking-api && ../venv/bin/python seed_dev.py)
venv/bin/python -m chatbot.scripts.index_knowledge_base
```

Start the services in three terminals:

```sh
(cd spa-booking-api && ../venv/bin/python run.py)
venv/bin/python -m chatbot.main
(cd spa-booking-frontend && npm run dev)
```

Open `http://localhost:3000/shops`. Flask serves `http://localhost:5000/api`;
the chatbot serves `http://localhost:8001`. The seed creates development-only
staff accounts. Customer booking creation needs no login; access to an
existing booking uses a five-minute code printed in the Flask development
terminal. Do not use the development seed or terminal code provider for a
public deployment.

## Current flows

- Customers browse shops and active courses, choose a date, guest count and
  available time, then submit a booking. Availability is optimistic; Flask
  checks capacity again during the write. There are no reservation holds.
- Customers view, edit, or cancel their own `Booked` bookings after phone-code
  verification. The development code is printed in the Flask terminal.
- Admins manage therapist shifts and NG List entries and can check bookings
  in and out. Assigned therapists can view and check in/out their own bookings.
  Staff actions require role JWTs.
- The chatbot discovers shops, catalog options and slots through Flask, shows
  a final draft before any write, and answers supported FAQ questions with
  citations from the knowledge index.

## Documentation and tests

- [RUNNING.md](RUNNING.md): full local configuration, test commands, and
  development access instructions.
- [Application overview](docs/APPLICATION_OVERVIEW.md): service boundaries and
  current user flows.
- [Domain glossary](docs/CONTEXT.md) and [API specification](docs/REST_API_Specification.md):
  current booking rules and endpoints.
- [Knowledge base guide](chatbot/knowledge/README.md): pgvector setup and FAQ
  indexing.
- [Project status](docs/PROJECT_STATUS.md), [Task 12 results](docs/progress/task-12.md),
  and [thesis](docs/BaoCao_KLTN_WebsiteDatLichMassageAI_1.md): implementation
  history, verification, and academic report.

Run the Flask, chatbot, and frontend tests using the commands in
[RUNNING.md](RUNNING.md). The browser booking-flow tests mock Flask; the live
HTTP and browser scenarios are opt-in and documented in the Task 12 record.

Production phone-code delivery, payments, voice booking, notifications, and
Socket.IO updates in the UI are outside the verified Task 12 flows.
