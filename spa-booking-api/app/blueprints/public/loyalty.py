from flask import request

from app.blueprints.public import public_bp
from app.services import loyalty_service
from app.services.booking_access import require_customer_phone
from app.services.customer_service import CustomerService
from app.utils import success_response
from app.utils.errors import ValidationError


@public_bp.route('/loyalty', methods=['GET'])
def get_loyalty():
    """Member rank and points for a phone the caller has verified by code."""
    phone = request.args.get('phone')
    if not phone:
        raise ValidationError('phone is required')
    require_customer_phone(phone)
    customers = CustomerService.matching_customers(phone)
    if not customers:
        return success_response(loyalty_service.empty_summary())
    # Every spelling of one phone shares a member record; report the busiest one.
    best = max(customers, key=lambda c: loyalty_service.spend_in_window(c.id))
    return success_response(loyalty_service.summary(best))
