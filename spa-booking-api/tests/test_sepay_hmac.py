import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta

from app.extensions import db
from app.models import AppointmentHold, BankTransaction, Booking, Payment, PaymentAttempt
from app.models.appointment_hold import utc_now
from tests.conftest import customer_headers


def _future_day(offset=7):
    return (datetime.utcnow().date() + timedelta(days=offset)).isoformat()


def _sign_sepay(raw_body: bytes, secret: str, timestamp: int | None = None) -> dict:
    ts = str(int(time.time()) if timestamp is None else timestamp)
    payload = f'{ts}.'.encode('utf-8') + raw_body
    digest = hmac.new(secret.encode('utf-8'), payload, hashlib.sha256).hexdigest()
    return {
        'X-SePay-Timestamp': ts,
        'X-SePay-Signature': f'sha256={digest}',
        'Content-Type': 'application/json',
    }


def _create_qr_booking(client, shop, course, phone='0901234567'):
    res = client.post('/api/bookings', headers=customer_headers(phone), json={
        'phoneNumber': phone,
        'shopId': shop.id,
        'bookingDate': _future_day(),
        'startTime': '10:00',
        'duration': course.duration,
        'numberOfPeople': 1,
        'services': [{'personIndex': 1, 'courseId': course.id}],
        'selectedCourses': [{'courseId': course.id, 'duration': course.duration, 'price': course.price}],
    })
    assert res.status_code == 201, res.get_json()
    return res.get_json()['data']


def test_sepay_health_endpoint_does_not_leak_secrets(client, app):
    app.config['PAYMENT_PROVIDER'] = 'sepay'
    app.config['PAYMENT_ENVIRONMENT'] = 'test'
    app.config['SEPAY_WEBHOOK_SECRET'] = 'super-secret-value'
    app.config['SEPAY_ACCOUNT_NUMBER'] = '0011223344'

    res = client.get('/api/payments/health')
    assert res.status_code == 200
    body = res.get_json()
    assert body['success'] is True
    assert body['data']['provider'] == 'sepay'
    assert body['data']['environment'] == 'test'
    assert body['data']['hmacConfigured'] is True
    assert body['data']['accountConfigured'] is True
    assert body['data']['missing'] == []
    assert 'super-secret-value' not in json.dumps(body)


def test_sepay_hmac_rejects_missing_invalid_expired_and_apikey_when_hmac_configured(client, app):
    app.config['SEPAY_WEBHOOK_SECRET'] = 'hmac-secret-123'
    app.config['SEPAY_API_KEY'] = 'legacy-key'
    raw = json.dumps({'id': 1, 'transferType': 'in', 'transferAmount': 300000, 'content': 'TEST'}).encode('utf-8')

    # Missing headers -> 401
    assert client.post('/api/payments/sepay', data=raw, content_type='application/json').status_code == 401

    # Legacy API Key must NOT bypass HMAC when SEPAY_WEBHOOK_SECRET is configured
    assert client.post(
        '/api/payments/sepay',
        data=raw,
        headers={'Authorization': 'Apikey legacy-key', 'Content-Type': 'application/json'},
    ).status_code == 401

    # Invalid HMAC signature -> 401
    bad_headers = _sign_sepay(raw, 'wrong-secret')
    assert client.post('/api/payments/sepay', data=raw, headers=bad_headers).status_code == 401

    # Tampered body after signing -> 401
    valid_headers = _sign_sepay(raw, 'hmac-secret-123')
    tampered = json.dumps({'id': 1, 'transferType': 'in', 'transferAmount': 1, 'content': 'TEST'}).encode('utf-8')
    assert client.post('/api/payments/sepay', data=tampered, headers=valid_headers).status_code == 401

    # Expired timestamp -> 401
    expired_headers = _sign_sepay(raw, 'hmac-secret-123', timestamp=int(time.time()) - 600)
    assert client.post('/api/payments/sepay', data=raw, headers=expired_headers).status_code == 401


def test_sepay_hmac_confirms_pending_payment_attempt_and_syncs_booking(client, app, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    app.config['PAYMENT_PROVIDER'] = 'sepay'
    app.config['PAYMENT_ENVIRONMENT'] = 'test'
    app.config['SEPAY_WEBHOOK_SECRET'] = 'hmac-secret-123'
    app.config['SEPAY_ACCOUNT_NUMBER'] = '9988776655'
    app.config['SEPAY_BANK_CODE'] = 'VCB'

    created = _create_qr_booking(client, sample_shop, course)
    booking_id = created['bookingId']
    tx_ref = created['payment']['transactionRef']
    assert tx_ref.startswith('SP')
    assert '-' not in tx_ref

    # Frontend payment endpoint returns SePay QR image URL and bank details
    inv_res = client.get(f'/api/bookings/{booking_id}/payment', headers=customer_headers('0901234567'))
    assert inv_res.status_code == 200
    inv = inv_res.get_json()['data']
    assert inv['simulated'] is False
    assert inv['paymentEnvironment'] == 'test'
    assert inv['bank']['accountNumber'] == '9988776655'
    assert inv['bank']['transferContent'] == tx_ref
    assert 'https://qr.sepay.vn/img?' in inv['bank']['qrImageUrl']

    raw = json.dumps({
        'id': 9001,
        'gateway': 'Vietcombank',
        'transactionDate': '2026-12-05 01:10:00',
        'accountNumber': '9988776655',
        'transferType': 'in',
        'transferAmount': course.price,
        'content': f'MBVCB {tx_ref} thanh toan',
        'referenceCode': 'FT263390001',
    }).encode('utf-8')
    res = client.post('/api/payments/sepay', data=raw, headers=_sign_sepay(raw, 'hmac-secret-123'))
    assert res.status_code == 200
    assert res.get_json() == {'success': True}

    booking = db.session.get(Booking, booking_id)
    attempt = PaymentAttempt.query.filter_by(transaction_ref=tx_ref).one()
    hold = AppointmentHold.query.filter_by(booking_id=booking_id).one()
    payment = Payment.query.filter_by(booking_id=booking_id).one()
    bt = BankTransaction.query.filter_by(external_id='9001').one()

    assert booking.status == 'CONFIRMED'
    assert attempt.status == 'PAID'
    assert hold.status == 'CONVERTED'
    assert payment.status == 'paid'
    assert payment.confirmed_by == 'sepay_hmac'
    assert bt.result == 'matched'

    # Duplicate webhook / retry is idempotent and does not create a second BankTransaction
    retry_res = client.post('/api/payments/sepay', data=raw, headers=_sign_sepay(raw, 'hmac-secret-123'))
    assert retry_res.status_code == 200
    assert BankTransaction.query.filter_by(external_id='9001').count() == 1


def test_sepay_hmac_edge_cases_wrong_amount_account_missing_unknown_outgoing_expired_live_guard(
    client, app, sample_shop, sample_courses, sample_therapists
):
    course = sample_courses[0]
    app.config['PAYMENT_PROVIDER'] = 'sepay'
    app.config['PAYMENT_ENVIRONMENT'] = 'test'
    app.config['SEPAY_WEBHOOK_SECRET'] = 'hmac-secret-123'
    app.config['SEPAY_ACCOUNT_NUMBER'] = '9988776655'

    created = _create_qr_booking(client, sample_shop, course)
    booking_id = created['bookingId']
    tx_ref = created['payment']['transactionRef']

    def post_payload(payload):
        raw = json.dumps(payload).encode('utf-8')
        return client.post('/api/payments/sepay', data=raw, headers=_sign_sepay(raw, 'hmac-secret-123'))

    # 1. Wrong amount -> amount_mismatch, booking remains PENDING_PAYMENT
    assert post_payload({
        'id': 1001, 'accountNumber': '9988776655', 'transferType': 'in',
        'transferAmount': course.price - 1000, 'content': tx_ref,
    }).status_code == 200
    assert BankTransaction.query.filter_by(external_id='1001').one().result == 'amount_mismatch'
    assert db.session.get(Booking, booking_id).status == 'PENDING_PAYMENT'

    # 2. Wrong receiving account -> ignored, not recorded
    assert post_payload({
        'id': 1002, 'accountNumber': '0000000000', 'transferType': 'in',
        'transferAmount': course.price, 'content': tx_ref,
    }).status_code == 200
    assert BankTransaction.query.filter_by(external_id='1002').first() is None
    assert db.session.get(Booking, booking_id).status == 'PENDING_PAYMENT'

    # 3. Missing payment code -> unmatched
    assert post_payload({
        'id': 1003, 'accountNumber': '9988776655', 'transferType': 'in',
        'transferAmount': course.price, 'content': '',
    }).status_code == 200
    assert BankTransaction.query.filter_by(external_id='1003').one().result == 'unmatched'

    # 4. Unknown payment code -> unmatched
    assert post_payload({
        'id': 1004, 'accountNumber': '9988776655', 'transferType': 'in',
        'transferAmount': course.price, 'content': 'SPUNKNOWN9999',
    }).status_code == 200
    assert BankTransaction.query.filter_by(external_id='1004').one().result == 'unmatched'

    # 5. Outgoing transaction -> ignored, not recorded
    assert post_payload({
        'id': 1005, 'accountNumber': '9988776655', 'transferType': 'out',
        'transferAmount': course.price, 'content': tx_ref,
    }).status_code == 200
    assert BankTransaction.query.filter_by(external_id='1005').first() is None

    # 6. Live mode rejects test-mode payload
    app.config['PAYMENT_ENVIRONMENT'] = 'live'
    assert post_payload({
        'id': 1006, 'accountNumber': '9988776655', 'transferType': 'in',
        'transferAmount': course.price, 'content': tx_ref, 'isTest': True,
    }).status_code == 200
    assert BankTransaction.query.filter_by(external_id='1006').first() is None
    assert db.session.get(Booking, booking_id).status == 'PENDING_PAYMENT'
    app.config['PAYMENT_ENVIRONMENT'] = 'test'

    # 7. Expired payment attempt -> recorded as expired, booking NOT confirmed
    attempt = PaymentAttempt.query.filter_by(transaction_ref=tx_ref).one()
    hold = AppointmentHold.query.filter_by(booking_id=booking_id).one()
    past = utc_now() - timedelta(minutes=1)
    attempt.expires_at = past
    hold.expires_at = past
    db.session.commit()

    assert post_payload({
        'id': 1007, 'accountNumber': '9988776655', 'transferType': 'in',
        'transferAmount': course.price, 'content': tx_ref,
    }).status_code == 200
    assert BankTransaction.query.filter_by(external_id='1007').one().result == 'expired'
    assert db.session.get(Booking, booking_id).status == 'PENDING_PAYMENT'
    assert db.session.get(PaymentAttempt, attempt.id).status == 'PENDING'


def test_sepay_test_va_generates_valid_sepay_qr_url(client, app, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    app.config['PAYMENT_PROVIDER'] = 'sepay'
    app.config['PAYMENT_ENVIRONMENT'] = 'test'
    app.config['SEPAY_WEBHOOK_SECRET'] = 'hmac-secret-123'
    app.config['SEPAY_ACCOUNT_NUMBER'] = 'SBSEPAYTESTVA01'
    app.config['SEPAY_BANK_CODE'] = '0000000001'
    app.config['PAYMENT_BANK_BIN'] = '970436'

    created = _create_qr_booking(client, sample_shop, course)
    inv_res = client.get(f"/api/bookings/{created['bookingId']}/payment", headers=customer_headers('0901234567'))
    assert inv_res.status_code == 200
    bank = inv_res.get_json()['data']['bank']
    assert bank['accountNumber'] == 'SBSEPAYTESTVA01'
    assert bank['bankCode'] == '0000000001'
    assert bank['isTestVa'] is True
    assert bank['qrImageUrl'].startswith('https://qr.sepay.vn/img?')
    assert 'bank=970436' in bank['qrImageUrl']
    assert 'acc=SBSEPAYTESTVA01' in bank['qrImageUrl']
    assert bank['transferContent'] == created['payment']['transactionRef']
    assert bank['amount'] == course.price


def test_sepay_hmac_matches_virtual_account_in_sub_account(client, app, sample_shop, sample_courses, sample_therapists):
    """Regression: SePay sends VA in subAccount and parent bank account in accountNumber."""
    course = sample_courses[0]
    app.config['PAYMENT_PROVIDER'] = 'sepay'
    app.config['PAYMENT_ENVIRONMENT'] = 'test'
    app.config['SEPAY_WEBHOOK_SECRET'] = 'hmac-secret-123'
    app.config['SEPAY_ACCOUNT_NUMBER'] = 'SBSEPAYFXCYQMWU14KY'
    app.config['SEPAY_BANK_CODE'] = '0000000001'

    created = _create_qr_booking(client, sample_shop, course)
    booking_id = created['bookingId']
    tx_ref = created['payment']['transactionRef']

    raw = json.dumps({
        'id': 88001,
        'gateway': 'SePay Sandbox',
        'transactionDate': '2026-12-05 02:05:00',
        'accountNumber': '0000000001',
        'subAccount': 'SBSEPAYFXCYQMWU14KY',
        'transferType': 'in',
        'transferAmount': course.price,
        'content': f'Chuyen khoan {tx_ref}',
        'referenceCode': 'FT2633988001',
    }).encode('utf-8')
    res = client.post('/api/payments/sepay', data=raw, headers=_sign_sepay(raw, 'hmac-secret-123'))
    assert res.status_code == 200
    assert res.get_json() == {'success': True}

    assert db.session.get(Booking, booking_id).status == 'CONFIRMED'
    assert PaymentAttempt.query.filter_by(transaction_ref=tx_ref).one().status == 'PAID'
    assert AppointmentHold.query.filter_by(booking_id=booking_id).one().status == 'CONVERTED'
    assert Payment.query.filter_by(booking_id=booking_id).one().status == 'paid'
    bt = BankTransaction.query.filter_by(external_id='88001').one()
    assert bt.result == 'matched'
    assert bt.account_number == 'SBSEPAYFXCYQMWU14KY'


def test_sepay_hmac_confirms_package_qr_payment_and_rejects_duplicate_or_mismatch(
    client, app, sample_shop, sample_courses, sample_therapists
):
    from app.models.package import MembershipPackage

    course = sample_courses[0]
    app.config['PAYMENT_PROVIDER'] = 'sepay'
    app.config['PAYMENT_ENVIRONMENT'] = 'test'
    app.config['SEPAY_WEBHOOK_SECRET'] = 'hmac-secret-123'
    app.config['SEPAY_ACCOUNT_NUMBER'] = '9988776655'
    app.config['SEPAY_BANK_CODE'] = 'VCB'
    app.config['PAYMENT_BANK_NAME'] = 'Vietcombank'
    app.config['PAYMENT_BANK_HOLDER'] = 'AN NHIEN SPA'

    headers = customer_headers('0907778899')
    plans_resp = client.get('/api/packages/plans')
    assert plans_resp.status_code == 200
    daily_plan = next(p for p in plans_resp.get_json()['data'] if p['packageType'] == 'daily')

    create_resp = client.post('/api/packages', json={
        'phoneNumber': '0907778899',
        'planId': daily_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': course.id,
        'startDate': _future_day(2),
        'slotTime': '10:00',
        'method': 'qr',
    }, headers=headers)
    assert create_resp.status_code == 201
    pkg_id = create_resp.get_json()['data']['packageId']

    inv_resp = client.get(f'/api/packages/{pkg_id}/payment', headers=headers)
    assert inv_resp.status_code == 200
    inv = inv_resp.get_json()['data']
    assert inv['simulated'] is False
    assert inv['paymentProvider'] == 'sepay'
    assert inv['bank'] is not None
    assert inv['bank']['accountNumber'] == '9988776655'
    assert inv['bank']['amount'] == daily_plan['price']
    tx_ref = inv['payment']['transactionRef']
    assert tx_ref.startswith('SPPK')
    assert tx_ref in inv['bank']['qrImageUrl']

    # 1. Wrong amount -> package stays pending
    bad_raw = json.dumps({
        'id': 99001, 'accountNumber': '9988776655', 'transferType': 'in',
        'transferAmount': daily_plan['price'] - 1000, 'content': f'TT {tx_ref}',
    }).encode('utf-8')
    assert client.post('/api/payments/sepay', data=bad_raw, headers=_sign_sepay(bad_raw, 'hmac-secret-123')).status_code == 200
    assert db.session.get(MembershipPackage, pkg_id).status == 'pending'
    assert BankTransaction.query.filter_by(external_id='99001').one().result == 'amount_mismatch'

    # 2. Valid webhook -> activates package & marks PaymentAttempt PAID
    ok_raw = json.dumps({
        'id': 99002, 'accountNumber': '9988776655', 'transferType': 'in',
        'transferAmount': daily_plan['price'], 'content': f'Chuyen khoan {tx_ref}',
        'referenceCode': 'FT99002',
    }).encode('utf-8')
    assert client.post('/api/payments/sepay', data=ok_raw, headers=_sign_sepay(ok_raw, 'hmac-secret-123')).status_code == 200
    pkg = db.session.get(MembershipPackage, pkg_id)
    assert pkg.status == 'active'
    assert pkg.paid_at is not None
    assert PaymentAttempt.query.filter_by(transaction_ref=tx_ref).one().status == 'PAID'
    assert Payment.query.filter_by(package_id=pkg_id, status='paid').count() == 1

    # 3. Duplicate retry -> idempotent, no duplicate Payment
    assert client.post('/api/payments/sepay', data=ok_raw, headers=_sign_sepay(ok_raw, 'hmac-secret-123')).status_code == 200
    assert Payment.query.filter_by(package_id=pkg_id, status='paid').count() == 1
