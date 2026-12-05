"""Payments and bills for bookings.

A payment is created ``pending`` with a price snapshot, and becomes ``paid`` only when staff (or the
bank webhook) confirms the money arrived. Points are redeemed at payment; earnings post after
both payment and service completion.
"""
from datetime import datetime
import json
from urllib.parse import quote as url_quote
from uuid import UUID

from flask import current_app
from sqlalchemy.exc import IntegrityError, OperationalError

from app.extensions import db
from app.models.booking import Booking
from app.models.customer import Customer
from app.models.payment import LoyaltyEntry, Payment
from app.services import loyalty_service, pricing_service
from app.utils.errors import APIError, BusinessRuleViolation, ResourceNotFound, ValidationError

METHODS = ('cash', 'qr')
PAYABLE_STATUSES = ('CONFIRMED', 'Booked', 'CheckedIn', 'CheckedOut', 'CHECKED_IN', 'IN_SERVICE', 'COMPLETED')


def normalize_method(value):
    if value in ('cash', 'PAY_AT_COUNTER'):
        return 'cash'
    if value in ('qr', 'QR'):
        return 'qr'
    raise ValidationError('method must be cash or qr')


def api_payment_method(method):
    if method in ('cash', 'PAY_AT_COUNTER'):
        return 'PAY_AT_COUNTER'
    if method in ('qr', 'QR'):
        return 'QR'
    return None


def canonical_payment_method(booking):
    if getattr(booking, 'payment_method', None) in ('QR', 'PAY_AT_COUNTER'):
        return booking.payment_method
    open_payment = _open_payment(booking)
    if open_payment:
        return api_payment_method(open_payment.method)
    if booking.payment_attempts:
        return 'QR'
    return None


def _lock_write():
    if db.engine.dialect.name == 'sqlite':
        db.session.connection().exec_driver_sql('BEGIN IMMEDIATE')


def _conflict(error):
    db.session.rollback()
    if db.engine.dialect.name == 'sqlite' and any(
        marker in str(error.orig).lower() for marker in ('locked', 'busy')
    ):
        raise APIError('PAYMENT_CONFLICT', 'Payments are busy; please try again', 409) from error
    raise error


def _parse_points(value):
    if value is None:
        return 0
    if type(value) is not int or value < 0:
        raise ValidationError('pointsToUse must be a non-negative integer')
    return value


def _parse_key(value):
    if value is None:
        return None
    try:
        if not isinstance(value, str) or str(UUID(value)) != value:
            raise ValueError
    except ValueError:
        raise ValidationError('idempotencyKey must use canonical UUID format')
    return value


def booking_total(booking):
    return booking.total_amount if booking.total_amount is not None else pricing_service.total_for_booking(booking)


def original_subtotal(booking):
    if getattr(booking, 'original_amount', None) is not None:
        return booking.original_amount
    return booking_total(booking)


def quote(booking, points_requested=0, now=None):
    """What the customer would pay now. Pure: writes nothing."""
    now = now or datetime.utcnow()
    subtotal = original_subtotal(booking)
    if subtotal <= 0:
        raise BusinessRuleViolation('NOTHING_TO_PAY', 'This booking has no priced services to pay for')
    tier = loyalty_service.current_tier(booking.customer_id, now)
    tier_name = tier['name']
    discount_pct = tier['discountPct']
    tier_discount = pricing_service.apply_loyalty_discount(subtotal, tier=tier, now=now)['discountAmount']
    after_discount = subtotal - tier_discount
    balance = loyalty_service.point_balance(booking.customer_id, now)
    cap = loyalty_service.max_redeemable_points(after_discount)
    max_points = min(balance, cap)
    if points_requested > max_points:
        raise BusinessRuleViolation(
            'POINTS_EXCEED_LIMIT',
            f'You can use at most {max_points} Reward Points on this bill',
            details={'maxPoints': max_points, 'balance': balance, 'limit': cap},
        )
    points_discount = points_requested * loyalty_service.POINT_VALUE_VND
    amount = after_discount - points_discount
    return {
        'subtotal': subtotal,
        'tier': tier_name,
        'tierDiscountPercent': discount_pct,
        'tierDiscount': tier_discount,
        'pointsBalance': balance,
        'maxPoints': max_points,
        'pointsUsed': points_requested,
        'pointsDiscount': points_discount,
        'amount': amount,
        'willEarnRewardPoints': loyalty_service.reward_points_for(amount, tier),
        'willEarnTierPoints': amount // loyalty_service.VND_PER_TIER_POINT,
    }


def _open_payment(booking):
    return next((p for p in booking.payments if p.status in ('pending', 'paid')), None)


def _next_bill_number(now):
    prefix = f'HD{now:%Y%m%d}'
    used = Payment.query.filter(Payment.bill_number.like(f'{prefix}%')).count()
    return f'{prefix}{used + 1:04d}'


def _load_booking_locked(booking_id):
    _lock_write()
    query = Booking.query.filter_by(id=booking_id)
    if db.engine.dialect.name != 'sqlite':
        query = query.with_for_update()
    booking = query.first()
    if booking is None:
        raise ResourceNotFound('Booking')
    return booking


def create(booking_id, data, actor, confirm_now=False):
    if not isinstance(data, dict) or set(data) - {'method', 'pointsToUse', 'idempotencyKey', 'confirm'}:
        raise ValidationError('Payment contains unsupported fields')
    method = normalize_method(data.get('method'))
    points = _parse_points(data.get('pointsToUse'))
    key = _parse_key(data.get('idempotencyKey'))
    try:
        booking = _load_booking_locked(booking_id)
        if key:
            existing = Payment.query.filter_by(idempotency_key=key).first()
            if existing:
                if existing.booking_id != booking.id:
                    raise APIError('IDEMPOTENCY_CONFLICT', 'This request ID was used for a different booking', 409)
                db.session.commit()
                return existing
        if booking.status not in PAYABLE_STATUSES:
            raise BusinessRuleViolation('PAYMENT_NOT_ALLOWED', 'A cancelled booking cannot be paid')
        open_payment = _open_payment(booking)
        if (open_payment and open_payment.status == 'paid') or any(
            a.status == 'PAID' for a in booking.payment_attempts
        ):
            raise APIError('ALREADY_PAID', 'This booking is already paid', 409)
        figures = quote(booking, points)
        if open_payment:
            open_payment.status = 'cancelled'  # the customer picked another way to pay
            db.session.flush()
        if booking.total_amount is None:
            booking.total_amount = figures['subtotal']
        if not booking.payment_method:
            booking.payment_method = api_payment_method(method)
        payment = Payment(
            booking_id=booking.id, customer_id=booking.customer_id, method=method, status='pending',
            subtotal=figures['subtotal'], tier_name=figures['tier'], tier_discount=figures['tierDiscount'],
            points_used=points, points_discount=figures['pointsDiscount'], amount=figures['amount'],
            reference=booking.booking_code, idempotency_key=key,
        )
        db.session.add(payment)
        db.session.flush()
        if confirm_now:
            _mark_paid(payment, booking, actor)
        db.session.commit()
        return payment
    except OperationalError as error:
        _conflict(error)
    except IntegrityError as error:
        db.session.rollback()
        raise APIError('PAYMENT_CONFLICT', 'Another payment for this booking was just created', 409) from error
    except Exception:
        db.session.rollback()
        raise


def collect_cash(booking_id, actor, idempotency_key=None):
    """Record cash received at the counter by staff without changing booking.status."""
    key = _parse_key(idempotency_key)
    try:
        booking = _load_booking_locked(booking_id)
        if key:
            existing = Payment.query.filter_by(idempotency_key=key).first()
            if existing:
                if existing.booking_id != booking.id:
                    raise APIError('IDEMPOTENCY_CONFLICT', 'This request ID was used for a different booking', 409)
                db.session.commit()
                return existing
        if booking.status not in PAYABLE_STATUSES:
            raise BusinessRuleViolation('PAYMENT_NOT_ALLOWED', 'This booking is not eligible for payment collection')
        open_payment = _open_payment(booking)
        if (open_payment and open_payment.status == 'paid') or any(
            a.status == 'PAID' for a in booking.payment_attempts
        ):
            raise APIError('ALREADY_PAID', 'This booking is already paid', 409)
        if getattr(booking, 'payment_method', None) == 'QR':
            raise BusinessRuleViolation('PAYMENT_METHOD_MISMATCH', 'QR bookings cannot be collected as cash')
        figures = quote(booking, 0)
        if open_payment:
            open_payment.status = 'cancelled'
            db.session.flush()
        if booking.total_amount is None:
            booking.total_amount = figures['subtotal']
        booking.payment_method = 'PAY_AT_COUNTER'
        payment = Payment(
            booking_id=booking.id, customer_id=booking.customer_id, method='cash', status='pending',
            subtotal=figures['subtotal'], tier_name=figures['tier'], tier_discount=figures['tierDiscount'],
            points_used=0, points_discount=0, amount=figures['amount'],
            reference=booking.booking_code, idempotency_key=key,
        )
        db.session.add(payment)
        db.session.flush()
        _mark_paid(payment, booking, str(actor))
        db.session.commit()
        return payment
    except OperationalError as error:
        _conflict(error)
    except IntegrityError as error:
        db.session.rollback()
        raise APIError('PAYMENT_CONFLICT', 'Another payment for this booking was just created', 409) from error
    except Exception:
        db.session.rollback()
        raise


def _mark_paid(payment, booking, actor, now=None):
    now = now or datetime.utcnow()
    if booking.status not in PAYABLE_STATUSES:
        raise BusinessRuleViolation('PAYMENT_NOT_ALLOWED', 'A cancelled booking cannot be paid')
    if payment.subtotal != original_subtotal(booking):
        raise APIError('PRICE_CHANGED', 'The booking price changed after this payment was created; start a new payment', 409)
    customer = db.session.get(Customer, payment.customer_id)
    loyalty_service.redeem(customer.id, payment, payment.points_used, now)
    payment.status = 'paid'
    payment.paid_at = now
    payment.confirmed_by = actor
    payment.bill_number = _next_bill_number(now)
    db.session.flush()
    if booking.status in ('COMPLETED', 'CheckedOut'):
        loyalty_service.earn(customer, payment, now)


def confirm(payment_id, actor):
    try:
        _lock_write()
        payment = db.session.get(Payment, payment_id)
        if payment is None:
            raise ResourceNotFound('Payment')
        if payment.status == 'paid':
            db.session.commit()
            return payment
        if payment.status != 'pending':
            raise APIError('INVALID_PAYMENT_STATUS', f'A {payment.status} payment cannot be confirmed', 409)
        _mark_paid(payment, payment.booking, actor)
        db.session.commit()
        return payment
    except OperationalError as error:
        _conflict(error)
    except Exception:
        db.session.rollback()
        raise


def confirm_by_reference(reference, amount, actor='webhook'):
    """Simulated bank notification: money arrived with this transfer content and amount."""
    if not isinstance(reference, str) or type(amount) is not int:
        raise ValidationError('reference and an integer amount are required')
    payment = Payment.query.filter(
        Payment.reference == reference.strip().upper(), Payment.status == 'pending',
        Payment.method == 'qr',
    ).first()
    if payment is None:
        paid = Payment.query.filter_by(reference=reference.strip().upper(), status='paid').first()
        if paid is not None and paid.amount == amount:
            return paid
        raise ResourceNotFound('Pending payment')
    if payment.amount != amount:
        raise BusinessRuleViolation(
            'AMOUNT_MISMATCH', 'The transferred amount does not match the bill',
            details={'expected': payment.amount})
    return confirm(payment.id, actor)


def on_booking_cancelled(booking_id):
    """A cancelled booking releases an unpaid payment and refunds a paid one in full."""
    try:
        _lock_write()
        booking = db.session.get(Booking, booking_id)
        if booking is None or booking.status not in ('Cancelled', 'CANCELLED'):
            db.session.rollback()
            return None
        payment = _open_payment(booking)
        if payment is None:
            db.session.rollback()
            return None
        now = datetime.utcnow()
        if payment.status == 'pending':
            payment.status = 'cancelled'
        else:
            payment.status = 'refunded'
            payment.refunded_at = now
            loyalty_service.reverse(db.session.get(Customer, payment.customer_id), payment, now)
        db.session.commit()
        return payment
    except OperationalError as error:
        _conflict(error)
    except Exception:
        db.session.rollback()
        raise


def _qr_url(payment):
    cfg = current_app.config
    account = str(cfg.get('SEPAY_ACCOUNT_NUMBER') or cfg['PAYMENT_BANK_ACCOUNT'])
    sepay_bank = str(cfg.get('SEPAY_BANK_CODE') or '')
    if cfg.get('PAYMENT_PROVIDER', 'sepay') == 'sepay' and sepay_bank:
        qr_bank = str(cfg.get('PAYMENT_BANK_BIN', '970436')) if sepay_bank == '0000000001' else sepay_bank
        return (
            f"https://qr.sepay.vn/img?acc={url_quote(account)}"
            f"&bank={url_quote(qr_bank)}"
            f"&amount={payment.amount}&des={url_quote(payment.reference)}"
        )
    return (
        f"https://img.vietqr.io/image/{cfg['PAYMENT_BANK_BIN']}-{account}-compact2.png"
        f"?amount={payment.amount}&addInfo={url_quote(payment.reference)}"
        f"&accountName={url_quote(cfg['PAYMENT_BANK_HOLDER'])}"
    )


def serialize_payment(payment):
    cfg = current_app.config
    result = {
        'paymentId': payment.id,
        'method': payment.method,
        'paymentMethod': api_payment_method(payment.method),
        'status': payment.status,
        'amount': payment.amount,
        'reference': payment.reference,
        'billNumber': payment.bill_number,
        'confirmedBy': payment.confirmed_by,
        'paidAt': payment.paid_at.isoformat() if payment.paid_at else None,
        'refundedAt': payment.refunded_at.isoformat() if payment.refunded_at else None,
    }
    if payment.status == 'pending' and payment.method == 'qr':
        result['bank'] = {
            'bankName': cfg['PAYMENT_BANK_NAME'],
            'accountNumber': cfg['PAYMENT_BANK_ACCOUNT'],
            'accountHolder': cfg['PAYMENT_BANK_HOLDER'],
            'transferContent': payment.reference,
            'amount': payment.amount,
            'qrImageUrl': _qr_url(payment),
        }
    return result


def _customer_name(booking):
    if booking.preferences_json:
        try:
            prefs = json.loads(booking.preferences_json)
            if isinstance(prefs, dict) and prefs.get('customerName'):
                return str(prefs['customerName'])
        except (TypeError, json.JSONDecodeError):
            pass
    if booking.customer and getattr(booking.customer, 'name', None):
        return booking.customer.name
    return booking.phone_number


def payment_status(booking):
    """unpaid / pending / paid / refunded, from the booking's payments or payment_attempts."""
    if booking.package_id is not None:
        return 'package'
    payments = booking.payments
    open_payment = next((p for p in payments if p.status in ('pending', 'paid')), None)
    if open_payment:
        return open_payment.status
    if any(p.status == 'refunded' for p in payments):
        return 'refunded'
    attempts = getattr(booking, 'payment_attempts', None) or []
    if attempts:
        latest = max(attempts, key=lambda a: a.attempt_number)
        if latest.status == 'PAID':
            return 'paid'
        if latest.status == 'PENDING':
            return 'pending'
        if latest.status in ('REFUNDED', 'REFUND_PENDING'):
            return 'refunded'
    return 'unpaid'


def bill(booking):
    """The bill for a booking: provisional until paid, a receipt afterwards."""
    payments = booking.payments
    payment = (_open_payment(booking)
               or next((p for p in reversed(payments) if p.status == 'refunded'), None))
    paid_attempt = None
    if payment is None:
        attempts = getattr(booking, 'payment_attempts', None) or []
        paid_attempt = next((a for a in reversed(attempts) if a.status == 'PAID'), None)
    lines = pricing_service.lines_for_booking(booking)
    if payment is not None:
        money = {
            'subtotal': payment.subtotal, 'tier': payment.tier_name, 'tierDiscount': payment.tier_discount,
            'pointsUsed': payment.points_used, 'pointsDiscount': payment.points_discount, 'amount': payment.amount,
        }
    elif booking.status in ('Cancelled', 'CANCELLED') or booking.package_id is not None:
        # A package visit was prepaid with the package, so there is nothing to charge.
        money = {'subtotal': original_subtotal(booking), 'tier': booking.loyalty_rank, 'tierDiscount': booking.discount_amount or 0,
                 'pointsUsed': 0, 'pointsDiscount': 0, 'amount': 0}
    else:
        figures = quote(booking, 0)
        money = {k: figures[v] for k, v in (
            ('subtotal', 'subtotal'), ('tier', 'tier'), ('tierDiscount', 'tierDiscount'),
            ('pointsUsed', 'pointsUsed'), ('pointsDiscount', 'pointsDiscount'), ('amount', 'amount'))}
    status = payment_status(booking)
    earned = None
    if payment is not None and payment.status == 'paid':
        entry = LoyaltyEntry.query.filter_by(payment_id=payment.id, kind='earn').first()
        if entry is not None:
            earned = {'rewardPoints': entry.reward_points,
                      'tierPoints': entry.spend // loyalty_service.VND_PER_TIER_POINT}
    elif paid_attempt is not None:
        entry = LoyaltyEntry.query.filter_by(payment_attempt_id=paid_attempt.id, kind='earn').first()
        if entry is not None:
            earned = {'rewardPoints': entry.reward_points,
                      'tierPoints': entry.spend // loyalty_service.VND_PER_TIER_POINT}
    method = payment.method if payment else ('qr' if paid_attempt else None)
    paid_at = (
        payment.paid_at.isoformat() if payment and payment.paid_at
        else (paid_attempt.processed_at.isoformat() if paid_attempt and paid_attempt.processed_at else None)
    )
    return {
        'status': status,
        'provisional': status not in ('paid', 'package'),
        'billNumber': payment.bill_number if payment else (paid_attempt.transaction_ref if paid_attempt else None),
        'booking': {
            'bookingId': booking.id,
            'bookingCode': booking.booking_code,
            'status': booking.status,
            'bookingDate': booking.booking_date.isoformat(),
            'startTime': booking.start_time.strftime('%H:%M'),
            'endTime': booking.end_time.strftime('%H:%M'),
            'numberOfPeople': booking.number_of_people,
            'phoneNumber': booking.phone_number,
            'customerName': _customer_name(booking),
            'shopName': booking.shop.name if booking.shop else None,
            'shopAddress': booking.shop.address if booking.shop else None,
        },
        'lines': lines,
        **money,
        'method': method,
        'paymentMethod': canonical_payment_method(booking),
        'paidAt': paid_at,
        'earned': earned,
        'payment': serialize_payment(payment) if payment else None,
    }
