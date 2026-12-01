"""Fixed synthetic mixed FAQ/booking workload for TA-10.

Run: venv/bin/python -m chatbot.evaluation.phase4_load
The baseline deliberately models the old synchronous FAQ call. No live DB or
model is involved, so results isolate event-loop responsiveness.
"""

import asyncio
import json
import time
from uuid import uuid4

from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.models import FAQSearchResponse
from chatbot.session.store import SessionData
from chatbot.tools.registry import ToolRegistry
from chatbot.tools.search_tools import FAQSearchTool, SearchShopsTool


class SlowKnowledge:
    def query(self, query, top_k=3):
        time.sleep(0.08)
        return []


class SlowFlask:
    async def get(self, path):
        await asyncio.sleep(0.005)
        return {"success": True, "data": [], "message": "Success"}


class MemorySessions:
    def __init__(self):
        self.sessions = {}

    async def get_session(self, session_id):
        return self.sessions.get(session_id)

    async def create_session(self, session_id, user_id):
        session = SessionData(session_id=session_id)
        self.sessions[session_id] = session
        return session

    async def save_session(self, session):
        self.sessions[session.session_id] = session


class BlockingFAQSearch(FAQSearchTool):
    async def execute(self, request):
        self._knowledge_service.query(request.query, top_k=request.topK)
        return FAQSearchResponse(success=True, data=[], message="Found 0 relevant chunks")


def percentile(values, p):
    ordered = sorted(values)
    return round(ordered[max(0, __import__("math").ceil(len(ordered) * p) - 1)] * 1000, 1)


async def run_once(threaded):
    knowledge = SlowKnowledge()
    registry = ToolRegistry()
    registry.register("faqSearch", FAQSearchTool(knowledge) if threaded else BlockingFAQSearch(knowledge))
    registry.register("searchShops", SearchShopsTool(SlowFlask()))
    endpoint = ChatEndpoint(session_store=MemorySessions(), tool_registry=registry)
    endpoint._initialized = True
    start = time.perf_counter()
    booking_times = []

    async def faq():
        response = await endpoint.process_message(ChatRequest(
            message="What is your cancellation policy?", session_id=str(uuid4())))
        assert response.success

    async def booking():
        response = await endpoint.process_message(ChatRequest(
            message="show me shops", session_id=str(uuid4())))
        assert response.success
        booking_times.append(time.perf_counter() - start)

    tasks = []
    for _ in range(12):
        tasks.append(asyncio.create_task(faq()))
        tasks.extend(asyncio.create_task(booking()) for _ in range(2))
    await asyncio.gather(*tasks)
    return {"faq_requests": 12, "booking_requests": 24,
            "booking_p50_ms": percentile(booking_times, .5),
            "booking_p95_ms": percentile(booking_times, .95)}


async def main():
    return {"workload": "phase4_mixed_v1", "runs": [
        {"before": await run_once(False), "after": await run_once(True)}
        for _ in range(3)
    ]}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main()), indent=2))
