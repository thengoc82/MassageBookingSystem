# Internal Development Notes & Archive

This directory contains historical project snapshots, progress logs, task trackers, and proposed/superseded designs retained for reference. They do **not** necessarily reflect the current implemented system.

For current, verified system documentation, see:
- [README.md](../../README.md) — Quick start and project overview
- [RUNNING.md](../../RUNNING.md) — Local setup, configuration, and test commands
- [docs/APPLICATION_OVERVIEW.md](../APPLICATION_OVERVIEW.md) — Service boundaries and current flows
- [docs/CONTEXT.md](../CONTEXT.md) — Canonical domain glossary and business rules
- [docs/Database_Schema.md](../Database_Schema.md) — Current database schema
- [docs/REST_API_Specification.md](../REST_API_Specification.md) — Current REST API specification
- [thesis/](../../thesis/) — Formal Vietnamese graduation thesis documentation

## Archived Contents

- **Historical Snapshots**:
  - [PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md) (July 2026 snapshot)
  - [PROJECT_SUMMARY.md](PROJECT_SUMMARY.md) (July 2026 snapshot)
  - [Business_Analysis_Domain_Model.md](Business_Analysis_Domain_Model.md) (early domain analysis, superseded by `docs/CONTEXT.md`)
  - [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md) (Tasks 1–12 roadmap)
  - [PROJECT_STATUS.md](PROJECT_STATUS.md) (Tasks 1–12 status checklist)
- **Proposed / Unimplemented Designs**:
  - [AI_Agent_Prompts.md](AI_Agent_Prompts.md) (proposed Twilio/GPT-4o phone voice agent design; not active)
- **Feature Notes & Progress Logs**:
  - [therapist-availability-gantt.md](therapist-availability-gantt.md)
  - `progress/` — Task 01–12 and chatbot phase 1–5 records
  - `chatbot/` — Technical audit, booking correction, and information assistant task trackers

## Known Issues & Deferred Production Boundaries

- **Phone-code delivery**: Development uses a terminal code provider (`FLASK_ENV=development`); production SMS/OTP delivery is not configured (`503 VERIFICATION_UNAVAILABLE`).
- **Database concurrency**: SQLite uses `BEGIN IMMEDIATE` for atomic booking/hold writes. Non-SQLite row-level locking (`SELECT ... FOR UPDATE`) has not been live-tested under concurrency.
- **Voice booking**: Browser voice input (`useVoice.ts` in the chat widget) is implemented; a full Twilio/GPT-4o phone voice agent (`voice_booking/` blueprint) remains a scaffold only.
- **Cross-branch staff transfers**: The admin transfer endpoints and service were removed; only the legacy `staff_transfers` table/model remains in migrations.
