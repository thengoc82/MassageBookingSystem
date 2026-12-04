# Running and Configuring the System

The application consists of three services:
1. **Flask Booking API** (`spa-booking-api`, port `5000`)
2. **FastAPI Chatbot** (`chatbot`, port `8001`)
3. **Next.js Frontend** (`spa-booking-frontend`, port `3000`)

Redis is required for phone-verification challenges and chatbot sessions. PostgreSQL with `pgvector` is required for chatbot FAQ retrieval.

---

## 1. Environment Configuration

Copy the tracked example files to local configuration files (all `.env*` local files are ignored by Git):

```sh
cp -n spa-booking-api/.env.example spa-booking-api/.env
cp -n chatbot/.env.example chatbot/.env
cp -n spa-booking-frontend/.env.local.example spa-booking-frontend/.env.local
```

### Core Environment Variables

| Component | Variable | Purpose |
| --- | --- | --- |
| Flask | `FLASK_ENV` | Set `development` locally to enable the terminal OTP code provider. |
| Flask | `DATABASE_URL` | Optional locally; defaults to `sqlite:///dev.db` (`spa-booking-api/instance/dev.db`). Set a PostgreSQL URI in deployment. |
| Flask | `REDIS_URL` | Default `redis://localhost:6379/0`. Required for customer phone-verification codes. |
| Flask | `SECRET_KEY`, `JWT_SECRET_KEY` | Required strong, private random strings in production. |
| Flask | `PAYMENT_BANK_BIN`, `PAYMENT_BANK_NAME`, `PAYMENT_BANK_ACCOUNT`, `PAYMENT_BANK_HOLDER` | Bank details used to generate VietQR payloads. |
| Flask | `SEPAY_API_KEY`, `SEPAY_ACCOUNT_NUMBER` | Enables real SePay bank webhook verification at `POST /api/payments/sepay` (returns 404 if unset). |
| Flask | `PAYMENT_WEBHOOK_SECRET` | Optional secret for the simulated `POST /api/payments/webhook` demo endpoint. |
| Frontend | `NEXT_PUBLIC_API_URL` | `http://localhost:5000/api` locally. |
| Frontend | `NEXT_PUBLIC_CHATBOT_URL` | `http://localhost:8001` locally. |
| Chatbot | `CHATBOT_GATEWAY_FLASK_BASE_URL` | Default `http://localhost:5000/api` (read from process environment). |
| Chatbot | `CHATBOT_REDIS_URL` | Default `redis://localhost:6379/0`. |
| Chatbot | `CHATBOT_PG_DSN` | PostgreSQL connection string for `pgvector` FAQ retrieval. |
| Chatbot | `CHATBOT_OPENAI_API_KEY` | Optional. Without it, grounded FAQ answers return cited excerpts without LLM rephrasing. |

---

## 2. Database Configuration: Development vs. Deployment

### Local Development
- **Booking API**: Uses SQLite by default (`spa-booking-api/instance/dev.db`).
  - For Vietnamese demo data, set `DATABASE_URL=sqlite:///demo_vi.db` before running migrations and `seed_vi_demo.py`.
  - Without `DATABASE_URL`, Flask commands target `instance/dev.db`.
  - SQLite concurrency is serialized using `BEGIN IMMEDIATE` before availability reads during booking and hold creation.
- **Chatbot RAG**: Requires a local PostgreSQL instance with the `vector` extension enabled (`CHATBOT_PG_DSN`).
- **Redis**: Local Redis server on `localhost:6379/0`.

### Deployment
- **Booking API**: Configure `DATABASE_URL` to a production PostgreSQL database, run `flask --app run:app db upgrade`, and serve behind Gunicorn/WSGI with `FLASK_ENV=production` and strong `SECRET_KEY` / `JWT_SECRET_KEY` values. Note: non-SQLite row-level locking (`with_for_update()`) has not been live-tested under high concurrency.
- **Customer OTP Delivery**: Production mode disables the terminal code provider (`503 VERIFICATION_UNAVAILABLE`) until an external SMS/OTP provider is integrated.
- **Payments**: Configure `SEPAY_API_KEY` and `SEPAY_ACCOUNT_NUMBER` to accept real SePay webhooks at `POST /api/payments/sepay`. Simulated payment endpoints are intended for local testing only.
- **Do not run** `seed_dev.py` or `seed_vi_demo.py` on a production database.

---

## 3. Starting Locally

1. **Start Redis and PostgreSQL** (with `pgvector` available).
2. **Install dependencies**:
   ```sh
   python3 -m venv venv
   venv/bin/python -m pip install -r spa-booking-api/requirements.txt -r chatbot/requirements.txt
   (cd spa-booking-frontend && npm ci)
   ```
3. **Migrate and seed the booking database**:
   ```sh
   cd spa-booking-api
   ../venv/bin/python -m flask --app run:app db upgrade
   ../venv/bin/python seed_dev.py
   ```
4. **Index the chatbot knowledge base** (from repository root):
   ```sh
   venv/bin/python -m chatbot.scripts.index_knowledge_base
   ```
5. **Run all three services**:
   ```sh
   # Terminal 1 (from spa-booking-api/)
   ../venv/bin/python run.py

   # Terminal 2 (from repo root)
   venv/bin/python -m chatbot.main

   # Terminal 3 (from spa-booking-frontend/)
   npm run dev
   ```
6. **Verify**:
   - Flask API: `GET http://localhost:5000/api/shops`
   - Chatbot API: `GET http://localhost:8001/health`
   - Frontend: `http://localhost:3000/shops`

---

## 4. Running Tests

- **Chatbot tests** (from repository root):
  ```sh
  venv/bin/python -m pytest -q -p no:asyncio -p scripts.pytest_asyncio_compat chatbot/tests
  ```
- **Flask API tests** (from `spa-booking-api/`):
  ```sh
  PYTHONPATH=.. ../venv/bin/python -m pytest -q -p no:asyncio -p scripts.pytest_asyncio_compat tests
  ```
- **Frontend unit tests & E2E** (from `spa-booking-frontend/`):
  ```sh
  npm test -- --runInBand
  ./node_modules/.bin/playwright test e2e/booking-flow.spec.ts --browser=chromium
  ```
  *(Note: `e2e/booking-flow.spec.ts` mocks Flask responses; live cross-service scenarios are documented in [docs/internal/progress/task-12.md](docs/internal/progress/task-12.md).)*
