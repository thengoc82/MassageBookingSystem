# AI Massage Booking Frontend

Next.js 16 (App Router, React 19, TypeScript, Tailwind CSS 4) frontend for the AI Massage Booking System.

## Quick Start

Prerequisites: Node.js 20.9+.

```bash
npm ci
cp -n .env.local.example .env.local
npm run dev
```

Frontend available at `http://localhost:3000`.

## Environment Variables

- `NEXT_PUBLIC_API_URL` — Flask API base URL (default `http://localhost:5000/api`)
- `NEXT_PUBLIC_CHATBOT_URL` — FastAPI chatbot origin (default `http://localhost:8001`)

## Project Structure

```text
spa-booking-frontend/
├── app/
│   ├── shops/              # Branch & service catalog
│   ├── dashboard/          # Real-time therapist & bed availability Gantt
│   ├── reservation/        # Slot-locked reservation entry
│   ├── booking/            # Multi-step booking wizard
│   ├── my-bookings/        # Phone-verified customer booking lookup
│   ├── bookings/[id]/      # Booking detail, edit, and QR payment (/pay)
│   ├── packages/           # Membership package catalog and QR payment (/pay)
│   ├── therapists/[id]/    # Public therapist profile
│   ├── login/              # Staff (admin/therapist) login
│   ├── admin/              # Admin portal (shops, beds, courses, therapists, schedules, bookings, customers, packages, profiles, bank-transactions)
│   └── therapist/          # Therapist portal (bookings, schedule, profile)
├── components/
│   ├── booking/            # BookingForm, BookingEditForm, PaymentPanel
│   ├── chatbot/            # ChatWidget, ChatWindow, ChatMessage, ConfirmationButtons
│   ├── payment/            # InvoicePaymentView, PackagePaymentView, SimulatedQrCode
│   └── TherapistGantt.tsx  # Availability Gantt chart
├── contexts/               # AuthContext, LocaleContext
├── lib/                    # API client (api.ts), hooks (useChat, useVoice), validation, money, dates
├── messages/               # Bilingual i18n dictionaries (vi.json, en.json)
└── e2e/                    # Playwright browser tests
```

## Features & Localization

- **Bilingual UI**: Defaults to Vietnamese (`vi`) with English (`en`) toggle stored under `massage-booking-language` in browser storage. Keep API values canonical and translate only on display (`messages/messages.test.ts` enforces parity).
- **AI Chat & Voice Input**: `ChatWidget` connects to the FastAPI chatbot and includes browser speech-to-text input via `lib/hooks/useVoice.ts`.
- **Testing**: See [RUNNING.md](../RUNNING.md) for Jest (`npm test -- --runInBand`) and Playwright commands.
