"""Flask-computed slot suggestions: nearest free times, busy-slot recovery, and the write gate."""

from datetime import date, time, timedelta
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
import respx
from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.conversation.booking_details import local_today
from chatbot.conversation.state import BookingContext, ConversationPhase, ConversationState
from chatbot.gateway.client import HTTPClient
from chatbot.gateway.config import GatewayConfig
from chatbot.gateway.errors import (
    ChatbotErrorCode,
    GatewayTimeoutError,
    TimeSlotUnavailableError,
    map_flask_error,
)
from chatbot.models import (
    CreateBookingRequest,
    CreateBookingResponse,
    SearchAvailableSlotsResponse,
    SuggestSlotsRequest,
    SuggestSlotsResponse,
)
from chatbot.session.store import SessionData
from chatbot.tools.search_tools import SuggestSlotsTool

BOOKING_DATE = (local_today() + timedelta(days=2)).isoformat()
NEXT_DAY = (local_today() + timedelta(days=3)).isoformat()


def slot_response(*times: str, capacity: int = 2) -> SearchAvailableSlotsResponse:
    return SearchAvailableSlotsResponse(
        success=True,
        data=[{"startTime": t, "endTime": "20:00", "availableCapacity": capacity} for t in times],
        message="Success",
    )


def suggestion(day: str, start: str, *names: str) -> dict:
    return {
        "date": day, "startTime": start, "endTime": "20:00", "availableCapacity": 2,
        "availableTherapists": [{"therapistId": i + 1, "name": n} for i, n in enumerate(names)],
    }


def suggest_response(*items: dict) -> SuggestSlotsResponse:
    return SuggestSlotsResponse(success=True, data=list(items), message="Success")


def make_endpoint(
    initial: SearchAvailableSlotsResponse,
    suggestions: SuggestSlotsResponse | Exception | None = None,
    booking_date: str | None = BOOKING_DATE,
) -> tuple[ChatEndpoint, dict[str, SessionData], MagicMock, MagicMock, MagicMock]:
    state = ConversationState(
        phase=ConversationPhase.COLLECTING_INFO,
        booking_context=BookingContext(
            shop_id=1, shop_name="Shinjuku Store", course_id=7, course_name="Full Body Massage",
            duration=60, date=booking_date, number_of_people=2,
        ),
    )
    sessions = {"s1": SessionData(session_id="s1", conversation_state=state.model_dump())}
    store = MagicMock()
    store.get_session = AsyncMock(
        side_effect=lambda sid: SessionData.model_validate_json(sessions[sid].model_dump_json())
    )

    async def save_session(session: SessionData) -> None:
        sessions[session.session_id] = SessionData.model_validate_json(session.model_dump_json())

    store.save_session = AsyncMock(side_effect=save_session)

    slots_tool = MagicMock()
    slots_tool.execute = AsyncMock(return_value=initial)
    suggest_tool = MagicMock()
    if isinstance(suggestions, Exception):
        suggest_tool.execute = AsyncMock(side_effect=suggestions)
    else:
        suggest_tool.execute = AsyncMock(return_value=suggestions or suggest_response())
    create_tool = MagicMock()
    create_tool.RequestModel = CreateBookingRequest
    create_tool.execute = AsyncMock(return_value=CreateBookingResponse(
        success=True, bookingId=91, bookingCode="BK202611230001", message="Booked"
    ))
    registry = MagicMock()
    registry.get.side_effect = lambda name: {
        "searchAvailableSlots": slots_tool,
        "suggestSlots": suggest_tool,
        "createBooking": create_tool,
    }.get(name)
    endpoint = ChatEndpoint(session_store=store, tool_registry=registry)
    endpoint._initialized = True
    return endpoint, sessions, slots_tool, suggest_tool, create_tool


async def send(endpoint: ChatEndpoint, message: str):
    return await endpoint.process_message(ChatRequest(message=message, session_id="s1"))


def saved_state(sessions: dict[str, SessionData]) -> ConversationState:
    return ConversationState(**sessions["s1"].conversation_state)


@pytest.mark.asyncio
async def test_busy_time_offers_flask_suggestions_from_later_days() -> None:
    endpoint, sessions, _, suggest_tool, create_tool = make_endpoint(
        slot_response("09:00"),
        suggest_response(suggestion(NEXT_DAY, "17:00", "Tanaka Yuki"), suggestion(NEXT_DAY, "17:15")),
    )

    response = await send(endpoint, "5pm")

    assert response.phase == ConversationPhase.SEARCHING_SLOTS
    assert "17:00 is unavailable" in response.message
    assert f"{NEXT_DAY} 17:00" in response.message
    assert response.data["suggestions"][0] == {
        "date": NEXT_DAY, "startTime": "17:00", "endTime": "20:00", "therapists": ["Tanaka Yuki"],
    }
    request = suggest_tool.execute.await_args.args[0]
    assert (request.shopId, request.numberOfPeople, request.duration) == (1, 2, 60)
    assert request.startTime == time(17, 0) and request.date.isoformat() == BOOKING_DATE
    assert saved_state(sessions).suggested_slots == response.data["suggestions"]
    create_tool.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_same_day_suggestions_keep_the_nearby_times_wording() -> None:
    endpoint, sessions, *_ = make_endpoint(
        slot_response("09:00"),
        suggest_response(suggestion(BOOKING_DATE, "16:45"), suggestion(BOOKING_DATE, "17:15")),
    )

    response = await send(endpoint, "5pm")

    assert "Nearby available times: 16:45, 17:15." in response.message
    assert saved_state(sessions).suggested_slot_times == ["16:45", "17:15"]


@pytest.mark.asyncio
async def test_vietnamese_reply_localises_cross_day_suggestions() -> None:
    endpoint, *_ = make_endpoint(
        slot_response("09:00"), suggest_response(suggestion(NEXT_DAY, "17:00")),
    )

    response = await endpoint.process_message(ChatRequest(message="5pm", session_id="s1", locale="vi"))

    assert "Các giờ trống gần nhất" in response.message
    assert f"{NEXT_DAY} 17:00" in response.message


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [GatewayTimeoutError(), None])
async def test_suggest_slots_failure_falls_back_to_same_day_times(failure) -> None:
    endpoint, _, _, suggest_tool, _ = make_endpoint(
        slot_response("16:45", "18:00"),
        failure if failure else SuggestSlotsResponse(success=True, data=[], message="Success"),
    )

    response = await send(endpoint, "5pm")

    assert "Nearby available times: 16:45, 18:00." in response.message
    assert response.data is None
    suggest_tool.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_missing_suggest_tool_does_not_break_the_existing_flow() -> None:
    endpoint, _, slots_tool, _, _ = make_endpoint(slot_response("16:45"))
    endpoint._tool_registry.get.side_effect = {"searchAvailableSlots": slots_tool}.get

    response = await send(endpoint, "5pm")

    assert "Nearby available times: 16:45." in response.message


@pytest.mark.asyncio
async def test_relative_date_is_resolved_before_asking_flask_for_suggestions() -> None:
    endpoint, _, _, suggest_tool, _ = make_endpoint(
        slot_response("09:00"), suggest_response(suggestion(NEXT_DAY, "17:00")), booking_date=None,
    )

    await send(endpoint, "tomorrow at 5pm")

    tomorrow = local_today() + timedelta(days=1)
    assert suggest_tool.execute.await_args.args[0].date == tomorrow


@pytest.mark.asyncio
async def test_busy_write_rejection_surfaces_the_suggestions_flask_attached() -> None:
    endpoint, sessions, slots_tool, suggest_tool, create_tool = make_endpoint(slot_response("17:00"))
    create_tool.execute.side_effect = map_flask_error(
        422, "NO_BED_AVAILABLE", "Need 2 beds, only 1 available",
        {"suggestedSlots": [suggestion(NEXT_DAY, "10:00", "Sato Mei")]},
    )
    await send(endpoint, "5pm")
    await send(endpoint, "yes")
    await send(endpoint, "0901234567")
    create_tool.execute.assert_not_awaited()

    response = await send(endpoint, "yes")

    assert response.phase == ConversationPhase.SEARCHING_SLOTS
    assert "The selected slot could not be booked." in response.message
    assert f"{NEXT_DAY} 10:00" in response.message
    assert response.data["suggestions"][0]["therapists"] == ["Sato Mei"]
    create_tool.execute.assert_awaited_once()
    suggest_tool.execute.assert_not_awaited()
    assert saved_state(sessions).pending_action is None
    assert saved_state(sessions).booking_context.phone_number == "0901234567"


@pytest.mark.asyncio
async def test_choosing_a_suggested_slot_by_chip_text_rechecks_and_waits_for_confirmation() -> None:
    endpoint, sessions, slots_tool, _, create_tool = make_endpoint(
        slot_response("09:00"), suggest_response(suggestion(NEXT_DAY, "17:00")),
    )
    await send(endpoint, "5pm")
    slots_tool.execute.return_value = slot_response("17:00")

    response = await send(endpoint, f"Book 17:00 on {NEXT_DAY}")

    state = saved_state(sessions)
    assert state.booking_context.date == NEXT_DAY
    assert state.booking_context.start_time == "17:00"
    assert response.phase == ConversationPhase.SEARCHING_SLOTS
    assert state.offered_slot_time == "17:00"
    assert "Confirm this slot?" in response.message
    create_tool.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_ordinal_reply_picks_a_cross_day_suggestion() -> None:
    endpoint, sessions, slots_tool, _, _ = make_endpoint(
        slot_response("09:00"),
        suggest_response(suggestion(NEXT_DAY, "17:00"), suggestion(NEXT_DAY, "18:00")),
    )
    await send(endpoint, "5pm")
    slots_tool.execute.return_value = slot_response("18:00")

    await send(endpoint, "the second one")

    state = saved_state(sessions)
    assert (state.booking_context.date, state.booking_context.start_time) == (NEXT_DAY, "18:00")


def test_flask_busy_codes_map_to_slot_unavailable_and_keep_details() -> None:
    for code in ("SLOT_UNAVAILABLE", "INSUFFICIENT_THERAPISTS", "NO_BED_AVAILABLE"):
        error = map_flask_error(422, code, "busy", {"suggestedSlots": [suggestion(NEXT_DAY, "10:00")]})
        assert isinstance(error, TimeSlotUnavailableError)
        assert error.code == ChatbotErrorCode.TIME_SLOT_UNAVAILABLE
        assert error.details["suggestedSlots"][0]["startTime"] == "10:00"


@pytest.mark.asyncio
@respx.mock
async def test_http_client_keeps_flask_error_details() -> None:
    respx.post("http://flask.test/api/bookings").mock(return_value=httpx.Response(422, json={
        "success": False,
        "error": {
            "code": "NO_BED_AVAILABLE", "message": "no beds",
            "details": {"suggestedSlots": [suggestion(NEXT_DAY, "10:00")]},
        },
    }))
    client = HTTPClient(GatewayConfig(flask_base_url="http://flask.test/api", max_retries=0))

    with pytest.raises(TimeSlotUnavailableError) as raised:
        await client.post("/bookings", json={})
    await client.close()

    assert raised.value.details["suggestedSlots"][0]["date"] == NEXT_DAY


@pytest.mark.asyncio
@respx.mock
async def test_suggest_slots_tool_calls_flask_with_the_requested_filters() -> None:
    route = respx.get("http://flask.test/api/shops/2/suggest-slots").mock(
        return_value=httpx.Response(200, json={
            "success": True, "message": "Success",
            "data": [suggestion(BOOKING_DATE, "14:30", "Ito Hana")],
        })
    )
    client = HTTPClient(GatewayConfig(flask_base_url="http://flask.test/api", max_retries=0))

    result = await SuggestSlotsTool(client).execute(SuggestSlotsRequest(
        shopId=2, date=date.fromisoformat(BOOKING_DATE), startTime=time(14, 0), duration=60,
        numberOfPeople=1, gender="Female", limit=3,
    ))
    await client.close()

    params = dict(route.calls.last.request.url.params)
    assert params == {
        "date": BOOKING_DATE, "startTime": "14:00", "duration": "60", "numberOfPeople": "1",
        "limit": "3", "searchDays": "3", "gender": "Female",
    }
    assert result.data[0].availableTherapists[0].name == "Ito Hana"
