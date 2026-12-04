from flask import request
from flask_jwt_extended import get_jwt_identity

from app.blueprints.admin import admin_bp
from app.services import transfer_service
from app.utils import success_response
from app.utils.decorators import role_required
from app.utils.errors import ValidationError


def _actor():
    return get_jwt_identity().get('username') or 'admin'


@admin_bp.route('/shops/<int:shop_id>/staff-transfer-suggestions', methods=['GET'])
@role_required('admin')
def suggest_staff_transfers(shop_id):
    course_id = request.args.get('courseId', type=int)
    duration = request.args.get('duration', type=int)
    found = transfer_service.suggestions(
        shop_id, request.args.get('date'), request.args.get('startTime'), duration, course_id)
    return success_response(found)


@admin_bp.route('/staff-transfers', methods=['GET'])
@role_required('admin')
def list_staff_transfers():
    rows = transfer_service.list_transfers(request.args.get('status'), request.args.get('shopId', type=int))
    return success_response([transfer_service.serialize(row) for row in rows])


@admin_bp.route('/staff-transfers', methods=['POST'])
@role_required('admin')
def request_staff_transfer():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationError('A JSON transfer request is required')
    transfer = transfer_service.request(body, _actor())
    return success_response(transfer_service.serialize(transfer), message='Transfer requested', status_code=201)


@admin_bp.route('/staff-transfers/<int:transfer_id>/<action>', methods=['PATCH'])
@role_required('admin')
def decide_staff_transfer(transfer_id, action):
    handlers = {'approve': transfer_service.approve, 'reject': transfer_service.reject, 'cancel': transfer_service.cancel}
    if action not in handlers:
        raise ValidationError('action must be approve, reject or cancel')
    transfer = handlers[action](transfer_id, _actor())
    return success_response(transfer_service.serialize(transfer), message=f'Transfer {transfer.status}')
