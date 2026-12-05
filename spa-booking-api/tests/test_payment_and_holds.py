from tests.conftest import admin_headers, customer_headers
"""Tests for atomic appointment holds, simulated QR payment, and attendance/analytics."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
import json
from threading import Barrier
from uuid import uuid4

from flask_jwt_extended import create_access_token
import pytest

from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.models import AppointmentHold, Booking, Course, PaymentAttempt, Shop, Therapist, TherapistShift
from app.models.appointment_hold import utc_now
from app.services.hold_service import HoldService


def _day(offset=7):
    return (datetime.utcnow().date() + timedelta(days=offset)).isoformat()


def _create(client, shop, course, *, start='10:00', phone='0901234567', guests=1, addons=None, extra=None):
    selected = [{'courseId': course.id, 'duration': course.duration, 'price': course.price}]
    addon_rows = []
    total_duration = course.duration
    for addon in addons or []:
        selected.append({'courseId': addon.id, 'duration': addon.duration, 'price': addon.price})
        total_duration += addon.duration
        for idx in range(1, guests + 1):
            addon_rows.append({'personIndex': idx, 'courseId': addon.id})

    body = {
        'phoneNumber': phone,
        'shopId': shop.id,
        'bookingDate': _day(),
        'startTime': start,
        'duration': total_duration,
        'numberOfPeople': guests,
        'services': [{'personIndex': idx, 'courseId': course.id} for idx in range(1, guests + 1)],
        'addOns': addon_rows,
        'selectedCourses': selected,
        **(extra or {}),
    }
    resp = client.post('/api/bookings', json=body, headers=admin_headers())
    return resp


def test_booking_creates_active_hold_and_pending_payment_before_qr(
        client, sample_shop, sample_courses, sample_therapists):
    main = sample_courses[0]
    addon = Course(shop_id=sample_shop.id, name='Herbal Foot Soak', duration=15, price=1500, course_type='addon')
    db.session.add(addon)
    db.session.flush()
    for t in sample_therapists:
        t.qualified_courses.append(addon)
    db.session.commit()

    resp = _create(client, sample_shop, main, guests=2, addons=[addon])
    assert resp.status_code == 201, resp.get_json()
    data = resp.get_json()['data']
    assert data['status'] == 'PENDING_PAYMENT'
    assert data['totalAmount'] == (6000 + 1500) * 2
    assert data['hold']['status'] == 'ACTIVE'
    assert data['payment']['status'] == 'PENDING'
    assert data['payment']['attemptNumber'] == 1
    assert data['payment']['disclaimer'] == 'SIMULATED PAYMENT - NOT A REAL TRANSACTION'
    qr = json.loads(data['payment']['qrPayload'])
    assert qr['bookingCode'] == data['bookingCode']
    assert qr['transactionRef'] == data['payment']['transactionRef']
    assert qr['amount'] == 15000

    # Slot capacity (3 therapists) must already reflect 2 therapists held.
    slots = client.get(
        f'/api/shops/{sample_shop.id}/available-slots',
        query_string={'date': _day(), 'duration': 75, 'numberOfPeople': 2},
    ).get_json()['data']
    assert all(slot['startTime'] != '10:00' for slot in slots)


def test_hold_rejects_overlapping_intervals_and_releases_on_cancel(
        client, sample_shop, sample_courses, sample_therapists):
    main = sample_courses[0]
    first = _create(
        client, sample_shop, main, start='10:00', phone='0901111111',
        extra={'therapistPreferenceType': 'specific', 'therapistPreferenceValue': sample_therapists[0].id},
    )
    assert first.status_code == 201
    first_data = first.get_json()['data']

    # Overlapping 10:30-11:30 for the same therapist must be rejected.
    overlap = _create(
        client, sample_shop, main, start='10:30', phone='0902222222',
        extra={'therapistPreferenceType': 'specific', 'therapistPreferenceValue': sample_therapists[0].id},
    )
    assert overlap.status_code == 422
    assert overlap.get_json()['error']['code'] == 'SLOT_UNAVAILABLE'

    # Cancel before payment releases the hold and expires the pending payment.
    customer_token = create_access_token(identity={'role': 'customer', 'type': 'customer_access', 'phone': '0901111111'})
    cancelled = client.patch(
        f"/api/bookings/{first_data['bookingId']}/cancel",
        headers={'Authorization': f'Bearer {customer_token}'},
    )
    assert cancelled.status_code == 200
    assert cancelled.get_json()['data']['status'] == 'CANCELLED'
    hold = AppointmentHold.query.filter_by(booking_id=first_data['bookingId']).one()
    payment = PaymentAttempt.query.filter_by(booking_id=first_data['bookingId']).one()
    assert hold.status == 'RELEASED'
    assert payment.status == 'EXPIRED'

    # Now the overlapping slot is available again.
    retry = _create(
        client, sample_shop, main, start='10:30', phone='0902222222',
        extra={'therapistPreferenceType': 'specific', 'therapistPreferenceValue': sample_therapists[0].id},
    )
    assert retry.status_code == 201


def test_payment_success_failure_retry_and_idempotency(
        client, sample_shop, sample_courses, sample_therapists):
    resp = _create(client, sample_shop, sample_courses[0])
    data = resp.get_json()['data']
    booking_id = data['bookingId']
    headers = {'X-Payment-Token': data['paymentToken']}

    # Unauthorized payment attempt is rejected.
    assert client.get(f'/api/bookings/{booking_id}/payment').status_code == 401
    assert client.post(f'/api/bookings/{booking_id}/payment/simulate', json={'outcome': 'success'}).status_code == 401
    wrong_token = create_access_token(identity={'role': 'customer', 'type': 'customer_access', 'phone': '0909999999'})
    assert client.post(
        f'/api/bookings/{booking_id}/payment/simulate',
        json={'outcome': 'success'},
        headers={'Authorization': f'Bearer {wrong_token}'},
    ).status_code == 403

    # Invalid amount is rejected.
    bad_amount = client.post(
        f'/api/bookings/{booking_id}/payment/simulate',
        json={'outcome': 'success', 'amount': 1},
        headers=headers,
    )
    assert bad_amount.status_code == 400

    # Simulated failure keeps booking PENDING_PAYMENT and hold ACTIVE.
    failed = client.post(
        f'/api/bookings/{booking_id}/payment/simulate',
        json={'outcome': 'failure', 'failureReason': 'Insufficient balance'},
        headers=headers,
    )
    assert failed.status_code == 200
    failed_data = failed.get_json()['data']
    assert failed_data['booking']['status'] == 'PENDING_PAYMENT'
    assert failed_data['hold']['status'] == 'ACTIVE'
    assert failed_data['payment']['status'] == 'FAILED'

    # Retry creates attempt #2 while hold is still active.
    retried = client.post(f'/api/bookings/{booking_id}/payment/attempts', headers=headers)
    assert retried.status_code == 200
    attempt2 = retried.get_json()['data']['payment']
    assert attempt2['attemptNumber'] == 2
    assert attempt2['status'] == 'PENDING'

    # Idempotent payment success confirms booking and converts hold.
    idem_key = str(uuid4())
    paid = client.post(
        f'/api/bookings/{booking_id}/payment/simulate',
        json={
            'outcome': 'success',
            'amount': 6000,
            'transactionRef': attempt2['transactionRef'],
            'idempotencyKey': idem_key,
        },
        headers=headers,
    )
    assert paid.status_code == 200
    paid_data = paid.get_json()['data']
    assert paid_data['booking']['status'] == 'CONFIRMED'
    assert paid_data['hold']['status'] == 'CONVERTED'
    assert paid_data['payment']['status'] == 'PAID'
    assert len(paid_data['paymentHistory']) == 2

    # Repeating the same request is idempotent and does not duplicate PAID rows.
    replay = client.post(
        f'/api/bookings/{booking_id}/payment/simulate',
        json={
            'outcome': 'success',
            'amount': 6000,
            'transactionRef': attempt2['transactionRef'],
            'idempotencyKey': idem_key,
        },
        headers=headers,
    )
    assert replay.status_code == 200
    assert replay.get_json()['data']['idempotentReplay'] is True
    assert PaymentAttempt.query.filter_by(booking_id=booking_id, status='PAID').count() == 1


def test_expired_hold_releases_capacity_and_blocks_late_payment(
        client, sample_shop, sample_courses, sample_therapists):
    resp = _create(
        client, sample_shop, sample_courses[0],
        extra={'therapistPreferenceType': 'specific', 'therapistPreferenceValue': sample_therapists[0].id},
    )
    data = resp.get_json()['data']
    booking_id = data['bookingId']
    headers = {'X-Payment-Token': data['paymentToken']}

    # Force hold expiration in the past.
    hold = AppointmentHold.query.filter_by(booking_id=booking_id).one()
    hold.expires_at = utc_now() - timedelta(seconds=5)
    db.session.commit()

    # Availability immediately treats the expired hold as free.
    slots = client.get(
        f'/api/shops/{sample_shop.id}/available-slots',
        query_string={'date': _day(), 'duration': 60, 'numberOfPeople': 1, 'show_therapists': 'true'},
    ).get_json()['data']
    ten_am = next(s for s in slots if s['startTime'] == '10:00')
    assert sample_therapists[0].id in ten_am['availableTherapistIds']

    # Late payment attempt is rejected with HOLD_EXPIRED and transitions booking/payment/hold to EXPIRED.
    late = client.post(
        f'/api/bookings/{booking_id}/payment/simulate',
        json={'outcome': 'success'},
        headers=headers,
    )
    assert late.status_code == 422
    assert late.get_json()['error']['code'] == 'HOLD_EXPIRED'
    assert db.session.get(Booking, booking_id).status == 'EXPIRED'
    assert db.session.get(AppointmentHold, hold.id).status == 'EXPIRED'
    assert PaymentAttempt.query.filter_by(booking_id=booking_id).one().status == 'EXPIRED'

    # A new customer can immediately book the released slot.
    new_booking = _create(
        client, sample_shop, sample_courses[0], phone='0903333333',
        extra={'therapistPreferenceType': 'specific', 'therapistPreferenceValue': sample_therapists[0].id},
    )
    assert new_booking.status_code == 201


def test_attendance_noshow_and_simulated_payment_analytics(
        client, sample_shop, sample_courses, sample_therapists):
    admin = {'Authorization': f"Bearer {create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 1})}"}

    # Booking 1: paid and completed.
    b1 = _create(client, sample_shop, sample_courses[0], start='10:00', phone='0901111111').get_json()['data']
    client.post(f"/api/bookings/{b1['bookingId']}/payment/simulate", json={'outcome': 'success'}, headers={'X-Payment-Token': b1['paymentToken']})
    assert client.patch(f"/api/admin/bookings/{b1['bookingId']}/checkin", headers=admin).status_code == 200
    assert client.patch(f"/api/admin/bookings/{b1['bookingId']}/start-service", headers=admin).get_json()['data']['status'] == 'IN_SERVICE'
    assert client.patch(f"/api/admin/bookings/{b1['bookingId']}/checkout", headers=admin).get_json()['data']['status'] == 'COMPLETED'

    # Booking 2: paid and marked NO_SHOW; payment stays PAID.
    b2 = _create(client, sample_shop, sample_courses[0], start='12:00', phone='0902222222').get_json()['data']
    client.post(f"/api/bookings/{b2['bookingId']}/payment/simulate", json={'outcome': 'success'}, headers={'X-Payment-Token': b2['paymentToken']})
    ns = client.patch(f"/api/admin/bookings/{b2['bookingId']}/no-show", headers=admin)
    assert ns.status_code == 200
    assert ns.get_json()['data']['status'] == 'NO_SHOW'
    assert PaymentAttempt.query.filter_by(booking_id=b2['bookingId']).one().status == 'PAID'

    # Booking 3: failed then expired.
    b3 = _create(client, sample_shop, sample_courses[0], start='14:00', phone='0903333333').get_json()['data']
    client.post(f"/api/bookings/{b3['bookingId']}/payment/simulate", json={'outcome': 'failure'}, headers={'X-Payment-Token': b3['paymentToken']})
    client.post(f"/api/bookings/{b3['bookingId']}/payment/attempts", headers={'X-Payment-Token': b3['paymentToken']})
    hold3 = AppointmentHold.query.filter_by(booking_id=b3['bookingId']).one()
    hold3.expires_at = utc_now() - timedelta(seconds=1)
    db.session.commit()
    HoldService.cleanup_expired_holds()

    analytics = client.get('/api/admin/payments/analytics', headers=admin)
    assert analytics.status_code == 200
    summary = analytics.get_json()['data']
    assert summary['simulated'] is True
    assert summary['successfulSimulatedPayments'] == 2
    assert summary['failedPaymentAttempts'] == 1
    assert summary['expiredPaymentAttempts'] == 1
    assert summary['completedServiceRevenue'] == 6000
    assert summary['paidNoShowCount'] == 1
    assert summary['paidNoShowAmount'] == 6000


def test_qr_payment_syncs_bill_and_booking_details_and_rejects_cash_collection(
        client, sample_shop, sample_courses, sample_therapists):
    resp = _create(client, sample_shop, sample_courses[0], phone='0901234567', extra={'paymentMethod': 'QR'})
    assert resp.status_code == 201
    created = resp.get_json()['data']
    booking_id = created['bookingId']
    assert created['status'] == 'PENDING_PAYMENT'
    assert created['paymentMethod'] == 'QR'

    paid = client.post(
        f'/api/bookings/{booking_id}/payment/simulate',
        json={'outcome': 'success'},
        headers={'X-Payment-Token': created['paymentToken']},
    )
    assert paid.status_code == 200
    assert paid.get_json()['data']['booking']['status'] == 'CONFIRMED'
    assert paid.get_json()['data']['payment']['status'] == 'PAID'

    customer_token = create_access_token(identity={'role': 'customer', 'type': 'customer_access', 'phone': '0901234567'})
    customer_headers = {'Authorization': f'Bearer {customer_token}'}

    bill = client.get(f'/api/bookings/{booking_id}/bill', headers=customer_headers).get_json()['data']
    assert bill['status'] == 'paid'
    assert bill['provisional'] is False
    assert bill['paymentMethod'] == 'QR'

    detail = client.get(f'/api/bookings/{booking_id}', headers=customer_headers).get_json()['data']
    assert detail['status'] == 'CONFIRMED'
    assert detail['paymentStatus'] == 'paid'
    assert detail['paymentMethod'] == 'QR'

    admin = {'Authorization': f"Bearer {create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 7, 'username': 'cashier'})}"}
    cash_attempt = client.post(f'/api/admin/bookings/{booking_id}/collect-cash', json={}, headers=admin)
    assert cash_attempt.status_code == 409
    assert cash_attempt.get_json()['error']['code'] == 'ALREADY_PAID'


def test_pay_at_counter_booking_and_admin_cash_collection(
        client, sample_shop, sample_courses, sample_therapists):
    resp = _create(
        client, sample_shop, sample_courses[0],
        phone='0905556666',
        extra={'paymentMethod': 'PAY_AT_COUNTER', 'customerName': 'Nguyen Van A'},
    )
    assert resp.status_code == 201, resp.get_json()
    created = resp.get_json()['data']
    booking_id = created['bookingId']
    assert created['status'] == 'CONFIRMED'
    assert created['paymentMethod'] == 'PAY_AT_COUNTER'
    assert created['paymentStatus'] == 'unpaid'
    assert created['hold'] is None
    assert created['payment'] is None

    customer_token = create_access_token(identity={'role': 'customer', 'type': 'customer_access', 'phone': '0905556666'})
    customer_headers = {'Authorization': f'Bearer {customer_token}'}
    bill_before = client.get(f'/api/bookings/{booking_id}/bill', headers=customer_headers).get_json()['data']
    assert bill_before['status'] == 'unpaid'
    assert bill_before['paymentMethod'] == 'PAY_AT_COUNTER'
    assert bill_before['booking']['customerName'] == 'Nguyen Van A'

    admin = {'Authorization': f"Bearer {create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 99, 'username': 'reception'})}"}
    idem = str(uuid4())
    collected = client.post(
        f'/api/admin/bookings/{booking_id}/collect-cash',
        json={'idempotencyKey': idem},
        headers=admin,
    )
    assert collected.status_code == 201, collected.get_json()
    bill_after = collected.get_json()['data']
    assert bill_after['status'] == 'paid'
    assert bill_after['paymentMethod'] == 'PAY_AT_COUNTER'
    assert bill_after['booking']['status'] == 'CONFIRMED'
    assert bill_after['paidAt'] is not None
    assert '99' in bill_after['payment']['confirmedBy']

    # Repeating with same idempotencyKey is idempotent; without key returns 409 ALREADY_PAID.
    replay = client.post(
        f'/api/admin/bookings/{booking_id}/collect-cash',
        json={'idempotencyKey': idem},
        headers=admin,
    )
    assert replay.status_code == 201
    dup = client.post(f'/api/admin/bookings/{booking_id}/collect-cash', json={}, headers=admin)
    assert dup.status_code == 409
    assert dup.get_json()['error']['code'] == 'ALREADY_PAID'


def test_bank_transfer_rejected_at_booking_create(client, sample_shop, sample_courses, sample_therapists):
    resp = _create(client, sample_shop, sample_courses[0], extra={'paymentMethod': 'bank_transfer'})
    assert resp.status_code == 400


def test_kanban_lifecycle_and_loyalty_for_cash_and_qr(
        client, sample_shop, sample_courses, sample_therapists):
    from app.models import Customer, LoyaltyEntry, Payment
    from app.services import loyalty_service

    course = sample_courses[0]
    course.price = 500_000
    course.set_durations([{'duration': 60, 'price': 500_000}])
    db.session.commit()

    admin = {'Authorization': f"Bearer {create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 10, 'username': 'reception'})}"}

    # 1. PAY_AT_COUNTER: Reserved -> Check-in -> Complete service -> Unpaid -> Collect cash -> Loyalty awarded once.
    r1 = _create(client, sample_shop, course, start='10:00', phone='0907778888', extra={'paymentMethod': 'PAY_AT_COUNTER', 'customerName': 'Tran Thi B'})
    assert r1.status_code == 201
    b1_id = r1.get_json()['data']['bookingId']

    assert client.patch(f'/api/admin/bookings/{b1_id}/checkin', headers=admin).status_code == 200
    assert client.patch(f'/api/admin/bookings/{b1_id}/checkout', headers=admin).status_code == 200

    cust1 = Customer.query.filter_by(phone_number='0907778888').one()
    assert loyalty_service.point_balance(cust1.id) == 0  # unpaid completed booking must NOT earn points yet

    board = client.get('/api/admin/bookings', headers=admin).get_json()['data']
    row1 = next(b for b in board if b['bookingId'] == b1_id)
    assert row1['status'] == 'COMPLETED'
    assert row1['paymentStatus'] == 'unpaid'
    assert row1['paymentMethod'] == 'PAY_AT_COUNTER'
    assert row1['shopName'] == sample_shop.name
    assert row1['services'][0]['courseName'] == course.name
    assert row1['amountDue'] == 500_000

    idem = str(uuid4())
    paid1 = client.post(f'/api/admin/bookings/{b1_id}/collect-cash', json={'idempotencyKey': idem}, headers=admin)
    assert paid1.status_code == 201
    assert loyalty_service.point_balance(cust1.id) == 50
    assert LoyaltyEntry.query.filter_by(customer_id=cust1.id, kind='earn').count() == 1
    assert Payment.query.filter_by(booking_id=b1_id, status='paid').count() == 1

    # Repeated request (same key or no key) does not duplicate payment or points.
    assert client.post(f'/api/admin/bookings/{b1_id}/collect-cash', json={'idempotencyKey': idem}, headers=admin).status_code == 201
    assert client.post(f'/api/admin/bookings/{b1_id}/collect-cash', json={}, headers=admin).status_code == 409
    assert LoyaltyEntry.query.filter_by(customer_id=cust1.id, kind='earn').count() == 1
    assert Payment.query.filter_by(booking_id=b1_id, status='paid').count() == 1

    # 2. QR payment before service completion -> Loyalty awarded ONLY after service completion.
    r2 = _create(client, sample_shop, course, start='12:00', phone='0908889999', extra={'paymentMethod': 'QR'})
    assert r2.status_code == 201
    b2 = r2.get_json()['data']
    assert client.post(
        f"/api/bookings/{b2['bookingId']}/payment/simulate",
        json={'outcome': 'success'},
        headers={'X-Payment-Token': b2['paymentToken']},
    ).status_code == 200
    cust2 = Customer.query.filter_by(phone_number='0908889999').one()
    assert loyalty_service.point_balance(cust2.id) == 0

    assert client.patch(f"/api/admin/bookings/{b2['bookingId']}/checkin", headers=admin).status_code == 200
    assert client.patch(f"/api/admin/bookings/{b2['bookingId']}/checkout", headers=admin).status_code == 200
    assert loyalty_service.point_balance(cust2.id) == 50
    assert LoyaltyEntry.query.filter_by(customer_id=cust2.id, kind='earn').count() == 1
