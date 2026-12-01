"""Bounded, deterministic recommendations from Flask catalog and availability results."""

from datetime import date, time, timedelta

from chatbot.conversation.booking_details import local_today, preference_rank
from chatbot.conversation.language import unaccent
from chatbot.conversation.state import BookingAlternative, BookingContext
from chatbot.models import (
    CourseInfo, SearchAvailableSlotsRequest, SearchAvailableSlotsResponse,
    SearchCoursesRequest, SearchShopsRequest,
)

MAX_QUERIES = 24
MAX_SUGGESTIONS = 3


def _options(course: CourseInfo) -> list[tuple[int, int]]:
    values = {(item.duration, item.price) for item in course.durations if item.duration > 0}
    if course.duration and course.price is not None:
        values.add((course.duration, course.price))
    return sorted(values)


def _rank(item: BookingAlternative, ctx: BookingContext) -> tuple:
    """Preserve party, service, branch, date, duration, staff, price, then time."""
    if ctx.start_time:
        preferred = time.fromisoformat(ctx.start_time)
        offered = time.fromisoformat(item.start_time)
        time_distance = abs((offered.hour * 60 + offered.minute) - (preferred.hour * 60 + preferred.minute))
    else:
        time_distance = preference_rank(item.start_time, ctx.time_preference)[0] if ctx.time_preference else 0
    original_date = date.fromisoformat(ctx.date)
    return (
        item.number_of_people != ctx.number_of_people,
        item.course_name != ctx.course_name,
        item.shop_id != ctx.shop_id,
        abs((date.fromisoformat(item.date) - original_date).days),
        item.duration != ctx.duration,
        item.therapist_id != (ctx.therapist_preference_value if ctx.therapist_preference_type == "specific" else None),
        item.price != ctx.selected_course_options[0]["price"],
        time_distance, item.date, item.start_time, item.shop_id, item.course_id,
        item.number_of_people, item.duration, item.therapist_id or 0,
    )


async def find_alternatives(ctx: BookingContext, current: SearchAvailableSlotsResponse, registry) -> list[BookingAlternative]:
    """Search a small, documented neighborhood; every emitted tuple is Flask verified.

    Search order covers same day/time, the next two dates, other catalog durations,
    other main services, a smaller party, and open branches. Cross-branch service
    names must match the selected Flask catalog name. Add-ons and named staff keep
    the search at the original branch because their IDs are branch-specific.
    """
    if not (ctx.shop_id and ctx.course_id and ctx.date and ctx.duration and ctx.number_of_people):
        return []
    if len(ctx.selected_course_options) != 1:
        return []
    try:
        catalog = [CourseInfo.model_validate(item) for item in ctx.catalog_courses]
        primary = next(item for item in catalog if item.courseId == ctx.course_id)
    except (ValueError, StopIteration):
        return []
    chosen = ctx.selected_course_options[0]
    selected = chosen.get("price")
    if (chosen.get("courseId") != ctx.course_id or chosen.get("duration") != ctx.duration
            or (ctx.duration, selected) not in _options(primary)):
        return []

    slots_tool = registry.get("searchAvailableSlots")
    if slots_tool is None:
        return []
    candidates: list[BookingAlternative] = []
    queried = 0
    today = local_today()
    booking_date = date.fromisoformat(ctx.date)
    dates = [booking_date + timedelta(days=offset) for offset in (0, 1, 2)
             if booking_date + timedelta(days=offset) >= today]
    requested_staff = ctx.therapist_preference_value if ctx.therapist_preference_type == "specific" else None

    def collect(shop_id, shop_name, course, duration, price, day, people, result,
                other_gender_only=False):
        if not result.success:
            return
        for slot in result.data:
            if slot.availableCapacity < people:
                continue
            staff_ids = slot.availableTherapistIds
            staff_choices = [requested_staff] if requested_staff and staff_ids and requested_staff in staff_ids else []
            if other_gender_only:
                staff_choices = [item.therapistId for item in result.therapists or []
                                 if item.therapistId in (staff_ids or [])
                                 and item.gender != ctx.therapist_preference_value]
            elif not requested_staff:
                staff_choices = [None]
            elif shop_id == ctx.shop_id and people == 1 and staff_ids is not None:
                staff_choices += [item.therapistId for item in result.therapists or []
                                  if item.therapistId in staff_ids and item.therapistId != requested_staff]
            for staff_id in staff_choices:
                if staff_id and (staff_ids is None or staff_id not in staff_ids):
                    continue
                therapist = next((item for item in result.therapists or [] if item.therapistId == staff_id), None)
                tradeoffs = []
                if shop_id != ctx.shop_id:
                    tradeoffs.append(f"branch: {shop_name}")
                if course.courseId != ctx.course_id or shop_id != ctx.shop_id and course.courseName != ctx.course_name:
                    if unaccent(course.courseName) != unaccent(ctx.course_name or ""):
                        tradeoffs.append(f"service: {course.courseName}")
                if day.isoformat() != ctx.date:
                    tradeoffs.append(f"date: {day.isoformat()}")
                if duration != ctx.duration:
                    tradeoffs.append(f"duration: {duration} minutes")
                if price != selected:
                    tradeoffs.append(f"price: {price:,} VND per guest")
                if people != ctx.number_of_people:
                    tradeoffs.append(f"guests: {people} instead of {ctx.number_of_people}")
                if requested_staff and staff_id != requested_staff:
                    tradeoffs.append(f"staff: {therapist.name}" if therapist else "different staff")
                elif other_gender_only and therapist:
                    tradeoffs.append(f"staff preference: {therapist.gender} instead of {ctx.therapist_preference_value}")
                candidates.append(BookingAlternative(
                    shop_id=shop_id, shop_name=shop_name, course_id=course.courseId,
                    course_name=course.courseName, duration=duration, price=price,
                    date=day.isoformat(), start_time=slot.startTime.strftime("%H:%M"),
                    number_of_people=people, therapist_id=staff_id,
                    therapist_name=therapist.name if therapist else None,
                    tradeoffs=tradeoffs,
                ))

    async def check(shop_id, shop_name, course, duration, price, day, people,
                    result=None, other_gender_only=False):
        nonlocal queried
        if queried >= MAX_QUERIES:
            return
        if result is None:
            queried += 1
            try:
                result = await slots_tool.execute(SearchAvailableSlotsRequest(
                    shopId=shop_id, date=day, duration=duration, numberOfPeople=people,
                    courseIds=str(course.courseId),
                    gender=(None if other_gender_only else ctx.therapist_preference_value)
                    if ctx.therapist_preference_type == "gender" else None,
                    showTherapists=people == 1,
                ))
            except Exception:
                return
        collect(shop_id, shop_name, course, duration, price, day, people, result,
                other_gender_only)

    for day in dates:
        await check(ctx.shop_id, ctx.shop_name, primary, ctx.duration, selected, day,
                    ctx.number_of_people, current if day == booking_date else None)
    if not requested_staff:
        for duration, price in _options(primary)[:4]:
            if duration != ctx.duration:
                await check(ctx.shop_id, ctx.shop_name, primary, duration, price,
                            booking_date, ctx.number_of_people)
        other_courses = [course for course in catalog if course.courseId != ctx.course_id
                         and course.courseType == "main"
                         and (course.status or "active").casefold() == "active"]
        for course in sorted(other_courses, key=lambda item: item.courseId)[:3]:
            for duration, price in _options(course):
                if duration == ctx.duration:
                    await check(ctx.shop_id, ctx.shop_name, course, duration, price,
                                booking_date, ctx.number_of_people)
        for people in range(ctx.number_of_people - 1, 0, -1)[:3]:
            await check(ctx.shop_id, ctx.shop_name, primary, ctx.duration, selected,
                        booking_date, people)
        if ctx.number_of_people == 1 and ctx.therapist_preference_type == "gender":
            await check(ctx.shop_id, ctx.shop_name, primary, ctx.duration, selected,
                        booking_date, 1, other_gender_only=True)

    if not requested_staff and registry.get("searchShops") and registry.get("searchCourses"):
        try:
            shops = await registry.get("searchShops").execute(SearchShopsRequest())
        except Exception:
            shops = None
        if shops and shops.success:
            eligible_shops = [shop for shop in shops.data if shop.shopId != ctx.shop_id
                              and shop.status.casefold() == "open"]
            for shop in sorted(eligible_shops, key=lambda item: item.shopId)[:3]:
                try:
                    response = await registry.get("searchCourses").execute(SearchCoursesRequest(shopId=shop.shopId))
                except Exception:
                    continue
                if not response.success:
                    continue
                matches = [course for course in response.data if course.courseType == "main"
                           and course.status not in {"inactive", "Inactive"}
                           and unaccent(course.courseName) == unaccent(ctx.course_name or "")]
                for course in sorted(matches, key=lambda item: item.courseId)[:1]:
                    for duration, price in _options(course):
                        if duration == ctx.duration:
                            for day in dates:
                                await check(shop.shopId, shop.shopName, course, duration, price,
                                            day, ctx.number_of_people)

    unique: dict[tuple, BookingAlternative] = {}
    for item in candidates:
        key = (item.shop_id, item.course_id, item.duration, item.date,
               item.start_time, item.number_of_people, item.therapist_id)
        unique[key] = item
    return sorted(unique.values(), key=lambda item: _rank(item, ctx))[:MAX_SUGGESTIONS]
