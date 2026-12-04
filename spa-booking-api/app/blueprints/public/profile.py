from flask import request

from app.blueprints.public import public_bp
from app.services import profile_service
from app.services.booking_access import booking_identity, require_customer_phone, verify_code
from app.utils import success_response
from app.utils.errors import Forbidden, ValidationError


@public_bp.route('/profile', methods=['GET'])
def get_profile():
    """The phone numbers sharing one customer profile with this verified phone."""
    phone = request.args.get('phone')
    if not phone:
        raise ValidationError('phone is required')
    require_customer_phone(phone)
    return success_response(profile_service.describe(phone))


@public_bp.route('/profile/links', methods=['POST'])
def link_phone():
    """Link another phone: the caller is verified for one phone, and proves the other with its code."""
    identity = booking_identity()
    if identity.get('type') != 'customer_access' or identity.get('role') != 'customer':
        raise Forbidden()
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationError('A JSON phone number and code are required')
    other = body.get('phoneNumber')
    verify_code(other, body.get('code'))  # raises 401 unless the code sent to that phone is right
    return success_response(profile_service.link(identity['phone'], other), message='Phone linked', status_code=201)
