from datetime import datetime, timedelta

from app.extensions import db
from app.models import Booking, Customer, LoyaltyEntry, Payment
from app.services import booking_access, loyalty_service
from app.utils.booking_clock import booking_now
from tests.conftest import admin_headers, customer_headers
from tests.test_booking_access import FakeRedis


def _grant_spend(phone, spend):
    customer = Customer.query.filter_by(phone_number=phone).first()
    if customer is None:
        customer = Customer(phone_number=phone, member_rank='Bronze')
        db.session.add(customer)
        db.session.flush()
    db.session.add(LoyaltyEntry(
        customer_id=customer.id,
        kind='earn',
        reward_points=0,
        spend=spend,
        remaining=0,
        expires_at=datetime.utcnow() + timedelta(days=365),
        created_at=datetime.utcnow(),
        note='Test spend',
    ))
    db.session.commit()
    return customer


def test_booking_create_and_quote_require_phone_verification(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    payload = {
        'phoneNumber': '0901112233',
        'shopId': sample_shop.id,
        'bookingDate': (booking_now().date() + timedelta(days=3)).isoformat(),
        'startTime': '10:00',
        'duration': course.duration,
        'numberOfPeople': 1,
        'courseId': course.id,
    }
    assert client.post('/api/bookings/quote', json=payload).status_code == 401
    assert client.post('/api/bookings', json=payload).status_code == 401

    # Verified for a different phone -> 403 Forbidden
    wrong_phone_headers = customer_headers('0909998877')
    assert client.post('/api/bookings/quote', json=payload, headers=wrong_phone_headers).status_code == 403
    assert client.post('/api/bookings', json=payload, headers=wrong_phone_headers).status_code == 403


def test_otp_flow_allows_quote_and_booking_and_rejects_invalid_or_rate_limited(
    client, monkeypatch, sample_shop, sample_courses, sample_therapists
):
    redis = FakeRedis()
    sent = []
    monkeypatch.setattr(booking_access, '_redis', lambda: redis)
    monkeypatch.setattr(booking_access, '_deliver_code', lambda phone, code: sent.append((phone, code)) or 'fake')

    phone = '0902223344'
    assert client.post('/api/booking-access/challenges', json={'phoneNumber': phone}).status_code == 200
    otp = sent[0][1]

    # Wrong OTP rejected
    bad_code = '999999' if otp != '999999' else '999998'
    assert client.post('/api/booking-access/verifications', json={'phoneNumber': phone, 'code': bad_code}).status_code == 401

    # Valid OTP issues token
    verify_resp = client.post('/api/booking-access/verifications', json={'phoneNumber': phone, 'code': otp})
    assert verify_resp.status_code == 200
    token = verify_resp.get_json()['data']['accessToken']
    headers = {'Authorization': f'Bearer {token}'}

    course = sample_courses[0]
    payload = {
        'phoneNumber': phone,
        'shopId': sample_shop.id,
        'bookingDate': (booking_now().date() + timedelta(days=3)).isoformat(),
        'startTime': '10:00',
        'duration': course.duration,
        'numberOfPeople': 1,
        'courseId': course.id,
        'paymentMethod': 'PAY_AT_COUNTER',
    }
    quote_resp = client.post('/api/bookings/quote', json=payload, headers=headers)
    assert quote_resp.status_code == 200
    assert quote_resp.get_json()['data']['loyaltyRank'] == 'Bronze'

    create_resp = client.post('/api/bookings', json=payload, headers=headers)
    assert create_resp.status_code == 201

    # Same verified session can quote again without re-entering OTP
    payload2 = {**payload, 'startTime': '12:00'}
    assert client.post('/api/bookings/quote', json=payload2, headers=headers).status_code == 200


def test_loyalty_rank_thresholds_and_discounts(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    course.price = 500_000
    course.set_durations([{'duration': 60, 'price': 500_000}])
    db.session.commit()

    cases = [
        ('0903000001', 0, 'Bronze', 0, 0, 500_000),
        ('0903000002', 9_999_999, 'Bronze', 0, 0, 500_000),
        ('0903000003', 10_000_000, 'Silver', 5, 25_000, 475_000),
        ('0903000004', 30_000_000, 'Gold', 10, 50_000, 450_000),
        ('0903000005', 60_000_000, 'Platinum', 15, 75_000, 425_000),
    ]
    for idx, (phone, spend, expected_rank, expected_pct, expected_disc, expected_final) in enumerate(cases):
        if spend > 0:
            _grant_spend(phone, spend)
        payload = {
            'phoneNumber': phone,
            'shopId': sample_shop.id,
            'bookingDate': (booking_now().date() + timedelta(days=4 + idx)).isoformat(),
            'startTime': '10:00',
            'duration': 60,
            'numberOfPeople': 1,
            'services': [{'personIndex': 1, 'courseId': course.id}],
            'selectedCourses': [{'courseId': course.id, 'duration': 60, 'price': 500_000}],
            'paymentMethod': 'QR',
        }
        headers = customer_headers(phone)
        q = client.post('/api/bookings/quote', json=payload, headers=headers).get_json()['data']
        assert q['originalAmount'] == 500_000
        assert q['loyaltyRank'] == expected_rank
        assert q['discountPercent'] == expected_pct
        assert q['discountAmount'] == expected_disc
        assert q['finalAmount'] == expected_final

        created = client.post('/api/bookings', json=payload, headers=headers)
        assert created.status_code == 201, created.get_json()
        data = created.get_json()['data']
        assert data['originalAmount'] == 500_000
        assert data['loyaltyRank'] == expected_rank
        assert data['discountPercent'] == expected_pct
        assert data['discountAmount'] == expected_disc
        assert data['finalAmount'] == expected_final
        assert data['totalAmount'] == expected_final
        assert data['payment']['amount'] == expected_final


def test_discount_manipulation_rejected_and_no_double_discount(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    course.price = 500_000
    course.set_durations([{'duration': 60, 'price': 500_000}])
    db.session.commit()

    phone = '0904445566'
    _grant_spend(phone, 30_000_000)  # Gold: 10%

    tampered_payload = {
        'phoneNumber': phone,
        'shopId': sample_shop.id,
        'bookingDate': (booking_now().date() + timedelta(days=5)).isoformat(),
        'startTime': '11:00',
        'duration': 60,
        'numberOfPeople': 1,
        'services': [{'personIndex': 1, 'courseId': course.id}],
        'selectedCourses': [{'courseId': course.id, 'duration': 60, 'price': 500_000}],
        'paymentMethod': 'PAY_AT_COUNTER',
        'loyaltyRank': 'Platinum',
        'discountPercent': 90,
        'discountAmount': 450_000,
        'finalAmount': 50_000,
        'totalAmount': 50_000,
    }
    headers = customer_headers(phone)
    created = client.post('/api/bookings', json=tampered_payload, headers=headers)
    assert created.status_code == 201
    data = created.get_json()['data']
    assert data['loyaltyRank'] == 'Gold'
    assert data['discountPercent'] == 10
    assert data['discountAmount'] == 50_000
    assert data['finalAmount'] == 450_000
    assert data['totalAmount'] == 450_000

    booking_id = data['bookingId']
    # PaymentService.quote and bill must NOT apply the 10% discount a second time
    pay_quote = client.get(f'/api/bookings/{booking_id}/payment-quote', headers=headers).get_json()['data']
    assert pay_quote['subtotal'] == 500_000
    assert pay_quote['tierDiscount'] == 50_000
    assert pay_quote['amount'] == 450_000

    assert client.post(f'/api/admin/bookings/{booking_id}/collect-cash', headers=admin_headers()).status_code == 201
    # Check amount directly on payment
    p = Payment.query.filter_by(booking_id=booking_id, status='paid').one()
    assert p.amount == 450_000


def test_rank_upgrade_after_completed_booking_applies_to_next_booking(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    course.price = 10_000_000
    course.set_durations([{'duration': 60, 'price': 10_000_000}])
    db.session.commit()

    phone = '0905556677'
    headers = customer_headers(phone)
    first_payload = {
        'phoneNumber': phone,
        'shopId': sample_shop.id,
        'bookingDate': (booking_now().date() + timedelta(days=3)).isoformat(),
        'startTime': '10:00',
        'duration': 60,
        'numberOfPeople': 1,
        'services': [{'personIndex': 1, 'courseId': course.id}],
        'selectedCourses': [{'courseId': course.id, 'duration': 60, 'price': 10_000_000}],
        'paymentMethod': 'PAY_AT_COUNTER',
    }
    first = client.post('/api/bookings', json=first_payload, headers=headers)
    assert first.status_code == 201
    b1_id = first.get_json()['data']['bookingId']
    assert first.get_json()['data']['loyaltyRank'] == 'Bronze'
    assert first.get_json()['data']['finalAmount'] == 10_000_000

    # Pay and complete first booking -> earns 10M spend -> upgrades to Silver (5%)
    assert client.post(f'/api/admin/bookings/{b1_id}/collect-cash', headers=admin_headers()).status_code == 201
    assert client.patch(f'/api/admin/bookings/{b1_id}/checkin', headers=admin_headers()).status_code == 200
    assert client.patch(f'/api/admin/bookings/{b1_id}/checkout', headers=admin_headers()).status_code == 200

    customer = Customer.query.filter_by(phone_number=phone).one()
    assert customer.member_rank == 'Silver'
    assert LoyaltyEntry.query.filter_by(customer_id=customer.id, kind='earn').count() == 1

    # Second booking automatically gets Silver 5% discount
    second_payload = {**first_payload, 'bookingDate': (booking_now().date() + timedelta(days=4)).isoformat()}
    second = client.post('/api/bookings', json=second_payload, headers=headers)
    assert second.status_code == 201
    sdata = second.get_json()['data']
    assert sdata['loyaltyRank'] == 'Silver'
    assert sdata['discountPercent'] == 5
    assert sdata['discountAmount'] == 500_000
    assert sdata['finalAmount'] == 9_500_000
