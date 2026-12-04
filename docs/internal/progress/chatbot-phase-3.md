# Chatbot technical audit — Phase 3 evidence

**Date:** 2026-12-01
**Task:** TA-17, recommend feasible booking alternatives. These results are local, using the fixed `alternatives_v1` scenario set in `chatbot/tests/test_phase3_alternatives.py`, mocked Flask search responses, and SQLite Flask route tests. They do not measure production traffic or non-SQLite concurrency.

## Decision rule and safety gates

When the requested creation slot is unavailable, the chatbot searches a bounded neighborhood of the saved draft: the requested date and next two dates; other listed durations and main services at the chosen branch; up to three smaller party sizes; up to three other open branches offering the same named service; and qualified staff alternatives for a single guest. It never derives capacity or staff qualification itself. Every displayed tuple comes from a Flask catalog option and a Flask availability response with enough capacity. Cross-branch service IDs are taken from that branch's Flask catalog. Multi-course bookings keep the existing same-branch time suggestions because the current booking flow cannot safely remap their add-ons across branches.

The deterministic rank preserves, in order: guest count, service name, branch, date, duration, staff preference, price, then distance from the stated time. IDs and time break ties. Search is capped at 24 extra slot queries and three displayed options. The message names each changed preference and the price, says the result is provisional, and asks for an option number. An affirmative reply alone does not select an option. Selecting one triggers a fresh Flask availability call and a slot confirmation; the final create confirmation rechecks availability again. A stale option is discarded without a write. Availability failures do not become invented explanations.

For an existing booking, a new authenticated Flask endpoint checks availability while excluding that booking's own reservation. Only the verified booking owner or an already authorized role can call it. The chatbot checks a proposed date/time before preparing a modify action and again after confirmation, before the keyed write. If it is unavailable, it offers up to three Flask-returned nearby times; the customer must choose one and pass the same checks. Flask still performs the final modification validation and write.

## Fixed scenario results

Command from the repository root:

```sh
venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider chatbot/tests/test_phase3_alternatives.py
```

The nine labeled scenarios cover nearby-time ranking, a later date, another duration, another service, a smaller party, another branch with a different catalog course ID, a different qualified staff member, another staff gender, and no feasible option. The mocked responses contain **10 feasible tuples** across the eight positive scenarios. The search returned all **10/10** in deterministic order, with **0 invented tuples** and **0 unsupported shop/course/staff IDs**; the negative scenario returned **0** suggestions. Each returned tuple was checked against the exact mocked Flask response, capacity, and qualified staff IDs. The test reruns each scenario to check ordering, and checks the expected first option and stated tradeoff. This is coverage of the fixed bounded scenarios, not all possible store inventories.

The same file contains five further checks: create alternatives require an option choice, a fresh check, slot confirmation, and final confirmation before one write; a stale create option causes zero writes; Vietnamese alternative copy retains catalog names; modify alternatives require a new choice and fresh check before one write; and a failed final modify recheck causes zero writes. Result: **14 passed**. In these flows, prematurely confirmed or written alternatives: **0**.

Flask route tests use an occupied two-guest booking to confirm that public availability omits its time while the authorized booking-specific response includes it, with unauthenticated and different-phone requests rejected. The real Flask/chatbot contract test observes two authorized availability GETs before a modification PATCH and one PATCH after confirmation.

## Regression verification

```sh
venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider chatbot/tests
# from spa-booking-api:
PYTHONPATH=.. ../venv/bin/python -m pytest -q -x --disable-warnings -p no:cacheprovider tests
git diff --check
```

Final local results: **371 chatbot tests passed**; **113 Flask tests passed, 7 skipped**. The skipped tests require opt-in live Task 12 services. `git diff --check` passed. The local `mirakuru`/`psutil` permission traceback appears at interpreter shutdown after pytest exits and does not change the reported test exit code.
