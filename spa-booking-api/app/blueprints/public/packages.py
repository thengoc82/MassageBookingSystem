from flask import request

from app.blueprints.public import public_bp
from app.services import package_service, profile_service, sepay_service
from app.services.booking_access import booking_identity, canonical_phone, require_customer_phone
from app.utils import success_response
from app.utils.errors import ResourceNotFound, ValidationError


def _json():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationError('A JSON object is required')
    return body


def _owned(package_id):
    """The package, if the caller is an admin or its verified owner. Anyone else sees a 404."""
    package = package_service.get(package_id)
    identity = booking_identity()
    if identity.get('role') == 'admin' and identity.get('type') == 'admin':
        return package, identity
    if (identity.get('role') == 'customer' and identity.get('type') == 'customer_access'
            and (identity.get('phone') == canonical_phone(package.phone_number)
                 or profile_service.same_profile(identity.get('phone'), package.phone_number))):
        return package, identity
    raise ResourceNotFound('Package')


@public_bp.route('/packages/plans', methods=['GET'])
def package_plans():
    return success_response(package_service.plans())


@public_bp.route('/packages', methods=['GET'])
def list_packages():
    phone = request.args.get('phone')
    if not phone:
        raise ValidationError('phone is required')
    require_customer_phone(phone)
    return success_response([package_service.serialize(p) for p in package_service.list_for_phone(phone)])


@public_bp.route('/packages', methods=['POST'])
def buy_package():
    identity = booking_identity()
    is_admin = identity.get('role') == 'admin' and identity.get('type') == 'admin'
    actor_phone = None if is_admin else require_customer_phone(_json().get('phoneNumber') or '')['phone']
    package = package_service.create(_json(), actor_phone=actor_phone)
    return success_response(package_service.serialize(package), message='Package created', status_code=201)


@public_bp.route('/packages/<int:package_id>', methods=['GET'])
def get_package(package_id):
    package, _ = _owned(package_id)
    return success_response(package_service.serialize(package, detailed=True))


@public_bp.route('/packages/<int:package_id>/sync', methods=['POST'])
def sync_package(package_id):
    package, _ = _owned(package_id)
    result = package_service.materialize(package.id)
    return success_response({**result, 'package': package_service.serialize(package_service.get(package.id), detailed=True)})


@public_bp.route('/packages/<int:package_id>/payment-check', methods=['POST'])
def check_package_payment(package_id):
    """"I have transferred": ask the bank gateway once whether the money arrived."""
    package, _ = _owned(package_id)
    sepay_service.check_now()
    return success_response(package_service.serialize(package_service.get(package.id), detailed=True))


@public_bp.route('/packages/<int:package_id>/hold', methods=['POST'])
def hold_package(package_id):
    _owned(package_id)
    body = _json()
    package = package_service.hold(package_id, body.get('fromDate'), body.get('days'))
    return success_response(package_service.serialize(package, detailed=True), message='Package held')


@public_bp.route('/packages/<int:package_id>/cancel', methods=['POST'])
def cancel_package(package_id):
    _owned(package_id)
    package = package_service.cancel(package_id)
    return success_response(package_service.serialize(package, detailed=True), message='Package cancelled')


@public_bp.route('/packages/<int:package_id>/transfer', methods=['POST'])
def transfer_package(package_id):
    _owned(package_id)
    package = package_service.transfer(package_id, _json().get('toPhone'))
    return success_response(package_service.serialize(package, detailed=True), message='Package transferred')


@public_bp.route('/packages/<int:package_id>/tickets', methods=['POST'])
def use_package_ticket(package_id):
    _owned(package_id)
    body = _json()
    booking = package_service.use_ticket(package_id, body.get('bookingDate'), body.get('startTime'))
    return success_response({
        'bookingId': booking.id, 'bookingCode': booking.booking_code,
        'package': package_service.serialize(package_service.get(package_id), detailed=True),
    }, message='Bonus ticket used', status_code=201)
