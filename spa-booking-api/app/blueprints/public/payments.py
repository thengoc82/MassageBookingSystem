import hashlib
import hmac
import json
import re
import time

from flask import current_app, jsonify, request
from sqlalchemy.exc import IntegrityError

from app.blueprints.public import public_bp
from app.extensions import db
from app.models.appointment_hold import AppointmentHold, utc_now
from app.models.bank_transaction import BankTransaction
from app.models.package import MembershipPackage
from app.models.payment import Payment
from app.models.payment_attempt import PaymentAttempt
from app.services import package_service as PackageService
from app.services import payment_service as PaymentService
from app.services.qr_payment_service import PaymentService as QrPaymentService
from app.utils import success_response
from app.utils.errors import BusinessRuleViolation, ResourceNotFound, Unauthorized, ValidationError


@public_bp.route('/payments/health', methods=['GET'])
def payment_health():
    """Safe, non-secret status check for SePay webhook configuration and tunnel reachability."""
    cfg = current_app.config
    provider = cfg.get('PAYMENT_PROVIDER', 'sepay')
    environment = cfg.get('PAYMENT_ENVIRONMENT', 'test')
    hmac_configured = bool(cfg.get('SEPAY_WEBHOOK_SECRET'))
    account_configured = bool(cfg.get('SEPAY_ACCOUNT_NUMBER'))
    missing = []
    if provider == 'sepay':
        if not hmac_configured and not cfg.get('SEPAY_API_KEY'):
            missing.append('SEPAY_WEBHOOK_SECRET')
        if not account_configured:
            missing.append('SEPAY_ACCOUNT_NUMBER')
    return success_response({
        'provider': provider,
        'environment': environment,
        'hmacConfigured': hmac_configured,
        'accountConfigured': account_configured,
        'webhookPath': cfg.get('SEPAY_WEBHOOK_PATH', '/api/payments/sepay'),
        'missing': missing,
    })


@public_bp.route('/payments/webhook', methods=['POST'])
def payment_webhook():
    """Simulated bank notification for demos. 404 unless a webhook secret is configured."""
    secret = current_app.config.get('PAYMENT_WEBHOOK_SECRET')
    if not secret:
        raise ResourceNotFound('Resource')
    supplied = request.headers.get('X-Webhook-Secret', '')
    if not hmac.compare_digest(supplied.encode(), secret.encode()):
        raise Unauthorized('Invalid webhook secret')
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {'reference', 'amount'}:
        raise ValidationError('reference and amount are required')
    payment = PaymentService.confirm_by_reference(data['reference'], data['amount'])
    return success_response({'paymentId': payment.id, 'status': payment.status}, message='Payment confirmed')


def _verify_sepay_hmac(raw_body, secret, tolerance_seconds):
    """Verify SePay X-SePay-Signature (sha256={hex}) over '{timestamp}.{raw_body}'."""
    signature_header = request.headers.get('X-SePay-Signature', '').strip()
    timestamp_header = request.headers.get('X-SePay-Timestamp', '').strip()
    if not signature_header or not timestamp_header:
        raise Unauthorized('Missing SePay signature headers')
    if not signature_header.startswith('sha256='):
        raise Unauthorized('Invalid signature format')
    try:
        ts = int(timestamp_header)
    except ValueError:
        raise Unauthorized('Invalid webhook timestamp')

    now_ts = int(time.time())
    if tolerance_seconds > 0 and abs(now_ts - ts) > tolerance_seconds:
        raise Unauthorized('Webhook timestamp expired')

    signed_payload = f'{timestamp_header}.'.encode('utf-8') + raw_body
    expected_hex = hmac.new(secret.encode('utf-8'), signed_payload, hashlib.sha256).hexdigest()
    incoming_hex = signature_header[7:]
    if not hmac.compare_digest(expected_hex.lower(), incoming_hex.lower()):
        raise Unauthorized('Invalid webhook signature')


def _sepay_match(content):
    """Find the pending Payment, PaymentAttempt, or MembershipPackage whose code appears in transfer text."""
    text = re.sub(r'[^A-Z0-9]', '', (content or '').upper())
    if not text:
        return None, None
    for payment in Payment.query.filter_by(status='pending', method='qr'):
        ref = re.sub(r'[^A-Z0-9]', '', (payment.reference or '').upper())
        if ref and ref in text:
            return 'payment', payment
    for attempt in PaymentAttempt.query.filter_by(status='PENDING'):
        ref = re.sub(r'[^A-Z0-9]', '', (attempt.transaction_ref or '').upper())
        if attempt.package_id:
            package = db.session.get(MembershipPackage, attempt.package_id)
            if package and package.status == 'pending':
                pkg_code = re.sub(r'[^A-Z0-9]', '', (package.code or '').upper())
                if (ref and ref in text) or (pkg_code and pkg_code in text):
                    return 'package', package
            continue
        booking_code = re.sub(r'[^A-Z0-9]', '', (attempt.booking.booking_code if attempt.booking else '').upper())
        if (ref and ref in text) or (booking_code and booking_code in text):
            return 'attempt', attempt
    for package in MembershipPackage.query.filter_by(status='pending', payment_method='qr'):
        code = re.sub(r'[^A-Z0-9]', '', (package.code or '').upper())
        if code and code in text:
            return 'package', package
    return None, None


@public_bp.route('/payments/sepay', methods=['POST'])
def sepay_webhook():
    """Real/Test Mode bank notification from SePay. Supports HMAC-SHA256 (primary) or legacy API Key."""
    raw_body = request.get_data(cache=True)
    hmac_secret = current_app.config.get('SEPAY_WEBHOOK_SECRET')
    api_key = current_app.config.get('SEPAY_API_KEY')
    actor = 'sepay_hmac'

    if hmac_secret:
        tolerance = int(current_app.config.get('SEPAY_WEBHOOK_TOLERANCE_SECONDS', 300))
        _verify_sepay_hmac(raw_body, hmac_secret, tolerance)
    elif api_key:
        supplied = request.headers.get('Authorization', '')
        if not hmac.compare_digest(supplied.encode(), f'Apikey {api_key}'.encode()):
            raise Unauthorized('Invalid API key')
        actor = 'sepay'
    else:
        raise ResourceNotFound('Resource')

    try:
        data = json.loads(raw_body.decode('utf-8')) if raw_body else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = None
    if not isinstance(data, dict):
        raise ValidationError('A JSON body is required')

    # Protect Live Mode from accepting test-mode payloads.
    if current_app.config.get('PAYMENT_ENVIRONMENT', 'test') == 'live':
        if data.get('isTest') is True or str(data.get('environment', '')).lower() == 'test':
            current_app.logger.warning('Rejected test-mode SePay payload in live mode')
            return jsonify({'success': True})

    # Only money coming in to our account matters; always answer success so SePay stops retrying.
    if data.get('transferType') != 'in':
        return jsonify({'success': True})

    amount = data.get('transferAmount')
    if isinstance(amount, float) and amount.is_integer():
        amount = int(amount)
    if type(amount) is not int or amount <= 0:
        raise ValidationError('transferAmount must be a positive whole number')

    account = current_app.config.get('SEPAY_ACCOUNT_NUMBER')
    incoming_account = str(data.get('accountNumber') or '').strip()
    incoming_sub_account = str(data.get('subAccount') or '').strip()
    if account and account not in (incoming_account, incoming_sub_account):
        current_app.logger.warning(
            'SePay transfer ignored due to account mismatch (accountNumber=%s, subAccount=%s)',
            incoming_account,
            incoming_sub_account,
        )
        return jsonify({'success': True})

    external_id = str(data.get('id') or data.get('referenceCode') or '').strip()
    if not external_id:
        raise ValidationError('A transaction id is required')
    existing = BankTransaction.query.filter_by(external_id=external_id).first()
    if existing is not None:
        if existing.result == 'matched' and existing.package_id:
            pkg = db.session.get(MembershipPackage, existing.package_id)
            if pkg is not None and pkg.status == 'pending':
                PackageService.confirm(pkg.id, actor)
        return jsonify({'success': True})  # idempotent retry

    now = utc_now()
    row = BankTransaction(
        external_id=external_id,
        amount=amount,
        content=str(data.get('content') or '')[:500],
        bank_reference=str(data.get('referenceCode') or '')[:64] or None,
        account_number=(incoming_sub_account or incoming_account)[:30] or None,
        transaction_time=str(data.get('transactionDate') or '')[:30] or None,
        result='unmatched',
    )
    kind, target = _sepay_match(f"{data.get('code') or ''} {data.get('content') or ''}")
    if target is not None:
        expected = target.price if kind == 'package' else target.amount
        if kind == 'attempt':
            hold = db.session.get(AppointmentHold, target.hold_id) if target.hold_id else None
            if target.expires_at <= now or not hold or hold.status != 'ACTIVE' or hold.expires_at <= now:
                row.result = 'expired'
            elif expected != amount:
                row.result = 'amount_mismatch'
            else:
                row.result = 'matched'
        elif expected != amount:
            row.result = 'amount_mismatch'
        else:
            row.result = 'matched'

        if kind == 'payment':
            row.payment_id = target.id
        elif kind == 'package':
            row.package_id = target.id

    db.session.add(row)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({'success': True})  # concurrent duplicate webhook delivery

    if row.result == 'matched':
        try:
            if kind == 'payment':
                PaymentService.confirm(target.id, actor)
            elif kind == 'attempt':
                QrPaymentService.confirm_attempt_from_sepay(target.id, actor, now=now)
            elif kind == 'package':
                PackageService.confirm(target.id, actor)
        except BusinessRuleViolation as exc:
            if exc.code == 'HOLD_EXPIRED':
                row.result = 'expired'
                db.session.commit()
            else:
                raise
    else:
        current_app.logger.warning('SePay transfer %s of %s needs review (%s)', external_id, amount, row.result)
    return jsonify({'success': True})
