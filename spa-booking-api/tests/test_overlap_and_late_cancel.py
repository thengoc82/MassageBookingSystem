from tests.conftest import admin_headers, customer_headers
from datetime import datetime, timedelta

from app.extensions import db
from app.models import Booking, CustomerRestriction
from app.services.booking_service import BookingService
from app.utils.booking_clock import booking_now


def _payload(shop, course, phone='0987654321', day=7, start='10:00', people=1):
    return {
        'phoneNumber': phone,
        'shopId': shop.id,
        'bookingDate': (booking_now().date() + timedelta(days=day)).isoformat(),
        'startTime': start,
        'duration': 60,
        'numberOfPeople': people,
        'courseId': course.id,
    }


def _book(client, *args, **kwargs):
    return client.post('/api/bookings', json=_payload(*args, **kwargs), headers=admin_headers())


def test_same_phone_cannot_hold_two_overlapping_single_bookings(client, sample_shop, sample_courses, sample_therapists):
    assert _book(client, sample_shop, sample_courses[0]).status_code == 201
    second = _book(client, sample_shop, sample_courses[0], start='10:30')
    assert second.status_code == 422
    error = second.get_json()['error']
    assert error['code'] == 'CUSTOMER_OVERLAP'
    assert error['details']['conflictingBookingCode']


def test_phone_spelling_does_not_bypass_the_check(client, sample_shop, sample_courses, sample_therapists):
    assert _book(client, sample_shop, sample_courses[0]).status_code == 201
    response = _book(client, sample_shop, sample_courses[0], phone='+84987654321')
    assert response.status_code == 422
    assert response.get_json()['error']['code'] == 'CUSTOMER_OVERLAP'


def test_back_to_back_and_other_phone_are_allowed(client, sample_shop, sample_courses, sample_therapists):
    assert _book(client, sample_shop, sample_courses[0]).status_code == 201
    assert _book(client, sample_shop, sample_courses[0], start='11:00').status_code == 201
    assert _book(client, sample_shop, sample_courses[0], phone='0911111111').status_code == 201


def test_group_booking_may_overlap_on_the_same_phone(client, sample_shop, sample_courses, sample_therapists):
    assert _book(client, sample_shop, sample_courses[0]).status_code == 201
    group = _book(client, sample_shop, sample_courses[0], people=2)
    assert group.status_code == 201, group.get_json()


def test_cancelled_booking_frees_the_customer(client, sample_shop, sample_courses, sample_therapists):
    first = _book(client, sample_shop, sample_courses[0])
    BookingService.cancel(first.get_json()['data']['bookingId'])
    assert _book(client, sample_shop, sample_courses[0]).status_code == 201


def test_rescheduling_into_an_overlap_is_rejected(client, sample_shop, sample_courses, sample_therapists):
    _book(client, sample_shop, sample_courses[0])
    moved = _book(client, sample_shop, sample_courses[0], start='13:00').get_json()['data']['bookingId']
    try:
        BookingService.update(moved, {'startTime': '10:30'})
    except Exception as error:
        assert getattr(error, 'code', None) == 'CUSTOMER_OVERLAP'
    else:
        raise AssertionError('overlapping reschedule was accepted')


def _make_imminent(booking_id, minutes=30):
    start = booking_now() + timedelta(minutes=minutes)
    booking = db.session.get(Booking, booking_id)
    booking.booking_date = start.date()
    booking.start_time = start.time().replace(second=0, microsecond=0)
    booking.end_time = (start + timedelta(minutes=60)).time().replace(second=0, microsecond=0)
    db.session.commit()


def test_cancel_well_ahead_is_free(client, sample_shop, sample_courses, sample_therapists):
    booking_id = _book(client, sample_shop, sample_courses[0]).get_json()['data']['bookingId']
    booking = BookingService.cancel(booking_id)
    assert booking.status == 'Cancelled'
    assert booking.late_cancel is False
    assert booking.cancelled_at is not None


def test_cancel_inside_two_hours_is_recorded_as_late(client, sample_shop, sample_courses, sample_therapists):
    booking_id = _book(client, sample_shop, sample_courses[0]).get_json()['data']['bookingId']
    _make_imminent(booking_id, minutes=60)
    booking = BookingService.cancel(booking_id)
    assert booking.status == 'Cancelled'
    assert booking.late_cancel is True
    assert BookingService._booking_to_dict(booking)['lateCancel'] is True


def test_three_late_cancellations_restrict_the_customer(client, sample_shop, sample_courses, sample_therapists):
    for day in (7, 8, 9):
        booking_id = _book(client, sample_shop, sample_courses[0], day=day).get_json()['data']['bookingId']
        _make_imminent(booking_id)
        BookingService.cancel(booking_id)
        db.session.expire_all()
        active = CustomerRestriction.query.filter_by(is_active=True).count()
        assert active == (1 if day == 9 else 0)
    blocked = _book(client, sample_shop, sample_courses[0], day=10)
    assert blocked.status_code == 422
    assert blocked.get_json()['error']['code'] == 'CUSTOMER_BLOCKED'
