"""Fixed local dialogue workload for TA-12; Flask writes are test doubles here.

Run: venv/bin/python -m chatbot.evaluation.phase5_workload --repeats 3
Pair with the SQLite Flask tests listed in the Phase 5 progress note.
"""

import argparse
import asyncio
import json

from chatbot.app.chat_endpoint import ChatRequest
from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.gateway.errors import GatewayTimeoutError
from chatbot.models import CreateBookingResponse
from chatbot.tests.test_customer_experience import setup_journey


VERSION = "phase5_dialogue_v1"
START = [
    "Book a massage for 2 people tomorrow at 5pm for 15m",
    "Shinjuku Store", "Full Body Massage", "yes", "0901234567",
]


async def _send(endpoint, message):
    return await endpoint.process_message(ChatRequest(message=message, session_id="s1"))


def _consistent(sessions, expected_phase):
    state = ConversationState(**sessions["s1"].conversation_state)
    state.assert_invariants()
    return state.phase == expected_phase and state.pending_action is None


async def run_case(name):
    endpoint, sessions, _, create = setup_journey([("17:00", 3 if name == "draft_correction" else 2)])
    turns = 0
    replies = []

    async def say(message):
        nonlocal turns
        turns += 1
        result = await _send(endpoint, message)
        replies.append(result)
        return result

    if name == "straight_booking":
        for message in START:
            await say(message)
        before_confirmation = create.execute.await_count == 0
        result = await say("yes")
        completed = result.phase == ConversationPhase.BOOKING_COMPLETE and before_confirmation
        recovery = None
    elif name == "faq_interruption":
        for message in START[:3]:
            await say(message)
        faq = await say("Do you offer services for couples?")
        resumed = "Would you like 17:00?" in faq.message
        for message in START[3:]:
            await say(message)
        result = await say("yes")
        completed = result.phase == ConversationPhase.BOOKING_COMPLETE
        recovery = resumed and completed
    elif name == "draft_correction":
        for message in START:
            await say(message)
        changed = await say("Actually make it 3 people")
        correct_draft = changed.booking_progress["details"]["people"] == 3
        await say("yes")
        result = await say("yes")
        completed = result.phase == ConversationPhase.BOOKING_COMPLETE and correct_draft
        completed = completed and create.execute.await_args.args[0].numberOfPeople == 3
        recovery = None
    elif name == "timeout_reconciliation":
        for message in START:
            await say(message)
        key = ConversationState(**sessions["s1"].conversation_state).pending_action.arguments["idempotencyKey"]
        create.execute.side_effect = [GatewayTimeoutError(), CreateBookingResponse(
            success=True, bookingId=91, bookingCode="BK202611230001")]
        uncertain = await say("yes")
        result = await say("check result")
        keys = [str(call.args[0].idempotencyKey) for call in create.execute.await_args_list]
        completed = result.phase == ConversationPhase.BOOKING_COMPLETE
        recovery = uncertain.phase == ConversationPhase.BOOKING_UNCERTAIN and completed
        recovery = recovery and keys == [key, key]
    elif name == "concurrent_confirmation":
        for message in START:
            await say(message)
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_create(request):
            started.set()
            await release.wait()
            return CreateBookingResponse(success=True, bookingId=91,
                                         bookingCode="BK202611230001")

        create.execute.side_effect = slow_create
        first = asyncio.create_task(say("yes"))
        await started.wait()
        second = asyncio.create_task(say("yes"))
        await asyncio.sleep(0)
        release.set()
        outcomes = await asyncio.gather(first, second)
        completed = all(item.phase == ConversationPhase.BOOKING_COMPLETE for item in outcomes)
        recovery = None
    else:
        raise ValueError(name)

    expected = ConversationPhase.BOOKING_COMPLETE
    return {
        "name": name, "turns": turns, "completed": bool(completed),
        "interruption_recovered": recovery if name == "faq_interruption" else None,
        "uncertain_write_recovered": recovery if name == "timeout_reconciliation" else None,
        "write_calls": create.execute.await_count,
        "duplicate_prevented": create.execute.await_count == 1 if name == "concurrent_confirmation" else None,
        "state_consistent": _consistent(sessions, expected),
    }


async def evaluate(repeats):
    names = ("straight_booking", "faq_interruption", "draft_correction",
             "timeout_reconciliation", "concurrent_confirmation")
    runs = []
    for repeat in range(repeats):
        cases = [await run_case(name) for name in names]
        runs.append({"repeat": repeat + 1, "cases": cases,
                     "completed": sum(case["completed"] for case in cases),
                     "state_consistent": sum(case["state_consistent"] for case in cases)})
    return {"version": VERSION, "repeats": repeats, "cases_per_repeat": len(names),
            "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    print(json.dumps(asyncio.run(evaluate(args.repeats)), indent=2))


if __name__ == "__main__":
    main()
