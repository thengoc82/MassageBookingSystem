# chatbot/tools/write_tools.py
from chatbot.gateway.client import HTTPClient
from chatbot.gateway.errors import ChatbotError, ChatbotErrorCode
from chatbot.models import (
    CancelBookingRequest,
    CancelBookingResponse,
    CreateBookingRequest,
    CreateBookingResponse,
    HoldPackageRequest,
    HoldPackageResponse,
    ModifyBookingRequest,
    ModifyBookingResponse,
    PurchasePackageRequest,
    PurchasePackageResponse,
)
from chatbot.tools.base import BaseTool


class CreateBookingTool(BaseTool[CreateBookingRequest, CreateBookingResponse]):
    """Tool to create a new booking."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__(
            "createBooking", CreateBookingRequest, CreateBookingResponse, is_write=True
        )
        self._client = http_client

    async def execute(self, request: CreateBookingRequest) -> CreateBookingResponse:
        payload = request.model_dump(mode="json", exclude={"accessToken"}, exclude_none=True)
        payload["startTime"] = request.startTime.strftime("%H:%M")
        headers = (
            {"Authorization": f"Bearer {request.accessToken}"}
            if request.accessToken
            else None
        )
        response = await self._client.post("/bookings", json=payload, headers=headers)
        data = response.get("data") or response
        return CreateBookingResponse(
            success=response["success"],
            bookingId=data.get("bookingId"),
            bookingCode=data.get("bookingCode"),
            status=data.get("status"),
            originalAmount=data.get("originalAmount"),
            loyaltyRank=data.get("loyaltyRank"),
            discountPercent=data.get("discountPercent"),
            discountAmount=data.get("discountAmount"),
            finalAmount=data.get("finalAmount"),
            totalAmount=data.get("totalAmount"),
            currency=data.get("currency"),
            therapistId=data.get("therapistId"),
            therapistName=data.get("therapistName"),
            therapistAssignments=data.get("therapistAssignments") or [],
            hold=data.get("hold"),
            payment=data.get("payment"),
            paymentToken=data.get("paymentToken"),
            invoiceUrl=data.get("invoiceUrl"),
            message=response.get("message"),
        )


class ModifyBookingTool(BaseTool[ModifyBookingRequest, ModifyBookingResponse]):
    """Tool to modify an existing booking."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__(
            "modifyBooking", ModifyBookingRequest, ModifyBookingResponse, is_write=True
        )
        self._client = http_client

    async def execute(self, request: ModifyBookingRequest) -> ModifyBookingResponse:
        if not request.accessToken:
            raise ChatbotError(ChatbotErrorCode.VALIDATION_ERROR, "Phone verification is required")
        booking_id = request.bookingId
        payload = request.model_dump(mode="json", exclude={"bookingId", "accessToken"}, exclude_none=True)
        unsupported = set(payload) - {"bookingDate", "startTime", "idempotencyKey"}
        if unsupported or not set(payload).intersection({"bookingDate", "startTime"}):
            raise ChatbotError(
                ChatbotErrorCode.VALIDATION_ERROR,
                "This booking change is not supported by the booking API",
            )
        if request.startTime:
            payload["startTime"] = request.startTime.strftime("%H:%M")
        response = await self._client.patch(f"/bookings/{booking_id}", json=payload, headers={"Authorization": f"Bearer {request.accessToken}"})
        data = response.get("data") or response
        return ModifyBookingResponse(
            success=response["success"], bookingId=data.get("bookingId"),
            status=data.get("status"),
            message=response.get("message"),
        )


class CancelBookingTool(BaseTool[CancelBookingRequest, CancelBookingResponse]):
    """Tool to cancel an existing booking."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__(
            "cancelBooking", CancelBookingRequest, CancelBookingResponse, is_write=True
        )
        self._client = http_client

    async def execute(self, request: CancelBookingRequest) -> CancelBookingResponse:
        if not request.accessToken:
            raise ChatbotError(ChatbotErrorCode.VALIDATION_ERROR, "Phone verification is required")
        booking_id = request.bookingId
        payload = ({"idempotencyKey": str(request.idempotencyKey)}
                   if request.idempotencyKey else {})
        response = await self._client.patch(f"/bookings/{booking_id}/cancel", json=payload, headers={"Authorization": f"Bearer {request.accessToken}"})
        data = response.get("data") or response
        return CancelBookingResponse(
            success=response["success"], bookingId=data.get("bookingId"),
            status=data.get("status"),
            message=response.get("message"),
        )


class PurchasePackageTool(BaseTool[PurchasePackageRequest, PurchasePackageResponse]):
    """Tool to purchase a massage package for a verified customer."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__(
            "purchasePackage", PurchasePackageRequest, PurchasePackageResponse, is_write=True
        )
        self._client = http_client

    async def execute(self, request: PurchasePackageRequest) -> PurchasePackageResponse:
        if not request.accessToken:
            raise ChatbotError(ChatbotErrorCode.VALIDATION_ERROR, "Phone verification is required")
        headers = {"Authorization": f"Bearer {request.accessToken}"}
        payload = request.model_dump(mode="json", exclude={"accessToken"}, exclude_none=True)
        response = await self._client.post("/packages", json=payload, headers=headers)
        data = response.get("data") or response
        package_id = data.get("packageId")
        bank = None
        payment_attempt = data.get("paymentAttempt")
        if package_id and request.method == "qr":
            try:
                inv = await self._client.get(f"/packages/{package_id}/payment", headers=headers)
                inv_data = inv.get("data") or {}
                bank = inv_data.get("bank")
                payment_attempt = inv_data.get("paymentAttempt") or payment_attempt
            except ChatbotError:
                pass
        return PurchasePackageResponse(
            success=bool(response.get("success", True)),
            packageId=package_id,
            code=data.get("code"),
            planName=data.get("planName"),
            price=data.get("price"),
            status=data.get("status"),
            paymentMethod=data.get("paymentMethod"),
            startDate=data.get("startDate"),
            endDate=data.get("endDate"),
            invoiceUrl=f"/packages/{package_id}/pay" if package_id else None,
            paymentAttempt=payment_attempt,
            bank=bank,
            message=response.get("message"),
        )


class HoldPackageTool(BaseTool[HoldPackageRequest, HoldPackageResponse]):
    """Tool to pause/hold an active massage package for a verified customer."""

    def __init__(self, http_client: HTTPClient) -> None:
        super().__init__(
            "holdPackage", HoldPackageRequest, HoldPackageResponse, is_write=True
        )
        self._client = http_client

    async def execute(self, request: HoldPackageRequest) -> HoldPackageResponse:
        if not request.accessToken:
            raise ChatbotError(ChatbotErrorCode.VALIDATION_ERROR, "Phone verification is required")
        headers = {"Authorization": f"Bearer {request.accessToken}"}
        response = await self._client.post(
            f"/packages/{request.packageId}/hold",
            json={"fromDate": request.fromDate, "days": request.days},
            headers=headers,
        )
        data = response.get("data") or response
        return HoldPackageResponse(
            success=bool(response.get("success", True)),
            packageId=data.get("packageId"),
            code=data.get("code"),
            status=data.get("status"),
            endDate=data.get("endDate"),
            holdDaysUsed=data.get("holdDaysUsed"),
            holdDaysLeft=data.get("holdDaysLeft"),
            message=response.get("message"),
        )
