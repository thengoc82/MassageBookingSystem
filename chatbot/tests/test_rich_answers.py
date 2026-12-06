"""Late-arrival questions, "who does this service", staff filters and small talk."""

import pytest

from chatbot.conversation.inquiries import classify_information
from chatbot.conversation.smalltalk import is_late_question, late_arrival_reply, no_answer_reply, small_talk_reply
from chatbot.conversation.state import ConversationState
from chatbot.models.intent import IntentType
from chatbot.tests.test_information_assistant import ask, endpoint_with_catalog


@pytest.mark.parametrize("message", [
    "tôi đặt lịch lúc 9h, 9h30 tôi tới thì như thế nào?",
    "mình đặt 9:00 nhưng 9:30 mới đến được thì sao",
    "nếu tôi đến muộn 15 phút thì sao",
    "I booked 9am but I'll arrive at 9:30, what happens?",
    "what if I am late?",
])
def test_late_arrival_questions_are_policy_questions(message):
    assert is_late_question(message)
    assert classify_information(message, ConversationState()) == IntentType.POLICY_FAQ


@pytest.mark.parametrize("message", [
    "tôi muốn đặt lịch lúc 9h",
    "đặt massage chân 15:00 ngày mai",
    "book 2 people at 3pm",
])
def test_plain_booking_requests_are_not_late_questions(message):
    assert not is_late_question(message)


def test_late_reply_computes_delay_and_offers_a_new_time():
    reply = late_arrival_reply("tôi đặt lịch lúc 9h, 9h30 tôi tới thì như thế nào?", vi=True)
    assert "9:00" in reply and "9:30" in reply and "trễ 30 phút" in reply
    assert "30 phút → tiệm kiểm tra lịch trống" in reply and "BÁO TRƯỚC" in reply


def test_late_reply_computes_remaining_time():
    reply = late_arrival_reply("tôi đến trễ 15 phút, liệu trình massage 60 phút", vi=True)
    assert "60 − 15 = 45 phút" in reply


def test_late_reply_without_minutes_asks_for_a_number():
    reply = late_arrival_reply("nếu tôi đến muộn thì sao", vi=True)
    assert "bao nhiêu phút" in reply and "Trễ dưới 15 phút" in reply


def test_late_reply_in_english():
    reply = late_arrival_reply("I booked 9am but I'll arrive at 9:30, what happens?", vi=False)
    assert "30 min late" in reply and "GIVE NOTICE" in reply


@pytest.mark.parametrize("message,key", [
    ("bạn là ai vậy", "Mình là trợ lý"),
    ("bạn là người thật hay bot", "chatbot AI"),
    ("bạn làm được gì", "Mình có thể"),
    ("cảm ơn nhé", "Không có gì"),
])
def test_small_talk_vi(message, key):
    assert key in small_talk_reply(message, vi=True)


def test_small_talk_ignores_long_or_unrelated_messages():
    assert small_talk_reply("tôi muốn đặt lịch massage chân vào ngày mai lúc bảy giờ tối cho hai người ở chi nhánh Bến Thành", True) is None
    assert small_talk_reply("massage chân", True) is None


def test_no_answer_reply_suggests_what_works():
    assert "Ai làm massage chân" in no_answer_reply(True)


@pytest.mark.parametrize("message", [
    "ai làm massage chân",
    "nhân viên nào làm massage chân",
    "who does foot massage",
    "có nhân viên nữ không",
    "any female therapists?",
])
def test_staff_questions_are_staff_inquiries(message):
    assert classify_information(message, ConversationState()) == IntentType.STAFF_INQUIRY


@pytest.mark.asyncio
async def test_who_does_foot_massage_lists_matching_staff_across_branches():
    endpoint, _, _ = endpoint_with_catalog()
    reply = await ask(endpoint, "nhân viên nào làm massage chân")
    assert "Mai" in reply.message
    assert "Lan" not in reply.message
    assert "Shinjuku Store" in reply.message and "Shibuya Store" in reply.message


@pytest.mark.asyncio
async def test_staff_gender_question_is_answered():
    endpoint, _, _ = endpoint_with_catalog()
    reply = await ask(endpoint, "Do you have any female therapists?")
    assert "Mai" in reply.message and "Lan" in reply.message


@pytest.mark.asyncio
async def test_late_question_does_not_start_a_booking():
    endpoint, session, _ = endpoint_with_catalog()
    reply = await ask(endpoint, "tôi đặt lịch lúc 9h, 9h30 tôi tới thì như thế nào?")
    assert "BÁO TRƯỚC" in reply.message
    assert session.conversation_state["phase"] == "greeting"


@pytest.mark.asyncio
async def test_small_talk_reaches_the_user():
    endpoint, _, _ = endpoint_with_catalog()
    reply = await ask(endpoint, "bạn là ai vậy")
    assert "trợ lý" in reply.message
