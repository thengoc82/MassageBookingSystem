import hmac
import re

from flask import current_app, jsonify, request

from app.blueprints.public import public_bp
from app.extensions import db
from app.models.bank_transaction import BankTransaction
from app.models.package import MembershipPackage
from app.models.payment import Payment
from app.services import package_service as PackageService
from app.services import payment_service as PaymentService
from app.utils import success_response
from app.utils.errors import ResourceNotFound, Unauthorized, ValidationError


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


def _sepay_match(content, amount):
    """Find the open bill or package whose transfer code appears in the bank's transfer text."""
    text = re.sub(r'[^A-Z0-9]', '', (content or '').upper())
    for payment in Payment.query.filter(Payment.status == 'pending', Payment.method.in_(('qr', 'bank_transfer'))):
        if payment.reference and payment.reference.upper() in text:
            return 'payment', payment
    for package in MembershipPackage.query.filter_by(status='pending'):
        if package.code.upper() in text:
            return 'package', package
    return None, None


@public_bp.route('/payments/sepay', methods=['POST'])
def sepay_webhook():
    """Real bank notification from SePay. 404 unless SEPAY_API_KEY is configured."""
    key = current_app.config.get('SEPAY_API_KEY')
    if not key:
        raise ResourceNotFound('Resource')
    supplied = request.headers.get('Authorization', '')
    if not hmac.compare_digest(supplied.encode(), f'Apikey {key}'.encode()):
        raise Unauthorized('Invalid API key')
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError('A JSON body is required')
    # Only money coming in to our account matters; always answer success so SePay stops retrying.
    if data.get('transferType') != 'in':
        return jsonify({'success': True})
    amount = data.get('transferAmount')
    if isinstance(amount, float) and amount.is_integer():
        amount = int(amount)
    if type(amount) is not int:
        raise ValidationError('transferAmount must be a whole number')
    account = current_app.config.get('SEPAY_ACCOUNT_NUMBER')
    if account and str(data.get('accountNumber', '')) != account:
        return jsonify({'success': True})
    external_id = str(data.get('id') or data.get('referenceCode') or '')
    if not external_id:
        raise ValidationError('A transaction id is required')
    if BankTransaction.query.filter_by(external_id=external_id).first() is not None:
        return jsonify({'success': True})  # a retry of a notification we already handled
    row = BankTransaction(
        external_id=external_id, amount=amount, content=str(data.get('content') or '')[:500],
        bank_reference=str(data.get('referenceCode') or '')[:64] or None,
        account_number=str(data.get('accountNumber') or '')[:30] or None,
        transaction_time=str(data.get('transactionDate') or '')[:30] or None, result='unmatched')
    kind, target = _sepay_match(f"{data.get('code') or ''} {data.get('content') or ''}", amount)
    if target is not None:
        expected = target.amount if kind == 'payment' else target.price
        if expected != amount:
            row.result = 'amount_mismatch'
        else:
            row.result = 'matched'
        if kind == 'payment':
            row.payment_id = target.id
        else:
            row.package_id = target.id
    db.session.add(row)
    db.session.commit()
    if row.result == 'matched':
        if kind == 'payment':
            PaymentService.confirm(target.id, 'sepay')
        else:
            PackageService.confirm(target.id, 'sepay')
    else:
        current_app.logger.warning('SePay transfer %s of %s needs an admin (%s)', external_id, amount, row.result)
    return jsonify({'success': True})
