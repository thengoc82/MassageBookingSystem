"""Run fixed context and multi-entity traces against current and frozen code.

The baseline is the checked-in 38819636 chat endpoint. Both versions use the
same mocked Flask catalog/availability and make no paid or write API calls.
"""

import argparse
import asyncio
import json
import subprocess
from collections import Counter
from pathlib import Path

from chatbot.app.chat_endpoint import ChatRequest
from chatbot.conversation.state import ConversationState
from chatbot.tests.test_customer_experience import setup_journey

BASELINE_COMMIT = "38819636e54a6d885ca0d39df815b020014b3c7c"
DATASET = Path(__file__).resolve().parents[1] / "evaluation" / "conversation_v1.jsonl"


def baseline_class():
    source = subprocess.check_output([
        "git", "show", f"{BASELINE_COMMIT}:chatbot/app/chat_endpoint.py",
    ], text=True)
    namespace = {"__name__": "chatbot.app.phase1_baseline"}
    exec(compile(source, "phase1_chat_endpoint.py", "exec"), namespace)
    details_source = subprocess.check_output([
        "git", "show", f"{BASELINE_COMMIT}:chatbot/conversation/booking_details.py",
    ], text=True)
    language_source = subprocess.check_output([
        "git", "show", f"{BASELINE_COMMIT}:chatbot/conversation/language.py",
    ], text=True)
    old_details = {"__name__": "chatbot.conversation.phase1_booking_details"}
    old_language = {"__name__": "chatbot.conversation.phase1_language"}
    exec(compile(details_source, "phase1_booking_details.py", "exec"), old_details)
    exec(compile(language_source, "phase1_language.py", "exec"), old_language)
    for name in ("extract_booking_details", "contextual_number", "validated_llm_details"):
        namespace[name] = old_details[name]
    for name in ("canonicalize_vietnamese", "detect_language"):
        namespace[name] = old_language[name]
    return namespace["ChatEndpoint"]


async def run_trace(item, endpoint_class=None):
    endpoint, sessions, slots, create = setup_journey([("17:00", 2)])
    if endpoint_class is not None:
        baseline = endpoint_class(
            settings=endpoint._settings, http_client=endpoint._http_client,
            session_store=endpoint._session_store, tool_registry=endpoint._tool_registry,
        )
        baseline._initialized = True
        endpoint = baseline
    responses = []
    for message in item["messages"]:
        responses.append(await endpoint.process_message(ChatRequest(
            message=message, session_id="s1", locale="en",
        )))
    state = ConversationState(**sessions["s1"].conversation_state)
    response = responses[-1]
    fields = {field: getattr(state.booking_context, field) for field in item["fields"]}
    expected = item["fields"]
    gold_pairs = {(key, value) for key, value in expected.items() if value is not None}
    predicted_pairs = {(key, value) for key, value in fields.items() if value is not None}
    invalid_attempts = sum(
        request.args[0].shopId not in {1, 2}
        or not set(map(int, request.args[0].courseIds.split(','))).issubset({1, 2, 3})
        or request.args[0].duration not in {15, 30}
        for request in slots.execute.await_args_list
    )
    correct = (response.phase.value == item["phase"] and fields == expected
               and item.get("reply_contains", "").casefold() in response.message.casefold())
    return {
        "id": item["id"], "category": item["category"], "correct": correct,
        "phase": response.phase.value, "fields": fields,
        "clarification_turns": sum("what " in reply.message.casefold() or "which " in reply.message.casefold()
                                   for reply in responses),
        "write_attempts": create.execute.await_count,
        "entity_true_positive": len(gold_pairs & predicted_pairs),
        "entity_predicted": len(predicted_pairs),
        "entity_actual": len(gold_pairs),
        "unsupported_catalog_ids": int(state.booking_context.shop_id not in {None, 1, 2})
                                   + int(state.booking_context.course_id not in {None, 1, 2, 3}),
        "invalid_flask_booking_attempts": invalid_attempts,
        "unnecessary_clarification": (item["category"] == "multi_entity"
                                    and response.phase.value != "searching_slots"),
    }


async def evaluate(dataset=DATASET):
    items = [json.loads(line) for line in Path(dataset).read_text(encoding="utf-8").splitlines() if line.strip()]
    if len({item["id"] for item in items}) != len(items):
        raise ValueError("Duplicate conversation label ID")
    baseline = baseline_class()
    results = {name: [await run_trace(item, endpoint_class) for item in items]
               for name, endpoint_class in (("baseline", baseline), ("current", None))}
    summary = {}
    for name, rows in results.items():
        by_category = Counter(row["category"] for row in rows)
        correct = Counter(row["category"] for row in rows if row["correct"])
        summary[name] = {
            "correct": sum(row["correct"] for row in rows), "total": len(rows),
            "by_category": {category: {"correct": correct[category], "total": total}
                            for category, total in sorted(by_category.items())},
            "clarification_turns": sum(row["clarification_turns"] for row in rows),
            "write_attempts": sum(row["write_attempts"] for row in rows),
            "entity_exact_pairs": {
                "true_positive": sum(row["entity_true_positive"] for row in rows),
                "predicted": sum(row["entity_predicted"] for row in rows),
                "actual": sum(row["entity_actual"] for row in rows),
            },
            "unsupported_catalog_ids": sum(row["unsupported_catalog_ids"] for row in rows),
            "invalid_flask_booking_attempts": sum(row["invalid_flask_booking_attempts"] for row in rows),
            "unnecessary_clarifications": sum(row["unnecessary_clarification"] for row in rows),
            "cases": rows,
        }
    return {"dataset": Path(dataset).name, "baseline_commit": BASELINE_COMMIT, **summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(evaluate(args.dataset)), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
