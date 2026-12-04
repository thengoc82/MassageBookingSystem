from app.blueprints.admin import admin_bp
from app.services.booking_service import BookingService
from app.services.qr_payment_service import PaymentService
from app.models.booking import Booking
from app.utils import success_response
from app.utils.decorators import role_required
from flask import request


@admin_bp.route('/bookings', methods=['GET'])
@role_required('admin')
def list_bookings():
    query = Booking.query

    shop_id = request.args.get('shopId', type=int)
    if shop_id:
        query = query.filter_by(shop_id=shop_id)

    status = request.args.get('status')
    if status:
        query = query.filter_by(status=status)

    phone = request.args.get('phone')
    if phone:
        query = query.filter_by(phone_number=phone)

    date_from = request.args.get('dateFrom')
    if date_from:
        query = query.filter(Booking.booking_date >= date_from)

    date_to = request.args.get('dateTo')
    if date_to:
        query = query.filter(Booking.booking_date <= date_to)

    bookings = query.order_by(Booking.booking_date.desc(), Booking.start_time).all()

    data = []
    for b in bookings:
        assignments = [{
            'personIndex': bt.person_index,
            'therapistId': bt.therapist.id,
            'therapistName': bt.therapist.name,
            'bedId': bt.bed_id,
            'bedName': bt.bed.name if bt.bed else None
        } for bt in b.booking_therapists]
        latest_payment = (
            max(b.payment_attempts, key=lambda p: p.attempt_number)
            if b.payment_attempts else None
        )
        data.append({
            'bookingId': b.id,
            'bookingCode': b.booking_code,
            'shopId': b.shop_id,
            'phoneNumber': b.phone_number,
            'bookingDate': b.booking_date.strftime('%Y-%m-%d'),
            'startTime': b.start_time.strftime('%H:%M'),
            'endTime': b.end_time.strftime('%H:%M'),
            'numberOfPeople': b.number_of_people,
            'therapistId': b.therapist_id,
            'therapistName': b.therapist.name if b.therapist else None,
            'therapistAssignments': assignments,
            'status': b.status,
            'totalAmount': b.total_amount,
            'currency': b.currency,
            'paymentStatus': latest_payment.status if latest_payment else None,
        })

    return success_response(data)


@admin_bp.route('/bookings/<int:booking_id>/cancel', methods=['PATCH'])
@role_required('admin')
def admin_cancel(booking_id):
    booking = BookingService.cancel(booking_id)

    return success_response(
        {'bookingId': booking.id, 'status': booking.status},
        message='Booking cancelled'
    )


@admin_bp.route('/bookings/<int:booking_id>/checkin', methods=['PATCH'])
@role_required('admin')
def admin_checkin(booking_id):
    booking = BookingService.checkin(booking_id)

    return success_response(
        {'bookingId': booking.id, 'status': booking.status},
        message='Checked in'
    )


@admin_bp.route('/bookings/<int:booking_id>/checkout', methods=['PATCH'])
@role_required('admin')
def admin_checkout(booking_id):
    booking = BookingService.checkout(booking_id)

    return success_response(
        {'bookingId': booking.id, 'status': booking.status},
        message='Checked out'
    )


@admin_bp.route('/bookings/<int:booking_id>/start-service', methods=['PATCH'])
@role_required('admin')
def admin_start_service(booking_id):
    booking = BookingService.start_service(booking_id)

    return success_response(
        {'bookingId': booking.id, 'status': booking.status},
        message='Service started'
    )


@admin_bp.route('/bookings/<int:booking_id>/no-show', methods=['PATCH'])
@role_required('admin')
def admin_no_show(booking_id):
    booking = BookingService.mark_no_show(booking_id)

    return success_response(
        {'bookingId': booking.id, 'status': booking.status},
        message='Marked as no-show'
    )


@admin_bp.route('/payments/analytics', methods=['GET'])
@role_required('admin')
def admin_payment_analytics():
    shop_id = request.args.get('shopId', type=int)
    return success_response(PaymentService.analytics_summary(shop_id=shop_id))
