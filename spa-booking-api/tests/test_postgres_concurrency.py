"""PostgreSQL row-level locking and concurrency tests for holds and payments."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
import os
from threading import Barrier

import pytest
from sqlalchemy import create_engine, text

from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.models import AppointmentHold, Booking, Course, PaymentAttempt, Shop, Therapist, TherapistShift
from app.models.appointment_hold import utc_now
from app.services.hold_service import HoldService


POSTGRES_URL = os.getenv('POSTGRES_TEST_URL')


def _future_date(days=7):
    return datetime.utcnow().date() + timedelta(days=days)


@pytest.fixture
def pg_app(monkeypatch):
    if not POSTGRES_URL:
        pytest.skip('POSTGRES_TEST_URL is not configured')
    monkeypatch.setattr(TestingConfig, 'SQLALCHEMY_DATABASE_URI', POSTGRES_URL)
    monkeypatch.setattr(
        TestingConfig,
        'SQLALCHEMY_ENGINE_OPTIONS',
        {'pool_size': 10, 'max_overflow': 10, 'pool_pre_ping': True},
    )
    app = create_app('testing')
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


def _seed_shop_with_one_therapist(app):
    with app.app_context():
        shop = Shop(
            name='Postgres Concurrency Spa',
            address='123 Nguyen Hue',
            phone_number='0123456700',
            status='Open',
            open_time=time(8, 0),
            close_time=time(21, 0),
        )
        db.session.add(shop)
        db.session.flush()
        c60 = Course(shop_id=shop.id, name='Full Body 60', duration=60, price=500000, course_type='main')
        c30 = Course(shop_id=shop.id, name='Foot 30', duration=30, price=250000, course_type='main')
        therapist = Therapist(shop_id=shop.id, name='Therapist X', gender='Female', status='active')
        db.session.add_all([c60, c30, therapist])
        db.session.flush()
        therapist.qualified_courses = [c60, c30]
        day_name = _future_date().strftime('%A')
        db.session.add(TherapistShift(
            therapist_id=therapist.id,
            day_of_week=day_name,
            start_time=time(9, 0),
            end_time=time(21, 0),
            effective_from=date(2026, 1, 1),
        ))
        db.session.commit()
        return shop.id, c60.id, c30.id, therapist.id


def test_pg_concurrent_same_slot_only_one_hold_succeeds(pg_app):
    shop_id, c60_id, _, therapist_id = _seed_shop_with_one_therapist(pg_app)
    day_str = _future_date().isoformat()
    barrier = Barrier(2)

    def book(phone):
        with pg_app.test_client() as client:
            barrier.wait(timeout=10)
            resp = client.post('/api/bookings', json={
                'phoneNumber': phone,
                'shopId': shop_id,
                'bookingDate': day_str,
                'startTime': '15:00',
                'duration': 60,
                'numberOfPeople': 1,
                'courseId': c60_id,
                'therapistPreferenceType': 'specific',
                'therapistPreferenceValue': therapist_id,
            })
            return resp.status_code, resp.get_json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(book, ('0901111111', '0902222222')))

    assert sorted(code for code, _ in results) == [201, 422]
    rejected = next(body for code, body in results if code == 422)
    assert rejected['error']['code'] == 'SLOT_UNAVAILABLE'
    with pg_app.app_context():
        assert Booking.query.count() == 1
        assert AppointmentHold.query.filter_by(status='ACTIVE').count() == 1
        assert PaymentAttempt.query.filter_by(status='PENDING').count() == 1


def test_pg_concurrent_overlapping_durations_only_one_hold_succeeds(pg_app):
    shop_id, c60_id, c30_id, therapist_id = _seed_shop_with_one_therapist(pg_app)
    day_str = _future_date().isoformat()
    barrier = Barrier(2)

    def book(args):
        phone, start_time, course_id, duration = args
        with pg_app.test_client() as client:
            barrier.wait(timeout=10)
            resp = client.post('/api/bookings', json={
                'phoneNumber': phone,
                'shopId': shop_id,
                'bookingDate': day_str,
                'startTime': start_time,
                'duration': duration,
                'numberOfPeople': 1,
                'courseId': course_id,
                'therapistPreferenceType': 'specific',
                'therapistPreferenceValue': therapist_id,
            })
            return resp.status_code, resp.get_json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(book, (
            ('0901111111', '15:00', c60_id, 60),
            ('0902222222', '15:30', c30_id, 30),
        )))

    assert sorted(code for code, _ in results) == [201, 422]
    with pg_app.app_context():
        assert AppointmentHold.query.filter_by(status='ACTIVE').count() == 1


def test_pg_concurrent_payment_requests_produce_single_paid_booking(pg_app):
    shop_id, c60_id, _, _ = _seed_shop_with_one_therapist(pg_app)
    day_str = _future_date().isoformat()
    with pg_app.test_client() as client:
        created = client.post('/api/bookings', json={
            'phoneNumber': '0901111111',
            'shopId': shop_id,
            'bookingDate': day_str,
            'startTime': '15:00',
            'duration': 60,
            'numberOfPeople': 1,
            'courseId': c60_id,
        }).get_json()['data']
    booking_id = created['bookingId']
    tx_ref = created['payment']['transactionRef']
    token = created['paymentToken']
    barrier = Barrier(2)

    def pay(_):
        with pg_app.test_client() as client:
            barrier.wait(timeout=10)
            resp = client.post(
                f'/api/bookings/{booking_id}/payment/simulate',
                json={'outcome': 'success', 'transactionRef': tx_ref, 'amount': 500000},
                headers={'X-Payment-Token': token},
            )
            return resp.status_code, resp.get_json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(pay, (1, 2)))

    assert all(code == 200 for code, _ in results)
    with pg_app.app_context():
        assert db.session.get(Booking, booking_id).status == 'CONFIRMED'
        assert AppointmentHold.query.filter_by(booking_id=booking_id, status='CONVERTED').count() == 1
        assert PaymentAttempt.query.filter_by(booking_id=booking_id, status='PAID').count() == 1


def test_pg_hold_expiration_races_with_payment_and_new_booking(pg_app):
    shop_id, c60_id, _, therapist_id = _seed_shop_with_one_therapist(pg_app)
    day_str = _future_date().isoformat()
    with pg_app.test_client() as client:
        created = client.post('/api/bookings', json={
            'phoneNumber': '0901111111',
            'shopId': shop_id,
            'bookingDate': day_str,
            'startTime': '15:00',
            'duration': 60,
            'numberOfPeople': 1,
            'courseId': c60_id,
            'therapistPreferenceType': 'specific',
            'therapistPreferenceValue': therapist_id,
        }).get_json()['data']
    booking_id = created['bookingId']
    token = created['paymentToken']

    # Expire the hold right at the boundary.
    with pg_app.app_context():
        hold = AppointmentHold.query.filter_by(booking_id=booking_id).one()
        hold.expires_at = utc_now() - timedelta(milliseconds=50)
        db.session.commit()

    barrier = Barrier(2)

    def try_late_pay():
        with pg_app.test_client() as client:
            barrier.wait(timeout=10)
            return client.post(
                f'/api/bookings/{booking_id}/payment/simulate',
                json={'outcome': 'success'},
                headers={'X-Payment-Token': token},
            ).status_code

    def try_new_booking():
        with pg_app.test_client() as client:
            barrier.wait(timeout=10)
            return client.post('/api/bookings', json={
                'phoneNumber': '0902222222',
                'shopId': shop_id,
                'bookingDate': day_str,
                'startTime': '15:00',
                'duration': 60,
                'numberOfPeople': 1,
                'courseId': c60_id,
                'therapistPreferenceType': 'specific',
                'therapistPreferenceValue': therapist_id,
            }).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_pay = pool.submit(try_late_pay)
        f_book = pool.submit(try_new_booking)
        pay_status = f_pay.result()
        book_status = f_book.result()

    assert pay_status == 422
    assert book_status == 201
    with pg_app.app_context():
        assert db.session.get(Booking, booking_id).status == 'EXPIRED'
        assert AppointmentHold.query.filter_by(status='ACTIVE').count() == 1
        assert AppointmentHold.query.filter_by(status='EXPIRED').count() == 1
