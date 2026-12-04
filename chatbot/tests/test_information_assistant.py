"""Message-to-response tests for read-only business inquiries."""

from datetime import date, time, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from chatbot.app.chat_endpoint import ChatEndpoint, ChatRequest
from chatbot.conversation.booking_details import local_today
from chatbot.conversation.inquiries import classify_information
from chatbot.conversation.intent_extractor import IntentExtractor
from chatbot.conversation.state import ConversationPhase, ConversationState
from chatbot.gateway.errors import ChatbotError, ChatbotErrorCode
from chatbot.models.conversation import Conversation
from chatbot.models import (
    CourseInfo, CourseDuration, FAQCitation, FAQItem, FAQSearchResponse,
    GetTherapistProfileResponse, GetTherapistsResponse,
    ListTherapistsResponse, SearchAvailableSlotsResponse, SearchCoursesResponse,
    SearchShopsResponse, ShopInfo, SlotInfo, TherapistProfile,
)
from chatbot.models.intent import Intent, IntentType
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
async def test_inquiry_branch_choice_remains_read_only():
    endpoint, session, tools = endpoint_with_catalog()
    first = await ask(endpoint, "What are the opening hours?")
    assert first.phase == ConversationPhase.GREETING
    assert {choice.branchId for choice in first.choices if choice.type == "branch"} == {1, 2}
    selected = await endpoint.process_message(ChatRequest(
        choice={"type": "branch", "branchId": 1}, session_id="inquiry-test",
    ))
    assert selected.phase == ConversationPhase.GREETING
    assert "09:00" in selected.message
    assert session.conversation_state["booking_context"]["shop_id"] is None
    assert session.conversation_state["information_context"]["shop_id"] == 1


@pytest.mark.asyncio
async def test_inquiry_branch_choice_does_not_replace_active_booking_branch():
    endpoint, session, _ = endpoint_with_catalog()
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    state.booking_context.shop_id = 2
    state.booking_context.shop_name = "Shibuya Store"
    state.information_context.pending_intent = IntentType.STORE_INQUIRY
    state.information_context.pending_slot = "shop"
    state.information_context.pending_message = "What are the opening hours?"
    state.information_context.last_kind = "shop"
    state.information_context.last_ids = [1, 2]
    state.information_context.last_names = ["Shinjuku Store", "Shibuya Store"]
    session.conversation_state = state.model_dump()
    selected = await endpoint.process_message(ChatRequest(
        choice={"type": "branch", "branchId": 1}, session_id="inquiry-test",
    ))
    assert selected.success
    assert "09:00" in selected.message
    assert session.conversation_state["booking_context"]["shop_id"] == 2
    assert session.conversation_state["information_context"]["shop_id"] == 1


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


@pytest.mark.asyncio
async def test_pricing_detail_and_context_followup():
    endpoint, session, tools = endpoint_with_catalog()
    catalog = tools["searchCourses"].execute.return_value.data
    catalog[0].durations.append(CourseDuration(duration=90, price=700000))
    catalog.append(CourseInfo(courseId=12, courseName="Herbal Foot Soak", courseType="addon",
                              durations=[CourseDuration(duration=15, price=90000)]))
    general = await ask(endpoint, "Dịch vụ giá bao nhiêu ở Shinjuku Store?")
    assert "**Bảng giá dịch vụ tại Shinjuku Store**" in general.message
    assert "\n\n| Dịch vụ | Thời lượng và giá |" in general.message
    assert "| Full Body Massage | 60 phút: 500,000 VND; 90 phút: 700,000 VND |" in general.message
    assert "dịch vụ bổ sung" in general.message.lower()
    assert "90 phút" in general.message
    assert general.message.count("Shinjuku Store") == 1
    assert "Bạn muốn xem chi tiết giá của dịch vụ nào?" in general.message
    local_followup = await ask(endpoint, "Giá ở đây bao nhiêu?")
    assert "500,000 VND" in local_followup.message
    chosen = await ask(endpoint, "Foot Massage")
    assert "30" in chosen.message and "200,000 VND" in chosen.message
    specific = await ask(endpoint, "Full Body Massage giá bao nhiêu?")
    assert "60 phút" in specific.message and "90 phút" in specific.message
    exact = await ask(endpoint, "90 phút bao nhiêu?")
    assert "700,000 VND" in exact.message and "500,000 VND" not in exact.message
    assert session.conversation_state["information_context"]["shop_id"] == 1


@pytest.mark.asyncio
async def test_catalog_description_comparison_and_synonyms():
    endpoint, _, _ = endpoint_with_catalog()
    for message in ("Có cơ sở nào?", "Có chi nhánh nào?", "Spa có những địa điểm nào?",
                    "Có cửa hàng nào?", "Hệ thống có bao nhiêu cơ sở?", "What locations do you have?"):
        response = await ask(endpoint, message)
        assert "Shinjuku Store" in response.message and "Shibuya Store" in response.message
    catalog = await ask(endpoint, "Có những dịch vụ nào ở Shinjuku Store?")
    assert "Full Body Massage" in catalog.message and "60 phút: 500,000" in catalog.message
    description = await ask(endpoint, "Mô tả Full Body Massage")
    assert "A full body service." in description.message and "500,000" not in description.message
    comparison = await ask(endpoint, "So sánh Foot Massage và Full Body Massage")
    assert "|" in comparison.message and "Foot Massage" in comparison.message


@pytest.mark.asyncio
async def test_general_and_selected_branch_service_questions_keep_catalog_details():
    endpoint, session, tools = endpoint_with_catalog()
    tools["searchCourses"].execute.return_value.data.append(CourseInfo(
        courseId=12, courseName="Herbal Foot Soak", courseType="addon",
        durations=[CourseDuration(duration=15, price=90000)]))
    general = await ask(endpoint, "Có những dịch vụ nào?")
    assert "Shinjuku Store" in general.message and "Shibuya Store" in general.message
    assert "Dịch vụ chính" in general.message and "Dịch vụ bổ sung" in general.message
    assert "60 phút: 500,000 VND" in general.message
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    state.booking_context.shop_id, state.booking_context.shop_name = 1, "Shinjuku Store"
    session.conversation_state = state.model_dump()
    branch = await ask(endpoint, "Chi nhánh có những dịch vụ gì?")
    assert "Full Body Massage" in branch.message and "60 phút: 500,000 VND" in branch.message
    assert "Herbal Foot Soak" in branch.message and "15 phút: 90,000 VND" in branch.message


@pytest.mark.asyncio
async def test_service_question_during_reselection_remains_read_only():
    endpoint, session, _ = endpoint_with_catalog()
    state = ConversationState(phase=ConversationPhase.SEARCHING_COURSES)
    state.booking_context.shop_id, state.booking_context.shop_name = 1, "Shinjuku Store"
    state.booking_context.course_id, state.booking_context.course_name = 10, "Full Body Massage"
    state.awaiting_draft_change = "course"
    session.conversation_state = state.model_dump()
    answer = await ask(endpoint, "Chi nhánh có những dịch vụ gì?")
    assert "Full Body Massage" in answer.message and "60 phút: 500,000 VND" in answer.message
    saved = ConversationState.model_validate(session.conversation_state)
    assert saved.booking_context.course_id == 10 and saved.awaiting_draft_change == "course"


@pytest.mark.asyncio
async def test_branch_list_selection_and_followup_preserve_information_context():
    endpoint, session, _ = endpoint_with_catalog()
    await ask(endpoint, "Có cơ sở nào?")
    selected = await ask(endpoint, "Shinjuku Store")
    assert "1 Shinjuku" in selected.message
    followup = await ask(endpoint, "Cơ sở đó mở cửa khi nào?")
    assert "09:00" in followup.message
    prices = await ask(endpoint, "Dịch vụ giá bao nhiêu?")
    assert "Shinjuku Store" in prices.message
    assert session.conversation_state["information_context"]["shop_id"] == 1


def vietnamese_endpoint():
    endpoint, session, tools = endpoint_with_catalog()
    tools['searchShops'].execute.return_value.data = [
        ShopInfo(shopId=1, shopName='An Nhiên - Bến Thành', address='123 Nguyễn Huệ',
                 phoneNumber='100', status='Open', openTime=time(9), closeTime=time(21)),
        ShopInfo(shopId=2, shopName='An Nhiên - Thảo Điền', address='45 Xuân Thủy',
                 phoneNumber='200', status='Open', openTime=time(10), closeTime=time(22)),
    ]
    tools['searchCourses'].execute.return_value.data = [
        CourseInfo(courseId=10, courseName='Massage chân', courseType='main',
                   description='Massage bàn chân và cẳng chân để thư giãn vùng chân.',
                   durations=[CourseDuration(duration=30, price=240000)]),
    ]
    return endpoint, session, tools


@pytest.mark.asyncio
async def test_pending_leg_recommendation_continues_after_vietnamese_branch_selection():
    endpoint, session, tools = vietnamese_endpoint()
    first = await ask(endpoint, 'Tôi bị mỏi chân.')
    assert 'chi nhánh nào' in first.message
    second = await ask(endpoint, 'An Nhiên - Bến Thành.')
    assert 'Massage chân' in second.message
    again = await ask(endpoint, 'Đề xuất dịch vụ.')
    assert 'Massage chân' in again.message
    hours = await ask(endpoint, 'Mở cửa mấy giờ?')
    assert '09:00' in hours.message and '21:00' in hours.message
    assert tools['searchCourses'].execute.call_args.args[0].shopId == 1
    assert session.conversation_state['booking_context']['shop_id'] is None
    assert session.conversation_state['booking_context']['course_id'] is None


@pytest.mark.asyncio
async def test_abbreviated_branch_answer_continues_pending_recommendation():
    endpoint, session, tools = vietnamese_endpoint()
    await ask(endpoint, 'Tôi bị mỏi chân.')
    answer = await ask(endpoint, 'Bến Thành.')
    assert 'Massage chân' in answer.message
    assert session.conversation_state['information_context']['shop_id'] == 1
    assert tools['searchCourses'].execute.call_args.args[0].shopId == 1


@pytest.mark.asyncio
async def test_selected_branch_answers_short_hours_question():
    endpoint, session, _ = vietnamese_endpoint()
    state = ConversationState()
    state.information_context.shop_id = 1
    state.information_context.shop_name = 'An Nhiên - Bến Thành'
    session.conversation_state = state.model_dump()
    answer = await ask(endpoint, 'Mở cửa mấy giờ?')
    assert '09:00' in answer.message and '21:00' in answer.message
    assert 'Thảo Điền' not in answer.message


@pytest.mark.asyncio
async def test_branch_context_answers_details_and_changes_branch_without_booking():
    endpoint, session, tools = vietnamese_endpoint()
    await ask(endpoint, 'Có những chi nhánh nào?')
    selected = await ask(endpoint, 'Bến Thành.')
    assert '123 Nguyễn Huệ' in selected.message
    assert 'mở cửa' in selected.message
    for question, expected in (
        ('Giờ mở cửa.', '09:00'),
        ('Địa chỉ ở đâu?', '123 Nguyễn Huệ'),
        ('Có dịch vụ gì?', 'Massage chân'),
        ('Giá bao nhiêu?', '240,000 VND'),
        ('Cơ sở đó mở cửa khi nào?', '09:00'),
    ):
        answer = await ask(endpoint, question)
        assert expected in answer.message, (question, answer.message)
        assert 'Thảo Điền' not in answer.message
    changed = await ask(endpoint, 'Còn chi nhánh Thảo Điền?')
    assert '45 Xuân Thủy' in changed.message
    hours = await ask(endpoint, 'Mở cửa mấy giờ?')
    assert '10:00' in hours.message and '22:00' in hours.message
    assert session.conversation_state['information_context']['shop_id'] == 2
    assert session.conversation_state['booking_context']['shop_id'] is None
    assert session.conversation_state['pending_action'] is None
    assert 'createBooking' not in [call.args[0] for call in endpoint._tool_registry.get.call_args_list]


@pytest.mark.asyncio
async def test_pending_hours_and_prices_resume_after_abbreviated_branch_answer():
    endpoint, session, _ = vietnamese_endpoint()
    question = await ask(endpoint, 'Mở cửa mấy giờ?')
    assert 'chi nhánh nào' in question.message
    selected = await ask(endpoint, 'Bến Thành.')
    assert '09:00' in selected.message and 'Thảo Điền' not in selected.message
    state = ConversationState()
    session.conversation_state = state.model_dump()
    price_question = await ask(endpoint, 'Giá dịch vụ bao nhiêu?')
    assert 'chi nhánh nào' in price_question.message
    prices = await ask(endpoint, 'Bến Thành.')
    assert '240,000 VND' in prices.message


@pytest.mark.asyncio
async def test_language_switch_and_unrelated_request_clear_pending_inquiry():
    endpoint, session, _ = vietnamese_endpoint()
    await ask(endpoint, 'Tôi bị mỏi chân.')
    unrelated = await ask(endpoint, 'Có những chi nhánh nào?')
    assert 'Bến Thành' in unrelated.message and 'Thảo Điền' in unrelated.message
    assert session.conversation_state['information_context']['pending_intent'] is None
    await ask(endpoint, 'Bến Thành.')
    english = await ask(endpoint, 'What are its opening hours?')
    assert 'open 09:00' in english.message and 'mở cửa' not in english.message
    vietnamese = await ask(endpoint, 'Địa chỉ ở đâu?')
    assert '123 Nguyễn Huệ' in vietnamese.message
    assert session.context['locale'] == 'vi'


@pytest.mark.asyncio
async def test_explicit_booking_replaces_pending_information_intent_without_writing():
    endpoint, session, tools = vietnamese_endpoint()
    await ask(endpoint, 'Tôi bị mỏi chân.')
    booking = await ask(endpoint, 'Tôi muốn đặt lịch massage.')
    assert booking.phase == 'searching_shops'
    assert session.conversation_state['information_context']['pending_intent'] is None
    assert session.conversation_state['information_context']['recommendation_request'] is None
    assert session.conversation_state['pending_action'] is None
    assert 'createBooking' not in [call.args[0] for call in endpoint._tool_registry.get.call_args_list]


@pytest.mark.asyncio
async def test_pending_recommendation_and_branch_survive_redis_session_restore():
    class FakeLock:
        async def acquire(self):
            return True

        async def release(self):
            return None

    class FakeRedis:
        def __init__(self):
            self.values = {}

        def lock(self, *args, **kwargs):
            return FakeLock()

        async def get(self, key):
            return self.values.get(key)

        async def setex(self, key, ttl, value):
            self.values[key] = value

        async def delete(self, key):
            self.values.pop(key, None)

    endpoint, _, tools = vietnamese_endpoint()
    redis = FakeRedis()
    store = RedisSessionStore()
    store._get_redis = AsyncMock(return_value=redis)
    endpoint._session_store = store
    first = await ask(endpoint, 'Tôi bị mỏi chân.')
    assert 'chi nhánh nào' in first.message
    saved = redis.values['chatbot:session:inquiry-test']
    assert 'recommendation_request' in saved and 'pending_intent' in saved

    reopened = ChatEndpoint(session_store=store, tool_registry=endpoint._tool_registry)
    reopened._initialized = True
    suggestion = await ask(reopened, 'Bến Thành.')
    assert 'Massage chân' in suggestion.message
    reopened_again = ChatEndpoint(session_store=store, tool_registry=endpoint._tool_registry)
    reopened_again._initialized = True
    hours = await ask(reopened_again, 'Giờ mở cửa.')
    assert '09:00' in hours.message
    restored = await store.get_session('inquiry-test')
    assert restored.conversation_state['information_context']['shop_id'] == 1
    assert restored.conversation_state['booking_context']['shop_id'] is None
    assert tools['searchCourses'].execute.await_count == 1


@pytest.mark.asyncio
async def test_information_followups_preserve_active_booking_draft():
    endpoint, session, _ = vietnamese_endpoint()
    state = ConversationState()
    state.phase = ConversationPhase.COLLECTING_INFO
    state.booking_context.shop_id = 2
    state.booking_context.shop_name = 'An Nhiên - Thảo Điền'
    state.booking_context.course_id = 20
    state.booking_context.course_name = 'Massage toàn thân'
    state.booking_context.date = '2026-12-10'
    state.information_context.shop_id = 1
    state.information_context.shop_name = 'An Nhiên - Bến Thành'
    session.conversation_state = state.model_dump()
    original_booking = session.conversation_state['booking_context'].copy()
    answer = await ask(endpoint, 'Mở cửa mấy giờ?')
    assert '09:00' in answer.message
    assert session.conversation_state['booking_context'] == original_booking
    assert session.conversation_state['pending_action'] is None
    assert 'createBooking' not in [call.args[0] for call in endpoint._tool_registry.get.call_args_list]


@pytest.mark.asyncio
async def test_recommendation_and_missing_description_preserve_booking():
    endpoint, session, tools = endpoint_with_catalog()
    catalog = tools["searchCourses"].execute.return_value.data
    catalog[0].description = "Gentle full body relaxation with essential oils."
    session.conversation_state = ConversationState().model_dump()
    session.conversation_state["booking_context"]["shop_id"] = 1
    session.conversation_state["booking_context"]["shop_name"] = "Shinjuku Store"
    response = await ask(endpoint, "Tôi muốn massage nhẹ nhàng bằng tinh dầu")
    assert "Full Body Massage" in response.message
    assert "Gentle" in response.message or "tinh dầu" in response.message
    assert "Foot Massage" not in response.message
    assert "đặt lịch" in response.message
    assert session.conversation_state["booking_context"]["shop_id"] == 1
    missing = await ask(endpoint, "Chân tôi thường xuyên mỏi, nên chọn dịch vụ nào?")
    assert "chưa có mô tả" in missing.message.lower()
    assert "Foot Massage" in missing.message
    assert "chữa" not in missing.message.lower() and "điều trị" not in missing.message.lower()


@pytest.mark.asyncio
async def test_recommendation_uses_only_selected_branch_and_details_followup():
    endpoint, session, tools = endpoint_with_catalog()
    course = CourseInfo(courseId=30, courseName="Hot Stone Massage", courseType="main",
                        description="Warm stones for relaxation.",
                        durations=[CourseDuration(duration=60, price=590000)])
    async def branch_courses(request):
        return SearchCoursesResponse(success=True, message="Success",
                                     data=[course] if request.shopId == 2 else tools["searchCourses"].execute.return_value.data)
    tools["searchCourses"].execute.side_effect = branch_courses
    first = await ask(endpoint, "I want a hot stone massage at Shibuya Store. What do you recommend?")
    assert "Hot Stone Massage" in first.message and "Full Body Massage" not in first.message
    details = await ask(endpoint, "More details on the first one")
    assert "Warm stones for relaxation" in details.message
    assert session.conversation_state["information_context"]["shop_id"] == 2


@pytest.mark.asyncio
async def test_booking_after_single_recommendation_rechecks_catalog():
    endpoint, session, tools = endpoint_with_catalog()
    tools["searchCourses"].execute.return_value.data[0].description = "Gentle relaxation massage."
    await ask(endpoint, "I want a gentle massage at Shinjuku Store. Recommend one")
    reply = await ask(endpoint, "Book it")
    assert reply.phase == "collecting_info"
    assert session.conversation_state["booking_context"]["shop_id"] == 1
    assert session.conversation_state["booking_context"]["course_id"] == 10
    assert session.conversation_state["pending_action"] is None
    assert tools["searchCourses"].execute.await_count >= 2


@pytest.mark.asyncio
async def test_ambiguous_booking_followup_asks_for_service():
    endpoint, session, _ = endpoint_with_catalog()
    await ask(endpoint, "Dịch vụ giá bao nhiêu ở Shinjuku Store?")
    reply = await ask(endpoint, "Đặt lịch dịch vụ đó")
    assert "Bạn muốn đặt dịch vụ nào?" in reply.message
    assert session.conversation_state["booking_context"]["course_id"] is None
    chosen = await ask(endpoint, "Foot Massage")
    assert chosen.phase == "collecting_info"
    assert session.conversation_state["booking_context"]["course_id"] == 11


@pytest.mark.asyncio
async def test_ambiguous_preference_and_unknown_keep_booking_draft():
    endpoint, session, _ = endpoint_with_catalog()
    state = ConversationState()
    state.booking_context.shop_id = 1
    state.booking_context.shop_name = "Shinjuku Store"
    session.conversation_state = state.model_dump()
    unclear = await ask(endpoint, "Tôi muốn được tư vấn dịch vụ phù hợp")
    assert "chưa có mô tả" in unclear.message.lower() or "sở thích" in unclear.message.lower()
    unknown = await ask(endpoint, "Tôi cần cái kia")
    assert "?" in unknown.message
    assert "Ví dụ:" in unknown.message
    assert "I'm not sure I understand" not in unknown.message
    assert session.conversation_state["booking_context"]["shop_id"] == 1


def test_comfort_statement_and_english_preference_route_to_recommendation():
    state = ConversationState()
    assert classify_information("Chân tôi thường xuyên mỏi.", state) == IntentType.COURSE_RECOMMENDATION
    assert classify_information("I want a gentle massage", state) == IntentType.COURSE_RECOMMENDATION
    assert classify_information("Tôi muốn massage đá nóng giá bao nhiêu?", state) == IntentType.COURSE_INQUIRY


@pytest.mark.asyncio
@pytest.mark.parametrize(('message', 'expected'), [
    ('Tôi bị mỏi lưng, nên chọn dịch vụ nào?', 'Massage toàn thân'),
    ('Tôi muốn thư giãn sau một ngày làm việc.', 'Massage toàn thân'),
    ('Tôi muốn massage nhẹ nhàng.', 'Massage tinh dầu'),
    ('Dịch vụ nào phù hợp nếu tôi muốn thư giãn toàn thân?', 'Massage toàn thân'),
    ('What massage would you recommend if I want to relax?', 'Massage toàn thân'),
    ('Which service is suitable for someone who prefers a gentle massage?', 'Massage tinh dầu'),
])
async def test_catalog_backed_recommendation_examples_are_read_only(message, expected):
    endpoint, session, tools = endpoint_with_catalog()
    courses = [
        CourseInfo(courseId=101, courseName='Massage toàn thân', courseType='main',
                   description='Massage các vùng trên cơ thể, gồm lưng và chân. Phù hợp khi muốn thư giãn toàn thân.',
                   durations=[CourseDuration(duration=60, price=500000)]),
        CourseInfo(courseId=102, courseName='Massage tinh dầu', courseType='main',
                   description='Massage cơ thể với tinh dầu, thao tác nhẹ nhàng để thư giãn.',
                   durations=[CourseDuration(duration=60, price=550000)]),
        CourseInfo(courseId=103, courseName='Chăm sóc da mặt', courseType='main',
                   description='Chăm sóc vùng mặt nhẹ nhàng để thư giãn.',
                   durations=[CourseDuration(duration=45, price=390000)]),
    ]
    tools['searchCourses'].execute.return_value.data = courses
    session.conversation_state = ConversationState().model_dump()
    session.conversation_state['information_context']['shop_id'] = 1
    answer = await ask(endpoint, message)
    assert expected in answer.message
    expected_price = '500,000 VND' if expected == 'Massage toàn thân' else '550,000 VND'
    assert expected_price in answer.message
    assert len(answer.data) <= 2
    assert session.conversation_state['booking_context']['course_id'] is None
    assert session.conversation_state['pending_action'] is None
    assert 'createBooking' not in [call.args[0] for call in endpoint._tool_registry.get.call_args_list]


@pytest.mark.asyncio
async def test_severe_pain_recommendation_advises_healthcare_without_booking():
    endpoint, session, tools = endpoint_with_catalog()
    session.conversation_state = ConversationState().model_dump()
    session.conversation_state['information_context']['shop_id'] = 1
    answer = await ask(endpoint, 'I have persistent severe back pain. What massage would you recommend?')
    assert 'qualified healthcare professional' in answer.message
    assert 'Full Body Massage' not in answer.message
    assert session.conversation_state['booking_context']['course_id'] is None
    assert tools['searchCourses'].execute.await_count == 0


@pytest.mark.asyncio
async def test_recommendation_waits_for_branch_and_uses_original_preference():
    endpoint, session, tools = endpoint_with_catalog()
    tools['searchCourses'].execute.return_value.data[0].description = 'Gentle full body massage for relaxation.'
    first = await ask(endpoint, 'I want a gentle massage. What would you recommend?')
    assert 'Which branch' in first.message
    assert tools['searchCourses'].execute.await_count == 0
    second = await ask(endpoint, 'Shinjuku Store')
    assert 'Full Body Massage' in second.message
    assert 'Gentle full body massage' in second.message
    assert tools['searchCourses'].execute.call_args.args[0].shopId == 1
    assert session.conversation_state['booking_context']['shop_id'] is None
    assert session.conversation_state['booking_context']['course_id'] is None


@pytest.mark.asyncio
async def test_recommendation_does_not_repeat_medical_claim_in_catalog():
    endpoint, session, tools = endpoint_with_catalog()
    session.conversation_state = ConversationState().model_dump()
    session.conversation_state["information_context"]["shop_id"] = 1
    tools["searchCourses"].execute.return_value.data[0].description = "Treats back pain."
    answer = await ask(endpoint, "I want help with back pain; recommend a service")
    assert "Treats back pain" not in answer.message
    assert "couldn't match" in answer.message or "descriptions" in answer.message


@pytest.mark.asyncio
async def test_optional_semantic_inquiry_routing_is_read_only():
    endpoint, session, tools = endpoint_with_catalog()
    endpoint._settings.openai_api_key = "test-key"
    endpoint._intent_extractor.extract_inquiry = AsyncMock(return_value=IntentType.STORE_INQUIRY)
    response = await ask(endpoint, "Nơi nào có thể ghé?")
    assert "Shinjuku Store" in response.message
    assert session.conversation_state["booking_context"]["shop_id"] is None
    assert "createBooking" not in [call.args[0] for call in endpoint._tool_registry.get.call_args_list]


@pytest.mark.asyncio
async def test_semantic_inquiry_classifier_rejects_booking_action():
    llm = MagicMock()
    llm.json_completion = AsyncMock(return_value=Intent(intent=IntentType.BOOK_MASSAGE))
    assert await IntentExtractor(llm).extract_inquiry(Conversation()) == IntentType.UNKNOWN


@pytest.mark.parametrize("message", ["Có cơ sở nào?", "Spa có những địa điểm nào?", "Hệ thống có bao nhiêu cơ sở?", "What stores are there?"])
def test_branch_synonym_intent(message):
    assert classify_information(message, ConversationState()) == IntentType.STORE_INQUIRY


@pytest.mark.asyncio
async def test_six_vietnamese_service_questions_at_selected_branch():
    endpoint, session, tools = endpoint_with_catalog()
    tools["searchCourses"].execute.return_value.data = [
        CourseInfo(courseId=10, courseName="Massage toàn thân", courseType="main",
                   description="Dịch vụ massage toàn thân thư giãn.", durations=[
                       CourseDuration(duration=30, price=300000), CourseDuration(duration=60, price=500000)]),
        CourseInfo(courseId=11, courseName="Massage chân", courseType="main",
                   description="Massage chân thư giãn.", durations=[CourseDuration(duration=30, price=240000)]),
        CourseInfo(courseId=12, courseName="Ngâm chân thảo mộc", courseType="addon",
                   durations=[CourseDuration(duration=15, price=90000)]),
    ]
    state = ConversationState()
    state.information_context.shop_id = 1
    session.conversation_state = state.model_dump()
    general = await ask(endpoint, "Dịch vụ giá bao nhiêu?")
    assert "| Massage toàn thân | 30 phút: 300,000 VND; 60 phút: 500,000 VND |" in general.message
    assert "| Massage chân | 30 phút: 240,000 VND |" in general.message
    catalog = await ask(endpoint, "Có những dịch vụ nào?")
    assert "Massage toàn thân" in catalog.message and "30 phút: 300,000" in catalog.message
    specific = await ask(endpoint, "Massage toàn thân giá bao nhiêu?")
    assert "30 phút: 300,000 VND" in specific.message and "60 phút: 500,000 VND" in specific.message
    exact = await ask(endpoint, "Massage toàn thân 60 phút bao nhiêu?")
    assert "500,000 VND" in exact.message and "300,000 VND" not in exact.message
    addons = await ask(endpoint, "Có dịch vụ bổ sung nào?")
    assert "Ngâm chân thảo mộc" in addons.message and "Massage toàn thân" not in addons.message
    compare = await ask(endpoint, "So sánh massage chân và massage toàn thân.")
    assert "| Massage chân |" in compare.message and "| Massage toàn thân |" in compare.message


def _vn_branch_endpoint():
    endpoint, session, tools = endpoint_with_catalog()
    shops = [
        ShopInfo(shopId=1, shopName="An Nhiên - Bến Thành", address="123 Lê Lợi, Q1",
                 phoneNumber="0901111111", status="Open", openTime=time(9), closeTime=time(21)),
        ShopInfo(shopId=2, shopName="An Nhiên - Thảo Điền", address="45 Xuân Thủy, Q2",
                 phoneNumber="0902222222", status="Open", openTime=time(9), closeTime=time(21)),
    ]
    ben_thanh_courses = [
        CourseInfo(courseId=21, courseName="Massage chân", courseType="main",
                   description="Massage chân thư giãn.",
                   durations=[CourseDuration(duration=45, price=320000)]),
        CourseInfo(courseId=22, courseName="Massage toàn thân", courseType="main",
                   description="Massage toàn thân nhẹ nhàng.",
                   durations=[CourseDuration(duration=60, price=500000)]),
    ]
    thao_dien_courses = [
        CourseInfo(courseId=31, courseName="Massage đá nóng", courseType="main",
                   durations=[CourseDuration(duration=60, price=550000)]),
    ]
    tools["searchShops"].execute = AsyncMock(
        return_value=SearchShopsResponse(success=True, data=shops, message="Success")
    )

    async def _search_courses(req):
        if req.shopId == 1:
            return SearchCoursesResponse(success=True, data=ben_thanh_courses, message="Success")
        return SearchCoursesResponse(success=True, data=thao_dien_courses, message="Success")

    tools["searchCourses"].execute = AsyncMock(side_effect=_search_courses)
    return endpoint, session, tools


@pytest.mark.asyncio
async def test_branch_service_inquiry_full_phrase_a():
    """Test A: Full branch service inquiry displays actual services, prices, and durations."""
    endpoint, session, _ = _vn_branch_endpoint()
    response = await ask(endpoint, "dịch vụ ở an nhiên bến thành")
    assert response.success
    assert "An Nhiên - Bến Thành" in response.message
    assert "Massage chân" in response.message and "45 phút" in response.message and "320,000 VND" in response.message
    assert "Massage toàn thân" in response.message and "60 phút" in response.message and "500,000 VND" in response.message
    assert "Massage đá nóng" not in response.message
    assert session.conversation_state["phase"] == ConversationPhase.GREETING.value
    assert session.conversation_state["booking_context"]["shop_id"] is None


@pytest.mark.asyncio
async def test_branch_clarification_followup_service_b():
    """Test B: 'thông tin về an nhiên bến thành' -> clarification -> 'dịch vụ' shows services."""
    endpoint, session, _ = _vn_branch_endpoint()
    clarify = await ask(endpoint, "thông tin về an nhiên bến thành")
    assert clarify.success
    assert "địa chỉ" in clarify.message and "giờ mở cửa" in clarify.message and "dịch vụ" in clarify.message
    assert session.conversation_state["information_context"]["pending_slot"] == "branch_detail"
    assert session.conversation_state["information_context"]["shop_id"] == 1

    services = await ask(endpoint, "dịch vụ")
    assert services.success
    assert "An Nhiên - Bến Thành" in services.message
    assert "Massage chân" in services.message and "320,000 VND" in services.message
    assert "Bạn muốn hỏi về địa chỉ, giờ mở cửa hay dịch vụ" not in services.message


@pytest.mark.asyncio
async def test_contextual_followup_there_services_c():
    """Test C: 'giờ mở cửa của an nhiên bến thành' -> 'dịch vụ ở đó có gì?' uses same branch."""
    endpoint, session, _ = _vn_branch_endpoint()
    hours = await ask(endpoint, "giờ mở cửa của an nhiên bến thành")
    assert hours.success
    assert "09:00–21:00" in hours.message

    followup = await ask(endpoint, "dịch vụ ở đó có gì?")
    assert followup.success
    assert "An Nhiên - Bến Thành" in followup.message
    assert "Massage chân" in followup.message and "Massage toàn thân" in followup.message


@pytest.mark.asyncio
async def test_branch_service_inquiry_preserves_incomplete_booking_d():
    """Test D: Service inquiry during active incomplete booking preserves phase and booking_context."""
    endpoint, session, _ = _vn_branch_endpoint()
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    state.booking_context.shop_id = 2
    state.booking_context.shop_name = "An Nhiên - Thảo Điền"
    state.booking_context.course_id = 31
    state.booking_context.course_name = "Massage đá nóng"
    state.booking_context.duration = 60
    state.booking_context.date = (local_today() + timedelta(days=1)).isoformat()
    session.conversation_state = state.model_dump()

    reply = await ask(endpoint, "dịch vụ của chi nhánh an nhiên bến thành")
    assert reply.success
    assert "An Nhiên - Bến Thành" in reply.message
    assert "Massage chân" in reply.message
    assert "I couldn't continue that step" not in reply.message

    restored = ConversationState.model_validate(session.conversation_state)
    assert restored.phase == ConversationPhase.COLLECTING_INFO
    assert restored.booking_context.shop_id == 2
    assert restored.booking_context.shop_name == "An Nhiên - Thảo Điền"
    assert restored.booking_context.course_id == 31
    assert restored.booking_context.course_name == "Massage đá nóng"
    assert restored.booking_context.date == state.booking_context.date


@pytest.mark.asyncio
async def test_booking_intent_remains_functional_e():
    """Test E: 'tôi muốn đặt massage chân ở an nhiên bến thành' enters booking workflow."""
    endpoint, session, _ = _vn_branch_endpoint()
    reply = await ask(endpoint, "tôi muốn đặt massage chân ở an nhiên bến thành")
    assert reply.success
    restored = ConversationState.model_validate(session.conversation_state)
    assert restored.booking_context.shop_id == 1
    assert restored.booking_context.course_id == 21
    assert restored.phase in {ConversationPhase.SEARCHING_COURSES, ConversationPhase.COLLECTING_INFO}


@pytest.mark.asyncio
async def test_bare_service_without_branch_context_asks_branch_f():
    """Test F: Bare 'dịch vụ' with no branch context asks which branch rather than inventing one."""
    endpoint, session, _ = _vn_branch_endpoint()
    reply = await ask(endpoint, "dịch vụ")
    assert reply.success
    assert "chi nhánh nào" in reply.message.lower()
    assert "An Nhiên - Bến Thành" in reply.message and "An Nhiên - Thảo Điền" in reply.message
    assert session.conversation_state["information_context"]["pending_slot"] == "shop"


@pytest.mark.asyncio
async def test_branch_service_api_failure_returns_vietnamese_error_without_resetting_booking_g():
    """Test G: Service catalog API failure explains temporary problem in Vietnamese and preserves booking."""
    endpoint, session, tools = _vn_branch_endpoint()
    state = ConversationState(phase=ConversationPhase.COLLECTING_INFO)
    state.booking_context.shop_id = 2
    state.booking_context.shop_name = "An Nhiên - Thảo Điền"
    session.conversation_state = state.model_dump()

    tools["searchCourses"].execute = AsyncMock(
        side_effect=ChatbotError(code=ChatbotErrorCode.GATEWAY_CONNECTION_ERROR, message="Service unavailable")
    )
    reply = await ask(endpoint, "dịch vụ ở an nhiên bến thành")
    assert not reply.success
    assert "I couldn't continue that step" not in reply.message
    assert "không thể tải thông tin dịch vụ" in reply.message.lower()
    assert "Massage chân" not in reply.message

    restored = ConversationState.model_validate(session.conversation_state)
    assert restored.phase == ConversationPhase.COLLECTING_INFO
    assert restored.booking_context.shop_id == 2
    assert restored.booking_context.shop_name == "An Nhiên - Thảo Điền"
