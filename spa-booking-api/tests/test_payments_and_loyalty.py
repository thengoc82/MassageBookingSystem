from tests.conftest import customer_headers
from datetime import datetime, timedelta

import pytest
from flask_jwt_extended import create_access_token

from app.extensions import db
from app.models import Booking, Course, Customer, LoyaltyEntry, Payment
from app.services import loyalty_service
from app.services.booking_service import BookingService
from app.utils.booking_clock import booking_now

PHONE = '0987654321'
PRICE = 500_000


def _admin():
    token = create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 1, 'username': 'cashier'})
    return {'Authorization': f'Bearer {token}'}


def _customer(phone=PHONE):
    token = create_access_token(identity={'role': 'customer', 'type': 'customer_access', 'phone': phone})
    return {'Authorization': f'Bearer {token}'}


@pytest.fixture
def course(sample_shop, sample_therapists):
    course = Course(shop_id=sample_shop.id, name='Premium Massage', duration=60, price=PRICE, course_type='main')
    db.session.add(course)
    db.session.flush()
    for therapist in sample_therapists:
        therapist.qualified_courses = list(therapist.qualified_courses) + [course]
    db.session.commit()
    return course


def _book(client, shop, course, phone=PHONE, day=7, start='10:00', people=1):
    response = client.post('/api/bookings', json={
        'phoneNumber': phone, 'shopId': shop.id, 'numberOfPeople': people, 'courseId': course.id,
        'bookingDate': (booking_now().date() + timedelta(days=day)).isoformat(),
        'startTime': start, 'duration': 60,
    }, headers=customer_headers(phone))
    assert response.status_code == 201, response.get_json()
    return response.get_json()['data']['bookingId']


def _pay(client, booking_id, headers, **body):
    return client.post(f'/api/bookings/{booking_id}/payments', json=body, headers=headers)


def _give_points(customer_id, spend, points=0, days_ago=1, expires_in=300):
    now = datetime.utcnow()
    db.session.add(LoyaltyEntry(
        customer_id=customer_id, kind='earn', reward_points=points, spend=spend, remaining=points,
        created_at=now - timedelta(days=days_ago), expires_at=now + timedelta(days=expires_in)))
    db.session.commit()


def test_price_is_snapshotted_when_booking_is_created(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    assert db.session.get(Booking, booking_id).total_amount == PRICE
    group_id = _book(client, sample_shop, course, phone='0911111111', people=2)
    assert db.session.get(Booking, group_id).total_amount == 2 * PRICE

    course.set_durations([{'duration': 60, 'price': 900_000}])
    db.session.commit()
    bill = client.get(f'/api/bookings/{booking_id}/bill', headers=_customer()).get_json()['data']
    assert bill['subtotal'] == PRICE  # a later catalog change does not touch an existing booking


def test_new_booking_has_a_provisional_bill(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    bill = client.get(f'/api/bookings/{booking_id}/bill', headers=_customer()).get_json()['data']
    assert bill['status'] == 'unpaid' and bill['provisional'] is True
    assert bill['billNumber'] is None
    assert bill['amount'] == PRICE and bill['tier'] == 'Bronze'
    assert bill['lines'][0]['name'] == 'Premium Massage' and bill['lines'][0]['price'] == PRICE


def test_bill_is_private_to_the_booking_owner(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    assert client.get(f'/api/bookings/{booking_id}/bill').status_code == 401
    assert client.get(f'/api/bookings/{booking_id}/bill', headers=_customer('0900000000')).status_code == 404


def test_counter_payment_issues_a_receipt_and_earns_points(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    response = _pay(client, booking_id, _admin(), method='cash', confirm=True)
    assert response.status_code == 201, response.get_json()
    bill = response.get_json()['data']
    assert bill['status'] == 'paid' and bill['provisional'] is False
    assert bill['billNumber'].startswith(f'HD{datetime.utcnow():%Y%m%d}')
    assert bill['amount'] == PRICE and bill['method'] == 'cash'
    assert bill['earned'] is None
    customer = Customer.query.filter_by(phone_number=PHONE).one()
    assert loyalty_service.point_balance(customer.id) == 0
    assert client.patch(f'/api/admin/bookings/{booking_id}/checkin', headers=_admin()).status_code == 200
    assert client.patch(f'/api/admin/bookings/{booking_id}/checkout', headers=_admin()).status_code == 200
    bill = client.get(f'/api/bookings/{booking_id}/bill', headers=_admin()).get_json()['data']
    assert bill['earned'] == {'rewardPoints': 50, 'tierPoints': 50}
    assert loyalty_service.point_balance(customer.id) == 50


def test_payment_after_completed_service_earns_once(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    assert client.patch(f'/api/admin/bookings/{booking_id}/checkin', headers=_admin()).status_code == 200
    assert client.patch(f'/api/admin/bookings/{booking_id}/checkout', headers=_admin()).status_code == 200
    customer = Customer.query.filter_by(phone_number=PHONE).one()
    assert loyalty_service.point_balance(customer.id) == 0
    paid = _pay(client, booking_id, _admin(), method='cash', confirm=True)
    assert paid.status_code == 201, paid.get_json()
    assert loyalty_service.point_balance(customer.id) == 50
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1


def test_customer_cannot_confirm_their_own_payment(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    assert _pay(client, booking_id, _customer(), method='cash', confirm=True).status_code == 403
    assert Payment.query.count() == 0


def test_online_payment_waits_for_staff_confirmation(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    started = _pay(client, booking_id, _customer(), method='qr').get_json()['data']
    assert started['status'] == 'pending'
    bank = started['payment']['bank']
    assert bank['transferContent'] == db.session.get(Booking, booking_id).booking_code
    assert bank['amount'] == PRICE and 'img.vietqr.io' in bank['qrImageUrl']
    assert Customer.query.filter_by(phone_number=PHONE).one().member_rank == 'Bronze'
    assert loyalty_service.point_balance(Customer.query.one().id) == 0  # nothing earned yet

    payment_id = started['payment']['paymentId']
    done = client.patch(f'/api/admin/payments/{payment_id}/confirm', headers=_admin())
    assert done.status_code == 200 and done.get_json()['data']['status'] == 'paid'
    again = client.patch(f'/api/admin/payments/{payment_id}/confirm', headers=_admin())
    assert again.status_code == 200
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 0
    assert client.patch(f'/api/admin/bookings/{booking_id}/checkin', headers=_admin()).status_code == 200
    assert client.patch(f'/api/admin/bookings/{booking_id}/checkout', headers=_admin()).status_code == 200
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1  # confirming twice earns once
    assert client.patch(f'/api/admin/payments/{payment_id}/confirm', headers=_customer()).status_code == 403


def test_bank_transfer_is_rejected(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    resp = _pay(client, booking_id, _customer(), method='bank_transfer')
    assert resp.status_code == 400


def test_paying_again_replaces_a_pending_payment_but_not_a_paid_one(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    _pay(client, booking_id, _customer(), method='qr')
    _pay(client, booking_id, _customer(), method='cash')
    assert sorted(p.status for p in Payment.query.all()) == ['cancelled', 'pending']
    _pay(client, booking_id, _admin(), method='cash', confirm=True)
    second = _pay(client, booking_id, _admin(), method='cash', confirm=True)
    assert second.status_code == 409 and second.get_json()['error']['code'] == 'ALREADY_PAID'


def test_cancelled_booking_cannot_be_paid(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    BookingService.cancel(booking_id)
    response = _pay(client, booking_id, _admin(), method='cash', confirm=True)
    assert response.status_code == 422 and response.get_json()['error']['code'] == 'PAYMENT_NOT_ALLOWED'


def test_webhook_confirms_a_matching_transfer(client, app, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    _pay(client, booking_id, _customer(), method='qr')
    code = db.session.get(Booking, booking_id).booking_code

    app.config['PAYMENT_WEBHOOK_SECRET'] = None
    assert client.post('/api/payments/webhook', json={'reference': code, 'amount': PRICE}).status_code == 404

    app.config['PAYMENT_WEBHOOK_SECRET'] = 's3cret'
    body = {'reference': code, 'amount': PRICE}
    assert client.post('/api/payments/webhook', json=body).status_code == 401
    wrong = client.post('/api/payments/webhook', json={**body, 'amount': PRICE - 1}, headers={'X-Webhook-Secret': 's3cret'})
    assert wrong.status_code == 422 and wrong.get_json()['error']['code'] == 'AMOUNT_MISMATCH'
    ok = client.post('/api/payments/webhook', json=body, headers={'X-Webhook-Secret': 's3cret'})
    assert ok.status_code == 200 and ok.get_json()['data']['status'] == 'paid'


def test_member_discount_points_cap_and_fifo(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    customer = Customer.query.filter_by(phone_number=PHONE).one()
    _give_points(customer.id, spend=10_000_000)  # reaches Silver
    soon = datetime.utcnow()
    db.session.add_all([
        LoyaltyEntry(customer_id=customer.id, kind='earn', reward_points=100, remaining=100, created_at=soon,
                     expires_at=soon + timedelta(days=10)),
        LoyaltyEntry(customer_id=customer.id, kind='earn', reward_points=400, remaining=400, created_at=soon,
                     expires_at=soon + timedelta(days=200)),
    ])
    db.session.commit()

    quote = client.get(f'/api/bookings/{booking_id}/payment-quote', headers=_customer()).get_json()['data']
    assert quote['tier'] == 'Silver' and quote['tierDiscount'] == 25_000  # 5% of 500,000
    assert quote['pointsBalance'] == 500
    assert quote['maxPoints'] == 500  # the 30% cap would allow 1,425 points, but only 500 are owned
    too_many = client.get(f'/api/bookings/{booking_id}/payment-quote?points=501', headers=_customer())
    assert too_many.status_code == 422 and too_many.get_json()['error']['code'] == 'POINTS_EXCEED_LIMIT'

    response = _pay(client, booking_id, _admin(), method='cash', confirm=True, pointsToUse=150)
    bill = response.get_json()['data']
    assert bill['tierDiscount'] == 25_000 and bill['pointsDiscount'] == 15_000
    assert bill['amount'] == 500_000 - 25_000 - 15_000
    lots = {lot.reward_points: lot.remaining for lot in LoyaltyEntry.query.filter_by(kind='earn').all() if lot.reward_points in (100, 400)}
    assert lots == {100: 0, 400: 350}  # the lot that expires first is spent first
    assert bill['earned'] is None
    client.patch(f'/api/admin/bookings/{booking_id}/checkin', headers=_admin())
    client.patch(f'/api/admin/bookings/{booking_id}/checkout', headers=_admin())
    bill = client.get(f'/api/bookings/{booking_id}/bill', headers=_admin()).get_json()['data']
    # Earned on what was really paid, at the Silver rate: 460,000 / 10,000 * 1.2 = 55.2 -> 55
    assert bill['earned']['rewardPoints'] == 55


def test_expired_points_are_not_spendable(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    customer = Customer.query.filter_by(phone_number=PHONE).one()
    db.session.add(LoyaltyEntry(customer_id=customer.id, kind='earn', reward_points=500, remaining=500,
                                created_at=datetime.utcnow() - timedelta(days=400),
                                expires_at=datetime.utcnow() - timedelta(days=35)))
    db.session.commit()
    assert loyalty_service.point_balance(customer.id) == 0
    response = client.get(f'/api/bookings/{booking_id}/payment-quote?points=1', headers=_customer())
    assert response.status_code == 422


def test_tiers_follow_rolling_twelve_month_spend(app, sample_customer):
    _give_points(sample_customer.id, spend=30_000_000)
    assert loyalty_service.current_tier(sample_customer.id)['name'] == 'Gold'
    _give_points(sample_customer.id, spend=40_000_000, days_ago=400)  # too old to count
    assert loyalty_service.current_tier(sample_customer.id)['name'] == 'Gold'
    _give_points(sample_customer.id, spend=30_000_000)
    assert loyalty_service.current_tier(sample_customer.id)['name'] == 'Platinum'


def test_cancelling_a_paid_booking_refunds_and_reverses_points(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    customer = Customer.query.filter_by(phone_number=PHONE).one()
    _give_points(customer.id, spend=0, points=200)
    _pay(client, booking_id, _admin(), method='cash', confirm=True, pointsToUse=100)
    assert loyalty_service.point_balance(customer.id) == 100  # redemption is immediate, earning waits for completion

    BookingService.cancel(booking_id)
    db.session.expire_all()
    payment = Payment.query.one()
    assert payment.status == 'refunded' and payment.refunded_at is not None
    assert loyalty_service.point_balance(customer.id) == 200  # earned points taken back, spent points returned
    assert loyalty_service.spend_in_window(customer.id) == 0
    bill = client.get(f'/api/bookings/{booking_id}/bill', headers=_admin()).get_json()['data']
    assert bill['status'] == 'refunded'


def test_cancelling_an_unpaid_booking_just_drops_the_pending_payment(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    _pay(client, booking_id, _customer(), method='qr')
    BookingService.cancel(booking_id)
    assert Payment.query.one().status == 'cancelled'


def test_paid_booking_cannot_change_price(client, sample_shop, course, sample_courses, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    _pay(client, booking_id, _admin(), method='cash', confirm=True)
    cheaper = sample_courses[0]  # Full Body, 6,000 VND
    with pytest.raises(Exception) as caught:
        BookingService.update(booking_id, {'courseId': cheaper.id})
    assert getattr(caught.value, 'code', None) == 'PAID_BOOKING_LOCKED'


def test_my_loyalty_summary_needs_a_verified_phone(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    _pay(client, booking_id, _admin(), method='cash', confirm=True)
    client.patch(f'/api/admin/bookings/{booking_id}/checkin', headers=_admin())
    client.patch(f'/api/admin/bookings/{booking_id}/checkout', headers=_admin())
    assert client.get(f'/api/loyalty?phone={PHONE}').status_code == 401
    assert client.get(f'/api/loyalty?phone={PHONE}', headers=_customer('0900000000')).status_code == 403
    data = client.get(f'/api/loyalty?phone={PHONE}', headers=_customer()).get_json()['data']
    assert data['rank'] == 'Bronze' and data['rewardPoints'] == 50
    assert data['nextRank'] == {'name': 'Silver', 'spendNeeded': 10_000_000 - PRICE}
    stranger = client.get('/api/loyalty?phone=0900000000', headers=_customer('0900000000')).get_json()['data']
    assert stranger['rewardPoints'] == 0 and stranger['rank'] == 'Bronze'


def test_admin_customer_list_shows_rank_and_points(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course)
    _pay(client, booking_id, _admin(), method='cash', confirm=True)
    client.patch(f'/api/admin/bookings/{booking_id}/checkin', headers=_admin())
    client.patch(f'/api/admin/bookings/{booking_id}/checkout', headers=_admin())
    rows = client.get('/api/admin/customers', headers=_admin()).get_json()['data']
    row = next(r for r in rows if r['phoneNumber'] == PHONE)
    assert row['rewardPoints'] == 50 and row['memberRank'] == 'Bronze' and row['spendLast12Months'] == PRICE


def test_sepay_webhook_confirms_only_the_right_incoming_transfer(client, app, sample_shop, course, sample_therapists):
    from app.models.bank_transaction import BankTransaction
    booking_id = _book(client, sample_shop, course)
    _pay(client, booking_id, _customer(), method='qr')
    code = db.session.get(Booking, booking_id).booking_code
    body = {'id': 1, 'transferType': 'in', 'transferAmount': PRICE, 'content': f'MBVCB 123 {code[:2]} {code[2:]} thanh toan'}

    app.config['SEPAY_API_KEY'] = None
    assert client.post('/api/payments/sepay', json=body).status_code == 404
    app.config['SEPAY_API_KEY'] = 'k3y'
    assert client.post('/api/payments/sepay', json=body).status_code == 401
    auth = {'Authorization': 'Apikey k3y'}

    # Wrong amount, money going out, and unknown text all answer success but confirm nothing.
    for n, bad in enumerate(({**body, 'id': 10, 'transferAmount': PRICE - 1}, {**body, 'id': 11, 'transferType': 'out'},
                             {**body, 'id': 12, 'content': 'hello'})):
        assert client.post('/api/payments/sepay', json=bad, headers=auth).get_json() == {'success': True}
    assert Payment.query.filter_by(reference=code).one().status == 'pending'
    kept = {r.external_id: r.result for r in BankTransaction.query}
    assert kept == {'10': 'amount_mismatch', '12': 'unmatched'}  # outgoing money is not recorded

    assert client.post('/api/payments/sepay', json=body, headers=auth).get_json() == {'success': True}
    assert Payment.query.filter_by(reference=code).one().status == 'paid'
    assert BankTransaction.query.filter_by(external_id='1').one().result == 'matched'
    # SePay retries are harmless and not stored twice.
    assert client.post('/api/payments/sepay', json=body, headers=auth).status_code == 200
    assert BankTransaction.query.filter_by(external_id='1').count() == 1

    listing = client.get('/api/admin/bank-transactions?result=unmatched', headers=_admin()).get_json()['data']
    assert [row['content'] for row in listing] == ['hello']
