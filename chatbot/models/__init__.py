from datetime import date, time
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
