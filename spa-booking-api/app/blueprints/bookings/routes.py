from app.blueprints.bookings import bookings_bp
from app.extensions import db
from app.services import payment_service as PaymentService
from app.services.qr_payment_service import PaymentService as QrPaymentService
from app.services.booking_service import BookingService
from app.services.hold_service import CONFIRMED_BOOKING_STATUSES
from app.services.slot_service import SlotService
from app.services.booking_access import (
    booking_identity,
    create_payment_token,
    require_booking_access,
    require_customer_phone,
    require_payment_access,
)
from app.models.booking import Booking, BookingWriteOperation
from app.utils import success_response
from app.utils.decorators import role_required
from app.utils.errors import Forbidden, ResourceNotFound, ValidationError
from flask import request
import json
from datetime import datetime


@bookings_bp.route('/quote', methods=['POST'])
def quote_booking():
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValidationError('A JSON booking quote object is required')
    require_customer_phone(data.get('phoneNumber'), allow_admin=True)
    return success_response(BookingService.quote_booking(data))


@bookings_bp.route('', methods=['POST'])
def create_booking():
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValidationError('A JSON booking object is required')
    require_customer_phone(data.get('phoneNumber'), allow_admin=True)
    booking = BookingService.create(data)

    if booking.creation_response_json:
        payload = json.loads(booking.creation_response_json)
        if 'paymentToken' not in payload:
            payload['paymentToken'] = create_payment_token(booking)
        return success_response(
            payload,
            message='Booking created successfully', status_code=201,
        )

    therapist_assignments = [{
        'personIndex': bt.person_index,
        'therapistId': bt.therapist.id,
        'therapistName': bt.therapist.name,
        'bedId': bt.bed_id,
        'bedName': bt.bed.name if bt.bed else None
    } for bt in booking.booking_therapists]

    latest_hold = max(booking.holds, key=lambda h: h.id) if booking.holds else None
    latest_payment = max(booking.payment_attempts, key=lambda p: p.attempt_number) if booking.payment_attempts else None

    return success_response({
        'bookingId': booking.id,
        'bookingCode': booking.booking_code,
        'status': booking.status,
        'paymentMethod': PaymentService.canonical_payment_method(booking),
        'paymentStatus': PaymentService.payment_status(booking),
        'originalAmount': booking.original_amount,
        'loyaltyRank': booking.loyalty_rank,
        'discountPercent': booking.discount_percent or 0,
        'discountAmount': booking.discount_amount or 0,
        'finalAmount': booking.total_amount,
        'totalAmount': booking.total_amount,
        'currency': booking.currency,
        'therapistId': booking.therapist_id,
        'therapistName': booking.therapist.name if booking.therapist else None,
        'therapistAssignments': therapist_assignments,
        'hold': latest_hold.to_dict() if latest_hold else None,
        'payment': latest_payment.to_dict() if latest_payment else None,
        'paymentToken': create_payment_token(booking),
        'invoiceUrl': f'/bookings/{booking.id}/pay' if booking.status == 'PENDING_PAYMENT' else None,
    }, message='Booking created successfully', status_code=201)

@bookings_bp.route('', methods=['GET'])
def get_bookings():
    phone = request.args.get('phone')
    if not phone:
        raise ValidationError('phone is required for customer booking lookup')
    require_customer_phone(phone)
    filters = {
        'shop_id': request.args.get('shopId', type=int),
        'phone': phone,
        'include_linked': True,
        'status': request.args.get('status'),
        'date_from': request.args.get('dateFrom'),
        'date_to': request.args.get('dateTo'),
        'page': request.args.get('page', type=int, default=1),
        'size': request.args.get('size', type=int, default=20)
    }

    result = BookingService.get_bookings(filters)

    return success_response(result)

@bookings_bp.route('/<int:booking_id>', methods=['GET'])
def get_booking(booking_id):
    booking_identity()
    row = Booking.query.get(booking_id)
    if not row:
        raise ResourceNotFound('Booking')
    require_booking_access(row)
    booking = BookingService.get_booking(booking_id)

    return success_response(booking)


@bookings_bp.route('/<int:booking_id>/available-slots', methods=['GET'])
def get_booking_available_slots(booking_id):
    """Authorized availability check that excludes this booking's own reservation."""
    booking = _authorized_booking(booking_id)
    if booking.status not in CONFIRMED_BOOKING_STATUSES:
        raise ValidationError('Only confirmed bookings can be changed')
    duration = int((
        datetime.combine(booking.booking_date, booking.end_time)
        - datetime.combine(booking.booking_date, booking.start_time)
    ).total_seconds() // 60)
    course_ids = sorted({item.course_id for item in booking.services + booking.addons})
    result = SlotService.get_available_slots(
        shop_id=booking.shop_id,
        date=request.args.get('date') or booking.booking_date.isoformat(),
        duration=duration,
        number_of_people=booking.number_of_people,
        course_ids=','.join(str(item) for item in course_ids),
        show_therapists=booking.number_of_people == 1,
        exclude_booking_id=booking.id,
    )
    if booking.number_of_people == 1:
        eligible = [item for item in result['slots']
                    if item['availableCapacity'] >= booking.number_of_people]
        return {'success': True, 'data': eligible,
                'therapists': result['therapists'], 'message': 'Success'}, 200
    return success_response(result)

@bookings_bp.route('/<int:booking_id>', methods=['PATCH'])
def update_booking(booking_id):
    _authorized_booking(booking_id, write=True)
    data = request.get_json(silent=True)
    booking = BookingService.update(booking_id, data)
    operation = (BookingWriteOperation.query.get(data['idempotencyKey'])
                 if isinstance(data, dict) and data.get('idempotencyKey') else None)

    return success_response(json.loads(operation.response_json) if operation else {
        'bookingId': booking.id,
        'status': booking.status
    }, message='Booking updated')

@bookings_bp.route('/<int:booking_id>/cancel', methods=['PATCH'])
def cancel_booking(booking_id):
    _authorized_booking(booking_id, write=True)
    data = request.get_json(silent=True) or {}
    booking = BookingService.cancel(booking_id, data)
    operation = (BookingWriteOperation.query.get(data['idempotencyKey'])
                 if data.get('idempotencyKey') else None)

    return success_response(json.loads(operation.response_json) if operation else {
        'bookingId': booking.id,
        'status': booking.status
    }, message='Booking cancelled')

@bookings_bp.route('/<int:booking_id>/checkin', methods=['PATCH'])
@role_required('admin')
def checkin_booking(booking_id):
    booking = BookingService.checkin(booking_id)

    return success_response({
        'bookingId': booking.id,
        'status': booking.status
    }, message='Checked in successfully')

@bookings_bp.route('/<int:booking_id>/checkout', methods=['PATCH'])
@role_required('admin')
def checkout_booking(booking_id):
    booking = BookingService.checkout(booking_id)

    return success_response({
        'bookingId': booking.id,
        'status': booking.status
    }, message='Checked out successfully')


@bookings_bp.route('/<int:booking_id>/start-service', methods=['PATCH'])
@role_required('admin')
def start_service_booking(booking_id):
    booking = BookingService.start_service(booking_id)

    return success_response({
        'bookingId': booking.id,
        'status': booking.status
    }, message='Service started')


@bookings_bp.route('/<int:booking_id>/no-show', methods=['PATCH'])
@role_required('admin')
def mark_no_show_booking(booking_id):
    booking = BookingService.mark_no_show(booking_id)

    return success_response({
        'bookingId': booking.id,
        'status': booking.status
    }, message='Marked as no-show')


@bookings_bp.route('/<int:booking_id>/payment', methods=['GET'])
def get_booking_payment(booking_id):
    booking = Booking.query.get(booking_id)
    if not booking:
        raise ResourceNotFound('Booking')
    require_payment_access(booking)
    return success_response(QrPaymentService.get_invoice_and_payment(booking_id))


@bookings_bp.route('/<int:booking_id>/payment/attempts', methods=['POST'])
def create_payment_attempt(booking_id):
    booking = Booking.query.get(booking_id)
    if not booking:
        raise ResourceNotFound('Booking')
    require_payment_access(booking)
    data = request.get_json(silent=True) or {}
    payload = QrPaymentService.create_retry_attempt(
        booking_id,
        idempotency_key=data.get('idempotencyKey'),
    )
    return success_response(payload, message='Payment attempt ready')


@bookings_bp.route('/<int:booking_id>/payment/simulate', methods=['POST'])
def simulate_booking_payment(booking_id):
    booking = Booking.query.get(booking_id)
    if not booking:
        raise ResourceNotFound('Booking')
    require_payment_access(booking)
    data = request.get_json(silent=True) or {}
    payload = QrPaymentService.process_simulated_payment(
        booking_id,
        outcome=data.get('outcome', 'success'),
        amount=data.get('amount'),
        transaction_ref=data.get('transactionRef'),
        idempotency_key=data.get('idempotencyKey'),
        failure_reason=data.get('failureReason'),
    )
    return success_response(payload, message='Simulated payment processed')
@bookings_bp.route('/<int:booking_id>/bill', methods=['GET'])
def get_bill(booking_id):
    booking = _authorized_booking(booking_id, write=True)
    return success_response(PaymentService.bill(booking))


@bookings_bp.route('/<int:booking_id>/payment-quote', methods=['GET'])
def get_payment_quote(booking_id):
    booking = _authorized_booking(booking_id, write=True)
    points = request.args.get('points', default=0, type=int)
    if points < 0:
        raise ValidationError('points must be a non-negative integer')
    return success_response(PaymentService.quote(booking, points))


@bookings_bp.route('/<int:booking_id>/payments', methods=['POST'])
def create_payment(booking_id):
    identity = booking_identity()
    booking = _authorized_booking(booking_id, write=True)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError('A JSON payment is required')
    confirm_now = bool(data.pop('confirm', False))
    is_admin = identity.get('role') == 'admin'
    if confirm_now and not is_admin:
        raise Forbidden('Only staff can confirm a payment')
    actor = (identity.get('username') or 'admin') if is_admin else 'customer'
    PaymentService.create(booking.id, data, actor, confirm_now=confirm_now)
    db.session.refresh(booking)
    return success_response(
        PaymentService.bill(booking),
        message='Payment recorded' if confirm_now else 'Payment started', status_code=201,
    )


@bookings_bp.route('/<int:booking_id>/payments/check', methods=['POST'])
def check_payment(booking_id):
    """"I have transferred": ask the bank gateway once whether the money arrived, then return the bill."""
    booking = _authorized_booking(booking_id, write=True)
    sepay_service.check_now()
    db.session.refresh(booking)
    return success_response(PaymentService.bill(booking))


def _authorized_booking(booking_id, *, write=False):
    booking_identity()
    booking = Booking.query.get(booking_id)
    if not booking:
        raise ResourceNotFound('Booking')
    require_booking_access(booking, write=write)
    return booking


