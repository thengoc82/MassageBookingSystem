from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class IntentType(str, Enum):
    UNKNOWN = "unknown"
    GREETING = "greeting"
    GOODBYE = "goodbye"
    HELP = "help"
    BOOK_MASSAGE = "book_massage"
    SEARCH_SHOPS = "search_shops"
    SEARCH_COURSES = "search_courses"
    SEARCH_SLOTS = "search_slots"
    CHECK_ELIGIBILITY = "check_eligibility"
    LOOKUP_BOOKING = "lookup_booking"
    CANCEL_BOOKING = "cancel_booking"
    MODIFY_BOOKING = "modify_booking"
    FAQ = "faq"
    STORE_INQUIRY = "store_inquiry"
    COURSE_INQUIRY = "course_inquiry"
    COURSE_RECOMMENDATION = "course_recommendation"
    STAFF_INQUIRY = "staff_inquiry"
    STAFF_AVAILABILITY_INQUIRY = "staff_availability_inquiry"
    SCHEDULE_INQUIRY = "schedule_inquiry"
    BOOKING_INQUIRY = "booking_inquiry"
    POLICY_FAQ = "policy_faq"
    GENERAL_FAQ = "general_faq"
    PURCHASE_PACKAGE = "purchase_package"
    VIEW_PACKAGES = "view_packages"
    PAUSE_PACKAGE = "pause_package"
    VIEW_INVOICES = "view_invoices"
    VIEW_LOYALTY = "view_loyalty"


class Intent(BaseModel):
    intent: IntentType
    slots: dict[str, Any] = Field(default_factory=dict)
    response: str | None = None
