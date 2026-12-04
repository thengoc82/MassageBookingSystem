"""What a booking costs, line by line.

Prices live in the course catalog, but a customer books one chosen duration/price option per
course, and that choice is stored in the booking's ``selectedCourses`` preference. The saved
choice wins; the catalog is only a fallback for bookings that never recorded one.
"""
import json
from datetime import datetime
from decimal import Decimal, ROUND_DOWN

from app.extensions import db
from app.models.course import Course


def booking_minutes(booking):
    start = datetime.combine(booking.booking_date, booking.start_time)
    end = datetime.combine(booking.booking_date, booking.end_time)
    return int((end - start).total_seconds() // 60)


def _saved_options(booking):
    if not booking.preferences_json:
        return {}
    try:
        saved = json.loads(booking.preferences_json).get('selectedCourses')
    except (json.JSONDecodeError, TypeError, AttributeError):
        return {}
    if not isinstance(saved, list):
        return {}
    return {
        item['courseId']: item for item in saved
        if isinstance(item, dict) and type(item.get('courseId')) is int
        and type(item.get('duration')) is int and type(item.get('price')) is int
    }


def _resolve_option(course, saved, minutes):
    if course.id in saved:
        return saved[course.id]
    options = course.get_bookable_durations()
    if not options:
        return {'duration': None, 'price': 0}
    if len(options) == 1:
        return options[0]
    return next((option for option in options if option['duration'] == minutes), options[0])


def lines_for_booking(booking):
    """One entry per guest and course: ``personIndex, courseId, name, kind, duration, price``."""
    saved = _saved_options(booking)
    minutes = booking_minutes(booking)
    lines = []
    for kind, rows in (('main', booking.services), ('addon', booking.addons)):
        for row in sorted(rows, key=lambda r: (r.person_index, r.course_id)):
            course = db.session.get(Course, row.course_id)
            if course is None:
                continue
            option = _resolve_option(course, saved, minutes)
            lines.append({
                'personIndex': row.person_index,
                'courseId': course.id,
                'name': course.name,
                'kind': kind,
                'duration': option['duration'],
                'price': option['price'],
            })
    return lines


def total_for_booking(booking):
    return sum(line['price'] for line in lines_for_booking(booking))


def apply_loyalty_discount(original_amount, customer_id=None, tier=None, now=None):
    """Calculate decimal-safe loyalty rank discount on an original VND amount."""
    from app.services import loyalty_service

    amount_int = max(0, int(original_amount or 0))
    if tier is None:
        tier = loyalty_service.current_tier(customer_id, now) if customer_id else loyalty_service.TIERS[0]
    discount_percent = int(tier.get('discountPct', 0))
    discount_decimal = (
        Decimal(amount_int) * Decimal(discount_percent) / Decimal(100)
    ).to_integral_value(rounding=ROUND_DOWN)
    discount_amount = int(discount_decimal)
    final_amount = max(0, amount_int - discount_amount)
    return {
        'originalAmount': amount_int,
        'loyaltyRank': tier['name'],
        'discountPercent': discount_percent,
        'discountAmount': discount_amount,
        'finalAmount': final_amount,
    }
