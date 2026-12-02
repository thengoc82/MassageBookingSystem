# AI Massage Booking Frontend

Next.js frontend for the AI Massage Booking system.

## Quick Start

### Prerequisites
- Node.js 20.9+
- npm or yarn

### Installation

1. Install dependencies:
```bash
npm ci
```

2. Set up environment:
```bash
cp -n .env.local.example .env.local
```

3. Configure `.env.local`:
```
NEXT_PUBLIC_API_URL=http://localhost:5000/api
NEXT_PUBLIC_CHATBOT_URL=http://localhost:8001
```

4. Run development server:
```bash
npm run dev
```

Frontend available at http://localhost:3000

## Project Structure

```
spa-booking-frontend/
├── app/                    # Next.js App Router
│   ├── page.tsx           # Home page
│   ├── layout.tsx         # Root layout
│   ├── booking/           # Booking flow
│   ├── my-bookings/       # Booking management
│   └── shops/             # Shop listings
├── lib/                   # Utilities
│   └── api.ts             # API client
├── types/                 # TypeScript definitions
│   └── index.ts
└── e2e/                   # Browser tests
```

## Features

- **Booking Flow**: Multi-step booking wizard
- **My Bookings**: Verify a short-lived phone code, then view, edit, or cancel eligible bookings
- **Shop Listings**: Browse locations and services
- **Admin and therapist pages**: JWT-protected shifts, restrictions, bookings, and role-authorized status actions
- **Chatbot**: Uses the FastAPI service on port 8001
- **Responsive Design**: Mobile-first with Tailwind CSS
- **TypeScript**: Full type safety

## Build for Production

```bash
npm run build
npm start
```

## Deployment

Recommended: Vercel (automatic Next.js optimization)

```bash
vercel deploy
```

## Environment Variables

- `NEXT_PUBLIC_API_URL` - Backend API base URL
- `NEXT_PUBLIC_CHATBOT_URL` - Chatbot service origin

See [RUNNING.md](../RUNNING.md) for the complete local configuration and test
commands. The phone code is printed only by the Flask development server;
knowing a phone number or booking code does not grant booking access.

## Languages

The website defaults to Vietnamese and offers English from the selector in the shared navigation. The selected language is stored as `massage-booking-language` in browser storage. Add matching entries to `messages/vi.json` and `messages/en.json` for new customer or staff text; `messages/messages.test.ts` checks key parity and literal translation calls. Keep API field names, statuses, course types, and saved booking values canonical, and translate them when displayed. The chat UI sends the selected locale as a hint; the chatbot also detects the customer's message language and retains it in its session.
