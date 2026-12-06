import pytest

from chatbot.conversation.booking_details import extract_booking_details
from chatbot.conversation.language import looks_like_phone_attempt, normalize_phone_numbers


@pytest.mark.parametrize("spoken,expected", [
    ("0911 33333", "091133333"),
    ("0911 333 333", "0911333333"),
    ("0911.333.333", "0911333333"),
    ("0911, 333, 333", "0911333333"),
    ("09 11 33 33 33", "0911333333"),
    ("0 9 1 1 3 3 3 3 3 3", "0911333333"),
    ("số của mình là 0911 333 333 nhé", "số của mình là 0911333333 nhé"),
    ("+84 911 333 333", "+84911333333"),
    ("không chín một một ba ba ba ba ba ba", "0911333333"),
    ("không chín một một 333 333", "0911333333"),
])
def test_split_phone_numbers_are_joined(spoken, expected):
    assert normalize_phone_numbers(spoken) == expected


@pytest.mark.parametrize("text", [
    "ngày 05 06 2026",
    "2026-12-06",
    "đặt lúc 10:30 cho 2 người",
    "mình năm người, ba giờ chiều",
    "hai ba bốn",
])
def test_non_phone_text_is_untouched(text):
    assert normalize_phone_numbers(text) == text


def test_time_after_phone_is_not_swallowed():
    assert normalize_phone_numbers("0911 333 333 10 giờ") == "0911333333 10 giờ"


def test_extract_booking_details_reads_split_phone():
    assert extract_booking_details("sdt 0911 333 333")["phone_number"] == "0911333333"
    assert "phone_number" not in extract_booking_details("sdt 0911 333")


@pytest.mark.parametrize("text,attempt", [
    ("0911 333", True),            # too short
    ("0911 333 333 333 3", True),  # too long
    ("hello", False),
    ("10:30", False),
])
def test_phone_attempt_detection(text, attempt):
    assert looks_like_phone_attempt(text) is attempt
