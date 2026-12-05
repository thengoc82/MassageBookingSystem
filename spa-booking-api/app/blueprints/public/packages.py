from flask import request

from app.blueprints.public import public_bp
from app.extensions import db
from app.services import package_service, profile_service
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


@public_bp.route('/packages/plans/<int:plan_id>/preview', methods=['GET'])
def preview_weekly_package_schedule(plan_id):
    from app.models.package_plan import PackagePlan
    from app.services import weekly_package_service
    plan = db.session.get(PackagePlan, plan_id)
    if plan is None or not plan.is_active:
        raise ResourceNotFound('Package plan')
    phone = request.args.get('phone')
    return success_response(weekly_package_service.preview_schedule(
        plan,
        request.args.get('startDate'),
        shop_id=request.args.get('shopId', type=int),
        course_id=request.args.get('courseId', type=int),
        phone_number=canonical_phone(phone) if phone else None,
        slot_time_str=request.args.get('slotTime'),
        fixed_weekday=request.args.get('weekday', type=int),
    ))


def _active_plan(plan_id):
    from app.models.package_plan import PackagePlan
    plan = db.session.get(PackagePlan, plan_id)
    if plan is None or not plan.is_active:
        raise ResourceNotFound('Package plan')
    return plan


@public_bp.route('/packages/plans/<int:plan_id>/addons', methods=['GET'])
def package_plan_addons(plan_id):
    plan = _active_plan(plan_id)
    shop_id, course_id = request.args.get('shopId', type=int), request.args.get('courseId', type=int)
    if shop_id is None or course_id is None:
        raise ValidationError('shopId and courseId are required')
    return success_response(package_service.available_addons(plan, shop_id, course_id))


@public_bp.route('/packages/plans/<int:plan_id>/quote', methods=['GET'])
def package_plan_quote(plan_id):
    plan = _active_plan(plan_id)
    shop_id, course_id = request.args.get('shopId', type=int), request.args.get('courseId', type=int)
    if shop_id is None or course_id is None:
        raise ValidationError('shopId and courseId are required')
    raw = request.args.get('addOnIds', '')
    try:
        ids = [int(part) for part in raw.split(',') if part.strip()]
    except ValueError:
        raise ValidationError('addOnIds must be comma-separated integers')
    return success_response(package_service.quote(plan, shop_id, course_id, ids))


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


@public_bp.route('/packages/<int:package_id>/hold-eligibility', methods=['GET'])
def hold_package_eligibility(package_id):
    _owned(package_id)
    from_date = request.args.get('fromDate')
    days = request.args.get('days', type=int)
    return success_response(package_service.check_hold_eligibility(package_id, from_date=from_date, days=days))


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


@public_bp.route('/packages/<int:package_id>/makeup', methods=['POST'])
def book_package_makeup(package_id):
    from app.services import weekly_package_service
    package, _ = _owned(package_id)
    body = _json()
    booking = weekly_package_service.book_makeup_session(
        package, body.get('bookingDate'), body.get('startTime')
    )
    return success_response({
        'bookingId': booking.id, 'bookingCode': booking.booking_code,
        'package': package_service.serialize(package_service.get(package_id), detailed=True),
    }, message='Makeup session booked', status_code=201)


@public_bp.route('/packages/<int:package_id>/payment', methods=['GET'])
def get_package_payment(package_id):
    _owned(package_id)
    return success_response(package_service.get_payment_invoice(package_id))


@public_bp.route('/packages/<int:package_id>/payment/attempts', methods=['POST'])
def create_package_payment_attempt(package_id):
    _owned(package_id)
    body = request.get_json(silent=True) or {}
    return success_response(
        package_service.create_qr_attempt(package_id, idempotency_key=body.get('idempotencyKey')),
        message='Payment attempt ready',
    )


@public_bp.route('/packages/<int:package_id>/payment/simulate', methods=['POST'])
def simulate_package_payment(package_id):
    _owned(package_id)
    body = request.get_json(silent=True) or {}
    payload = package_service.simulate_qr_payment(
        package_id,
        outcome=body.get('outcome', 'success'),
        amount=body.get('amount'),
        transaction_ref=body.get('transactionRef'),
        idempotency_key=body.get('idempotencyKey'),
        failure_reason=body.get('failureReason'),
    )
    return success_response(payload, message='Simulated payment processed')
