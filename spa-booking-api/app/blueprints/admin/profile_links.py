from flask import request

from app.blueprints.admin import admin_bp
from app.services import profile_service
from app.utils import success_response
from app.utils.decorators import role_required
from app.utils.errors import ValidationError


@admin_bp.route('/profile', methods=['GET'])
@role_required('admin')
def admin_get_profile():
    phone = request.args.get('phone')
    if not phone:
        raise ValidationError('phone is required')
    return success_response(profile_service.describe(phone))


@admin_bp.route('/profile/links', methods=['DELETE'])
@role_required('admin')
def admin_unlink_phone():
    body = request.get_json(silent=True)
    phone = body.get('phoneNumber') if isinstance(body, dict) else None
    if not phone:
        raise ValidationError('phoneNumber is required')
    return success_response(profile_service.unlink(phone), message='Phone unlinked')
