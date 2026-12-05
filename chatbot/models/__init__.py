from datetime import date, time
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# SearchShops
class SearchShopsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ShopInfo(BaseModel):
    shopId: int
    shopName: str
    address: str
    phoneNumber: str
    status: str
    openTime: time
    closeTime: time
    description: str | None = None


class SearchShopsResponse(BaseModel):
    success: bool
    data: list[ShopInfo]
    message: str


# SearchCourses
class SearchCoursesRequest(BaseModel):
    shopId: int
    type: str | None = Field(default=None, pattern="^(main|addon)$")


class CourseDuration(BaseModel):
    duration: int
    price: int


class CourseInfo(BaseModel):
    courseId: int
    courseName: str
    description: str | None = None
    durations: list[CourseDuration] = Field(default_factory=list)
    duration: int | None = None
    price: int | None = None
    courseType: str
    status: str | None = None


class SearchCoursesResponse(BaseModel):
    success: bool
    data: list[CourseInfo]
    message: str


# SearchAvailableSlots
class SearchAvailableSlotsRequest(BaseModel):
    shopId: int
    date: date
    duration: int = Field(ge=1)
    numberOfPeople: int = Field(ge=1)
    startTime: time | None = None
    courseIds: str | None = None
    gender: str | None = Field(default=None, pattern="^(Male|Female)$")
    showTherapists: bool = False


class SlotInfo(BaseModel):
    startTime: time
    endTime: time
    availableCapacity: int
    availableTherapistIds: list[int] | None = None


class TherapistInfo(BaseModel):
    therapistId: int
    name: str
    gender: str
    isAvailable: bool | None = None


class TherapistProfile(BaseModel):
    therapistId: int
    name: str
    gender: str
    photoUrl: str | None = None
    experienceYears: int | None = None
    specialties: str | None = None
    languages: str | None = None
    bio: str | None = None
    shopId: int | None = None
    courseIds: list[int] = Field(default_factory=list)


class ListTherapistsRequest(BaseModel):
    shopId: int


class ListTherapistsResponse(BaseModel):
    success: bool
    data: list[TherapistProfile]
    message: str


class GetTherapistProfileRequest(BaseModel):
    therapistId: int


class GetTherapistProfileResponse(BaseModel):
    success: bool
    data: TherapistProfile
    message: str


class SearchAvailableSlotsResponse(BaseModel):
    success: bool
    data: list[SlotInfo]
    message: str
    therapists: list[TherapistInfo] | None = None


class SearchBookingSlotsRequest(BaseModel):
    bookingId: int = Field(gt=0)
    date: date
    accessToken: str = Field(min_length=1, repr=False)


# SuggestSlots
class SuggestSlotsRequest(BaseModel):
    shopId: int
    date: date
    startTime: time
    duration: int = Field(ge=1)
    numberOfPeople: int = Field(default=1, ge=1)
    gender: str | None = Field(default=None, pattern="^(Male|Female)$")
    therapistId: int | None = None
    courseIds: str | None = None
    limit: int = Field(default=3, ge=1, le=10)
    searchDays: int = Field(default=3, ge=1, le=14)


class SuggestedTherapist(BaseModel):
    therapistId: int
    name: str


class SuggestedSlot(BaseModel):
    date: date
    startTime: time
    endTime: time
    availableCapacity: int
    availableTherapists: list[SuggestedTherapist] = Field(default_factory=list)


class SuggestSlotsResponse(BaseModel):
    success: bool
    data: list[SuggestedSlot]
    message: str


# GetTherapists
class GetTherapistsRequest(BaseModel):
    shopId: int
    date: date
    startTime: time
    duration: int = Field(default=60, ge=1)
    gender: str | None = Field(default=None, pattern="^(Male|Female)$")


class GetTherapistsResponse(BaseModel):
    success: bool
    data: list[TherapistInfo]
    message: str


# LookupBooking
class LookupBookingRequest(BaseModel):
    bookingCode: str | None = None
    phoneNumber: str | None = None
    accessToken: str | None = Field(default=None, repr=False)
    dateFrom: str | None = None
    dateTo: str | None = None


class BookingService(BaseModel):
    personIndex: int
    courseId: int
    courseName: str | None = None


class BookingAddOn(BaseModel):
    personIndex: int
    courseId: int
    courseName: str | None = None


class BookingInfo(BaseModel):
    bookingId: int
    bookingCode: str
    shopId: int
    shopName: str
    phoneNumber: str
    bookingDate: date
    startTime: time
    endTime: time | None = None
    numberOfPeople: int
    status: str
    services: list[BookingService] = Field(default_factory=list)
    addOns: list[BookingAddOn] = Field(default_factory=list)
    therapistId: int | None = None
    therapistName: str | None = None
    paymentMethod: str | None = None
    paymentStatus: str | None = None
    finalAmount: int | None = None
    packageId: int | None = None
    packageKind: str | None = None


class LookupBookingResponse(BaseModel):
    success: bool
    data: list[BookingInfo]
    message: str
    pagination: dict | None = None


# CheckEligibility
class CheckEligibilityRequest(BaseModel):
    phoneNumber: str = Field(pattern=r"^\d{9,11}$")


class EligibilityInfo(BaseModel):
    customerId: int | None = None
    isEligible: bool
    memberRank: str | None = None
    visitCount: int = 0
    isBlocked: bool = False
    blockReason: str | None = None


class CheckEligibilityResponse(BaseModel):
    success: bool
    data: EligibilityInfo
    message: str


# FAQ Search
class FAQSearchRequest(BaseModel):
    query: str = Field(min_length=1)
    topK: int = Field(default=3, ge=1, le=10)
    shopId: int | None = None
    category: str | None = None
    language: str | None = None


class FAQCitation(BaseModel):
    """Citation for an FAQ answer."""

    source_file: str
    document_title: str
    heading: str | None = None
    document_id: str | None = None
    source: str | None = None


class FAQItem(BaseModel):
    """A single FAQ answer with citation."""

    content: str
    score: float
    citation: FAQCitation


class FAQSearchResponse(BaseModel):
    success: bool
    data: list[FAQItem]
    message: str


# CreateBooking
class CreateBookingService(BaseModel):
    personIndex: int
    courseId: int


class CreateBookingAddOn(BaseModel):
    personIndex: int
    courseId: int


class SelectedCourseOption(BaseModel):
    courseId: int
    duration: int = Field(ge=1)
    price: int = Field(ge=0)


class CreateBookingRequest(BaseModel):
    shopId: int
    phoneNumber: str
    bookingDate: date
    startTime: time
    duration: int = Field(ge=1)
    numberOfPeople: int
    services: list[CreateBookingService]
    addOns: list[CreateBookingAddOn] | None = None
    selectedCourses: list[SelectedCourseOption] | None = None
    therapistPreferenceType: str | None = Field(default=None, pattern="^(no_preference|specific|gender)$")
    therapistPreferenceValue: int | str | None = None
    idempotencyKey: UUID | None = None
    accessToken: str | None = Field(default=None, repr=False)


class CreateBookingResponse(BaseModel):
    success: bool
    bookingId: int | None = None
    bookingCode: str | None = None
    status: str | None = None
    originalAmount: int | None = None
    loyaltyRank: str | None = None
    discountPercent: int | None = None
    discountAmount: int | None = None
    finalAmount: int | None = None
    totalAmount: int | None = None
    currency: str | None = None
    therapistId: int | None = None
    therapistName: str | None = None
    therapistAssignments: list[dict] = Field(default_factory=list)
    hold: dict | None = None
    payment: dict | None = None
    paymentToken: str | None = None
    invoiceUrl: str | None = None
    message: str | None = None


# ModifyBooking
class ModifyBookingService(BaseModel):
    personIndex: int
    courseId: int


class ModifyBookingAddOn(BaseModel):
    personIndex: int
    courseId: int


class ModifyBookingRequest(BaseModel):
    bookingId: int
    accessToken: str | None = Field(default=None, repr=False)
    idempotencyKey: UUID | None = None
    bookingDate: date | None = None
    startTime: time | None = None
    model_config = ConfigDict(extra="forbid")


class ModifyBookingResponse(BaseModel):
    success: bool
    bookingId: int | None = None
    status: str | None = None
    message: str | None = None


# CancelBooking
class CancelBookingRequest(BaseModel):
    bookingId: int
    accessToken: str | None = Field(default=None, repr=False)
    idempotencyKey: UUID | None = None
    model_config = ConfigDict(extra="forbid")


class CancelBookingResponse(BaseModel):
    success: bool
    bookingId: int | None = None
    status: str | None = None
    message: str | None = None


# Package Plans & Customer Packages
class ListPackagePlansRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PackagePlanInfo(BaseModel):
    planId: int
    name: str
    description: str | None = None
    packageType: str = "daily"
    days: int
    discountPercent: int = 0
    bonusTickets: int = 0
    baseDayPrice: int = 0
    price: int
    dayPrice: int = 0
    sessionMinutes: int = 60
    isActive: bool = True
    sessionsPerWeek: int = 1
    fixedWeekday: int | None = None
    fixedTime: str | None = None
    durationValue: int | None = None
    durationUnit: str | None = None
    shopId: int | None = None
    shopName: str | None = None
    courseId: int | None = None
    courseName: str | None = None
    serviceDuration: int = 60
    cancelDeadlineHours: int = 2
    allowMakeup: bool = False
    maxMakeupSessions: int = 2
    expireUnusedSessions: bool = False


class ListPackagePlansResponse(BaseModel):
    success: bool
    data: list[PackagePlanInfo]
    message: str = "Success"


class PreviewPackageScheduleRequest(BaseModel):
    planId: int
    startDate: str
    shopId: int | None = None
    courseId: int | None = None
    slotTime: str | None = None
    weekday: int | None = None
    phone: str | None = None
    model_config = ConfigDict(extra="forbid")


class PackageSchedulePreviewInfo(BaseModel):
    planId: int
    packageType: str = "daily"
    shopId: int
    courseId: int
    startDate: str
    endDate: str
    fixedWeekday: int | None = None
    fixedTime: str
    serviceDuration: int = 60
    totalSessions: int = 0
    allAvailable: bool = False
    occurrences: list[dict[str, Any]] = Field(default_factory=list)
    unavailableDates: list[dict[str, Any]] = Field(default_factory=list)


class PreviewPackageScheduleResponse(BaseModel):
    success: bool
    data: PackageSchedulePreviewInfo
    message: str = "Success"


class ListCustomerPackagesRequest(BaseModel):
    phoneNumber: str
    accessToken: str | None = Field(default=None, repr=False)
    model_config = ConfigDict(extra="forbid")


class CustomerPackageBooking(BaseModel):
    bookingId: int
    bookingCode: str
    bookingDate: str
    startTime: str
    status: str
    kind: str | None = None
    therapistName: str | None = None


class CustomerPackageInfo(BaseModel):
    packageId: int
    code: str
    phoneNumber: str
    planId: int | None = None
    planName: str
    planDescription: str | None = None
    packageType: str = "daily"
    shopId: int | None = None
    shopName: str | None = None
    courseId: int | None = None
    courseName: str | None = None
    planDays: int
    totalSessions: int
    slotTime: str
    startDate: str
    endDate: str
    price: int
    status: str
    paid: bool = False
    paymentStatus: str | None = None
    paymentMethod: str | None = None
    bonusTicketsTotal: int = 0
    bonusTicketsLeft: int = 0
    holdDaysUsed: int = 0
    holdDaysLeft: int = 0
    usedDays: int = 0
    remainingDays: int = 0
    bookings: list[CustomerPackageBooking] = Field(default_factory=list)


class ListCustomerPackagesResponse(BaseModel):
    success: bool
    data: list[CustomerPackageInfo]
    message: str = "Success"


class GetPackageDetailRequest(BaseModel):
    packageId: int
    accessToken: str | None = Field(default=None, repr=False)
    model_config = ConfigDict(extra="forbid")


class GetPackageDetailResponse(BaseModel):
    success: bool
    data: CustomerPackageInfo
    message: str = "Success"


class CheckPackageHoldEligibilityRequest(BaseModel):
    packageId: int
    fromDate: str | None = None
    days: int | None = None
    accessToken: str | None = Field(default=None, repr=False)
    model_config = ConfigDict(extra="forbid")


class PackageHoldEligibilityInfo(BaseModel):
    eligible: bool
    packageId: int
    code: str
    planName: str | None = None
    status: str
    maxHoldDays: int
    holdDaysUsed: int
    holdDaysLeft: int
    minStartDate: str
    freeCancelWindowHours: int = 2
    errorCode: str | None = None
    reason: str | None = None


class CheckPackageHoldEligibilityResponse(BaseModel):
    success: bool
    data: PackageHoldEligibilityInfo
    message: str = "Success"


class PurchasePackageRequest(BaseModel):
    phoneNumber: str
    planId: int
    shopId: int
    courseId: int
    startDate: str
    slotTime: str
    method: str = Field(pattern="^(qr|cash)$")
    fixedWeekday: int | None = None
    therapistGender: str | None = None
    addOnIds: list[int] = Field(default_factory=list)
    accessToken: str | None = Field(default=None, repr=False)
    model_config = ConfigDict(extra="forbid")


class PurchasePackageResponse(BaseModel):
    success: bool
    packageId: int | None = None
    code: str | None = None
    planName: str | None = None
    price: int | None = None
    status: str | None = None
    paymentMethod: str | None = None
    startDate: str | None = None
    endDate: str | None = None
    invoiceUrl: str | None = None
    paymentAttempt: dict[str, Any] | None = None
    bank: dict[str, Any] | None = None
    message: str | None = None


class HoldPackageRequest(BaseModel):
    packageId: int
    fromDate: str
    days: int = Field(ge=1)
    accessToken: str | None = Field(default=None, repr=False)
    model_config = ConfigDict(extra="forbid")


class HoldPackageResponse(BaseModel):
    success: bool
    packageId: int | None = None
    code: str | None = None
    status: str | None = None
    endDate: str | None = None
    holdDaysUsed: int | None = None
    holdDaysLeft: int | None = None
    message: str | None = None


# Invoices
class ListInvoicesRequest(BaseModel):
    phoneNumber: str
    accessToken: str | None = Field(default=None, repr=False)
    model_config = ConfigDict(extra="forbid")


class InvoiceInfo(BaseModel):
    invoiceNumber: str
    kind: str
    referenceCode: str
    bookingId: int | None = None
    packageId: int | None = None
    date: str | None = None
    shopName: str | None = None
    services: list[str] = Field(default_factory=list)
    subtotal: int = 0
    tierDiscount: int = 0
    pointsUsed: int = 0
    pointsDiscount: int = 0
    amount: int = 0
    paymentMethod: str | None = None
    paymentStatus: str | None = None
    provisional: bool = False


class ListInvoicesResponse(BaseModel):
    success: bool
    data: list[InvoiceInfo]
    message: str = "Success"


class GetInvoiceRequest(BaseModel):
    phoneNumber: str
    invoiceRef: str
    accessToken: str | None = Field(default=None, repr=False)
    model_config = ConfigDict(extra="forbid")


class GetInvoiceResponse(BaseModel):
    success: bool
    data: InvoiceInfo
    message: str = "Success"


# Loyalty
class GetLoyaltyRequest(BaseModel):
    phoneNumber: str
    accessToken: str | None = Field(default=None, repr=False)
    model_config = ConfigDict(extra="forbid")


class LoyaltyEntryInfo(BaseModel):
    kind: str
    rewardPoints: int
    spend: int | None = 0
    note: str | None = None
    createdAt: str | None = None


class LoyaltyNextRankInfo(BaseModel):
    name: str
    spendNeeded: int


class LoyaltyTierInfo(BaseModel):
    name: str
    minSpend: int
    discountPercent: int
    earnMultiplier: float


class LoyaltySummaryInfo(BaseModel):
    customerId: int | None = None
    rank: str
    discountPercent: int
    earnMultiplier: float
    rewardPoints: int
    rewardPointValue: int
    maxRedeemPercent: int = 30
    pointLifetimeDays: int = 365
    totalPointsEarned: int = 0
    totalPointsRedeemed: int = 0
    expiringSoonPoints: int = 0
    tierPoints: int = 0
    spendLast12Months: int = 0
    nextRank: LoyaltyNextRankInfo | None = None
    tiers: list[LoyaltyTierInfo] = Field(default_factory=list)
    recent: list[LoyaltyEntryInfo] = Field(default_factory=list)


class GetLoyaltyResponse(BaseModel):
    success: bool
    data: LoyaltySummaryInfo
    message: str = "Success"
