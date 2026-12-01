"""Tests for tools — read-only HTTP wrapper tools"""
from datetime import date, time
from unittest.mock import AsyncMock, MagicMock

import pytest
from chatbot.gateway.client import HTTPClient
from chatbot.models import (
    CheckEligibilityRequest,
    FAQSearchRequest,
    GetTherapistsRequest,
    LookupBookingRequest,
    SearchAvailableSlotsRequest,
    SearchCoursesRequest,
    SearchShopsRequest,
)
from chatbot.tools.search_tools import (
    CheckEligibilityTool,
    FAQSearchTool,
    GetTherapistsTool,
    LookupBookingTool,
    SearchAvailableSlotsTool,
    SearchCoursesTool,
    SearchShopsTool,
)


def make_client_mock(response_data: dict) -> HTTPClient:
    client = HTTPClient()
    client.get = AsyncMock(return_value=response_data)
    client.post = AsyncMock(return_value=response_data)
    return client


@pytest.mark.asyncio
async def test_search_shops_tool() -> None:
    client = make_client_mock({
        "success": True,
        "data": [
            {
                "shopId": 1,
                "shopName": "Spa A",
                "address": "123 Main",
                "phoneNumber": "0123456789",
                "status": "Open",
                "openTime": "08:00:00",
                "closeTime": "21:00:00",
            }
        ],
        "message": "Success",
    })
    tool = SearchShopsTool(client)
    result = await tool.execute(SearchShopsRequest())
    assert result.success is True
    assert len(result.data) == 1
    assert result.data[0].shopName == "Spa A"
    client.get.assert_called_once_with("/shops")


@pytest.mark.asyncio
async def test_search_courses_tool() -> None:
    client = make_client_mock({
        "success": True,
        "data": [
            {
                "courseId": 1,
                "courseName": "Thai Massage",
                "duration": 60,
                "price": 500000,
                "courseType": "main",
                "status": "Active",
            }
        ],
        "message": "Success",
    })
    tool = SearchCoursesTool(client)
    result = await tool.execute(SearchCoursesRequest(shopId=1))
    assert result.success is True
    assert len(result.data) == 1
    assert result.data[0].courseName == "Thai Massage"
    client.get.assert_called_once_with("/shops/1/courses", params={})


@pytest.mark.asyncio
async def test_search_courses_with_type_filter() -> None:
    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = SearchCoursesTool(client)
    await tool.execute(SearchCoursesRequest(shopId=1, type="main"))
    client.get.assert_called_once_with("/shops/1/courses", params={"type": "main"})


@pytest.mark.asyncio
async def test_search_available_slots_tool() -> None:
    client = make_client_mock({
        "success": True,
        "data": [
            {
                "startTime": "09:00:00",
                "endTime": "10:00:00",
                "availableCapacity": 2,
            }
        ],
        "message": "Success",
    })
    tool = SearchAvailableSlotsTool(client)
    request = SearchAvailableSlotsRequest(
        shopId=1,
        date=date(2026, 7, 15),
        duration=60,
        numberOfPeople=2,
    )
    result = await tool.execute(request)
    assert result.success is True
    assert len(result.data) == 1
    client.get.assert_called_once()


@pytest.mark.asyncio
async def test_search_booking_slots_tool_uses_verified_booking_route() -> None:
    from chatbot.models import SearchBookingSlotsRequest
    from chatbot.tools.search_tools import SearchBookingSlotsTool

    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = SearchBookingSlotsTool(client)
    result = await tool.execute(SearchBookingSlotsRequest(
        bookingId=91, date=date(2030, 1, 4), accessToken="verified-token",
    ))
    assert result.success
    client.get.assert_awaited_once_with(
        "/bookings/91/available-slots",
        params={"date": "2030-01-04"},
        headers={"Authorization": "Bearer verified-token"},
    )


@pytest.mark.asyncio
async def test_search_available_slots_with_therapists() -> None:
    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = SearchAvailableSlotsTool(client)
    request = SearchAvailableSlotsRequest(
        shopId=1,
        date=date(2026, 7, 15),
        duration=60,
        numberOfPeople=2,
        showTherapists=True,
    )
    await tool.execute(request)
    call_args = client.get.call_args
    assert call_args[1]["params"]["show_therapists"] == "true"


@pytest.mark.asyncio
async def test_search_available_slots_sends_start_time_in_api_format() -> None:
    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = SearchAvailableSlotsTool(client)
    request = SearchAvailableSlotsRequest(
        shopId=1,
        date=date(2026, 11, 22),
        duration=15,
        numberOfPeople=2,
        startTime=time(17, 0),
    )

    await tool.execute(request)

    assert client.get.await_args.kwargs["params"]["startTime"] == "17:00"


@pytest.mark.asyncio
async def test_get_therapists_tool() -> None:
    client = make_client_mock({
        "success": True,
        "data": [
            {"therapistId": 1, "name": "Anna", "gender": "Female", "isAvailable": True}
        ],
        "message": "Success",
    })
    tool = GetTherapistsTool(client)
    request = GetTherapistsRequest(
        shopId=1,
        date=date(2026, 7, 15),
        startTime=time(9, 0),
    )
    result = await tool.execute(request)
    assert result.success is True
    assert len(result.data) == 1
    assert result.data[0].name == "Anna"
    client.get.assert_called_once_with(
        "/shops/1/available-therapists",
        params={"date": "2026-07-15", "startTime": "09:00", "duration": 60},
    )


@pytest.mark.asyncio
async def test_get_therapists_with_gender() -> None:
    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = GetTherapistsTool(client)
    request = GetTherapistsRequest(
        shopId=1,
        date=date(2026, 7, 15),
        startTime=time(9, 0),
        gender="Female",
    )
    await tool.execute(request)
    call_args = client.get.call_args
    assert call_args[1]["params"]["gender"] == "Female"


@pytest.mark.asyncio
async def test_lookup_booking_by_code() -> None:
    client = HTTPClient()
    client.get = AsyncMock(return_value={
        "success": True,
        "data": {"data": [{
            "bookingId": 120,
            "bookingCode": "BK20260715001",
            "shopId": 1,
            "shopName": "Spa A",
            "phoneNumber": "0123456789",
            "bookingDate": "2026-07-15",
            "startTime": "10:00:00",
            "numberOfPeople": 1,
            "status": "Booked",
        }]},
        "message": "Success",
    })
    tool = LookupBookingTool(client)
    request = LookupBookingRequest(
        bookingCode="BK20260715001", phoneNumber="0123456789", accessToken="verified-token"
    )
    result = await tool.execute(request)
    assert result.success is True
    assert len(result.data) == 1
    client.get.assert_awaited_once_with("/bookings", params={"phone": "0123456789"}, headers={"Authorization": "Bearer verified-token"})


@pytest.mark.asyncio
async def test_lookup_code_without_phone_never_queries_all_bookings() -> None:
    from chatbot.gateway.errors import ChatbotError

    client = HTTPClient()
    client.get = AsyncMock()
    with pytest.raises(ChatbotError):
        await LookupBookingTool(client).execute(
            LookupBookingRequest(bookingCode="BK20260715001")
        )
    client.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_lookup_phone_without_verification_never_queries_bookings() -> None:
    from chatbot.gateway.errors import ChatbotError

    client = HTTPClient()
    client.get = AsyncMock()
    with pytest.raises(ChatbotError):
        await LookupBookingTool(client).execute(LookupBookingRequest(phoneNumber="0123456789"))
    client.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_lookup_booking_by_phone() -> None:
    client = make_client_mock({
        "success": True,
        "data": [],
        "message": "Success",
        "pagination": {"page": 1, "size": 20, "total": 0, "totalPages": 0},
    })
    tool = LookupBookingTool(client)
    request = LookupBookingRequest(phoneNumber="0123456789", accessToken="verified-token")
    result = await tool.execute(request)
    assert result.success is True
    client.get.assert_called_once_with("/bookings", params={"phone": "0123456789"}, headers={"Authorization": "Bearer verified-token"})


@pytest.mark.asyncio
async def test_check_eligibility_tool() -> None:
    client = make_client_mock({
        "success": True,
        "data": {
            "customerId": 5,
            "isEligible": True,
            "memberRank": "Gold",
            "visitCount": 10,
            "isBlocked": False,
        },
        "message": "Success",
    })
    tool = CheckEligibilityTool(client)
    request = CheckEligibilityRequest(phoneNumber="0123456789")
    result = await tool.execute(request)
    assert result.success is True
    assert result.data.isEligible is True
    assert result.data.memberRank == "Gold"
    client.post.assert_called_once_with(
        "/booking-eligibility-checks", json={"phoneNumber": "0123456789"}
    )


@pytest.mark.asyncio
async def test_faq_search_tool() -> None:
    knowledge_service = MagicMock()
    knowledge_service.query = MagicMock(return_value=[])
    tool = FAQSearchTool(knowledge_service)
    request = FAQSearchRequest(query="How to book?")
    result = await tool.execute(request)
    assert result.success is True
    assert result.message is not None
    knowledge_service.query.assert_called_once_with("How to book?", top_k=3)


def test_search_shops_tool_name() -> None:
    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = SearchShopsTool(client)
    assert tool.name == "searchShops"


def test_search_courses_tool_name() -> None:
    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = SearchCoursesTool(client)
    assert tool.name == "searchCourses"


def test_search_available_slots_tool_name() -> None:
    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = SearchAvailableSlotsTool(client)
    assert tool.name == "searchAvailableSlots"


def test_get_therapists_tool_name() -> None:
    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = GetTherapistsTool(client)
    assert tool.name == "getTherapists"


def test_lookup_booking_tool_name() -> None:
    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = LookupBookingTool(client)
    assert tool.name == "lookupBooking"


def test_check_eligibility_tool_name() -> None:
    client = make_client_mock({"success": True, "data": [], "message": "Success"})
    tool = CheckEligibilityTool(client)
    assert tool.name == "checkEligibility"


def test_faq_search_tool_name() -> None:
    knowledge_service = MagicMock()
    knowledge_service.query = MagicMock(return_value=[])
    tool = FAQSearchTool(knowledge_service)
    assert tool.name == "faqSearch"


@pytest.mark.asyncio
async def test_faq_search_tool_with_results() -> None:
    """Test FAQ search tool returns properly formatted citations."""
    from chatbot.knowledge.knowledge_service import KnowledgeResult

    knowledge_service = MagicMock()
    knowledge_service.query = MagicMock(
        return_value=[
            KnowledgeResult(
                chunk_id="001",
                source_file="/docs/knowledge/faq.md",
                title="FAQ",
                heading="Opening Hours",
                content="We are open from 10am to 10pm",
                score=0.95,
            )
        ]
    )
    tool = FAQSearchTool(knowledge_service)
    request = FAQSearchRequest(query="What are your hours?", topK=3)
    result = await tool.execute(request)

    assert result.success is True
    assert len(result.data) == 1
    item = result.data[0]
    assert item.content == "We are open from 10am to 10pm"
    assert item.score == 0.95
    assert item.citation.source_file == "/docs/knowledge/faq.md"
    assert item.citation.document_title == "FAQ"
    assert item.citation.heading == "Opening Hours"
