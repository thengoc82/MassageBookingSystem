"""Local clock used for customer booking dates and slot suggestions."""

from datetime import datetime
from zoneinfo import ZoneInfo


BOOKING_ZONE = ZoneInfo('Asia/Ho_Chi_Minh')


def booking_now():
    return datetime.now(BOOKING_ZONE)
