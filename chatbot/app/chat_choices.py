"""Typed, short-lived answers to questions posed by the chat state machine."""

from datetime import date as Date, datetime, time as Time, timedelta
from zoneinfo import ZoneInfo
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.conversation.catalog import valid_course_options
from chatbot.conversation.booking_details import local_today
from chatbot.models import CourseInfo, SearchCoursesResponse, SearchShopsResponse, SearchAvailableSlotsResponse

_VN_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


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
    price: int | None = Field(default=None, ge=0)


class AddonChoice(_Choice):
    type: Literal["addon"]
    courseId: int = Field(gt=0)
    duration: int = Field(gt=0)
    price: int = Field(ge=0)
    action: Literal["add", "remove"]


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


class StaffChoice(_Choice):
    type: Literal["staff"]
    preferenceType: Literal["no_preference", "gender", "specific"]
    preferenceValue: int | Literal["Male", "Female"] | None = None

    @model_validator(mode="after")
    def valid_preference(self):
        value = self.preferenceValue
        valid = (
            self.preferenceType == "no_preference" and value is None
            or self.preferenceType == "gender" and value in {"Male", "Female"}
            or self.preferenceType == "specific" and type(value) is int and value > 0
        )
        if not valid:
            raise ValueError("Invalid staff preference")
        return self


class ConfirmationChoice(_Choice):
    type: Literal["confirmation"]
    action: Literal["confirm", "change", "cancel"]


class ServiceConfirmationChoice(_Choice):
    type: Literal["service_confirmation"]


class BookingChoice(_Choice):
    type: Literal["booking"]
    bookingId: int = Field(gt=0)


class PackageChoice(_Choice):
    type: Literal["package"]
    packageId: int = Field(gt=0)


class AddonContinueChoice(_Choice):
    type: Literal["addon_continue"]


class TreatmentChoice(_Choice):
    type: Literal["treatment"]
    courseId: int = Field(gt=0)


class PaymentMethodChoice(_Choice):
    type: Literal["payment_method"]
    method: Literal["qr", "cash"]


ChatChoiceRequest = Annotated[
    BranchChoice | ServiceChoice | AddonChoice | DateChoice | TimeChoice | GuestsChoice | StaffChoice | ConfirmationChoice | ServiceConfirmationChoice | BookingChoice | PackageChoice | TreatmentChoice | PaymentMethodChoice | AddonContinueChoice,
    Field(discriminator="type"),
]


class ChatChoiceOption(_Choice):
    type: Literal["branch", "service", "addon", "service_confirmation", "date", "time", "guests", "staff", "confirmation", "booking", "package", "treatment", "payment_method", "addon_continue", "date_picker"]
    label: str
    bookingId: int | None = None
    bookingCode: str | None = None
    shopName: str | None = None
    status: str | None = None
    services: list[str] = Field(default_factory=list)
    packageId: int | None = None
    packageKind: str | None = None
    branchId: int | None = None
    address: str | None = None
    openTime: str | None = None
    closeTime: str | None = None
    courseId: int | None = None
    courseName: str | None = None
    courseType: Literal["main", "addon"] | None = None
    description: str | None = None
    fullDescription: str | None = None
    duration: int | None = None
    price: int | None = None
    date: Date | None = None
    startTime: Time | None = None
    numberOfPeople: int | None = None
    preferenceType: Literal["no_preference", "gender", "specific"] | None = None
    preferenceValue: int | Literal["Male", "Female"] | None = None
    action: Literal["confirm", "change", "cancel", "add", "remove"] | None = None
    method: Literal["qr", "cash"] | None = None
    minDate: Date | None = None
    allowedWeekday: int | None = Field(default=None, ge=0, le=6)
    selected: bool = False
    disabled: bool = False

    @model_validator(mode="after")
    def complete_for_type(self):
        required = {
            "branch": ("branchId",),
            "service": ("courseId", "duration", "price"),
            "addon": ("courseId", "duration", "price", "action"),
            "date": ("date",),
            "time": ("date", "startTime"),
            "guests": ("numberOfPeople",),
            "staff": ("preferenceType",),
            "confirmation": ("action",),
            "service_confirmation": (),
            "booking": ("bookingId",),
            "package": ("packageId",),
            "treatment": ("courseId",),
            "payment_method": ("method",),
            "addon_continue": (),
            "date_picker": ("minDate",),
        }[self.type]
        if not self.label.strip() or any(getattr(self, field) is None for field in required):
            raise ValueError(f"Incomplete {self.type} choice")
        return self


_WEEKDAY_VI = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]


def package_start_date_choices(draft: dict) -> list[ChatChoiceOption]:
    """Suggested start dates plus a date picker, all derived from the plan rules held in the draft.

    Rules are evaluated in Asia/Ho_Chi_Minh. Flask still re-validates whichever date is chosen.
    """
    now = datetime.now(_VN_ZONE)
    today = now.date()
    weekday = draft.get("fixedWeekday")
    close_raw = str(draft.get("shopCloseTime") or "")[:5]
    closed_today = False
    if close_raw:
        try:
            close_at = datetime.combine(today, Time.fromisoformat(close_raw), tzinfo=_VN_ZONE)
            duration = int(draft.get("serviceDuration") or 60)
            closed_today = now + timedelta(minutes=duration) > close_at
        except ValueError:
            pass

    def ok(day: Date, *, is_today: bool = False) -> bool:
        return (weekday is None or day.weekday() == weekday) and not (is_today and closed_today)

    result = [
        ChatChoiceOption(type="date", label="Hôm nay", date=today, disabled=not ok(today, is_today=True)),
        ChatChoiceOption(type="date", label="Ngày mai", date=today + timedelta(days=1),
                         disabled=not ok(today + timedelta(days=1))),
    ]
    if weekday is not None:
        nxt = next(today + timedelta(days=i) for i in range(1, 8) if (today + timedelta(days=i)).weekday() == weekday)
        if all(opt.date != nxt for opt in result):
            result.append(ChatChoiceOption(
                type="date", label=f"{_WEEKDAY_VI[weekday]} ({nxt.strftime('%d/%m')})", date=nxt,
            ))
    result.append(ChatChoiceOption(
        type="date_picker", label="Chọn ngày khác",
        minDate=today + timedelta(days=1) if closed_today else today,
        allowedWeekday=weekday,
    ))
    return result


def choices_for_state(state: ConversationState) -> list[ChatChoiceOption]:
    """Expose only choices justified by the latest saved, Flask-derived context."""
    result: list[ChatChoiceOption] = []
    ctx = state.booking_context
    if state.self_service_action == "purchase_package" and state.phase != ConversationPhase.CONFIRMING_ACTION:
        draft = state.package_purchase_draft
        if not draft.get("planId") and draft.get("plans"):
            for p in draft["plans"]:
                price = int(p.get("price") or 0)
                price_str = f"{price:,}đ".replace(",", ".")
                result.append(ChatChoiceOption(
                    type="package",
                    packageId=p["planId"],
                    label=f"{p['name']} — {price_str}",
                    price=price,
                    description=p.get("description"),
                ))
            return result
        if draft.get("planId") and not draft.get("shopId") and draft.get("shops"):
            for s in draft["shops"]:
                open_t = str(s.get("openTime") or "")[:5] or None
                close_t = str(s.get("closeTime") or "")[:5] or None
                result.append(ChatChoiceOption(
                    type="branch",
                    branchId=s["shopId"],
                    label=s["shopName"],
                    address=s.get("address"),
                    openTime=open_t,
                    closeTime=close_t,
                ))
            return result
        if draft.get("planId") and draft.get("shopId") and not draft.get("courseId") and draft.get("courses"):
            for c in draft["courses"]:
                result.append(ChatChoiceOption(
                    type="treatment",
                    courseId=c["courseId"],
                    label=c["courseName"],
                ))
            return result
        if (
            draft.get("planId") and draft.get("shopId") and draft.get("courseId")
            and not draft.get("addonsDecided") and draft.get("addOnOptions")
        ):
            selected_ids = set(draft.get("addOnIds") or [])
            for a in draft["addOnOptions"]:
                is_selected = a["courseId"] in selected_ids
                price = int(a.get("price") or 0)
                result.append(ChatChoiceOption(
                    type="addon", courseId=a["courseId"], courseName=a["courseName"], courseType="addon",
                    label=f"{a['duration']} min · {price:,}đ", duration=a["duration"], price=price,
                    action="remove" if is_selected else "add", selected=is_selected,
                ))
            result.append(ChatChoiceOption(
                type="addon_continue", label="Tiếp tục" if selected_ids else "Không chọn thêm",
            ))
            return result
        if (
            draft.get("planId") and draft.get("shopId") and draft.get("courseId")
            and draft.get("addonsDecided") and not draft.get("startDate")
        ):
            return package_start_date_choices(draft)
        if (
            draft.get("planId")
            and draft.get("shopId")
            and draft.get("courseId")
            and draft.get("startDate")
            and not draft.get("slotTime")
            and draft.get("availableTimes")
        ):
            try:
                day = Date.fromisoformat(draft["startDate"])
            except (TypeError, ValueError):
                day = None
            if day is not None:
                for value in draft["availableTimes"][:12]:
                    try:
                        start_time = Time.fromisoformat(value)
                    except ValueError:
                        continue
                    result.append(ChatChoiceOption(
                        type="time",
                        label=value,
                        date=day,
                        startTime=start_time,
                    ))
                if result:
                    return result
        if (
            draft.get("planId") and draft.get("shopId") and draft.get("courseId")
            and draft.get("addonsDecided") and draft.get("startDate")
            and not draft.get("slotTime") and not draft.get("availableTimes")
        ):
            # No usable time on that date: let the customer pick another one.
            return package_start_date_choices(draft)
        if (
            draft.get("planId")
            and draft.get("shopId")
            and draft.get("courseId")
            and draft.get("startDate")
            and draft.get("slotTime")
            and not draft.get("method")
        ):
            result.append(ChatChoiceOption(type="payment_method", method="qr", label="Chuyển khoản QR"))
            result.append(ChatChoiceOption(type="payment_method", method="cash", label="Tiền mặt tại quầy"))
            return result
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
                if course.courseType not in {"main", "addon"} or (course.status or "").casefold() == "inactive":
                    continue
                for option in valid_course_options(course):
                    result.append(ChatChoiceOption(
                        type="service" if course.courseType == "main" else "addon",
                        label=f"{option.duration} min · {option.price:,}đ",
                        courseId=course.courseId, courseName=course.courseName,
                        courseType=course.courseType, description=short_description(course.description),
                        fullDescription=course.description,
                        duration=option.duration, price=option.price,
                        action="add" if course.courseType == "addon" else None,
                        disabled=course.courseType == "addon",
                    ))
    elif state.phase == ConversationPhase.COLLECTING_INFO:
        if ctx.course_id and ctx.duration is None:
            for raw in ctx.catalog_courses:
                if raw.get("courseId") != ctx.course_id:
                    continue
                course = CourseInfo.model_validate(raw)
                for option in valid_course_options(course):
                    result.append(ChatChoiceOption(
                        type="service", label=f"{option.duration} min · {option.price:,}đ",
                        courseId=course.courseId, courseName=course.courseName,
                        courseType="main", description=short_description(course.description),
                        fullDescription=course.description,
                        duration=option.duration, price=option.price,
                    ))
        elif not state.is_selecting_services() and ctx.date and ctx.duration and ctx.number_of_people is None:
            result.extend(ChatChoiceOption(type="guests", label=f"{n} guest" if n == 1 else f"{n} guests", numberOfPeople=n)
                          for n in range(1, 5))
    elif state.phase == ConversationPhase.SELECTING_THERAPIST and ctx.number_of_people == 1:
        try:
            slots = SearchAvailableSlotsResponse.model_validate(state.last_tool_result)
            if not slots.success:
                raise ValueError("Availability lookup failed")
            selected = next(item for item in slots.data
                            if item.startTime.strftime("%H:%M") == ctx.start_time
                            and item.availableCapacity >= 1)
            ids = set(selected.availableTherapistIds or [])
            available = [item for item in slots.therapists or [] if item.therapistId in ids]
        except (TypeError, ValueError, StopIteration):
            available = []
        if available:
            result.append(ChatChoiceOption(type="staff", label="Any therapist",
                                           preferenceType="no_preference"))
            for gender in ("Female", "Male"):
                if any(item.gender == gender for item in available):
                    result.append(ChatChoiceOption(type="staff", label=f"{gender} therapist",
                                                   preferenceType="gender", preferenceValue=gender))
            result.extend(ChatChoiceOption(type="staff", label=item.name,
                                           preferenceType="specific", preferenceValue=item.therapistId)
                          for item in available)
    elif state.phase == ConversationPhase.SEARCHING_SLOTS:
        visible_times: set[tuple[Date, Time]] = set()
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
                start_time = Time.fromisoformat(value)
                visible_times.add((current_day, start_time))
                result.append(ChatChoiceOption(type="time", label=value, date=current_day,
                                               startTime=start_time, selected=value == state.offered_slot_time))
        for item in state.suggested_slots[:5]:
            day = Date.fromisoformat(item["date"])
            start_time = Time.fromisoformat(item["startTime"])
            if (day, start_time) in visible_times:
                continue
            visible_times.add((day, start_time))
            result.append(ChatChoiceOption(type="time", label=start_time.strftime("%H:%M"),
                                           date=day, startTime=start_time))
    elif state.phase == ConversationPhase.CONFIRMING_ACTION and state.pending_action and state.pending_action.tool_name in {"createBooking", "cancelBooking", "modifyBooking", "purchasePackage", "holdPackage"} and state.pending_action.status == "pending":
        if state.pending_action.tool_name == "createBooking":
            result.extend(ChatChoiceOption(type="confirmation", label=label, action=action)
                          for action, label in (("confirm", "Confirm booking"), ("change", "Change details"), ("cancel", "Cancel")))
        elif state.pending_action.tool_name == "cancelBooking":
            result.extend(ChatChoiceOption(type="confirmation", label=label, action=action)
                          for action, label in (("confirm", "Confirm cancellation"), ("cancel", "Keep booking")))
        elif state.pending_action.tool_name in {"purchasePackage", "holdPackage"}:
            result.extend(ChatChoiceOption(type="confirmation", label=label, action=action)
                          for action, label in (("confirm", "Confirm"), ("cancel", "Cancel")))
        else:
            result.extend(ChatChoiceOption(type="confirmation", label=label, action=action)
                          for action, label in (("confirm", "Confirm change"), ("cancel", "Cancel")))
    elif state.phase == ConversationPhase.LOOKING_UP_BOOKING and state.management_bookings:
        for item in state.management_bookings:
            booking_id = item.get("bookingId")
            if not isinstance(booking_id, int) or booking_id <= 0:
                continue
            shop_name = item.get("shopName") or "Branch"
            b_date = item.get("bookingDate")
            b_time = item.get("startTime")
            guests = item.get("numberOfPeople")
            status = item.get("status")
            service_names = item.get("services") or []
            service_str = ", ".join(service_names) if service_names else "Spa service"
            guest_str = f"{guests} guest" if guests == 1 else f"{guests} guests"
            pkg_id = item.get("packageId")
            pkg_tag = " [Package]" if pkg_id is not None else ""
            code = item.get("bookingCode")
            code_tag = f" #{code}" if code else ""
            label = f"{shop_name} · {b_date} {b_time} · {service_str} · {guest_str} ({status}){pkg_tag}{code_tag}"
            result.append(ChatChoiceOption(
                type="booking",
                label=label,
                bookingId=booking_id,
                bookingCode=code,
                shopName=shop_name,
                date=Date.fromisoformat(b_date) if isinstance(b_date, str) else b_date,
                startTime=Time.fromisoformat(b_time) if isinstance(b_time, str) else b_time,
                numberOfPeople=guests,
                status=status,
                services=service_names,
                packageId=pkg_id,
                packageKind=item.get("packageKind"),
            ))
    # The saved workflow is the only source of catalog visibility. Reopening
    # service selection exposes the same selected draft and Flask catalog.
    if ctx.shop_id and ctx.course_id and state.is_selecting_services():
        try:
            catalog = [CourseInfo.model_validate(item) for item in ctx.catalog_courses]
        except (ValueError, TypeError):
            catalog = []
        selected = {item.get("courseId"): item for item in ctx.selected_course_options}
        has_primary_option = any(item.get("courseType") == "main" for item in ctx.selected_course_options)
        result = [item for item in result if item.type not in {"service", "addon"}]
        for course in catalog:
            if (course.status or "").casefold() == "inactive":
                continue
            for option in valid_course_options(course):
                chosen = selected.get(course.courseId)
                is_selected = bool(chosen and chosen.get("duration") == option.duration
                                   and chosen.get("price") == option.price)
                common = dict(courseId=course.courseId, courseName=course.courseName,
                              courseType=course.courseType, description=short_description(course.description),
                              fullDescription=course.description,
                              duration=option.duration, price=option.price,
                              label=f"{option.duration} min · {option.price:,}đ", selected=is_selected)
                if course.courseType == "main":
                    result.append(ChatChoiceOption(type="service", **common))
                elif course.courseType == "addon":
                    result.append(ChatChoiceOption(type="addon", action="remove" if is_selected else "add",
                                                   disabled=not has_primary_option, **common))
        for item in ctx.selected_course_options:
            if item.get("courseType") != "addon" or any(
                choice.type == "addon" and choice.courseId == item.get("courseId") and choice.selected
                for choice in result
            ):
                continue
            if all(isinstance(item.get(key), int) for key in ("courseId", "duration", "price")):
                result.append(ChatChoiceOption(
                    type="addon", courseId=item["courseId"], courseName=item.get("courseName"),
                    courseType="addon", duration=item["duration"], price=item["price"],
                    label=f"{item['duration']} min · {item['price']:,}đ", action="remove", selected=True,
                ))
        if ctx.selected_course_options and ctx.service_selection_confirmed is False:
            result.append(ChatChoiceOption(type="service_confirmation", label="Confirm services"))
    return result
