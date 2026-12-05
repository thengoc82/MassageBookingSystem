from tests.conftest import customer_headers
from datetime import timedelta

import pytest
from flask_jwt_extended import create_access_token

from app.extensions import db
from app.models import Booking, Course, LoyaltyEntry, MembershipPackage
from app.services import package_service
from app.utils.booking_clock import booking_now

PHONE = '0987654321'


def _admin():
    token = create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 1, 'username': 'cashier'})
    return {'Authorization': f'Bearer {token}'}


def _customer(phone=PHONE):
    token = create_access_token(identity={'role': 'customer', 'type': 'customer_access', 'phone': phone})
    return {'Authorization': f'Bearer {token}'}


def _day(offset):
    return (booking_now().date() + timedelta(days=offset)).isoformat()


@pytest.fixture
def course(sample_shop, sample_therapists):
    course = Course(shop_id=sample_shop.id, name='Full body', duration=60, price=500_000, course_type='main')
    db.session.add(course)
    db.session.flush()
    for therapist in sample_therapists:
        therapist.qualified_courses = list(therapist.qualified_courses) + [course]
    db.session.commit()
    return course


def _buy(client, shop, course, days=30, headers=None, phone=PHONE, **extra):
    body = {'phoneNumber': phone, 'shopId': shop.id, 'courseId': course.id, 'planDays': days,
            'slotTime': '10:00', 'startDate': _day(1), 'method': 'cash', **extra}
    return client.post('/api/packages', json=body, headers=headers or _customer(phone))


def _active(client, shop, course, days=30, **extra):
    package_id = _buy(client, shop, course, days, **extra).get_json()['data']['packageId']
    response = client.patch(f'/api/admin/packages/{package_id}/confirm', headers=_admin())
    assert response.status_code == 200, response.get_json()
    return package_id


def test_plans_follow_the_agreed_prices(client):
    plans = {p['days']: p for p in client.get('/api/packages/plans').get_json()['data']}
    assert plans[30]['price'] == 7_200_000 and plans[30]['bonusTickets'] == 1
    assert plans[90]['price'] == 20_250_000 and plans[90]['discountPercent'] == 25
    assert plans[180]['price'] == 37_800_000 and plans[180]['bonusTickets'] == 15
    assert plans[365]['price'] == 71_175_000 and plans[365]['bonusTickets'] == 40


def test_admin_plan_edits_and_deactivation_preserve_existing_purchase(client, sample_shop, course):
    plan = next(p for p in client.get('/api/packages/plans').get_json()['data'] if p['days'] == 30)
    bought = _buy(client, sample_shop, course)
    assert bought.status_code == 201, bought.get_json()
    purchase_id = bought.get_json()['data']['packageId']
    assert client.patch(f"/api/admin/package-plans/{plan['planId']}", json={'price': 8_000_000}).status_code == 401
    edited = client.patch(f"/api/admin/package-plans/{plan['planId']}", headers=_admin(),
                          json={'name': 'Daily care', 'price': 8_000_000, 'bonusTickets': 2})
    assert edited.status_code == 200, edited.get_json()
    public = client.get('/api/packages/plans').get_json()['data']
    assert next(p for p in public if p['days'] == 30)['price'] == 8_000_000
    assert _buy(client, sample_shop, course, phone='0900000001').get_json()['data']['price'] == 8_000_000
    detail = client.get(f'/api/admin/packages/{purchase_id}', headers=_admin()).get_json()['data']
    assert detail['price'] == 7_200_000 and detail['bonusTicketsTotal'] == 1
    purchases = client.get(f"/api/admin/package-plans/{plan['planId']}/purchases", headers=_admin()).get_json()['data']
    assert any(p['packageId'] == purchase_id for p in purchases)
    changed_term = client.patch(f"/api/admin/package-plans/{plan['planId']}", headers=_admin(), json={'days': 31})
    assert changed_term.status_code == 200, changed_term.get_json()
    purchases = client.get(f"/api/admin/package-plans/{plan['planId']}/purchases", headers=_admin()).get_json()['data']
    assert any(p['packageId'] == purchase_id and p['planDays'] == 30 for p in purchases)
    disabled = client.patch(f"/api/admin/package-plans/{plan['planId']}", headers=_admin(), json={'isActive': False})
    assert disabled.status_code == 200
    assert all(p['days'] != 31 for p in client.get('/api/packages/plans').get_json()['data'])
    assert _buy(client, sample_shop, course, phone='0900000002').status_code == 400
    assert client.get(f'/api/admin/packages/{purchase_id}', headers=_admin()).get_json()['data']['price'] == 7_200_000


def test_admin_creates_plan_and_changes_pending_schedule(client, sample_shop, course):
    created = client.post('/api/admin/package-plans', headers=_admin(), json={
        'name': 'Trial', 'description': 'One week', 'days': 7, 'baseDayPrice': 300000,
        'discountPercent': 10, 'price': 1_890_000, 'bonusTickets': 0, 'isActive': True})
    assert created.status_code == 201, created.get_json()
    assert any(p['days'] == 7 for p in client.get('/api/packages/plans').get_json()['data'])
    bought = _buy(client, sample_shop, course, days=7)
    assert bought.status_code == 201, bought.get_json()
    package_id = bought.get_json()['data']['packageId']
    moved = client.patch(f'/api/admin/packages/{package_id}', headers=_admin(),
                         json={'slotTime': '11:00', 'startDate': _day(3)})
    assert moved.status_code == 200, moved.get_json()
    assert moved.get_json()['data']['slotTime'] == '11:00'


def test_buying_creates_a_pending_package_without_bookings(client, sample_shop, course, sample_therapists):
    response = _buy(client, sample_shop, course)
    assert response.status_code == 201, response.get_json()
    data = response.get_json()['data']
    assert data['status'] == 'pending' and data['price'] == 7_200_000
    assert data['code'].startswith('PK') and data['bonusTicketsLeft'] == 1
    assert Booking.query.count() == 0


def test_customer_can_only_buy_for_their_own_phone(client, sample_shop, course):
    assert _buy(client, sample_shop, course, headers=_customer('0900000000')).status_code == 403
    assert client.post('/api/packages', json={}).status_code == 401


def test_course_needs_a_60_minute_option(client, sample_shop, sample_therapists):
    short = Course(shop_id=sample_shop.id, name='Quick', duration=30, price=300_000, course_type='main')
    db.session.add(short)
    db.session.commit()
    assert _buy(client, sample_shop, short).status_code == 400


def test_confirming_books_the_next_two_weeks_for_free(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    bookings = Booking.query.filter_by(package_id=package_id).all()
    assert len(bookings) == 14
    assert all(b.package_kind == 'daily' and b.total_amount == 0 and b.start_time.strftime('%H:%M') == '10:00'
               for b in bookings)
    bill = client.get(f'/api/bookings/{bookings[0].id}/bill', headers=_customer()).get_json()['data']
    assert bill['status'] == 'package' and bill['amount'] == 0 and bill['provisional'] is False
    # Confirming twice does not double-book or double-award loyalty points.
    client.patch(f'/api/admin/packages/{package_id}/confirm', headers=_admin())
    assert Booking.query.filter_by(package_id=package_id).count() == 14
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1
    first = bookings[0]
    assert client.patch(f'/api/admin/bookings/{first.id}/checkin', headers=_admin()).status_code == 200
    assert client.patch(f'/api/admin/bookings/{first.id}/checkout', headers=_admin()).status_code == 200
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1


def test_only_admins_confirm_money(client, sample_shop, course, sample_therapists):
    package_id = _buy(client, sample_shop, course).get_json()['data']['packageId']
    assert client.patch(f'/api/admin/packages/{package_id}/confirm', headers=_customer()).status_code in (401, 403)
    assert db.session.get(MembershipPackage, package_id).status == 'pending'


def test_early_cancel_returns_the_day_to_the_end_of_the_term(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    before = db.session.get(MembershipPackage, package_id).end_date
    booking = Booking.query.filter_by(package_id=package_id).order_by(Booking.booking_date).all()[3]
    assert client.patch(f'/api/bookings/{booking.id}/cancel', headers=_customer()).status_code == 200
    package = db.session.get(MembershipPackage, package_id)
    assert package.end_date == before + timedelta(days=1)
    assert package_service.used_days(package) == 0  # nothing attended; the early cancel is not a used day
    dates = [b.booking_date for b in Booking.query.filter_by(package_id=package_id, status='Booked')]
    assert booking.booking_date not in dates


def test_late_cancel_uses_the_day(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    package = db.session.get(MembershipPackage, package_id)
    end_before = package.end_date
    first = Booking.query.filter_by(package_id=package_id).order_by(Booking.booking_date).first()
    soon = booking_now() + timedelta(minutes=30)
    first.booking_date, first.start_time = soon.date(), soon.time().replace(microsecond=0)
    first.end_time = (soon + timedelta(minutes=60)).time().replace(microsecond=0)
    db.session.commit()
    response = client.patch(f'/api/bookings/{first.id}/cancel', headers=_customer())
    assert response.status_code == 200
    assert db.session.get(Booking, first.id).late_cancel is True
    db.session.refresh(package)
    assert package.end_date == end_before  # the day is not given back
    assert package_service.used_days(package) == 1  # only the late-cancelled day is used


def test_cancelling_an_unused_paid_package_refunds_everything(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    response = client.post(f'/api/packages/{package_id}/cancel', headers=_customer())
    assert response.status_code == 200, response.get_json()
    data = response.get_json()['data']
    assert data['status'] == 'cancelled' and data['refundAmount'] == 7_200_000
    assert Booking.query.filter_by(package_id=package_id, status='Booked').count() == 0


def test_refund_subtracts_used_days_at_the_package_day_price(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    day_price = 7_200_000 // 30
    for booking in Booking.query.filter_by(package_id=package_id).order_by(Booking.booking_date).limit(3).all():
        booking.status = 'CheckedOut'
    db.session.commit()
    data = client.post(f'/api/packages/{package_id}/cancel', headers=_customer()).get_json()['data']
    assert data['refundAmount'] == 7_200_000 - 3 * day_price
    assert data['usedDays'] == 3


def test_cancelling_an_unpaid_package_refunds_nothing(client, sample_shop, course):
    package_id = _buy(client, sample_shop, course).get_json()['data']['packageId']
    data = client.post(f'/api/packages/{package_id}/cancel', headers=_customer()).get_json()['data']
    assert data['status'] == 'cancelled' and data['refundAmount'] is None


def test_hold_moves_the_term_and_releases_the_days(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    end_before = db.session.get(MembershipPackage, package_id).end_date
    response = client.post(f'/api/packages/{package_id}/hold', json={'fromDate': _day(3), 'days': 5}, headers=_customer())
    assert response.status_code == 200, response.get_json()
    data = response.get_json()['data']
    assert data['holdDaysUsed'] == 5 and data['holdDaysLeft'] == 55
    assert data['endDate'] == (end_before + timedelta(days=5)).isoformat()
    held = {_day(3 + i) for i in range(5)}
    booked = {b.booking_date.isoformat() for b in Booking.query.filter_by(package_id=package_id, status='Booked')}
    assert not held & booked
    # Held days are free cancellations, never late.
    assert Booking.query.filter_by(package_id=package_id, late_cancel=True).count() == 0


def test_hold_is_limited_to_60_days_in_total(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course, days=90)
    assert client.post(f'/api/packages/{package_id}/hold', json={'fromDate': _day(20), 'days': 50},
                       headers=_customer()).status_code == 200
    response = client.post(f'/api/packages/{package_id}/hold', json={'fromDate': _day(80), 'days': 11}, headers=_customer())
    assert response.status_code == 422
    assert response.get_json()['error']['code'] == 'HOLD_LIMIT'


def test_package_can_be_transferred_only_once(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    first = client.post(f'/api/packages/{package_id}/transfer', json={'toPhone': '0911222333'}, headers=_customer())
    assert first.status_code == 200, first.get_json()
    assert first.get_json()['data']['phoneNumber'] == '0911222333'
    assert Booking.query.filter_by(package_id=package_id, phone_number='0911222333').count() == 14
    # The new owner may not pass it on again; the old owner has lost access.
    assert client.post(f'/api/packages/{package_id}/transfer', json={'toPhone': '0944555666'},
                       headers=_customer(PHONE)).status_code == 404
    again = client.post(f'/api/packages/{package_id}/transfer', json={'toPhone': '0944555666'},
                        headers=_customer('0911222333'))
    assert again.status_code == 422 and again.get_json()['error']['code'] == 'TRANSFER_LIMIT'


def test_bonus_ticket_books_a_free_flexible_visit(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    response = client.post(f'/api/packages/{package_id}/tickets',
                           json={'bookingDate': _day(2), 'startTime': '15:00'}, headers=_customer())
    assert response.status_code == 201, response.get_json()
    booking = db.session.get(Booking, response.get_json()['data']['bookingId'])
    assert booking.package_kind == 'ticket' and booking.total_amount == 0
    assert response.get_json()['data']['package']['bonusTicketsLeft'] == 0
    again = client.post(f'/api/packages/{package_id}/tickets',
                        json={'bookingDate': _day(3), 'startTime': '15:00'}, headers=_customer())
    assert again.status_code == 422 and again.get_json()['error']['code'] == 'NO_TICKETS_LEFT'


def test_cancelling_a_ticket_visit_in_time_gives_the_ticket_back(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    booking_id = client.post(f'/api/packages/{package_id}/tickets',
                             json={'bookingDate': _day(2), 'startTime': '15:00'},
                             headers=_customer()).get_json()['data']['bookingId']
    client.patch(f'/api/bookings/{booking_id}/cancel', headers=_customer())
    assert db.session.get(MembershipPackage, package_id).bonus_tickets_used == 0


def test_tickets_expire_with_the_package_and_are_not_deducted_from_a_refund(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    late = client.post(f'/api/packages/{package_id}/tickets',
                       json={'bookingDate': _day(40), 'startTime': '15:00'}, headers=_customer())
    assert late.status_code == 422 and late.get_json()['error']['code'] == 'TICKET_EXPIRED'
    client.post(f'/api/packages/{package_id}/tickets', json={'bookingDate': _day(2), 'startTime': '15:00'}, headers=_customer())
    package = db.session.get(MembershipPackage, package_id)
    assert package_service.used_days(package) == 0
    assert package_service.refund_due(package) == 7_200_000


def test_packages_are_private_to_their_owner(client, sample_shop, course, sample_therapists):
    package_id = _active(client, sample_shop, course)
    assert client.get(f'/api/packages/{package_id}').status_code == 401
    assert client.get(f'/api/packages/{package_id}', headers=_customer('0900000000')).status_code == 404
    assert client.get(f'/api/packages/{package_id}', headers=_customer()).status_code == 200
    assert client.get('/api/packages', query_string={'phone': PHONE}, headers=_customer('0900000000')).status_code == 403
    listed = client.get('/api/packages', query_string={'phone': PHONE}, headers=_customer()).get_json()['data']
    assert [p['packageId'] for p in listed] == [package_id]


def test_a_taken_slot_is_reported_instead_of_failing_the_package(client, sample_shop, course, sample_therapists):
    package_id = _buy(client, sample_shop, course).get_json()['data']['packageId']
    # The customer already holds a booking on day 3 at the same time (different phone alias is not enough).
    other = client.post('/api/bookings', json={
        'phoneNumber': PHONE, 'shopId': sample_shop.id, 'numberOfPeople': 1, 'courseId': course.id,
        'bookingDate': _day(3), 'startTime': '10:00', 'duration': 60}, headers=customer_headers(PHONE))
    assert other.status_code == 201
    client.patch(f'/api/admin/packages/{package_id}/confirm', headers=_admin())
    result = client.post(f'/api/packages/{package_id}/sync', headers=_customer()).get_json()['data']
    assert [c['date'] for c in result['conflicts']] == [_day(3)]
    assert result['conflicts'][0]['code'] == 'CUSTOMER_OVERLAP'


def test_sync_all_tops_up_every_active_package_and_is_repeatable(client, sample_shop, course, sample_therapists):
    from app.services import package_service
    for phone in (PHONE, '0911000111'):
        pkg = client.post('/api/packages', json={'phoneNumber': phone, 'planDays': 30, 'method': 'cash', 'shopId': sample_shop.id,
                          'courseId': course.id, 'slotTime': '10:00', 'startDate': _day(1)}, headers=_customer(phone)).get_json()['data']
        client.patch(f"/api/admin/packages/{pkg['packageId']}/confirm", headers=_admin())
    first = package_service.sync_all()
    again = package_service.sync_all()
    assert first['packages'] == 2 and again['created'] == 0


def test_simulated_qr_package_purchase_activates_schedule_and_awards_loyalty_once(client, app, sample_shop, course, sample_therapists):
    from app.models.payment import Payment
    from app.models.payment_attempt import PaymentAttempt, utc_now

    app.config['PAYMENT_PROVIDER'] = 'simulated'

    created = client.post('/api/packages', json={
        'phoneNumber': PHONE, 'planDays': 30, 'method': 'qr',
        'shopId': sample_shop.id, 'courseId': course.id, 'slotTime': '10:00', 'startDate': _day(1),
    }, headers=_customer())
    assert created.status_code == 201
    pkg = created.get_json()['data']
    package_id = pkg['packageId']
    assert pkg['status'] == 'pending' and pkg['paymentStatus'] == 'UNPAID'
    assert 'bank' not in pkg
    assert Booking.query.filter_by(package_id=package_id).count() == 0
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 0

    invoice = client.get(f'/api/packages/{package_id}/payment', headers=_customer()).get_json()['data']
    assert invoice['simulated'] is True
    assert invoice['disclaimer'] == 'SIMULATED PAYMENT - NOT A REAL TRANSACTION'
    tx_ref = invoice['payment']['transactionRef']

    paid = client.post(f'/api/packages/{package_id}/payment/simulate', json={
        'outcome': 'success', 'amount': pkg['price'], 'transactionRef': tx_ref, 'idempotencyKey': 'pkg-qr-1',
    }, headers=_customer())
    assert paid.status_code == 200
    paid_data = paid.get_json()['data']
    assert paid_data['payment']['status'] == 'PAID'
    assert paid_data['package']['status'] == 'active'
    assert paid_data['package']['paymentStatus'] == 'PAID'
    assert paid_data['package']['paymentMethod'] == 'qr'
    assert Booking.query.filter_by(package_id=package_id).count() == 14
    assert Payment.query.filter_by(package_id=package_id, status='paid').count() == 1
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1

    # Idempotent replay does not duplicate payment or loyalty points; new request returns 409 ALREADY_PAID.
    replay = client.post(f'/api/packages/{package_id}/payment/simulate', json={
        'outcome': 'success', 'amount': pkg['price'], 'transactionRef': tx_ref, 'idempotencyKey': 'pkg-qr-1',
    }, headers=_customer())
    assert replay.status_code == 200 and replay.get_json()['data']['idempotentReplay'] is True
    dup = client.post(f'/api/packages/{package_id}/payment/simulate', json={
        'outcome': 'success', 'amount': pkg['price'],
    }, headers=_customer())
    assert dup.status_code == 409
    assert PaymentAttempt.query.filter_by(package_id=package_id, status='PAID').count() == 1
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1


def test_sepay_activates_only_a_matching_qr_package(client, app, sample_shop, course, sample_therapists):
    from app.models.bank_transaction import BankTransaction
    from app.models.payment_attempt import PaymentAttempt

    qr = _buy(client, sample_shop, course, method='qr').get_json()['data']
    cash = _buy(client, sample_shop, course, phone='0911111111').get_json()['data']
    app.config['SEPAY_API_KEY'] = 'sepay-test-key'
    headers = {'Authorization': 'Apikey sepay-test-key'}

    def notify(transaction_id, package):
        return client.post('/api/payments/sepay', headers=headers, json={
            'id': transaction_id, 'transferType': 'in', 'transferAmount': package['price'],
            'content': f"Payment for {package['code']}",
        })

    assert notify(501, cash).status_code == 200
    assert db.session.get(MembershipPackage, cash['packageId']).status == 'pending'
    assert BankTransaction.query.filter_by(external_id='501').one().result == 'unmatched'

    assert notify(502, qr).status_code == 200
    db.session.expire_all()
    assert db.session.get(MembershipPackage, qr['packageId']).status == 'active'
    assert BankTransaction.query.filter_by(external_id='502').one().result == 'matched'
    assert PaymentAttempt.query.filter_by(package_id=qr['packageId'], status='PENDING').count() == 0


def test_failed_and_expired_qr_package_payment_do_not_activate_and_can_retry(client, sample_shop, course, sample_therapists):
    from app.models.payment_attempt import PaymentAttempt, utc_now

    pkg = client.post('/api/packages', json={
        'phoneNumber': PHONE, 'planDays': 30, 'method': 'qr',
        'shopId': sample_shop.id, 'courseId': course.id, 'slotTime': '10:00', 'startDate': _day(1),
    }, headers=_customer()).get_json()['data']
    package_id = pkg['packageId']

    failed = client.post(f'/api/packages/{package_id}/payment/simulate', json={
        'outcome': 'failure', 'amount': pkg['price'], 'failureReason': 'Insufficient balance',
    }, headers=_customer())
    assert failed.status_code == 200
    assert failed.get_json()['data']['payment']['status'] == 'FAILED'
    assert db.session.get(MembershipPackage, package_id).status == 'pending'
    assert Booking.query.filter_by(package_id=package_id).count() == 0
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 0

    retried = client.post(f'/api/packages/{package_id}/payment/attempts', headers=_customer())
    assert retried.status_code == 200
    attempt2_ref = retried.get_json()['data']['payment']['transactionRef']

    # Expire attempt 2 and verify it cannot be paid until retried again.
    attempt2 = PaymentAttempt.query.filter_by(transaction_ref=attempt2_ref).first()
    attempt2.expires_at = utc_now() - timedelta(minutes=1)
    db.session.commit()

    expired = client.post(f'/api/packages/{package_id}/payment/simulate', json={
        'outcome': 'success', 'amount': pkg['price'], 'transactionRef': attempt2_ref,
    }, headers=_customer())
    assert expired.status_code == 422
    assert db.session.get(MembershipPackage, package_id).status == 'pending'
    assert Booking.query.filter_by(package_id=package_id).count() == 0


def test_cash_package_purchase_and_admin_collection_records_payment_and_loyalty(client, sample_shop, course, sample_therapists):
    from app.models.payment import Payment

    pkg = _buy(client, sample_shop, course, method='cash').get_json()['data']
    package_id = pkg['packageId']
    assert pkg['status'] == 'pending' and pkg['paymentStatus'] == 'UNPAID'
    payment = Payment.query.filter_by(package_id=package_id).first()
    assert payment is not None and payment.status == 'pending' and payment.method == 'cash'

    confirmed = client.patch(f'/api/admin/packages/{package_id}/confirm', headers=_admin())
    assert confirmed.status_code == 200
    data = confirmed.get_json()['data']
    assert data['status'] == 'active' and data['paymentStatus'] == 'PAID'
    assert data['confirmedBy'] == 'cashier' and data['paidAt'] is not None
    db.session.refresh(payment)
    assert payment.status == 'paid' and payment.confirmed_by == 'cashier' and payment.paid_at is not None
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1
