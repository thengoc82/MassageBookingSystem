"""Typed, short-lived answers to questions posed by the chat state machine."""

from datetime import date as Date, time as Time, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.conversation.catalog import valid_course_options
from chatbot.conversation.booking_details import local_today
from chatbot.models import SearchCoursesResponse, SearchShopsResponse, SearchAvailableSlotsResponse


def short_description(description: str | None) -> str | None:
    """Use the first authored catalog sentence on a compact service card."""
    if not description:
        return None
    return description.strip().split(". ", 1)[0].rstrip(".") + "."


class _Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BranchChoice(_Choice):
    type: Literal["branch"]
    branchId: int = Field(gt=0)


class ServiceChoice(_Choice):
    type: Literal["service"]
    courseId: int = Field(gt=0)
    duration: int = Field(gt=0)


class DateChoice(_Choice):
    type: Literal["date"]
    date: Date


class TimeChoice(_Choice):
    type: Literal["time"]
    date: Date
    startTime: Time


class GuestsChoice(_Choice):
    type: Literal["guests"]
    numberOfPeople: int = Field(ge=1)


class ConfirmationChoice(_Choice):
    type: Literal["confirmation"]
    action: Literal["confirm", "change", "cancel"]


ChatChoiceRequest = Annotated[
    BranchChoice | ServiceChoice | DateChoice | TimeChoice | GuestsChoice | ConfirmationChoice,
    Field(discriminator="type"),
]


class ChatChoiceOption(_Choice):
    type: Literal["branch", "service", "date", "time", "guests", "confirmation"]
    label: str
    branchId: int | None = None
    address: str | None = None
    openTime: str | None = None
    closeTime: str | None = None
    courseId: int | None = None
    courseName: str | None = None
    description: str | None = None
    duration: int | None = None
    price: int | None = None
    date: Date | None = None
    startTime: Time | None = None
    numberOfPeople: int | None = None
    action: Literal["confirm", "change", "cancel"] | None = None
    selected: bool = False

    @model_validator(mode="after")
    def complete_for_type(self):
        required = {
            "branch": ("branchId",),
            "service": ("courseId", "duration", "price"),
            "date": ("date",),
            "time": ("date", "startTime"),
            "guests": ("numberOfPeople",),
            "confirmation": ("action",),
        }[self.type]
        if not self.label.strip() or any(getattr(self, field) is None for field in required):
            raise ValueError(f"Incomplete {self.type} choice")
        return self


def choices_for_state(state: ConversationState) -> list[ChatChoiceOption]:
    """Expose only choices justified by the latest saved, Flask-derived context."""
    result: list[ChatChoiceOption] = []
    ctx = state.booking_context
    if state.phase == ConversationPhase.SEARCHING_SHOPS:
        try:
            shops = SearchShopsResponse.model_validate(state.last_tool_result)
        except (ValueError, TypeError):
            shops = None
        if shops and shops.success:
            result.extend(ChatChoiceOption(
                type="branch", label=shop.shopName, branchId=shop.shopId,
                openTime=shop.openTime.strftime("%H:%M"),
                closeTime=shop.closeTime.strftime("%H:%M"),
                selected=ctx.shop_id == shop.shopId,
            ) for shop in shops.data if shop.status.casefold() not in {"closed", "inactive"})
    elif state.phase == ConversationPhase.GREETING and state.information_context.pending_slot == "shop":
        # Inquiry branch choices are filled by the endpoint from a fresh shop lookup.
        pass
    elif state.phase == ConversationPhase.SEARCHING_COURSES:
        try:
            courses = SearchCoursesResponse.model_validate(state.last_tool_result)
        except (ValueError, TypeError):
            courses = None
        if courses and courses.success:
            for course in courses.data:
                if course.courseType != "main" or (course.status or "").casefold() == "inactive":
                    continue
                for option in valid_course_options(course):
                    result.append(ChatChoiceOption(
                        type="service", label=f"{option.duration} min · {option.price:,}đ",
                        courseId=course.courseId, courseName=course.courseName,
                        description=short_description(course.description), duration=option.duration, price=option.price,
                    ))
    elif state.phase == ConversationPhase.COLLECTING_INFO:
        if ctx.course_id and ctx.duration is None:
            for raw in ctx.catalog_courses:
                if raw.get("courseId") != ctx.course_id:
                    continue
                from chatbot.models import CourseInfo
                course = CourseInfo.model_validate(raw)
                for option in valid_course_options(course):
                    result.append(ChatChoiceOption(
                        type="service", label=f"{option.duration} min · {option.price:,}đ",
                        courseId=course.courseId, courseName=course.courseName,
                        description=short_description(course.description), duration=option.duration, price=option.price,
                    ))
        elif ctx.date and ctx.duration and ctx.number_of_people is None:
            result.extend(ChatChoiceOption(type="guests", label=f"{n} guest" if n == 1 else f"{n} guests", numberOfPeople=n)
                          for n in range(1, 5))
    elif state.phase == ConversationPhase.SEARCHING_SLOTS:
        try:
            current_day = (local_today() + timedelta(days=1 if ctx.date == "tomorrow" else 0)
                           if ctx.date in {"today", "tomorrow"} else Date.fromisoformat(ctx.date))
        except (TypeError, ValueError):
            current_day = None
        try:
            slots = SearchAvailableSlotsResponse.model_validate(state.last_tool_result)
        except (ValueError, TypeError):
            slots = None
        if slots and slots.success and current_day:
            times = {item.startTime.strftime("%H:%M") for item in slots.data
                     if item.availableCapacity >= (ctx.number_of_people or 1)}
            visible = set(state.suggested_slot_times) | ({state.offered_slot_time} if state.offered_slot_time else set())
            for value in sorted(times & visible)[:12]:
                result.append(ChatChoiceOption(type="time", label=value, date=current_day,
                                               startTime=Time.fromisoformat(value), selected=value == state.offered_slot_time))
        for item in state.suggested_slots[:5]:
            result.append(ChatChoiceOption(type="time", label=f"{item['date']} · {item['startTime']}",
                                           date=Date.fromisoformat(item["date"]),
                                           startTime=Time.fromisoformat(item["startTime"])))
        for day in sorted({item.date for item in result if item.type == "time" and item.date != current_day}):
            result.append(ChatChoiceOption(type="date", label=day.isoformat(), date=day))
    elif state.phase == ConversationPhase.CONFIRMING_ACTION and state.pending_action and state.pending_action.tool_name == "createBooking" and state.pending_action.status == "pending":
        result.extend(ChatChoiceOption(type="confirmation", label=label, action=action)
                      for action, label in (("confirm", "Confirm booking"), ("change", "Change details"), ("cancel", "Cancel")))
    return result
