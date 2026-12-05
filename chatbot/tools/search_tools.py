# chatbot/tools/search_tools.py
import asyncio
from chatbot.gateway.client import HTTPClient
from chatbot.gateway.errors import ChatbotError, ChatbotErrorCode
from chatbot.knowledge.knowledge_service import KnowledgeService
from chatbot.observability.events import span
from chatbot.models import (
    CheckEligibilityRequest,
    CheckEligibilityResponse,
    CheckPackageHoldEligibilityRequest,
    CheckPackageHoldEligibilityResponse,
    FAQCitation,
    FAQItem,
    FAQSearchRequest,
    FAQSearchResponse,
    GetInvoiceRequest,
    GetInvoiceResponse,
    GetLoyaltyRequest,
    GetLoyaltyResponse,
    GetPackageDetailRequest,
    GetPackageDetailResponse,
    GetTherapistsRequest,
    GetTherapistsResponse,
    GetTherapistProfileRequest,
    GetTherapistProfileResponse,
    ListCustomerPackagesRequest,
    ListCustomerPackagesResponse,
    ListInvoicesRequest,
    ListInvoicesResponse,
    ListPackagePlansRequest,
    ListPackagePlansResponse,
    PreviewPackageScheduleRequest,
    PreviewPackageScheduleResponse,
    ListTherapistsRequest,
    ListTherapistsResponse,
    LookupBookingRequest,
    LookupBookingResponse,
    SearchAvailableSlotsRequest,
    SearchAvailableSlotsResponse,
    SearchBookingSlotsRequest,
    SearchCoursesRequest,
    SearchCoursesResponse,
    SearchShopsRequest,
    SearchShopsResponse,
    SuggestSlotsRequest,
    SuggestSlotsResponse,
)
from chatbot.tools.base import BaseTool


class SearchShopsTool(BaseTool[SearchShopsRequest, SearchShopsResponse]):
    """Tool to search for all available shops."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("searchShops", SearchShopsRequest, SearchShopsResponse)
        self._client = http_client

    async def execute(self, request: SearchShopsRequest) -> SearchShopsResponse:
        response = await self._client.get("/shops")
        return SearchShopsResponse(**response)


class SearchCoursesTool(BaseTool[SearchCoursesRequest, SearchCoursesResponse]):
    """Tool to search for courses at a specific shop."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("searchCourses", SearchCoursesRequest, SearchCoursesResponse)
        self._client = http_client

    async def execute(self, request: SearchCoursesRequest) -> SearchCoursesResponse:
        if request.shopId is None:
            raise ChatbotError(ChatbotErrorCode.VALIDATION_ERROR, "shopId is required")
        path = f"/shops/{request.shopId}/courses"
        params = {}
        if request.type:
            params["type"] = request.type
        response = await self._client.get(path, params=params)
        return SearchCoursesResponse(**response)


class SearchAvailableSlotsTool(BaseTool[SearchAvailableSlotsRequest, SearchAvailableSlotsResponse]):
    """Tool to search for available time slots."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__(
            "searchAvailableSlots",
            SearchAvailableSlotsRequest,
            SearchAvailableSlotsResponse,
        )
        self._client = http_client


    async def execute(self, request: SearchAvailableSlotsRequest) -> SearchAvailableSlotsResponse:
        path = f"/shops/{request.shopId}/available-slots"
        params = {
            "date": request.date.isoformat(),
            "duration": request.duration,
            "numberOfPeople": request.numberOfPeople,
        }
        if request.startTime:
            params["startTime"] = request.startTime.strftime("%H:%M")
        if request.courseIds:
            params["courseIds"] = request.courseIds
        if request.gender:
            params["gender"] = request.gender
        if request.showTherapists:
            params["show_therapists"] = "true"
        response = await self._client.get(path, params=params)
        return SearchAvailableSlotsResponse(**response)


class SearchBookingSlotsTool(BaseTool[SearchBookingSlotsRequest, SearchAvailableSlotsResponse]):
    """Read availability for an authorized existing booking, excluding itself."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("searchBookingSlots", SearchBookingSlotsRequest, SearchAvailableSlotsResponse)
        self._client = http_client

    async def execute(self, request: SearchBookingSlotsRequest) -> SearchAvailableSlotsResponse:
        response = await self._client.get(
            f"/bookings/{request.bookingId}/available-slots",
            params={"date": request.date.isoformat()},
            headers={"Authorization": f"Bearer {request.accessToken}"},
        )
        return SearchAvailableSlotsResponse(**response)


class SuggestSlotsTool(BaseTool[SuggestSlotsRequest, SuggestSlotsResponse]):
    """Nearest free slots to a requested time, computed by Flask (therapist and bed aware)."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("suggestSlots", SuggestSlotsRequest, SuggestSlotsResponse)
        self._client = http_client

    async def execute(self, request: SuggestSlotsRequest) -> SuggestSlotsResponse:
        params: dict[str, str | int] = {
            "date": request.date.isoformat(),
            "startTime": request.startTime.strftime("%H:%M"),
            "duration": request.duration,
            "numberOfPeople": request.numberOfPeople,
            "limit": request.limit,
            "searchDays": request.searchDays,
        }
        if request.gender:
            params["gender"] = request.gender
        if request.therapistId is not None:
            params["therapistId"] = request.therapistId
        if request.courseIds:
            params["courseIds"] = request.courseIds
        response = await self._client.get(f"/shops/{request.shopId}/suggest-slots", params=params)
        return SuggestSlotsResponse(**response)


class GetTherapistsTool(BaseTool[GetTherapistsRequest, GetTherapistsResponse]):
    """Tool to get available therapists at a specific time."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("getTherapists", GetTherapistsRequest, GetTherapistsResponse)
        self._client = http_client

    async def execute(self, request: GetTherapistsRequest) -> GetTherapistsResponse:
        path = f"/shops/{request.shopId}/available-therapists"
        params = {
            "date": request.date.isoformat(),
            "startTime": request.startTime.strftime("%H:%M"),
            "duration": request.duration,
        }
        if request.gender:
            params["gender"] = request.gender
        response = await self._client.get(path, params=params)
        return GetTherapistsResponse(**response)


class ListTherapistsTool(BaseTool[ListTherapistsRequest, ListTherapistsResponse]):
    """Read only the public therapist profile fields for a branch."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("listTherapists", ListTherapistsRequest, ListTherapistsResponse)
        self._client = http_client

    async def execute(self, request: ListTherapistsRequest) -> ListTherapistsResponse:
        response = await self._client.get(f"/shops/{request.shopId}/therapists")
        return ListTherapistsResponse(**response)


class GetTherapistProfileTool(BaseTool[GetTherapistProfileRequest, GetTherapistProfileResponse]):
    """Read a single public therapist profile; no private staff fields."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("getTherapistProfile", GetTherapistProfileRequest, GetTherapistProfileResponse)
        self._client = http_client

    async def execute(self, request: GetTherapistProfileRequest) -> GetTherapistProfileResponse:
        response = await self._client.get(f"/therapists/{request.therapistId}")
        return GetTherapistProfileResponse(**response)


class LookupBookingTool(BaseTool[LookupBookingRequest, LookupBookingResponse]):
    """Tool to look up booking by booking code or phone number."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("lookupBooking", LookupBookingRequest, LookupBookingResponse)
        self._client = http_client

    async def execute(self, request: LookupBookingRequest) -> LookupBookingResponse:
        if not request.phoneNumber:
            raise ChatbotError(
                ChatbotErrorCode.VALIDATION_ERROR,
                "A phone number is required to look up a booking",
            )
        if not request.accessToken:
            raise ChatbotError(ChatbotErrorCode.VALIDATION_ERROR, "Phone verification is required")
        page = 1
        all_listings: list[dict[str, Any]] = []
        while True:
            params: dict[str, Any] = {"phone": request.phoneNumber}
            if request.dateFrom:
                params["dateFrom"] = request.dateFrom
            if request.dateTo:
                params["dateTo"] = request.dateTo
            if page > 1:
                params["page"] = page
            response = await self._client.get("/bookings", params=params, headers={"Authorization": f"Bearer {request.accessToken}"})
            payload = response.get("data")
            listings = payload.get("data", []) if isinstance(payload, dict) else (payload or [])
            pagination = payload.get("pagination") if isinstance(payload, dict) else response.get("pagination")
            if request.bookingCode:
                matched = [
                    item for item in listings
                    if item.get("bookingCode") == request.bookingCode
                ]
                if matched:
                    all_listings = matched
                    break
            else:
                all_listings.extend(listings)
            if not pagination or page >= pagination.get("totalPages", page):
                break
            page += 1
        return LookupBookingResponse(
            success=bool(response.get("success")),
            data=all_listings,
            message=response.get("message", "Success"),
            pagination=pagination,
        )


class CheckEligibilityTool(BaseTool[CheckEligibilityRequest, CheckEligibilityResponse]):
    """Tool to check customer booking eligibility."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("checkEligibility", CheckEligibilityRequest, CheckEligibilityResponse)
        self._client = http_client

    async def execute(self, request: CheckEligibilityRequest) -> CheckEligibilityResponse:
        response = await self._client.post(
            "/booking-eligibility-checks", json={"phoneNumber": request.phoneNumber}
        )

        return CheckEligibilityResponse(**response)


class FAQSearchTool(BaseTool[FAQSearchRequest, FAQSearchResponse]):
    """Tool to search the FAQ knowledge base using vector search."""

    def __init__(self, knowledge_service: KnowledgeService) -> None:
        super().__init__("faqSearch", FAQSearchRequest, FAQSearchResponse)
        self._knowledge_service = knowledge_service

    async def execute(self, request: FAQSearchRequest) -> FAQSearchResponse:
        if not self._knowledge_service:
            raise ChatbotError(
                ChatbotErrorCode.INTERNAL_SERVER_ERROR,
                "Knowledge service not configured",
            )

        filters = {
            key: value for key, value in {
                "shop_id": request.shopId,
                "category": request.category,
                "language": request.language,
            }.items() if value is not None
        }
        # Embedding and psycopg2 are synchronous. Keep the whole query on one
        # worker thread so the store's connection is never used concurrently.
        with span("retrieval", "faq"):
            if filters:
                results = await asyncio.to_thread(
                    self._knowledge_service.query,
                    request.query, top_k=request.topK, filter=filters,
                )
            else:
                results = await asyncio.to_thread(
                    self._knowledge_service.query,
                    request.query, top_k=request.topK,
                )

        items = [
            FAQItem(
                content=result.content,
                score=result.score,
                citation=FAQCitation(
                    source_file=result.source_file,
                    document_title=result.title,
                    heading=result.heading,
                    document_id=result.document_id,
                    source=result.source,
                ),
            )
            for result in results
        ]

        return FAQSearchResponse(
            success=True,
            data=items,
            message=f"Found {len(items)} relevant chunks",
        )


def _require_access_token(token: str | None) -> dict[str, str]:
    if not token:
        raise ChatbotError(ChatbotErrorCode.VALIDATION_ERROR, "Phone verification is required")
    return {"Authorization": f"Bearer {token}"}


class ListPackagePlansTool(BaseTool[ListPackagePlansRequest, ListPackagePlansResponse]):
    """Tool to list active massage package plans."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("listPackagePlans", ListPackagePlansRequest, ListPackagePlansResponse)
        self._client = http_client

    async def execute(self, request: ListPackagePlansRequest) -> ListPackagePlansResponse:
        response = await self._client.get("/packages/plans")
        return ListPackagePlansResponse(**response)


class PreviewPackageScheduleTool(BaseTool[PreviewPackageScheduleRequest, PreviewPackageScheduleResponse]):
    """Tool to validate and preview a daily or weekly package schedule via Flask."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("previewPackageSchedule", PreviewPackageScheduleRequest, PreviewPackageScheduleResponse)
        self._client = http_client

    async def execute(self, request: PreviewPackageScheduleRequest) -> PreviewPackageScheduleResponse:
        params: dict[str, str | int] = {"startDate": request.startDate}
        if request.shopId is not None:
            params["shopId"] = request.shopId
        if request.courseId is not None:
            params["courseId"] = request.courseId
        if request.slotTime:
            params["slotTime"] = request.slotTime
        if request.weekday is not None:
            params["weekday"] = request.weekday
        if request.phone:
            params["phone"] = request.phone
        response = await self._client.get(f"/packages/plans/{request.planId}/preview", params=params)
        return PreviewPackageScheduleResponse(**response)


class ListCustomerPackagesTool(BaseTool[ListCustomerPackagesRequest, ListCustomerPackagesResponse]):
    """Tool to list a verified customer's purchased packages."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("listCustomerPackages", ListCustomerPackagesRequest, ListCustomerPackagesResponse)
        self._client = http_client

    async def execute(self, request: ListCustomerPackagesRequest) -> ListCustomerPackagesResponse:
        headers = _require_access_token(request.accessToken)
        response = await self._client.get(
            "/packages",
            params={"phone": request.phoneNumber},
            headers=headers,
        )
        return ListCustomerPackagesResponse(**response)


class GetPackageDetailTool(BaseTool[GetPackageDetailRequest, GetPackageDetailResponse]):
    """Tool to get detailed package info including usage history."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("getPackageDetail", GetPackageDetailRequest, GetPackageDetailResponse)
        self._client = http_client

    async def execute(self, request: GetPackageDetailRequest) -> GetPackageDetailResponse:
        headers = _require_access_token(request.accessToken)
        response = await self._client.get(
            f"/packages/{request.packageId}",
            headers=headers,
        )
        return GetPackageDetailResponse(**response)


class CheckPackageHoldEligibilityTool(
    BaseTool[CheckPackageHoldEligibilityRequest, CheckPackageHoldEligibilityResponse]
):
    """Tool to check package pause eligibility and business rules through Flask."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__(
            "checkPackageHoldEligibility",
            CheckPackageHoldEligibilityRequest,
            CheckPackageHoldEligibilityResponse,
        )
        self._client = http_client

    async def execute(
        self, request: CheckPackageHoldEligibilityRequest
    ) -> CheckPackageHoldEligibilityResponse:
        headers = _require_access_token(request.accessToken)
        params: dict[str, object] = {}
        if request.fromDate is not None:
            params["fromDate"] = request.fromDate
        if request.days is not None:
            params["days"] = request.days
        response = await self._client.get(
            f"/packages/{request.packageId}/hold-eligibility",
            params=params or None,
            headers=headers,
        )
        return CheckPackageHoldEligibilityResponse(**response)


class ListInvoicesTool(BaseTool[ListInvoicesRequest, ListInvoicesResponse]):
    """Tool to list a verified customer's invoices."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("listInvoices", ListInvoicesRequest, ListInvoicesResponse)
        self._client = http_client

    async def execute(self, request: ListInvoicesRequest) -> ListInvoicesResponse:
        headers = _require_access_token(request.accessToken)
        response = await self._client.get(
            "/invoices",
            params={"phone": request.phoneNumber},
            headers=headers,
        )
        return ListInvoicesResponse(**response)


class GetInvoiceTool(BaseTool[GetInvoiceRequest, GetInvoiceResponse]):
    """Tool to retrieve a specific invoice by invoice number or booking/package code."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("getInvoice", GetInvoiceRequest, GetInvoiceResponse)
        self._client = http_client

    async def execute(self, request: GetInvoiceRequest) -> GetInvoiceResponse:
        headers = _require_access_token(request.accessToken)
        response = await self._client.get(
            f"/invoices/{request.invoiceRef}",
            params={"phone": request.phoneNumber},
            headers=headers,
        )
        return GetInvoiceResponse(**response)


class GetLoyaltyTool(BaseTool[GetLoyaltyRequest, GetLoyaltyResponse]):
    """Tool to retrieve a verified customer's loyalty points and tier summary."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__("getLoyalty", GetLoyaltyRequest, GetLoyaltyResponse)
        self._client = http_client

    async def execute(self, request: GetLoyaltyRequest) -> GetLoyaltyResponse:
        headers = _require_access_token(request.accessToken)
        response = await self._client.get(
            "/loyalty",
            params={"phone": request.phoneNumber},
            headers=headers,
        )
        return GetLoyaltyResponse(**response)
