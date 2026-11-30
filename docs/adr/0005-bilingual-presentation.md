# ADR 0005 — Bilingual presentation without localized business data

## Context

The Next.js application uses one App Router tree and shared client components. The Flask booking API and database store canonical business values. The FastAPI chatbot has Redis sessions and a deterministic booking flow with English intent rules.

## Decision

- Keep one set of routes and one booking model. A client locale context reads `massage-booking-language` from browser storage, defaults to Vietnamese, and updates subscribed components without remounting the route or chat widget.
- Store English and Vietnamese UI messages under `spa-booking-frontend/messages/`. Display code uses translation keys and interpolates values at render time. The two dictionaries have matching keys.
- The chatbot accepts an optional `locale` hint on `/chat` without changing existing tool arguments. It detects the customer's message language, keeps that choice in the existing Redis session context, and normalizes common Vietnamese expressions for the existing intent and detail handling. User messages remain in their original form in conversation history. Replies are localized at the response boundary.
- Keep booking status values, course types, therapist gender values, API field names, and database records canonical. Translate them only when displayed.

## Consequences

- Changing the website language preserves the mounted booking form and chat session. Other browser tabs can restore the last website choice from storage on mount.
- The frontend can add translations without new routes or a Next.js routing migration. Chatbot language coverage depends on the explicit normalization and reply catalog; new conversation branches must add Vietnamese handling alongside English.
