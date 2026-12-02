"""Message-to-response tests for read-only business inquiries."""

from datetime import date, time, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.conversation.booking_details import local_today
from chatbot.conversation.inquiries import classify_information
from chatbot.conversation.state import ConversationState
from chatbot.models import (
    CourseInfo, CourseDuration, FAQCitation, FAQItem, FAQSearchResponse,
    GetTherapistProfileResponse, GetTherapistsResponse,
    ListTherapistsResponse, SearchAvailableSlotsResponse, SearchCoursesResponse,
    SearchShopsResponse, ShopInfo, SlotInfo, TherapistProfile,
)
from chatbot.models.intent import IntentType
from chatbot.session.store import RedisSessionStore, SessionData
from chatbot.tools.registry import ToolRegistry


def endpoint_with_catalog():
    endpoint = ChatEndpoint()
    session = SessionData(session_id="inquiry-test")
    store = MagicMock(spec=RedisSessionStore)
    store.get_session = AsyncMock(return_value=session)
    store.save_session = AsyncMock()
    endpoint._session_store = store
    endpoint._initialized = True

    shops = [
        ShopInfo(shopId=1, shopName="Shinjuku Store", address="1 Shinjuku",
                 phoneNumber="100", status="Open", openTime=time(9), closeTime=time(21)),
        ShopInfo(shopId=2, shopName="Shibuya Store", address="2 Shibuya",
                 phoneNumber="200", status="Open", openTime=time(10), closeTime=time(22)),
    ]
    courses = [
        CourseInfo(courseId=10, courseName="Full Body Massage", courseType="main",
                   description="A full body service.", durations=[CourseDuration(duration=60, price=500000)]),
        CourseInfo(courseId=11, courseName="Foot Massage", courseType="main",
                   durations=[CourseDuration(duration=30, price=200000)]),
    ]
    staff = [
        TherapistProfile(therapistId=7, name="Mai", gender="Female", specialties="Foot massage"),
        TherapistProfile(therapistId=8, name="Lan", gender="Female", specialties="Full body massage"),
    ]
    response_by_name = {
        "searchShops": SearchShopsResponse(success=True, data=shops, message="Success"),
        "searchCourses": SearchCoursesResponse(success=True, data=courses, message="Success"),
        "listTherapists": ListTherapistsResponse(success=True, data=staff, message="Success"),
        "getTherapistProfile": GetTherapistProfileResponse(success=True, data=staff[0], message="Success"),
        "getTherapists": GetTherapistsResponse(success=True, data=[], message="Success"),
        "searchAvailableSlots": SearchAvailableSlotsResponse(success=True, data=[
            SlotInfo(startTime=time(10), endTime=time(11), availableCapacity=1,
                     availableTherapistIds=[7])
        ], message="Success"),
    }
    registry = MagicMock(spec=ToolRegistry)
    tools = {}
    for name, result in response_by_name.items():
        tool = MagicMock()
        tool.execute = AsyncMock(return_value=result)
        tools[name] = tool
    registry.get.side_effect = tools.__getitem__
    endpoint._tool_registry = registry
    return endpoint, session, tools


async def ask(endpoint, message):
    return await endpoint.process_message(ChatRequest(message=message, session_id="inquiry-test"))


@pytest.mark.asyncio
async def test_course_ordinal_followup_and_no_booking_write():
    endpoint, session, tools = endpoint_with_catalog()
    first = await ask(endpoint, "What courses are available at Shinjuku?")
    second = await ask(endpoint, "How much is the second one?")
    assert "Foot Massage" in second.message
    assert "200,000" in second.message
    assert first.phase == second.phase
    assert session.conversation_state["booking_context"]["course_id"] is None
    assert set(endpoint._tool_registry.get.call_args_list[i].args[0]
               for i in range(endpoint._tool_registry.get.call_count)) <= {"searchShops", "searchCourses"}


@pytest.mark.asyncio
async def test_branch_comparison_and_hours_reference():
    endpoint, session, _ = endpoint_with_catalog()
    comparison = await ask(endpoint, "Compare Shinjuku and Shibuya")
    followup = await ask(endpoint, "What about its opening hours?")
    assert "Shinjuku Store" in comparison.message and "Shibuya Store" in comparison.message
    assert "Services: Full Body Massage" in comparison.message
    assert "09:00" in followup.message
    assert session.conversation_state["booking_context"]["shop_id"] is None


@pytest.mark.asyncio
async def test_nearest_branch_does_not_invent_distance():
    endpoint, _, _ = endpoint_with_catalog()
    response = await ask(endpoint, "Which branch is nearest to me?")
    assert "can't verify which is nearest" in response.message
    assert "1 Shinjuku" in response.message


@pytest.mark.asyncio
async def test_staff_list_then_date_availability():
    endpoint, session, tools = endpoint_with_catalog()
    first = await ask(endpoint, "Who are the therapists at Shinjuku?")
    second = await ask(endpoint, "Which ones are available tomorrow?")
    assert "Mai" in first.message and "Lan" in first.message
    assert "Mai: 10:00" in second.message
    assert "Lan: no available slots shown" in second.message
    tools["searchAvailableSlots"].execute.assert_awaited_once()
    assert session.conversation_state["information_context"]["date"] == (local_today() + timedelta(days=1)).isoformat()


@pytest.mark.asyncio
async def test_vietnamese_tomorrow_does_not_select_therapist_named_mai():
    endpoint, _, _ = endpoint_with_catalog()
    await ask(endpoint, "Nhân viên ở Shinjuku có những ai?")
    response = await ask(endpoint, "Nhân viên nào rảnh ngày mai?")
    assert "Mai" in response.message and "Lan" in response.message


@pytest.mark.asyncio
async def test_public_profile_does_not_include_private_fields():
    endpoint, _, tools = endpoint_with_catalog()
    response = await ask(endpoint, "Tell me about therapist Mai at Shinjuku")
    assert "Foot massage" in response.message
    assert "phoneNumber" not in str(response.data)
    tools["getTherapistProfile"].execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_vietnamese_staff_question_returns_vietnamese_answer():
    endpoint, _, _ = endpoint_with_catalog()
    response = await ask(endpoint, "Nhân viên ở Shinjuku có những ai?")
    assert "Thông tin kỹ thuật viên" in response.message
    assert "Mai" in response.message


@pytest.mark.asyncio
async def test_read_only_availability_and_booking_requirements():
    endpoint, _, tools = endpoint_with_catalog()
    response = await ask(endpoint, "Are there available slots at Shinjuku tomorrow for 60 minutes?")
    assert "10:00" in response.message
    assert "Availability may change" in response.message
    assert "createBooking" not in [c.args[0] for c in endpoint._tool_registry.get.call_args_list]
    requirements = await ask(endpoint, "Can I request a specific therapist?")
    assert "specific therapist" in requirements.message


@pytest.mark.asyncio
async def test_unknown_course_and_ambiguous_branch_comparison_do_not_guess():
    endpoint, _, _ = endpoint_with_catalog()
    unknown = await ask(endpoint, "How much is Swedish Massage at Shinjuku?")
    ambiguous = await ask(endpoint, "Compare Shinjuku branches")
    assert "couldn't verify that course" in unknown.message
    assert "Which two branches" in ambiguous.message


@pytest.mark.asyncio
async def test_staff_exact_time_uses_availability_tool():
    endpoint, _, tools = endpoint_with_catalog()
    tools["getTherapists"].execute.return_value = GetTherapistsResponse(
        success=True, message="Success", data=[
            {"therapistId": 7, "name": "Mai", "gender": "Female", "isAvailable": True},
            {"therapistId": 8, "name": "Lan", "gender": "Female", "isAvailable": False},
        ],
    )
    response = await ask(endpoint, "Which therapists at Shinjuku are available tomorrow at 10:00?")
    assert "Mai: available" in response.message
    assert "Lan: unavailable" in response.message
    tools["getTherapists"].execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_policy_faq_uses_cited_evidence_and_contextual_rewrite():
    endpoint, session, tools = endpoint_with_catalog()
    endpoint._settings.openai_api_key = "test-key"
    endpoint._llm_service.generate_grounded_answer = AsyncMock(return_value="Cards are accepted.")
    faq_tool = MagicMock()
    faq_tool.execute = AsyncMock(return_value=FAQSearchResponse(
        success=True, message="Success", data=[FAQItem(
            content="Payment methods\n\nAccepted payment methods have not been published. Ask the branch.",
            score=0.9, citation=FAQCitation(
                source_file="faq.md", document_title="Frequently Asked Questions",
                heading="What payment methods do you accept?",
            ),
        )],
    ))
    tools["faqSearch"] = faq_tool
    endpoint._tool_registry.has.return_value = True
    first = await ask(endpoint, "What payment methods do you accept?")
    second = await ask(endpoint, "What about that?")
    assert "not been published" in first.message
    assert "Source:" in first.message
    assert "payment" in faq_tool.execute.call_args.args[0].query
    assert session.conversation_state["information_context"]["faq_topic"] == "payment"
    assert "not been published" in second.message
    endpoint._llm_service.generate_grounded_answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_vietnamese_policy_answer_preserves_unknown_and_citation():
    endpoint, _, tools = endpoint_with_catalog()
    faq_tool = MagicMock()
    faq_tool.execute = AsyncMock(return_value=FAQSearchResponse(
        success=True, message="Success", data=[FAQItem(
            content="Payment methods\n\nAccepted payment methods have not been published. Ask the branch.",
            score=0.9, citation=FAQCitation(
                source_file="faq.md", document_title="Frequently Asked Questions",
                heading="What payment methods do you accept?",
            ),
        )],
    ))
    tools["faqSearch"] = faq_tool
    endpoint._tool_registry.has.return_value = True
    response = await ask(endpoint, "Tôi có thể thanh toán bằng thẻ không?")
    assert "chưa được công bố" in response.message
    assert "Nguồn:" in response.message


@pytest.mark.asyncio
async def test_catalog_failure_is_explicit_and_preserves_booking_state():
    endpoint, session, tools = endpoint_with_catalog()
    tools["searchCourses"].execute.side_effect = ValueError("down")
    response = await ask(endpoint, "What courses are available at Shinjuku?")
    assert not response.success
    assert "couldn't verify" in response.message
    assert session.conversation_state["booking_context"]["shop_id"] is None


def test_vietnamese_and_policy_intent_selection():
    state = ConversationState()
    assert classify_information("Nhân viên ở Shinjuku có rảnh ngày mai không?", state) == IntentType.STAFF_AVAILABILITY_INQUIRY
    assert classify_information("Phương thức thanh toán là gì?", state) == IntentType.POLICY_FAQ
    assert classify_information("Địa chỉ chi nhánh Shinjuku?", state) == IntentType.STORE_INQUIRY


@pytest.mark.parametrize("message,expected", [
    ("What stores do you have?", IntentType.STORE_INQUIRY),
    ("Where is Shinjuku Store?", IntentType.STORE_INQUIRY),
    ("What time does Shinjuku close?", IntentType.STORE_INQUIRY),
    ("Compare Shinjuku and Shibuya", IntentType.STORE_INQUIRY),
    ("Which courses are available at Shibuya?", IntentType.COURSE_INQUIRY),
    ("How much is Full Body Massage for 60 minutes?", IntentType.COURSE_INQUIRY),
    ("Who are the therapists at Shinjuku?", IntentType.STAFF_INQUIRY),
    ("Which therapists are available tomorrow?", IntentType.STAFF_AVAILABILITY_INQUIRY),
    ("Are there available slots tomorrow?", IntentType.SCHEDULE_INQUIRY),
    ("Can I request a specific therapist?", IntentType.BOOKING_INQUIRY),
    ("What payment methods do you accept?", IntentType.POLICY_FAQ),
    ("Có những chi nhánh nào?", IntentType.STORE_INQUIRY),
    ("Địa chỉ chi nhánh Shinjuku?", IntentType.STORE_INQUIRY),
    ("Ở Shibuya có dịch vụ nào?", IntentType.COURSE_INQUIRY),
    ("Giá Full Body Massage 60 phút?", IntentType.COURSE_INQUIRY),
    ("Nhân viên ở Shinjuku có những ai?", IntentType.STAFF_INQUIRY),
    ("Nhân viên nào rảnh ngày mai?", IntentType.STAFF_AVAILABILITY_INQUIRY),
    ("Thanh toán bằng thẻ?", IntentType.POLICY_FAQ),
    ("Book a massage tomorrow", None),
    ("Change therapist", None),
])
def test_inquiry_intent_matrix(message, expected):
    assert classify_information(message, ConversationState()) == expected
