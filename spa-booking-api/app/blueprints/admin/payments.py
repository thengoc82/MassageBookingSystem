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
