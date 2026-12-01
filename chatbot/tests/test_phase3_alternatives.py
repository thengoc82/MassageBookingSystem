"""Fixed alternatives_v1 scenarios and the customer choice/write gate."""

from unittest.mock import AsyncMock

import pytest

from chatbot.conversation.alternatives import find_alternatives
from chatbot.conversation.language import localize_reply
from chatbot.conversation.state import BookingContext, ConversationPhase, ConversationState
from chatbot.models import (
    CourseInfo, ModifyBookingRequest, ModifyBookingResponse, SearchAvailableSlotsResponse, SearchCoursesResponse,
    SearchShopsResponse,
)
from chatbot.tests.test_customer_experience import saved, send, setup_journey
from chatbot.tests.test_shop_selection_flow import SHOPS

DAY = "2030-01-03"
NEXT = "2030-01-04"
DATASET_VERSION = "alternatives_v1"
MAIN = CourseInfo(courseId=1, courseName="Full Body Massage", courseType="main",
                  durations=[{"duration": 15, "price": 1500}, {"duration": 30, "price": 3000}])
OTHER = CourseInfo(courseId=2, courseName="Dry Head Spa", courseType="main",
                   durations=[{"duration": 15, "price": 1600}])
BRANCH_MAIN = CourseInfo(courseId=12, courseName="Full Body Massage", courseType="main",
                         durations=[{"duration": 15, "price": 1700}])


def response(*slots, therapists=None):
    return SearchAvailableSlotsResponse(success=True, message="Success", data=list(slots),
                                        therapists=therapists)


def slot(start, capacity=1, staff=None):
    return {"startTime": start, "endTime": "20:00", "availableCapacity": capacity,
            "availableTherapistIds": staff}


def base_context(**updates):
    data = dict(shop_id=1, shop_name="Shinjuku Store", course_id=1,
                course_name="Full Body Massage", duration=15, date=DAY,
                start_time="17:00", number_of_people=2,
                catalog_courses=[MAIN.model_dump(mode="json"), OTHER.model_dump(mode="json")],
                selected_course_options=[{"courseId": 1, "courseName": "Full Body Massage",
                                          "courseType": "main", "duration": 15, "price": 1500}])
    data.update(updates)
    return BookingContext(**data)


# Each entry is a complete mocked Flask response map. Unlisted combinations return no slots.
SCENARIOS = [
    ("nearby_rank", {}, response(slot("17:15", 2), slot("16:45", 2)),
     {(1, NEXT, 15, 2, 1): response(slot("17:00", 2))},
     {"start_time": "16:45"}, "different time"),
    ("next_date", {}, response(), {(1, NEXT, 15, 2, 1): response(slot("17:00", 2))},
     {"date": NEXT}, "date: 2030-01-04"),
    ("other_duration", {}, response(), {(1, DAY, 30, 2, 1): response(slot("17:00", 2))},
     {"duration": 30}, "duration: 30 minutes"),
    ("other_service", {}, response(), {(1, DAY, 15, 2, 2): response(slot("17:00", 2))},
     {"course_id": 2}, "service: Dry Head Spa"),
    ("smaller_party", {}, response(), {(1, DAY, 15, 1, 1): response(slot("17:00", 1))},
     {"number_of_people": 1}, "guests: 1 instead of 2"),
    ("other_branch_verified_id", {}, response(), {(2, DAY, 15, 2, 12): response(slot("17:00", 2))},
     {"shop_id": 2, "course_id": 12}, "branch: Shibuya Store"),
    ("qualified_staff", {"number_of_people": 1, "therapist_preference_type": "specific",
                          "therapist_preference_value": 7},
     response(slot("17:00", 1, [8]), therapists=[{"therapistId": 8, "name": "Lan", "gender": "Female"}]),
     {}, {"therapist_id": 8}, "staff: Lan"),
    ("other_staff_gender", {"number_of_people": 1, "therapist_preference_type": "gender",
                            "therapist_preference_value": "Male"},
     response(), {(1, DAY, 15, 1, 1): response(
         slot("17:00", 1, [8]), therapists=[{"therapistId": 8, "name": "Lan", "gender": "Female"}])},
     {"therapist_id": 8}, "staff preference: Female instead of Male"),
    ("nothing_feasible", {}, response(), {}, None, None),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("name,changes,current,available,expected,tradeoff", SCENARIOS,
                         ids=[item[0] for item in SCENARIOS])
async def test_fixed_scenario_feasibility_and_rank(name, changes, current, available, expected, tradeoff):
    ctx = base_context(**changes)
    verified = {(1, DAY, 15, ctx.number_of_people, 1): current}

    async def lookup(request):
        key = (request.shopId, request.date.isoformat(), request.duration,
               request.numberOfPeople, int(request.courseIds))
        result = available.get(key, response())
        verified[key] = result
        return result

    async def catalog(request):
        return SearchCoursesResponse(success=True, message="Success",
                                     data=[BRANCH_MAIN] if request.shopId == 2 else [MAIN, OTHER])

    class Registry:
        def get(self, name):
            return {
                "searchAvailableSlots": type("Tool", (), {"execute": staticmethod(lookup)})(),
                "searchShops": type("Tool", (), {"execute": staticmethod(
                    AsyncMock(return_value=SearchShopsResponse(success=True, message="Success", data=SHOPS)))})(),
                "searchCourses": type("Tool", (), {"execute": staticmethod(catalog)})(),
            }.get(name)

    registry = Registry()
    ranked = await find_alternatives(ctx, current, registry)
    repeated = await find_alternatives(ctx, current, registry)
    assert ranked == repeated
    assert len(ranked) <= 3
    assert len(ranked) == (0 if name == "nothing_feasible" else 3 if name == "nearby_rank" else 1)
    if expected is None:
        assert ranked == []
    else:
        assert ranked
        assert all(getattr(ranked[0], field) == value for field, value in expected.items())
        assert tradeoff in "; ".join(ranked[0].tradeoffs) or tradeoff == "different time"
    if name == "nearby_rank":
        assert [(item.date, item.start_time) for item in ranked] == [
            (DAY, "16:45"), (DAY, "17:15"), (NEXT, "17:00"),
        ]
    for item in ranked:
        key = (item.shop_id, item.date, item.duration, item.number_of_people, item.course_id)
        flask = verified[key]
        assert any(s.startTime.strftime("%H:%M") == item.start_time
                   and s.availableCapacity >= item.number_of_people
                   and (item.therapist_id is None or item.therapist_id in (s.availableTherapistIds or []))
                   for s in flask.data)


@pytest.mark.asyncio
async def test_alternative_requires_choice_recheck_and_two_confirmations():
    endpoint, sessions, slots_tool, create_tool = setup_journey([])
    registry = endpoint._tool_registry
    courses_tool = registry.get("searchCourses")
    courses_tool.execute.side_effect = lambda request: SearchCoursesResponse(
        success=True, message="Success", data=[BRANCH_MAIN] if request.shopId == 2 else [MAIN, OTHER])
    calls = []

    async def availability(request):
        calls.append(request)
        return response(slot("17:00", 2)) if request.shopId == 2 else response()

    slots_tool.execute = AsyncMock(side_effect=availability)
    suggested = await send(endpoint, f"Book Full Body Massage at Shinjuku Store on {DAY} at 5pm for 2 people 15m, phone 0901234567")
    assert suggested.phase == ConversationPhase.SEARCHING_SLOTS
    assert "Shibuya Store" in suggested.message
    state = saved(sessions)
    assert state.booking_context.shop_id == 1
    assert state.suggested_alternatives[0].course_id == 12
    assert not state.slot_confirmed
    assert (await send(endpoint, "yes")).message.startswith("Please choose an option number")
    create_tool.execute.assert_not_awaited()

    offered = await send(endpoint, "option 1")
    assert "Confirm this slot?" in offered.message
    assert saved(sessions).booking_context.shop_id == 2
    assert saved(sessions).booking_context.course_id == 12
    assert sum(request.shopId == 2 for request in calls) >= 2
    create_tool.execute.assert_not_awaited()

    assert (await send(endpoint, "yes")).phase == ConversationPhase.CONFIRMING_ACTION
    create_tool.execute.assert_not_awaited()
    assert (await send(endpoint, "yes")).phase == ConversationPhase.BOOKING_COMPLETE
    assert create_tool.execute.await_count == 1
    assert create_tool.execute.await_args.args[0].shopId == 2
    assert create_tool.execute.await_args.args[0].services[0].courseId == 12


@pytest.mark.asyncio
async def test_stale_alternative_is_not_offered_or_written():
    endpoint, sessions, slots_tool, create_tool = setup_journey([])
    registry = endpoint._tool_registry
    registry.get("searchCourses").execute.side_effect = lambda request: SearchCoursesResponse(
        success=True, message="Success", data=[BRANCH_MAIN] if request.shopId == 2 else [MAIN, OTHER])
    branch_checks = 0

    async def availability(request):
        nonlocal branch_checks
        if request.shopId == 2:
            branch_checks += 1
            return response(slot("17:00", 2)) if branch_checks == 1 else response()
        return response()

    slots_tool.execute = AsyncMock(side_effect=availability)
    await send(endpoint, f"Book Full Body Massage at Shinjuku Store on {DAY} at 5pm for 2 people 15m")
    stale = await send(endpoint, "1")
    assert "no longer available" in stale.message
    assert saved(sessions).booking_context.shop_id == 1
    assert not saved(sessions).suggested_alternatives
    create_tool.execute.assert_not_awaited()


def test_alternative_copy_is_localized_without_changing_catalog_names():
    message = (
        "17:00 is unavailable. These choices were available when checked, but may change:\n"
        "1. 17:15 on 2030-01-03, Shinjuku Store, Full Body Massage, 15 minutes, "
        "2 guests, 1,500 VND per guest (same booking details; different time)\n"
        "Choose an option number. I will recheck it before asking you to confirm."
    )
    translated = localize_reply(message, "vi")
    assert "không còn trống" in translated
    assert "Vui lòng chọn số thứ tự" in translated
    assert "Full Body Massage" in translated


@pytest.mark.asyncio
async def test_modify_alternative_needs_choice_and_recheck_before_write():
    endpoint, sessions, _, create_tool = setup_journey([])
    await send(endpoint, "hello")
    state = saved(sessions)
    state.phase = ConversationPhase.LOOKING_UP_BOOKING
    state.management_action = "modify"
    state.management_booking_id = 91
    state.management_booking_code = "BK203001030001"
    state.management_booking_date = DAY
    state.management_booking_start_time = "10:00"
    state.lookup_access_token = "verified-token"
    sessions["s1"].conversation_state = state.model_dump()
    checks = []

    async def availability(request):
        checks.append(request)
        if len(checks) == 1:
            return response(slot("16:45", 1))
        return response(slot("16:45", 1))

    slots_tool = type("Tool", (), {"execute": staticmethod(AsyncMock(side_effect=availability))})()
    modify_tool = type("Tool", (), {
        "RequestModel": ModifyBookingRequest,
        "execute": staticmethod(AsyncMock(return_value=ModifyBookingResponse(
            success=True, bookingId=91, status="Booked"))),
    })()
    previous = endpoint._tool_registry.get.side_effect
    endpoint._tool_registry.get.side_effect = lambda name: {
        "searchBookingSlots": slots_tool, "modifyBooking": modify_tool,
    }.get(name) or previous(name)

    proposed = await send(endpoint, f"Change to {NEXT} at 17:00")
    assert "Verified nearby times: 1. 16:45" in proposed.message
    assert saved(sessions).pending_action is None
    assert (await send(endpoint, "yes")).message.startswith("Please choose an option number")
    modify_tool.execute.assert_not_awaited()

    selected = await send(endpoint, "option 1")
    assert selected.phase == ConversationPhase.CONFIRMING_ACTION
    assert len(checks) == 2
    modify_tool.execute.assert_not_awaited()
    completed = await send(endpoint, "yes")
    assert completed.phase == ConversationPhase.ACTION_COMPLETE, completed.message
    assert len(checks) == 3
    assert modify_tool.execute.await_count == 1
    request = modify_tool.execute.await_args.args[0]
    assert request.bookingDate.isoformat() == NEXT
    assert request.startTime.strftime("%H:%M") == "16:45"
    create_tool.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_modify_recheck_failure_prevents_write():
    endpoint, sessions, _, _ = setup_journey([])
    await send(endpoint, "hello")
    state = saved(sessions)
    state.phase = ConversationPhase.LOOKING_UP_BOOKING
    state.management_action = "modify"
    state.management_booking_id = 91
    state.management_booking_code = "BK203001030001"
    state.management_booking_date = DAY
    state.management_booking_start_time = "10:00"
    state.lookup_access_token = "verified-token"
    sessions["s1"].conversation_state = state.model_dump()
    slots_tool = type("Tool", (), {"execute": staticmethod(AsyncMock(side_effect=[
        response(slot("17:00", 1)), response(),
    ]))})()
    modify_tool = type("Tool", (), {
        "RequestModel": ModifyBookingRequest,
        "execute": staticmethod(AsyncMock(return_value=ModifyBookingResponse(
            success=True, bookingId=91, status="Booked"))),
    })()
    previous = endpoint._tool_registry.get.side_effect
    endpoint._tool_registry.get.side_effect = lambda name: {
        "searchBookingSlots": slots_tool, "modifyBooking": modify_tool,
    }.get(name) or previous(name)
    assert (await send(endpoint, f"{NEXT} at 17:00")).phase == ConversationPhase.CONFIRMING_ACTION
    stale = await send(endpoint, "yes")
    assert "unavailable" in stale.message
    assert saved(sessions).pending_action is None
    modify_tool.execute.assert_not_awaited()
