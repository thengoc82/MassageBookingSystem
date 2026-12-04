from app.blueprints.admin import admin_bp
from app.services import payment_service as UnifiedPaymentService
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
        services = []
        seen_service_ids = set()
        for s in b.services:
            if s.course_id not in seen_service_ids:
                seen_service_ids.add(s.course_id)
                services.append({
                    'courseId': s.course_id,
                    'courseName': s.course.name if s.course else f'Service #{s.course_id}',
                })
        addons = []
        seen_addon_ids = set()
        for a in b.addons:
            if a.course_id not in seen_addon_ids:
                seen_addon_ids.add(a.course_id)
                addons.append({
                    'courseId': a.course_id,
                    'courseName': a.course.name if a.course else f'Addon #{a.course_id}',
                })
        open_payment = UnifiedPaymentService._open_payment(b)
        if open_payment is not None:
            amount_due = open_payment.amount
        elif b.package_id is not None or b.status in ('Cancelled', 'CANCELLED'):
            amount_due = 0
        else:
            subtotal = UnifiedPaymentService.booking_total(b)
            if subtotal > 0:
                try:
                    amount_due = UnifiedPaymentService.quote(b, 0)['amount']
                except Exception:
                    amount_due = subtotal
            else:
                amount_due = 0
        data.append({
            'bookingId': b.id,
            'bookingCode': b.booking_code,
            'shopId': b.shop_id,
            'shopName': b.shop.name if b.shop else None,
            'phoneNumber': b.phone_number,
            'customerName': UnifiedPaymentService._customer_name(b),
            'bookingDate': b.booking_date.strftime('%Y-%m-%d'),
            'startTime': b.start_time.strftime('%H:%M'),
            'endTime': b.end_time.strftime('%H:%M'),
            'numberOfPeople': b.number_of_people,
            'therapistId': b.therapist_id,
            'therapistName': b.therapist.name if b.therapist else None,
            'therapistAssignments': assignments,
            'services': services,
            'addOns': addons,
            'status': b.status,
            'originalAmount': b.original_amount if b.original_amount is not None else b.total_amount,
            'loyaltyRank': b.loyalty_rank,
            'discountPercent': b.discount_percent or 0,
            'discountAmount': b.discount_amount or 0,
            'finalAmount': b.total_amount,
            'totalAmount': b.total_amount,
            'amountDue': amount_due,
            'currency': b.currency,
            'paymentMethod': UnifiedPaymentService.canonical_payment_method(b),
            'paymentStatus': UnifiedPaymentService.payment_status(b),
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
