"""Calculation questions: ask for one concrete number, then compute with the policy formula."""

import pytest

from chatbot.conversation.calculator import calculate, calculation_kind
from chatbot.tests.test_information_assistant import ask, endpoint_with_catalog


@pytest.mark.parametrize("message,kind", [
    ("hóa đơn 500k thì tôi được tích bao nhiêu điểm", "earn"),
    ("tôi có 500 điểm đổi được bao nhiêu tiền", "redeem"),
    ("hủy thì được hoàn bao nhiêu tiền", "refund"),
    ("đặt cọc bao nhiêu", "deposit"),
    ("hạng Gold giảm bao nhiêu", "discount"),
])
def test_calculation_kind(message, kind):
    assert calculation_kind(message) == kind


@pytest.mark.parametrize("message", ["điểm thành viên là gì", "massage chân giá bao nhiêu", "xin chào"])
def test_non_calculations_are_ignored(message):
    assert calculate(message, None, True) is None


def test_without_a_number_it_asks_for_one():
    reply, pending = calculate("đặt cọc bao nhiêu", None, True)
    assert "giá trị dịch vụ" in reply and pending["kind"] == "deposit"


def test_follow_up_number_completes_the_calculation():
    _, pending = calculate("đặt cọc bao nhiêu", None, True)
    reply, pending = calculate("1.000.000đ", pending, True)
    assert "200.000đ" in reply and "300.000đ" in reply and pending is None


def test_earn_points_all_tiers():
    reply, _ = calculate("hóa đơn 500k tích bao nhiêu điểm", None, True)
    assert "Bronze: 50" in reply and "Silver: 60" in reply and "Gold: 75" in reply and "Platinum: 100" in reply


def test_earn_points_for_one_tier():
    reply, _ = calculate("tôi hạng Gold, hóa đơn 1 triệu được bao nhiêu điểm", None, True)
    assert "Gold: 150" in reply and "Silver:" not in reply


def test_redeem_points_respects_the_thirty_percent_cap():
    reply, pending = calculate("tôi có 5000 điểm, hóa đơn 1.000.000đ đổi được bao nhiêu", None, True)
    assert "300.000đ" in reply and "3.000 điểm" in reply and pending is None


def test_refund_formula():
    reply, _ = calculate("đã trả 5.000.000đ, đã dùng 2.000.000đ, hoàn bao nhiêu", None, True)
    assert "R = P − U − D" in reply and "3.000.000đ" in reply


def test_english_discount():
    reply, _ = calculate("how much discount do I get as Gold member on 1,000,000", None, False)
    assert "10% off" in reply and "900.000đ" in reply


def test_late_follow_up_number():
    reply, pending = calculate("20 phút", {"kind": "late"}, True)
    assert "20 phút" in reply and "15–30 phút →" in reply and pending is None
    reply, _ = calculate("trễ 20 phút, liệu trình 60 phút", {"kind": "late"}, True)
    assert "60 − 20 = 40 phút" in reply


@pytest.mark.asyncio
async def test_calculation_in_chat_flow():
    endpoint, session, _ = endpoint_with_catalog()
    first = await ask(endpoint, "đặt cọc bao nhiêu")
    assert "giá trị dịch vụ" in first.message
    second = await ask(endpoint, "1.000.000đ")
    assert "200.000đ" in second.message
    assert session.conversation_state["information_context"]["pending_calc"] is None
