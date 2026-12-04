"""Membership packages: prepaid blocks of daily 60-minute massages at a fixed time.

A package is bought ``pending`` and becomes ``active`` when an admin confirms the money arrived.
Each covered day is a real Booking (``package_kind = 'daily'``) created a couple of weeks ahead, so
beds, therapists and the customer's own diary are protected by the normal booking rules. Bonus
tickets are extra one-off visits (``package_kind = 'ticket'``) that expire with the package.

Rules: a day cancelled at least 2 hours ahead goes back to the end of the term; a late cancel or a
no-show uses the day. Cancelling the package refunds what is paid minus used days at the package's
per-day price. A package can be held for up to 60 days in total and transferred once.
"""
import json
import secrets
import uuid
from datetime import date, datetime, timedelta
from urllib.parse import quote as url_quote

from flask import current_app
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.booking import Booking
from app.models.course import Course
from app.models.package import MembershipPackage
from app.models.package_plan import PackagePlan
from app.models.shop import Shop
from app.services.booking_access import canonical_phone
from app.services.customer_service import CustomerService
from app.utils.booking_clock import booking_now
from app.utils.errors import APIError, BusinessRuleViolation, ResourceNotFound, ValidationError

BASE_DAY_PRICE = 300000
SESSION_MINUTES = 60
FREE_CANCEL_WINDOW = timedelta(hours=2)
MAX_HOLD_DAYS = 60
MAX_TRANSFERS = 1
MATERIALIZE_AHEAD_DAYS = 14
METHODS = ('cash', 'qr', 'bank_transfer')
# plan length in days -> member discount percent and bonus tickets
PLANS = {
    30: {'discountPercent': 20, 'bonusTickets': 1},
    90: {'discountPercent': 25, 'bonusTickets': 5},
    180: {'discountPercent': 30, 'bonusTickets': 15},
    365: {'discountPercent': 35, 'bonusTickets': 40},
}
_NAMESPACE = uuid.UUID('6f1c0c2e-5a77-4d52-9f0e-3b1d3d0c9a11')


def _ensure_plans():
    """Support fresh create_all test databases; deployed databases get these rows in the migration."""
    if PackagePlan.query.first() is None:
        for days, terms in PLANS.items():
            db.session.add(PackagePlan(
                name=f'{days}-day package', days=days, base_day_price=BASE_DAY_PRICE,
                discount_percent=terms['discountPercent'], bonus_tickets=terms['bonusTickets'],
                price=BASE_DAY_PRICE * days * (100 - terms['discountPercent']) // 100,
            ))
        db.session.commit()


def _plan_dict(plan):
    return {
        'planId': plan.id, 'name': plan.name, 'description': plan.description,
        'days': plan.days, 'discountPercent': plan.discount_percent,
        'bonusTickets': plan.bonus_tickets, 'baseDayPrice': plan.base_day_price,
        'price': plan.price, 'dayPrice': plan.price // plan.days,
        'sessionMinutes': plan.session_minutes, 'isActive': plan.is_active,
    }


def all_plans():
    _ensure_plans()
    return [_plan_dict(p) for p in PackagePlan.query.order_by(PackagePlan.days).all()]


def plan_price(days):
    _ensure_plans()
    plan = PackagePlan.query.filter_by(days=days, is_active=True).first()
    if plan is None:
        raise ValidationError('This package plan is unavailable')
    return plan.price


def plans():
    return [p for p in all_plans() if p['isActive']]


def save_plan(data, plan_id=None):
    if not isinstance(data, dict):
        raise ValidationError('A JSON package plan is required')
    allowed = {'name', 'description', 'days', 'baseDayPrice', 'discountPercent', 'price',
               'bonusTickets', 'isActive'}
    if set(data) - allowed:
        raise ValidationError('Package plan contains unsupported fields')
    _ensure_plans()
    plan = db.session.get(PackagePlan, plan_id) if plan_id is not None else PackagePlan()
    if plan_id is not None and plan is None:
        raise ResourceNotFound('Package plan')
    if not data and plan_id is None:
        raise ValidationError('Package plan fields are required')
    values = {
        'name': data.get('name', plan.name), 'description': data.get('description', plan.description or ''),
        'days': data.get('days', plan.days), 'baseDayPrice': data.get('baseDayPrice', plan.base_day_price),
        'discountPercent': data.get('discountPercent', plan.discount_percent),
        'price': data.get('price', plan.price), 'bonusTickets': data.get('bonusTickets', plan.bonus_tickets),
        'isActive': data.get('isActive', plan.is_active if plan_id is not None else True),
    }
    if not isinstance(values['name'], str) or not values['name'].strip() or len(values['name']) > 100:
        raise ValidationError('name must be 1–100 characters')
    if not isinstance(values['description'], str) or len(values['description']) > 500:
        raise ValidationError('description must be at most 500 characters')
    for key in ('days', 'baseDayPrice', 'discountPercent', 'price', 'bonusTickets'):
        if type(values[key]) is not int or values[key] < 0:
            raise ValidationError(f'{key} must be a non-negative integer')
    if values['days'] == 0 or values['discountPercent'] > 100 or type(values['isActive']) is not bool:
        raise ValidationError('Invalid package plan terms')
    duplicate = PackagePlan.query.filter_by(days=values['days']).first()
    if duplicate is not None and duplicate.id != plan_id:
        raise APIError('PLAN_DAYS_EXISTS', 'A plan for this duration already exists', 409)
    plan.name = values['name'].strip()
    plan.description = values['description'].strip()
    plan.days = values['days']
    plan.base_day_price = values['baseDayPrice']
    plan.discount_percent = values['discountPercent']
    plan.price = values['price']
    plan.bonus_tickets = values['bonusTickets']
    plan.is_active = values['isActive']
    db.session.add(plan)
    db.session.commit()
    return _plan_dict(plan)


def _today():
    return booking_now().date()


def _skips(package):
    return {date.fromisoformat(d) for d in json.loads(package.skip_dates_json or '[]')}


def _term_end(start, days, skips):
    """The date of the last covered session: skipped days do not count towards the plan length."""
    day, counted = start, 0
    while True:
        if day not in skips:
            counted += 1
            if counted == days:
                return day
        day += timedelta(days=1)


def _set_skips(package, skips):
    package.skip_dates_json = json.dumps(sorted(d.isoformat() for d in skips))
    package.end_date = _term_end(package.start_date, package.plan_days, skips)


def covered_dates(package):
    skips, out, day = _skips(package), [], package.start_date
    while day <= package.end_date:
        if day not in skips:
            out.append(day)
        day += timedelta(days=1)
    return out


def _daily(package):
    return Booking.query.filter_by(package_id=package.id, package_kind='daily')


def used_days(package):
    """Daily sessions that were consumed: attended, no-show (day passed) or cancelled late.

    Future booked days are not used yet, and bonus tickets are gifts that never count.
    """
    today = _today()
    return sum(1 for b in _daily(package).all() if (
        b.status in ('CheckedIn', 'CheckedOut')
        or (b.status == 'Booked' and b.booking_date < today)
        or (b.status == 'Cancelled' and b.late_cancel)))


def per_day_price(package):
    return package.price // package.plan_days


def refund_due(package):
    if package.paid_at is None:
        return 0
    return max(0, package.price - used_days(package) * per_day_price(package))


def _lock_write():
    if db.engine.dialect.name == 'sqlite':
        db.session.connection().exec_driver_sql('BEGIN IMMEDIATE')


def get(package_id):
    package = db.session.get(MembershipPackage, package_id)
    if package is None:
        raise ResourceNotFound('Package')
    return package


def _new_code():
    return f"PK{datetime.utcnow():%Y%m%d}{secrets.randbelow(10000):04d}"


def effective_status(package):
    if package.status == 'active' and _today() > package.end_date:
        return 'completed'
    return package.status


def serialize(package, detailed=False):
    cfg = current_app.config
    course = db.session.get(Course, package.course_id)
    used = used_days(package)
    result = {
        'packageId': package.id, 'code': package.code, 'phoneNumber': package.phone_number,
        'planId': package.plan_id,
        'shopId': package.shop_id, 'courseId': package.course_id,
        'courseName': course.name if course else None,
        'planDays': package.plan_days, 'slotTime': package.slot_time.strftime('%H:%M'),
        'therapistId': package.therapist_id, 'therapistGender': package.therapist_gender,
        'startDate': package.start_date.isoformat(), 'endDate': package.end_date.isoformat(),
        'baseDayPrice': package.base_day_price, 'discountPercent': package.discount_percent,
        'price': package.price, 'dayPrice': per_day_price(package), 'status': effective_status(package),
        'paid': package.paid_at is not None, 'paymentMethod': package.payment_method,
        'paidAt': package.paid_at.isoformat() if package.paid_at else None,
        'bonusTicketsTotal': package.bonus_tickets_total,
        'bonusTicketsLeft': package.bonus_tickets_total - package.bonus_tickets_used,
        'holdDaysUsed': package.hold_days_used, 'holdDaysLeft': MAX_HOLD_DAYS - package.hold_days_used,
        'transferCount': package.transfer_count, 'canTransfer': package.transfer_count < MAX_TRANSFERS,
        'usedDays': used, 'remainingDays': max(0, package.plan_days - used),
        'refundAmount': package.refund_amount,
        'skippedDates': sorted(d.isoformat() for d in _skips(package)),
    }
    if package.status in ('pending', 'active'):
        result['refundIfCancelledNow'] = refund_due(package)
    if package.status == 'pending' and package.payment_method in ('qr', 'bank_transfer'):
        result['bank'] = {
            'bankName': cfg['PAYMENT_BANK_NAME'], 'accountNumber': cfg['PAYMENT_BANK_ACCOUNT'],
            'accountHolder': cfg['PAYMENT_BANK_HOLDER'], 'transferContent': package.code, 'amount': package.price,
        }
        if package.payment_method == 'qr':
            result['bank']['qrImageUrl'] = (
                f"https://img.vietqr.io/image/{cfg['PAYMENT_BANK_BIN']}-{cfg['PAYMENT_BANK_ACCOUNT']}-compact2.png"
                f"?amount={package.price}&addInfo={url_quote(package.code)}"
                f"&accountName={url_quote(cfg['PAYMENT_BANK_HOLDER'])}"
            )
    if detailed:
        result['bookings'] = [{
            'bookingId': b.id, 'bookingCode': b.booking_code, 'bookingDate': b.booking_date.isoformat(),
            'startTime': b.start_time.strftime('%H:%M'), 'status': b.status, 'kind': b.package_kind,
            'lateCancel': bool(b.late_cancel),
        } for b in Booking.query.filter_by(package_id=package.id).order_by(Booking.booking_date).all()]
    return result


def _sixty_minute_option(course):
    return next((o for o in course.get_bookable_durations() if o['duration'] == SESSION_MINUTES), None)


def _booking_data(package, day, kind, start_time=None):
    option = _sixty_minute_option(db.session.get(Course, package.course_id)) or {}
    data = {
        'phoneNumber': package.phone_number, 'shopId': package.shop_id,
        'bookingDate': day.isoformat(), 'startTime': start_time or package.slot_time.strftime('%H:%M'),
        'duration': SESSION_MINUTES, 'numberOfPeople': 1, 'courseId': package.course_id,
        'selectedCourses': [{'courseId': package.course_id, 'duration': SESSION_MINUTES,
                             'price': option.get('price', 0)}],
        'idempotencyKey': str(uuid.uuid5(_NAMESPACE, f'{package.id}:{kind}:{day.isoformat()}:{package.phone_number}')),
    }
    if kind == 'daily' and package.therapist_id:
        data.update(therapistPreferenceType='specific', therapistPreferenceValue=package.therapist_id)
    elif kind == 'daily' and package.therapist_gender:
        data.update(therapistPreferenceType='gender', therapistPreferenceValue=package.therapist_gender)
    return data


def _create_covered_booking(package, day, kind, start_time=None):
    from app.services.booking_service import BookingService
    booking = BookingService.create(_booking_data(package, day, kind, start_time))
    booking.package_id = package.id
    booking.package_kind = kind
    booking.total_amount = 0  # paid for by the package
    booking.created_by = 'package'
    db.session.commit()
    return booking


def materialize(package_id):
    """Book the covered days of the next two weeks. Returns the days that could not be booked."""
    package = get(package_id)
    if package.status != 'active':
        return {'created': 0, 'conflicts': []}
    today = _today()
    horizon = today + timedelta(days=MATERIALIZE_AHEAD_DAYS)
    booked = {b.booking_date for b in _daily(package).all()}
    created, conflicts = 0, []
    for day in covered_dates(package):
        if day < today or day > horizon or day in booked:
            continue
        try:
            _create_covered_booking(package, day, 'daily')
            created += 1
        except APIError as error:
            db.session.rollback()
            conflicts.append({'date': day.isoformat(), 'code': error.code, 'message': error.message})
    return {'created': created, 'conflicts': conflicts}


def create(data, *, actor_phone=None):
    """Buy a package. ``actor_phone`` pins the buyer to a verified customer; admins pass None."""
    if not isinstance(data, dict):
        raise ValidationError('A JSON package is required')
    phone = canonical_phone(data.get('phoneNumber'))
    if actor_phone is not None and phone != actor_phone:
        raise APIError('FORBIDDEN', 'You can only buy a package for your own phone number', 403)
    days = data.get('planDays')
    _ensure_plans()
    plan = PackagePlan.query.filter_by(days=days, is_active=True).first()
    if plan is None:
        raise ValidationError('planDays must identify an active package plan')
    method = data.get('method')
    if method not in METHODS:
        raise ValidationError(f'method must be one of {", ".join(METHODS)}')
    shop_id, course_id = data.get('shopId'), data.get('courseId')
    if type(shop_id) is not int or type(course_id) is not int:
        raise ValidationError('shopId and courseId must be integers')
    try:
        slot = datetime.strptime(data.get('slotTime') or '', '%H:%M').time()
        start = date.fromisoformat(data.get('startDate') or '')
    except (TypeError, ValueError):
        raise ValidationError('slotTime must be HH:MM and startDate must be YYYY-MM-DD')
    if start < _today():
        raise ValidationError('startDate cannot be in the past')
    therapist_id, gender = data.get('therapistId'), data.get('therapistGender')
    if gender not in (None, 'Male', 'Female'):
        raise ValidationError('Invalid therapist gender')
    if therapist_id is not None and type(therapist_id) is not int:
        raise ValidationError('therapistId must be an integer')
    course = db.session.get(Course, course_id)
    if course is None or _sixty_minute_option(course) is None:
        raise ValidationError(f'courseId must be a course with a {SESSION_MINUTES}-minute option')

    try:
        _lock_write()
        shop = db.session.get(Shop, shop_id)
        if shop is None:
            raise ResourceNotFound('Shop')
        end_of_session = (datetime.combine(start, slot) + timedelta(minutes=SESSION_MINUTES)).time()
        if shop.status != 'Open' or slot < shop.open_time or end_of_session > shop.close_time:
            raise BusinessRuleViolation('SHOP_CLOSED', 'The shop is not open at that time of day')
        if not CustomerService.check_eligibility(phone, lock=True)['isEligible']:
            raise BusinessRuleViolation('CUSTOMER_BLOCKED', 'Customer on NG List')
        customer = CustomerService.find_or_create(phone)
        package = MembershipPackage(
            code=_new_code(), customer_id=customer.id, plan_id=plan.id, phone_number=phone, shop_id=shop_id, course_id=course_id,
            plan_days=days, slot_time=slot, therapist_id=therapist_id, therapist_gender=gender,
            start_date=start, end_date=start + timedelta(days=days - 1), base_day_price=plan.base_day_price,
            discount_percent=plan.discount_percent, price=plan.price, status='pending',
            bonus_tickets_total=plan.bonus_tickets, payment_method=method, skip_dates_json='[]',
        )
        db.session.add(package)
        db.session.commit()
        return package
    except IntegrityError:
        db.session.rollback()
        raise APIError('PACKAGE_CONFLICT', 'Could not allocate a package code; please try again', 409)
    except Exception:
        db.session.rollback()
        raise


def confirm(package_id, actor):
    """Admin confirms the money arrived: the package starts and its first days are booked."""
    package = get(package_id)
    if package.status == 'active':
        return package
    if package.status != 'pending':
        raise APIError('INVALID_PACKAGE_STATUS', f'A {package.status} package cannot be confirmed', 409)
    if package.start_date < _today():
        # Paid late: the term starts today instead of in the past.
        package.start_date = _today()
        package.end_date = _term_end(package.start_date, package.plan_days, _skips(package))
    package.status = 'active'
    package.paid_at = datetime.utcnow()
    package.confirmed_by = actor
    db.session.commit()
    materialize(package.id)
    return get(package_id)


def update_pending(package_id, data):
    """Reschedule an unsold/unpaid purchase; active visits retain their original reservation."""
    if not isinstance(data, dict) or not data or set(data) - {'slotTime', 'startDate', 'shopId', 'courseId'}:
        raise ValidationError('Only slotTime, startDate, shopId and courseId can be edited')
    _lock_write()
    query = MembershipPackage.query.filter_by(id=package_id)
    if db.engine.dialect.name != 'sqlite':
        query = query.with_for_update()
    package = query.first()
    if package is None:
        raise ResourceNotFound('Package')
    if package.status != 'pending':
        raise BusinessRuleViolation('PACKAGE_ALREADY_STARTED', 'Only an unpaid package schedule can be edited')
    try:
        slot = datetime.strptime(data.get('slotTime', package.slot_time.strftime('%H:%M')), '%H:%M').time()
        start = date.fromisoformat(data.get('startDate', package.start_date.isoformat()))
    except (TypeError, ValueError):
        raise ValidationError('slotTime must be HH:MM and startDate must be YYYY-MM-DD')
    if start < _today():
        raise ValidationError('startDate cannot be in the past')
    shop_id, course_id = data.get('shopId', package.shop_id), data.get('courseId', package.course_id)
    if type(shop_id) is not int or type(course_id) is not int:
        raise ValidationError('shopId and courseId must be integers')
    shop, course = db.session.get(Shop, shop_id), db.session.get(Course, course_id)
    if shop is None or course is None or course.shop_id != shop_id or _sixty_minute_option(course) is None:
        raise ValidationError('Choose a branch and its 60-minute course')
    end = (datetime.combine(start, slot) + timedelta(minutes=SESSION_MINUTES)).time()
    if shop.status != 'Open' or slot < shop.open_time or end > shop.close_time:
        raise BusinessRuleViolation('SHOP_CLOSED', 'The shop is not open at that time of day')
    package.slot_time, package.start_date = slot, start
    package.shop_id, package.course_id = shop_id, course_id
    package.end_date = _term_end(start, package.plan_days, _skips(package))
    db.session.commit()
    return package


def _cancel_booking(booking):
    from app.services.booking_service import BookingService
    if booking.status == 'Booked':
        BookingService.cancel(booking.id)


def hold(package_id, from_date, days):
    """Pause the package for ``days`` days starting ``from_date``; the term moves out by the same amount."""
    package = get(package_id)
    if package.status != 'active' or _today() > package.end_date:
        raise BusinessRuleViolation('PACKAGE_NOT_ACTIVE', 'Only an active package can be held')
    if type(days) is not int or days <= 0:
        raise ValidationError('days must be a positive integer')
    if package.hold_days_used + days > MAX_HOLD_DAYS:
        raise BusinessRuleViolation(
            'HOLD_LIMIT', f'A package can be held for {MAX_HOLD_DAYS} days in total',
            details={'holdDaysLeft': MAX_HOLD_DAYS - package.hold_days_used})
    try:
        first = date.fromisoformat(from_date)
    except (TypeError, ValueError):
        raise ValidationError('fromDate must be YYYY-MM-DD')
    if first <= _today():
        raise ValidationError('A hold must start after today')
    held = {first + timedelta(days=i) for i in range(days)}
    targets = [b for b in _daily(package).filter(Booking.status == 'Booked').all() if b.booking_date in held]
    # A day too close to its start refuses the whole hold, before anything is released.
    for booking in targets:
        start = datetime.combine(booking.booking_date, booking.start_time, tzinfo=booking_now().tzinfo)
        if start - booking_now() < FREE_CANCEL_WINDOW:
            raise BusinessRuleViolation('HOLD_TOO_LATE', 'A day starting within 2 hours cannot be held')
    for booking in targets:
        _cancel_booking(booking)
    package = get(package_id)
    _set_skips(package, _skips(package) | held)
    package.hold_days_used += days
    db.session.commit()
    materialize(package.id)
    return get(package_id)


def cancel(package_id):
    """End the package: unpaid ones just close; paid ones refund what is left after the used days."""
    package = get(package_id)
    if package.status == 'cancelled':
        return package
    refund = refund_due(package)
    package.refund_amount = refund if package.paid_at else None
    package.status = 'cancelled'
    package.cancelled_at = datetime.utcnow()
    db.session.commit()
    # Future visits are released; the package is already cancelled, so the day-return hook ignores them.
    for booking in Booking.query.filter_by(package_id=package.id, status='Booked').all():
        if booking.booking_date >= _today():
            _cancel_booking(booking)
    return get(package_id)


def transfer(package_id, to_phone):
    package = get(package_id)
    if package.status != 'active' or _today() > package.end_date:
        raise BusinessRuleViolation('PACKAGE_NOT_ACTIVE', 'Only an active package can be transferred')
    if package.transfer_count >= MAX_TRANSFERS:
        raise BusinessRuleViolation('TRANSFER_LIMIT', 'A package can be transferred only once')
    phone = canonical_phone(to_phone)
    if phone == package.phone_number:
        raise ValidationError('The package already belongs to this phone number')
    if not CustomerService.check_eligibility(phone, lock=True)['isEligible']:
        raise BusinessRuleViolation('CUSTOMER_BLOCKED', 'Customer on NG List')
    customer = CustomerService.find_or_create(phone)
    package.original_phone = package.original_phone or package.phone_number
    package.phone_number, package.customer_id = phone, customer.id
    package.transfer_count += 1
    for booking in Booking.query.filter_by(package_id=package.id, status='Booked').all():
        booking.phone_number, booking.customer_id = phone, customer.id
    db.session.commit()
    return package


def use_ticket(package_id, booking_date, start_time):
    """Spend a bonus ticket on one flexible 60-minute visit before the package ends."""
    package = get(package_id)
    if package.status != 'active' or _today() > package.end_date:
        raise BusinessRuleViolation('PACKAGE_NOT_ACTIVE', 'Only an active package has bonus tickets')
    if package.bonus_tickets_used >= package.bonus_tickets_total:
        raise BusinessRuleViolation('NO_TICKETS_LEFT', 'All bonus tickets have been used')
    try:
        day = date.fromisoformat(booking_date)
        datetime.strptime(start_time, '%H:%M')
    except (TypeError, ValueError):
        raise ValidationError('bookingDate must be YYYY-MM-DD and startTime must be HH:MM')
    if day > package.end_date:
        raise BusinessRuleViolation('TICKET_EXPIRED', 'Bonus tickets expire with the package',
                                    details={'endDate': package.end_date.isoformat()})
    # Reserve the ticket first; give it back if the visit cannot be booked.
    package.bonus_tickets_used += 1
    db.session.commit()
    try:
        return _create_covered_booking(package, day, 'ticket', start_time)
    except Exception:
        db.session.rollback()
        package = get(package_id)
        package.bonus_tickets_used -= 1
        db.session.commit()
        raise


def on_booking_cancelled(booking_id):
    """A covered visit was cancelled: early gives the day or ticket back, late uses it."""
    booking = db.session.get(Booking, booking_id)
    if booking is None or booking.package_id is None or booking.status != 'Cancelled' or booking.late_cancel:
        return
    package = db.session.get(MembershipPackage, booking.package_id)
    if package is None or package.status != 'active':
        return
    if booking.package_kind == 'ticket':
        if package.bonus_tickets_used > 0:
            package.bonus_tickets_used -= 1
    else:
        _set_skips(package, _skips(package) | {booking.booking_date})
    db.session.commit()
    if booking.package_kind == 'daily':
        materialize(package.id)


def list_for_phone(phone):
    from app.services import profile_service
    return MembershipPackage.query.filter(
        MembershipPackage.phone_number.in_(profile_service.profile_phones(phone)),
    ).order_by(MembershipPackage.id.desc()).all()


def sync_all():
    """Book the coming days of every active package. Safe to run as often as you like."""
    created, conflicts = 0, 0
    ids = [row.id for row in MembershipPackage.query.filter_by(status='active').with_entities(MembershipPackage.id).all()]
    for package_id in ids:
        result = materialize(package_id)
        created += result['created']
        conflicts += len(result['conflicts'])
    return {'packages': len(ids), 'created': created, 'conflicts': conflicts}
