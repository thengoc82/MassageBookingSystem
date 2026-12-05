from tests.conftest import admin_headers, customer_headers
"""A confirmed chat request may be replayed after its response is lost."""

from datetime import timedelta
from datetime import date, time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.models import Booking, Course, Shop, Therapist, TherapistShift
from app.services.booking_service import BookingService
from app.utils.booking_clock import booking_now


def payload(sample_shop, sample_courses, sample_therapists):
    return {
        'phoneNumber': '0901234567',
        'shopId': sample_shop.id,
        'bookingDate': (booking_now().date() + timedelta(days=7)).isoformat(),
        'startTime': '10:00',
        'duration': 60,
        'numberOfPeople': 1,
        'services': [{'personIndex': 1, 'courseId': sample_courses[0].id}],
        'idempotencyKey': str(uuid4()),
    }


def test_replay_returns_original_result_without_a_second_booking(
    client, sample_shop, sample_courses, sample_therapists, monkeypatch,
):
    body = payload(sample_shop, sample_courses, sample_therapists)
    pos_calls = []

    def pos(booking):
        pos_calls.append(booking.id)
        return {'success': True}

    monkeypatch.setattr(BookingService, '_call_pos_api', pos)
    committed = []

    def lose_response_after_commit():
        first = client.post('/api/bookings', json=body, headers=admin_headers())
        assert first.status_code == 201
        committed.append(first.get_json()['data'])
        raise TimeoutError('simulated lost HTTP response after commit')

    with pytest.raises(TimeoutError):
        lose_response_after_commit()
    original = committed[0]

    # Replay after the first response is lost and catalog state changes.
    sample_shop.status = 'Closed'
    db.session.commit()
    replay = client.post('/api/bookings', json=body, headers=admin_headers())
    assert replay.status_code == 201
    assert replay.get_json()['data'] == original
    assert Booking.query.count() == 1
    assert pos_calls == [original['bookingId']]


def test_key_reuse_with_changed_details_is_rejected(
    client, sample_shop, sample_courses, sample_therapists,
):
    body = payload(sample_shop, sample_courses, sample_therapists)
    assert client.post('/api/bookings', json=body, headers=admin_headers()).status_code == 201
    changed = {**body, 'startTime': '11:00'}
    result = client.post('/api/bookings', json=changed, headers=admin_headers())
    assert result.status_code == 409
    assert result.get_json()['error']['code'] == 'IDEMPOTENCY_CONFLICT'
    assert Booking.query.count() == 1


def test_code_collision_retries_without_duplicate_rows(
    client, sample_shop, sample_courses, sample_therapists, monkeypatch,
):
    first = payload(sample_shop, sample_courses, sample_therapists)
    assert client.post('/api/bookings', json=first, headers=admin_headers()).status_code == 201
    code = Booking.query.one().booking_code
    codes = iter([code, 'BK209901010001'])
    monkeypatch.setattr(BookingService, '_generate_booking_code', lambda: next(codes))
    second = {**payload(sample_shop, sample_courses, sample_therapists), 'startTime': '12:00'}
    result = client.post('/api/bookings', json=second, headers=admin_headers())
    assert result.status_code == 201
    assert result.get_json()['data']['bookingCode'] == 'BK209901010001'
    assert Booking.query.count() == 2


def test_invalid_key_is_rejected(client, sample_shop, sample_courses, sample_therapists):
    body = {**payload(sample_shop, sample_courses, sample_therapists), 'idempotencyKey': 'same'}
    result = client.post('/api/bookings', json=body, headers=admin_headers())
    assert result.status_code == 400
    assert Booking.query.count() == 0


def test_concurrent_replay_returns_one_booking(tmp_path, monkeypatch):
    database_path = tmp_path / 'idempotent-booking.db'
    monkeypatch.setattr(TestingConfig, 'SQLALCHEMY_DATABASE_URI', f'sqlite:///{database_path}')
    app = create_app('testing')
    booking_date = booking_now().date() + timedelta(days=7)
    with app.app_context():
        db.create_all()
        shop = Shop(name='Replay Spa', address='Test', phone_number='0123456790',
                    status='Open', open_time=time(8), close_time=time(21))
        db.session.add(shop)
        db.session.flush()
        course = Course(shop_id=shop.id, name='Massage', duration=60,
                        price=6000, course_type='main')
        therapist = Therapist(shop_id=shop.id, name='Only Therapist',
                              gender='Female', status='active')
        db.session.add_all([course, therapist])
        db.session.flush()
        therapist.qualified_courses.append(course)
        db.session.add(TherapistShift(
            therapist_id=therapist.id, day_of_week=booking_date.strftime('%A'),
            start_time=time(9), end_time=time(21), effective_from=date(2026, 1, 1),
        ))
        db.session.commit()
        request_body = {
            'phoneNumber': '0901234567', 'shopId': shop.id,
            'bookingDate': booking_date.isoformat(), 'startTime': '10:00',
            'duration': 60, 'numberOfPeople': 1,
            'services': [{'personIndex': 1, 'courseId': course.id}],
            'idempotencyKey': str(uuid4()),
        }

        headers = admin_headers()

    barrier = Barrier(2)

    def submit():
        with app.test_client() as client:
            barrier.wait(timeout=5)
            response = client.post('/api/bookings', json=request_body, headers=headers)
            return response.status_code, response.get_json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: submit(), range(2)))

    assert [status for status, _ in responses] == [201, 201]
    assert responses[0][1]['data'] == responses[1][1]['data']
    with app.app_context():
        assert Booking.query.count() == 1
        db.session.remove()
        db.drop_all()
