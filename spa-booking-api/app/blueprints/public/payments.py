import hmac

from flask import current_app, jsonify, request

from app.blueprints.public import public_bp
from app.services import payment_service as PaymentService
from app.services import sepay_service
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
    sepay_service.ingest(data)  # always answers success so SePay stops retrying
    return jsonify({'success': True})
