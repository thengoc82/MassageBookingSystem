import asyncio
import sqlite3
from uuid import uuid4

import pytest

from chatbot.observability.events import operation_trace, record, span, summary, trace
from chatbot.observability.tracing import set_operation_id, set_trace_id
from chatbot.tools.registry import ToolRegistry
from chatbot.tools.search_tools import FAQSearchTool
from chatbot.models import FAQSearchRequest


def test_durable_trace_and_aggregate_survive_new_reader(tmp_path, monkeypatch):
    path = tmp_path / "trace.sqlite3"
    monkeypatch.setenv("CHATBOT_TELEMETRY_DB_PATH", str(path))
    request_id, operation_id = str(uuid4()), str(uuid4())
    set_trace_id(request_id)
    set_operation_id(operation_id)
    try:
        record("write", "createBooking", "in_progress")
        with span("flask_api", "POST /bookings"):
            pass
        record("write", "booking", "committed")
        record("write", "booking", "committed")  # replay must not inflate success
        record("result", "chat", "ok")
        record("request", "chat", "ok", 12.5)
    finally:
        set_trace_id("")
        set_operation_id("")
    events = trace(request_id, str(path))
    assert [event["kind"] for event in events] == [
        "write", "flask_api", "write", "write", "result", "request",
    ]
    assert {event["operation_id"] for event in events} == {operation_id}
    assert {event["request_id"] for event in operation_trace(operation_id, str(path))} == {request_id}
    assert summary(str(path))["confirmed_attempt_success_rate"] == 1
    with sqlite3.connect(path) as db:
        fields = [row[1] for row in db.execute("PRAGMA table_info(events)")]
    assert "message" not in fields and "phone" not in fields and "token" not in fields


@pytest.mark.asyncio
async def test_slow_faq_retrieval_does_not_block_another_chat_task():
    import time

    class SlowKnowledge:
        def query(self, query, top_k=3):
            time.sleep(0.15)
            return []

    registry = ToolRegistry()
    registry.register("faqSearch", FAQSearchTool(SlowKnowledge()))
    tick = asyncio.Event()

    async def unrelated_booking_task():
        await asyncio.sleep(0.02)
        tick.set()

    faq = asyncio.create_task(registry.get("faqSearch").execute(FAQSearchRequest(query="policy")))
    booking = asyncio.create_task(unrelated_booking_task())
    await asyncio.wait_for(tick.wait(), timeout=0.1)
    await asyncio.gather(faq, booking)
