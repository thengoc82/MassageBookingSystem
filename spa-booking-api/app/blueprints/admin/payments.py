from flask import request
from flask_jwt_extended import get_jwt_identity

from app.blueprints.admin import admin_bp
from app.services import payment_service as PaymentService
from app.utils import success_response
from app.utils.decorators import role_required


@admin_bp.route('/payments/<int:payment_id>/confirm', methods=['PATCH'])
@role_required('admin')
def confirm_payment(payment_id):
    actor = get_jwt_identity().get('username') or 'admin'
    payment = PaymentService.confirm(payment_id, actor)
    return success_response(PaymentService.bill(payment.booking), message='Payment confirmed')


@admin_bp.route('/bookings/<int:booking_id>/collect-cash', methods=['POST'])
@role_required('admin')
def collect_cash_payment(booking_id):
    identity = get_jwt_identity() or {}
    username = identity.get('username') or 'admin'
    user_id = identity.get('user_id')
    actor = f'{username} (#{user_id})' if user_id is not None else username
    data = request.get_json(silent=True) or {}
    payment = PaymentService.collect_cash(
        booking_id,
        actor=actor,
        idempotency_key=data.get('idempotencyKey'),
    )
    return success_response(PaymentService.bill(payment.booking), message='Cash payment collected', status_code=201)
