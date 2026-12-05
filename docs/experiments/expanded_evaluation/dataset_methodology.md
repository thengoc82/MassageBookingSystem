# Dataset Construction & Labeling Methodology

This document defines the labeling rules, dataset separation, and leakage-prevention protocol for all expanded evaluation datasets under `docs/experiments/expanded_evaluation/`.

---

## 1. Strict Split Separation & Anti-Leakage Rules

- **Development / Training (`dev`)**: Used to inspect errors, tune vocabulary normalization, and refine deterministic rules.
- **Regression (`regression`)**: Preserves existing `nlu_v1.jsonl` (plus new regression cases) to detect regressions; **never** reported as an independent holdout score.
- **Blind Holdout (`holdout`)**: Written from scratch from system specifications and `docs/knowledge/*.md` **without** inspecting model failures on these items. Must **never** be used to tune code, prompts, thresholds, or normalization rules.
- **Leakage Checks (Automated)**:
  1. Exact normalized text deduplication across all splits.
  2. Near-duplicate check (token Jaccard similarity $\ge 0.80$) between `dev`/`regression` and `holdout`.
  3. Verification that holdout questions do not copy-paste unique headings verbatim from `docs/knowledge/*.md`.

---

## 2. NLU Dataset Design (`nlu_dataset_v2.jsonl`, `nlu_regression_v2.jsonl`, `nlu_holdout_v2.jsonl`)

- **Targets**: `100` dev + `50` regression + `100` blind holdout = **250 examples**.
- **10 Intent Categories** (matching `chatbot/models/intent.py`):
  1. `book_massage`: Requesting to book a massage appointment (with or without slots).
  2. `modify_booking`: Changing date, time, service, guest count, or therapist of an existing booking or draft.
  3. `cancel_booking`: Cancelling an existing booking or aborting a pending booking.
  4. `lookup_booking`: Checking status/details of an existing booking.
  5. `search_shops`: Asking about spa branches, locations, or opening hours.
  6. `search_courses`: Asking about available services, durations, prices, or add-ons.
  7. `search_slots`: Asking about available times or therapist availability for a date/shop.
  8. `faq`: Asking general spa policies, payment methods, packages, loyalty, or medical advice.
  9. `greeting`: Salutations or conversation openers without a booking/search request.
  10. `unknown`: Out-of-scope, unsupported, or gibberish requests (e.g., weather, ordering food, flights).
- **7 Entity Types** (matching `extract_booking_details()`):
  - `shop_name` / `shop_id`, `course_name`, `addon_name`, `date`, `start_time`, `number_of_people`, `therapist_name` / `therapist_gender`, `duration`.
- **Language & Linguistic Coverage**:
  - Vietnamese with diacritics (`vi`), Vietnamese without diacritics (`vi_ascii`), English (`en`), Mixed Vietnamese-English (`mixed`).
  - Phenomena: missing info, user corrections, negation (e.g., *"không cần thêm đá nóng"*, *"don't book for tomorrow"*), multi-entity turns, ambiguous times/dates, and unsupported requests.

---

## 3. RAG Dataset Design (`rag_development_v2.jsonl`, `rag_holdout_v2.jsonl`)

- **Targets**: `50` development + `100` blind holdout = **150 questions**.
- **Ground-Truth Schema**: Every item specifies:
  - `id`, `split`, `language` (`en`, `vi`, `vi_ascii`, `mixed`), `category`
  - `question`: Natural user phrasing (paraphrased, not copied verbatim from headings)
  - `should_answer`: `true` or `false`
  - `gold_documents`: Source file(s) in `docs/knowledge/`
  - `gold_headings`: Ground-truth section heading(s)
  - `essential_facts`: Key factual points required in a valid answer (or `abstention_reason` when `should_answer=false`).
- **100-Question Holdout Distribution**:
  - Booking policies (`15`), Cancellation & modification (`15`), Services & treatments (`15`), Membership packages (`15`), Payment policies (`10`), English (`10`), Unaccented VI / mixed-language (`10`), Unsupported / out-of-scope (`10`).
- **Threshold Investigation**: Sweep cosine threshold (`0.20, 0.25, 0.30, 0.35, 0.40, 0.45`) **strictly on `rag_development_v2.jsonl`** to justify `0.35`, then evaluate `rag_holdout_v2.jsonl` once with frozen code.

---

## 4. E2E Dialogue (`e2e_scenarios_v2.jsonl`), Workload, Concurrency & Payment

- **E2E Dialogue (40 scenarios)**: `8` basic booking, `6` modification, `5` cancellation, `5` multi-guest/multi-service, `5` missing info & clarification, `4` FAQ interruption & recovery, `4` confirmation/expiration/retry, `3` invalid/unsupported input — each asserting expected state transitions and DB/mock invariants.
- **Workload (100 runs)**: `10` representative scenarios × `10` repetitions (reporting P50/P95 latency, throughput, error rate, completion rate, FAQ recovery, same-key replay), **separated** from real Redis + Flask integration runs.
- **Concurrency (400 competing requests)**: `4` groups × `100` concurrent threads on file-backed SQLite (`100` same-idempotency-key, `100` final qualified therapist, `100` final available bed, `100` create-vs-modify), verifying zero duplicate bookings, zero therapist overlaps, zero bed overlaps, and clean rollbacks.
- **Payment & HMAC (≥80 test cases)**: Preserving existing `62` tests + adding `20+` edge cases (concurrent duplicate webhook race, missing/empty `external_id`, package activation retry/atomicity, late webhook after hold expiry, etc.).
