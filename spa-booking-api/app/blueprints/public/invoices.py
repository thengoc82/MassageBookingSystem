from flask import request

from app.blueprints.public import public_bp
from app.services import invoice_service
from app.services.booking_access import require_customer_phone
from app.utils import success_response
from app.utils.errors import ValidationError


@public_bp.route('/invoices', methods=['GET'])
def list_invoices():
    phone = request.args.get('phone')
    if not phone:
        raise ValidationError('phone is required')
    require_customer_phone(phone)
    return success_response(invoice_service.list_for_phone(phone))


@public_bp.route('/invoices/<invoice_ref>', methods=['GET'])
def get_invoice(invoice_ref):
    phone = request.args.get('phone')
    if not phone:
        raise ValidationError('phone is required')
    require_customer_phone(phone)
    return success_response(invoice_service.get_by_reference(phone, invoice_ref))
