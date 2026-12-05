from datetime import timezone

from app.models.booking import Booking
from app.models.package import MembershipPackage
from app.services import package_service
from app.services import payment_service as PaymentService
from app.services import profile_service
from app.utils.errors import ResourceNotFound


def _iso_utc(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _booking_invoice(booking):
    bill = PaymentService.bill(booking)
    booking_info = bill['booking']
    invoice_number = bill.get('billNumber') or booking.booking_code
    return {
        'invoiceNumber': invoice_number,
        'kind': 'booking',
        'referenceCode': booking.booking_code,
        'bookingId': booking.id,
        'packageId': None,
        'date': bill.get('paidAt') or _iso_utc(booking.created_at),
        'shopName': booking_info.get('shopName'),
        'services': [line['name'] for line in bill.get('lines', []) if line.get('name')],
        'subtotal': bill.get('subtotal', 0),
        'tierDiscount': bill.get('tierDiscount', 0),
        'pointsUsed': bill.get('pointsUsed', 0),
        'pointsDiscount': bill.get('pointsDiscount', 0),
        'amount': bill.get('amount', 0),
        'paymentMethod': bill.get('method') or PaymentService.canonical_payment_method(booking),
        'paymentStatus': bill.get('status'),
        'provisional': bool(bill.get('provisional')),
    }


def _package_invoice(package):
    pkg = package_service.serialize(package)
    payment = pkg.get('payment') or {}
    attempt = pkg.get('paymentAttempt') or {}
    invoice_number = payment.get('billNumber') or attempt.get('transactionRef') or pkg['code']
    course_name = pkg.get('courseName')
    service_label = f"{pkg['planName']} ({course_name})" if course_name else pkg['planName']
    if pkg.get('paid'):
        status = 'paid'
    elif pkg.get('status') == 'cancelled':
        status = 'cancelled'
    else:
        status = 'pending'
    return {
        'invoiceNumber': invoice_number,
        'kind': 'package',
        'referenceCode': pkg['code'],
        'bookingId': None,
        'packageId': pkg['packageId'],
        'date': pkg.get('paidAt') or pkg.get('createdAt'),
        'shopName': pkg.get('shopName'),
        'services': [service_label],
        'subtotal': pkg.get('price', 0),
        'tierDiscount': 0,
        'pointsUsed': 0,
        'pointsDiscount': 0,
        'amount': pkg.get('price', 0),
        'paymentMethod': pkg.get('paymentMethod'),
        'paymentStatus': status,
        'provisional': not bool(pkg.get('paid')),
    }


def list_for_phone(phone):
    phones = profile_service.profile_phones(phone)
    bookings = Booking.query.filter(Booking.phone_number.in_(phones)).all()
    packages = MembershipPackage.query.filter(MembershipPackage.phone_number.in_(phones)).all()
    items = [_booking_invoice(b) for b in bookings] + [_package_invoice(p) for p in packages]
    items.sort(key=lambda item: item.get('date') or '', reverse=True)
    return items


def get_by_reference(phone, invoice_ref):
    needle = (invoice_ref or '').strip().upper()
    if not needle:
        raise ResourceNotFound('Invoice')
    for item in list_for_phone(phone):
        if (item.get('invoiceNumber') or '').upper() == needle or (item.get('referenceCode') or '').upper() == needle:
            return item
    raise ResourceNotFound('Invoice')
