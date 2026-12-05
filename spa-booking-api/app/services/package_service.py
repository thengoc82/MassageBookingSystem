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

from flask import current_app
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.booking import Booking
from app.models.course import Course
from app.models.customer import Customer
from app.models.package import MembershipPackage
from app.models.package_plan import PackagePlan
from app.models.payment import Payment
from app.models.payment_attempt import PaymentAttempt, utc_now
from app.models.shop import Shop
from app.services import loyalty_service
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
METHODS = ('cash', 'qr')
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


WEEKLY_SEED_PLANS = (
    {
        'name': 'Weekly Massage Package - 3 Months',
        'description': 'Customer-selected weekly 60-minute massage for 3 months.',
        'duration_value': 3, 'duration_unit': 'months', 'days': 90,
        'price': 2400000, 'base_day_price': BASE_DAY_PRICE, 'discount_percent': 20,
    },
    {
        'name': 'Weekly Massage Package - 6 Months',
        'description': 'Customer-selected weekly 60-minute massage for 6 months.',
        'duration_value': 6, 'duration_unit': 'months', 'days': 180,
        'price': 4500000, 'base_day_price': BASE_DAY_PRICE, 'discount_percent': 25,
    },
    {
        'name': 'Weekly Massage Package - 12 Months',
        'description': 'Customer-selected weekly 60-minute massage for 12 months.',
        'duration_value': 12, 'duration_unit': 'months', 'days': 365,
        'price': 8400000, 'base_day_price': BASE_DAY_PRICE, 'discount_percent': 30,
    },
)


def ensure_weekly_seed_plans():
    """Idempotently seed 3-, 6-, and 12-month weekly package templates without overwriting edits."""
    _ensure_plans()
    created = 0
    for spec in WEEKLY_SEED_PLANS:
        existing = PackagePlan.query.filter_by(
            package_type='weekly',
            duration_value=spec['duration_value'],
            duration_unit=spec['duration_unit'],
        ).first() or PackagePlan.query.filter_by(name=spec['name']).first()
        if existing is None:
            db.session.add(PackagePlan(
                name=spec['name'],
                description=spec['description'],
                package_type='weekly',
                days=spec['days'],
                base_day_price=spec['base_day_price'],
                discount_percent=spec['discount_percent'],
                price=spec['price'],
                bonus_tickets=0,
                session_minutes=SESSION_MINUTES,
                sessions_per_week=1,
                duration_value=spec['duration_value'],
                duration_unit=spec['duration_unit'],
                service_duration=SESSION_MINUTES,
                cancel_deadline_hours=2,
                allow_makeup=True,
                max_makeup_sessions=2,
                expire_unused_sessions=True,
                is_active=True,
            ))
            created += 1
    if created:
        db.session.commit()
    return created


def _plan_dict(plan):
    shop = db.session.get(Shop, plan.shop_id) if plan.shop_id else None
    course = db.session.get(Course, plan.course_id) if plan.course_id else None
    return {
        'planId': plan.id, 'name': plan.name, 'description': plan.description,
        'packageType': plan.package_type or 'daily',
        'days': plan.days, 'discountPercent': plan.discount_percent,
        'bonusTickets': plan.bonus_tickets, 'baseDayPrice': plan.base_day_price,
        'price': plan.price, 'dayPrice': plan.price // max(1, plan.days),
        'sessionMinutes': plan.session_minutes, 'isActive': plan.is_active,
        'sessionsPerWeek': plan.sessions_per_week or 1,
        'fixedWeekday': plan.fixed_weekday,
        'fixedTime': plan.fixed_time.strftime('%H:%M') if plan.fixed_time else None,
        'durationValue': plan.duration_value,
        'durationUnit': plan.duration_unit,
        'shopId': plan.shop_id,
        'shopName': shop.name if shop else None,
        'courseId': plan.course_id,
        'courseName': course.name if course else None,
        'serviceDuration': plan.service_duration or 60,
        'cancelDeadlineHours': plan.cancel_deadline_hours if plan.cancel_deadline_hours is not None else 2,
        'allowMakeup': bool(plan.allow_makeup),
        'maxMakeupSessions': plan.max_makeup_sessions if plan.max_makeup_sessions is not None else 2,
        'expireUnusedSessions': bool(plan.expire_unused_sessions),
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
    allowed = {
        'name', 'description', 'packageType', 'days', 'baseDayPrice', 'discountPercent', 'price',
        'bonusTickets', 'isActive', 'sessionsPerWeek', 'fixedWeekday', 'fixedTime',
        'durationValue', 'durationUnit', 'shopId', 'courseId', 'serviceDuration',
        'cancelDeadlineHours', 'allowMakeup', 'maxMakeupSessions', 'expireUnusedSessions',
    }
    if set(data) - allowed:
        raise ValidationError('Package plan contains unsupported fields')
    _ensure_plans()
    plan = db.session.get(PackagePlan, plan_id) if plan_id is not None else PackagePlan()
    if plan_id is not None and plan is None:
        raise ResourceNotFound('Package plan')
    if not data and plan_id is None:
        raise ValidationError('Package plan fields are required')

    pkg_type = data.get('packageType', plan.package_type or 'daily')
    if pkg_type not in ('standard', 'daily', 'weekly'):
        raise ValidationError('packageType must be standard, daily, or weekly')

    duration_val = data.get('durationValue', plan.duration_value)
    duration_unit = data.get('durationUnit', plan.duration_unit)
    days_default = plan.days
    if pkg_type == 'weekly' and 'days' not in data and duration_val and duration_unit:
        days_default = duration_val * (7 if duration_unit == 'weeks' else 30)

    values = {
        'name': data.get('name', plan.name), 'description': data.get('description', plan.description or ''),
        'days': data.get('days', days_default or 30),
        'baseDayPrice': data.get('baseDayPrice', plan.base_day_price if plan.base_day_price is not None else 0),
        'discountPercent': data.get('discountPercent', plan.discount_percent if plan.discount_percent is not None else 0),
        'price': data.get('price', plan.price),
        'bonusTickets': data.get('bonusTickets', plan.bonus_tickets if plan.bonus_tickets is not None else 0),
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

    if pkg_type == 'daily':
        duplicate = PackagePlan.query.filter_by(days=values['days'], package_type='daily').first()
        if duplicate is not None and duplicate.id != plan_id:
            raise APIError('PLAN_DAYS_EXISTS', 'A plan for this duration already exists', 409)

    fixed_weekday = data.get('fixedWeekday', plan.fixed_weekday)
    fixed_time_raw = data.get('fixedTime', plan.fixed_time.strftime('%H:%M') if plan.fixed_time else None)
    fixed_time_obj = None
    shop_id = data.get('shopId', plan.shop_id)
    course_id = data.get('courseId', plan.course_id)
    service_duration = data.get('serviceDuration', plan.service_duration or 60)
    sessions_per_week = data.get('sessionsPerWeek', plan.sessions_per_week or 1)
    cancel_deadline_hours = data.get('cancelDeadlineHours', plan.cancel_deadline_hours if plan.cancel_deadline_hours is not None else 2)
    allow_makeup = data.get('allowMakeup', plan.allow_makeup if plan.allow_makeup is not None else True)
    max_makeup_sessions = data.get('maxMakeupSessions', plan.max_makeup_sessions if plan.max_makeup_sessions is not None else 2)
    expire_unused_sessions = data.get('expireUnusedSessions', plan.expire_unused_sessions if plan.expire_unused_sessions is not None else True)

    if pkg_type == 'weekly':
        if type(duration_val) is not int or duration_val <= 0:
            raise ValidationError('durationValue must be a positive integer')
        if duration_unit not in ('weeks', 'months'):
            raise ValidationError('durationUnit must be weeks or months')
        if type(sessions_per_week) is not int or sessions_per_week != 1:
            raise ValidationError('sessionsPerWeek must be 1')
        # Optional legacy template fields: validate only when explicitly provided.
        if fixed_weekday is not None and (type(fixed_weekday) is not int or fixed_weekday < 0 or fixed_weekday > 6):
            raise ValidationError('fixedWeekday must be 0–6 (Monday–Sunday)')
        if fixed_time_raw is not None and fixed_time_raw != '':
            try:
                fixed_time_obj = datetime.strptime(fixed_time_raw, '%H:%M').time()
            except (TypeError, ValueError):
                raise ValidationError('fixedTime must be HH:MM')
        if shop_id is not None and type(shop_id) is not int:
            raise ValidationError('shopId must be an integer')
        if course_id is not None and type(course_id) is not int:
            raise ValidationError('courseId must be an integer')
        if shop_id is not None and course_id is not None:
            shop = db.session.get(Shop, shop_id)
            course = db.session.get(Course, course_id)
            if shop is None or course is None or course.shop_id != shop_id:
                raise ValidationError('Choose a valid branch and service for this weekly package')
            if type(service_duration) is not int or not any(o['duration'] == service_duration for o in course.get_bookable_durations()):
                raise ValidationError('serviceDuration must match a valid duration of the selected service')
        elif type(service_duration) is not int or service_duration <= 0:
            raise ValidationError('serviceDuration must be a positive integer')

    if type(cancel_deadline_hours) is not int or cancel_deadline_hours < 0:
        raise ValidationError('cancelDeadlineHours must be a non-negative integer')
    if type(allow_makeup) is not bool or type(expire_unused_sessions) is not bool:
        raise ValidationError('allowMakeup and expireUnusedSessions must be booleans')
    if type(max_makeup_sessions) is not int or max_makeup_sessions < 0:
        raise ValidationError('maxMakeupSessions must be a non-negative integer')

    plan.name = values['name'].strip()
    plan.description = values['description'].strip()
    plan.package_type = pkg_type
    plan.days = values['days']
    plan.base_day_price = values['baseDayPrice']
    plan.discount_percent = values['discountPercent']
    plan.price = values['price']
    plan.bonus_tickets = values['bonusTickets']
    plan.is_active = values['isActive']
    plan.sessions_per_week = sessions_per_week
    plan.fixed_weekday = fixed_weekday if pkg_type == 'weekly' else None
    plan.fixed_time = fixed_time_obj if pkg_type == 'weekly' else None
    plan.duration_value = duration_val if pkg_type == 'weekly' else None
    plan.duration_unit = duration_unit if pkg_type == 'weekly' else None
    plan.shop_id = shop_id if pkg_type == 'weekly' else None
    plan.course_id = course_id if pkg_type == 'weekly' else None
    plan.service_duration = service_duration
    plan.session_minutes = service_duration
    plan.cancel_deadline_hours = cancel_deadline_hours
    plan.allow_makeup = allow_makeup
    plan.max_makeup_sessions = max_makeup_sessions
    plan.expire_unused_sessions = expire_unused_sessions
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


def _weekly_and_makeup(package):
    return Booking.query.filter(
        Booking.package_id == package.id,
        Booking.package_kind.in_(('weekly', 'makeup')),
    )


def used_days(package):
    """Sessions that were consumed: attended, no-show (day passed) or cancelled late.

    Future booked days are not used yet, and bonus tickets are gifts that never count.
    """
    today = _today()
    if package.package_type == 'weekly':
        return sum(1 for b in _weekly_and_makeup(package).all() if (
            b.status in ('CHECKED_IN', 'IN_SERVICE', 'COMPLETED', 'CheckedIn', 'CheckedOut', 'NO_SHOW')
            or (b.status in ('CONFIRMED', 'Booked') and b.booking_date < today)
            or (b.status in ('CANCELLED', 'Cancelled') and b.late_cancel)))
    return sum(1 for b in _daily(package).all() if (
        b.status in ('CheckedIn', 'CheckedOut')
        or (b.status == 'Booked' and b.booking_date < today)
        or (b.status == 'Cancelled' and b.late_cancel)))


def per_day_price(package):
    total = package.total_sessions or package.plan_days
    return package.price // max(1, total)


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
    if package.status == 'active' and package.expire_unused_sessions and _today() > package.end_date:
        return 'completed'
    return package.status


def serialize(package, detailed=False):
    course = db.session.get(Course, package.course_id)
    shop = db.session.get(Shop, package.shop_id)
    plan = db.session.get(PackagePlan, package.plan_id) if package.plan_id else None
    used = used_days(package)
    total_sessions = package.total_sessions or package.plan_days
    latest_attempt = PaymentAttempt.query.filter_by(package_id=package.id).order_by(
        PaymentAttempt.attempt_number.desc()).first()
    latest_payment = Payment.query.filter_by(package_id=package.id).order_by(Payment.id.desc()).first()
    result = {
        'packageId': package.id, 'code': package.code, 'phoneNumber': package.phone_number,
        'planId': package.plan_id,
        'planName': plan.name if plan else f'{package.plan_days}-day package',
        'planDescription': plan.description if plan else None,
        'packageType': package.package_type or 'daily',
        'shopId': package.shop_id, 'shopName': shop.name if shop else None,
        'courseId': package.course_id,
        'courseName': course.name if course else None,
        'planDays': total_sessions if package.package_type == 'weekly' else package.plan_days,
        'totalSessions': total_sessions,
        'slotTime': package.slot_time.strftime('%H:%M'),
        'fixedWeekday': package.fixed_weekday,
        'durationValue': package.duration_value,
        'durationUnit': package.duration_unit,
        'serviceDuration': package.service_duration or 60,
        'therapistId': package.therapist_id, 'therapistGender': package.therapist_gender,
        'startDate': package.start_date.isoformat(), 'endDate': package.end_date.isoformat(),
        'createdAt': package.created_at.isoformat() if package.created_at else None,
        'activatedAt': package.activated_at.isoformat() if package.activated_at else None,
        'baseDayPrice': package.base_day_price, 'discountPercent': package.discount_percent,
        'price': package.price, 'dayPrice': per_day_price(package), 'status': effective_status(package),
        'paid': package.paid_at is not None,
        'paymentStatus': 'PAID' if package.paid_at is not None else 'UNPAID',
        'paymentMethod': package.payment_method,
        'paidAt': package.paid_at.isoformat() if package.paid_at else None,
        'confirmedBy': package.confirmed_by,
        'bonusTicketsTotal': package.bonus_tickets_total,
        'bonusTicketsLeft': package.bonus_tickets_total - package.bonus_tickets_used,
        'holdDaysUsed': package.hold_days_used, 'holdDaysLeft': MAX_HOLD_DAYS - package.hold_days_used,
        'cancelDeadlineHours': package.cancel_deadline_hours if package.cancel_deadline_hours is not None else 2,
        'allowMakeup': bool(package.allow_makeup),
        'maxMakeupSessions': package.max_makeup_sessions if package.max_makeup_sessions is not None else 2,
        'makeupSessionsUsed': package.makeup_sessions_used or 0,
        'makeupCredits': package.makeup_credits or 0,
        'expireUnusedSessions': bool(package.expire_unused_sessions),
        'transferCount': package.transfer_count, 'canTransfer': package.transfer_count < MAX_TRANSFERS,
        'usedDays': used, 'remainingDays': max(0, total_sessions - used),
        'refundAmount': package.refund_amount,
        'addOns': json.loads(package.addons_json or '[]'), 'addOnTotal': package.addon_total or 0,
        'skippedDates': sorted(d.isoformat() for d in _skips(package)),
        'paymentAttempt': latest_attempt.to_dict() if latest_attempt else None,
        'payment': {
            'paymentId': latest_payment.id,
            'method': latest_payment.method,
            'status': latest_payment.status,
            'amount': latest_payment.amount,
            'billNumber': latest_payment.bill_number,
            'confirmedBy': latest_payment.confirmed_by,
            'paidAt': latest_payment.paid_at.isoformat() if latest_payment.paid_at else None,
        } if latest_payment else None,
    }
    if package.status in ('pending', 'active'):
        result['refundIfCancelledNow'] = refund_due(package)
    if detailed:
        result['bookings'] = [{
            'bookingId': b.id, 'bookingCode': b.booking_code, 'bookingDate': b.booking_date.isoformat(),
            'startTime': b.start_time.strftime('%H:%M'), 'status': b.status, 'kind': b.package_kind,
            'therapistId': b.therapist_id,
            'therapistName': b.therapist.name if b.therapist else None,
            'lateCancel': bool(b.late_cancel),
            'canCancel': b.status in ('CONFIRMED', 'Booked') and b.booking_date >= _today(),
        } for b in Booking.query.filter_by(package_id=package.id).order_by(Booking.booking_date, Booking.start_time).all()]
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


def _bookable_addons(shop_id, course_id):
    """Active add-ons of the branch that can be sold with the chosen treatment.

    Add-ons are branch-level catalogue items; an add-on is compatible when it belongs to the same
    branch as the treatment, is active and has a bookable duration/price option.
    """
    course = db.session.get(Course, course_id) if type(course_id) is int else None
    if course is None or course.course_type != 'main' or course.status != 'active' or course.shop_id != shop_id:
        return []
    result = []
    for addon in Course.query.filter_by(shop_id=shop_id, course_type='addon', status='active').order_by(Course.id):
        options = sorted(addon.get_bookable_durations(), key=lambda o: (o['duration'], o['price']))
        if options:
            result.append({'courseId': addon.id, 'courseName': addon.name, 'description': addon.description,
                           'duration': options[0]['duration'], 'price': options[0]['price']})
    return result


def available_addons(plan, shop_id, course_id):
    """Add-ons offered for this plan, branch and treatment (empty when the treatment is not sellable)."""
    if plan.shop_id is not None and plan.shop_id != shop_id:
        return []
    if plan.course_id is not None and plan.course_id != course_id:
        return []
    return _bookable_addons(shop_id, course_id)


def quote(plan, shop_id, course_id, addon_ids=None):
    """Single source of truth for what a package costs: the plan price plus a one-off charge per add-on.

    Raises ValidationError for unknown, duplicated or incompatible add-ons.
    """
    ids = addon_ids if addon_ids is not None else []
    if not isinstance(ids, list) or any(type(i) is not int for i in ids) or len(set(ids)) != len(ids):
        raise ValidationError('addOnIds must be a list of unique integers')
    if type(shop_id) is not int or type(course_id) is not int:
        raise ValidationError('shopId and courseId must be integers')
    if (plan.shop_id is not None and plan.shop_id != shop_id
            or plan.course_id is not None and plan.course_id != course_id):
        raise ValidationError('This branch or treatment is not available for the package plan')
    course = db.session.get(Course, course_id)
    if (course is None or course.shop_id != shop_id or course.course_type != 'main'
            or course.status != 'active' or _sixty_minute_option(course) is None):
        raise ValidationError('The treatment is not available for this package and branch')
    offered = {a['courseId']: a for a in available_addons(plan, shop_id, course_id)}
    unknown = [i for i in ids if i not in offered]
    if unknown:
        raise ValidationError(f'Add-ons {unknown} are not available for this package, branch and treatment')
    chosen = [{k: offered[i][k] for k in ('courseId', 'courseName', 'duration', 'price')} for i in ids]
    addon_total = sum(a['price'] for a in chosen)
    return {
        'planId': plan.id, 'planName': plan.name, 'shopId': shop_id, 'courseId': course_id,
        'basePrice': plan.price, 'addOns': chosen, 'addOnTotal': addon_total,
        'totalPrice': plan.price + addon_total, 'currency': 'VND',
    }


def create(data, *, actor_phone=None):
    """Buy a package. ``actor_phone`` pins the buyer to a verified customer; admins pass None."""
    from app.services import weekly_package_service
    from app.services.booking_service import BookingService

    if not isinstance(data, dict):
        raise ValidationError('A JSON package is required')
    phone = canonical_phone(data.get('phoneNumber'))
    if actor_phone is not None and phone != actor_phone:
        raise APIError('FORBIDDEN', 'You can only buy a package for your own phone number', 403)
    _ensure_plans()
    plan_id = data.get('planId')
    days = data.get('planDays')
    if plan_id is not None:
        plan = PackagePlan.query.filter_by(id=plan_id, is_active=True).first()
    else:
        plan = PackagePlan.query.filter_by(days=days, is_active=True).first()
    if plan is None:
        raise ValidationError('planId or planDays must identify an active package plan')
    pkg_type = plan.package_type or 'daily'
    method = data.get('method')
    if method not in METHODS:
        raise ValidationError(f'method must be one of {", ".join(METHODS)}')
    addon_quote = quote(plan, data.get('shopId') or plan.shop_id, data.get('courseId') or plan.course_id,
                        data.get('addOnIds'))

    if pkg_type == 'weekly':
        shop_id = data.get('shopId') or plan.shop_id
        course_id = data.get('courseId') or plan.course_id
        if type(shop_id) is not int or type(course_id) is not int:
            raise ValidationError('shopId and courseId must be integers')
        slot_raw = data.get('slotTime')
        if slot_raw:
            try:
                slot = datetime.strptime(slot_raw, '%H:%M').time()
            except (TypeError, ValueError):
                raise ValidationError('slotTime must be HH:MM')
        elif plan.fixed_time is not None:
            slot = plan.fixed_time
        else:
            raise ValidationError('slotTime must be HH:MM')
        service_duration = plan.service_duration or 60
        try:
            start = date.fromisoformat(data.get('startDate') or '')
        except (TypeError, ValueError):
            raise ValidationError('startDate must be YYYY-MM-DD')
        if start < _today():
            raise ValidationError('startDate cannot be in the past')
        chosen_weekday = data.get('fixedWeekday')
        if chosen_weekday is None:
            chosen_weekday = plan.fixed_weekday if plan.fixed_weekday is not None else start.weekday()
        if type(chosen_weekday) is not int or chosen_weekday < 0 or chosen_weekday > 6:
            raise ValidationError('fixedWeekday must be between 0 (Monday) and 6 (Sunday)')
        end_date, occurrences = weekly_package_service.generate_weekly_occurrences(
            start, chosen_weekday, plan.duration_value, plan.duration_unit
        )
        try:
            shop = BookingService._lock_shop_for_booking(shop_id)
            if shop is None:
                raise ResourceNotFound('Shop')
            if not CustomerService.check_eligibility(phone, lock=True)['isEligible']:
                raise BusinessRuleViolation('CUSTOMER_BLOCKED', 'Customer on NG List')
            customer = CustomerService.find_or_create(phone)
            now = utc_now()
            hold_expires_at = now + timedelta(minutes=QR_HOLD_MINUTES if method == 'qr' else 24 * 60)
            package = MembershipPackage(
                code=_new_code(), customer_id=customer.id, plan_id=plan.id, package_type='weekly',
                phone_number=phone, shop_id=shop_id, course_id=course_id,
                plan_days=plan.days, total_sessions=len(occurrences),
                slot_time=slot, fixed_weekday=chosen_weekday,
                duration_value=plan.duration_value, duration_unit=plan.duration_unit,
                service_duration=service_duration,
                start_date=start, end_date=end_date,
                base_day_price=plan.base_day_price, discount_percent=plan.discount_percent,
                price=plan.price + addon_quote['addOnTotal'], status='pending',
                addons_json=json.dumps(addon_quote['addOns'], ensure_ascii=False),
                addon_total=addon_quote['addOnTotal'],
                bonus_tickets_total=plan.bonus_tickets,
                cancel_deadline_hours=plan.cancel_deadline_hours,
                allow_makeup=plan.allow_makeup,
                max_makeup_sessions=plan.max_makeup_sessions,
                expire_unused_sessions=plan.expire_unused_sessions,
                payment_method=method, skip_dates_json='[]',
            )
            db.session.add(package)
            db.session.flush()
            weekly_package_service.reserve_weekly_appointments(package, occurrences, hold_expires_at)
            if method == 'qr':
                _create_qr_attempt_row(package, plan.name, attempt_number=1, now=now)
            else:
                tier = loyalty_service.current_tier(customer.id, now)
                db.session.add(Payment(
                    package_id=package.id, customer_id=customer.id, method='cash', status='pending',
                    subtotal=package.price, tier_name=tier['name'], tier_discount=0,
                    points_used=0, points_discount=0, amount=package.price, reference=package.code,
                ))
            db.session.commit()
            return package
        except IntegrityError:
            db.session.rollback()
            raise APIError('PACKAGE_CONFLICT', 'Could not allocate a package code; please try again', 409)
        except Exception:
            db.session.rollback()
            raise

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
            code=_new_code(), customer_id=customer.id, plan_id=plan.id, package_type=pkg_type,
            phone_number=phone, shop_id=shop_id, course_id=course_id,
            plan_days=plan.days, total_sessions=plan.days, slot_time=slot,
            therapist_id=therapist_id, therapist_gender=gender,
            start_date=start, end_date=start + timedelta(days=plan.days - 1),
            base_day_price=plan.base_day_price, discount_percent=plan.discount_percent,
            price=plan.price + addon_quote['addOnTotal'], status='pending',
                addons_json=json.dumps(addon_quote['addOns'], ensure_ascii=False),
                addon_total=addon_quote['addOnTotal'],
            bonus_tickets_total=plan.bonus_tickets, payment_method=method, skip_dates_json='[]',
        )
        db.session.add(package)
        db.session.flush()
        now = utc_now()
        if method == 'qr':
            _create_qr_attempt_row(package, plan.name, attempt_number=1, now=now)
        else:
            tier = loyalty_service.current_tier(customer.id, now)
            db.session.add(Payment(
                package_id=package.id, customer_id=customer.id, method='cash', status='pending',
                subtotal=package.price, tier_name=tier['name'], tier_discount=0,
                points_used=0, points_discount=0, amount=package.price, reference=package.code,
            ))
        db.session.commit()
        return package
    except IntegrityError:
        db.session.rollback()
        raise APIError('PACKAGE_CONFLICT', 'Could not allocate a package code; please try again', 409)
    except Exception:
        db.session.rollback()
        raise


QR_HOLD_MINUTES = 10


def _build_package_qr_payload(package, plan_name, transaction_ref, expires_at):
    return json.dumps({
        'type': 'SIMULATED_QR_PAYMENT',
        'disclaimer': 'SIMULATED PAYMENT - NOT A REAL TRANSACTION',
        'packageCode': package.code,
        'packageName': plan_name,
        'transactionRef': transaction_ref,
        'amount': package.price,
        'currency': 'VND',
        'expiresAt': expires_at.isoformat() + 'Z',
    }, separators=(',', ':'), ensure_ascii=False)


def _create_qr_attempt_row(package, plan_name, attempt_number, now, idempotency_key=None):
    from app.services.qr_payment_service import PaymentService as QrPaymentService
    tx_ref = QrPaymentService._generate_transaction_ref(package.code, attempt_number)
    expires_at = now + timedelta(minutes=QR_HOLD_MINUTES)
    attempt = PaymentAttempt(
        package_id=package.id,
        booking_id=None,
        transaction_ref=tx_ref,
        idempotency_key=idempotency_key,
        amount=package.price,
        currency='VND',
        status='PENDING',
        attempt_number=attempt_number,
        qr_payload=_build_package_qr_payload(package, plan_name, tx_ref, expires_at),
        created_at=now,
        expires_at=expires_at,
    )
    db.session.add(attempt)
    db.session.flush()
    return attempt


def _invoice_payload(package):
    from app.services.qr_payment_service import PaymentService as QrPaymentService
    history = PaymentAttempt.query.filter_by(package_id=package.id).order_by(
        PaymentAttempt.attempt_number.asc()).all()
    latest = next((p for p in reversed(history) if p.status == 'PENDING'), history[-1] if history else None)
    provider = current_app.config.get('PAYMENT_PROVIDER', 'sepay')
    environment = current_app.config.get('PAYMENT_ENVIRONMENT', 'test')
    is_simulated = provider == 'simulated'
    bank = (
        QrPaymentService._sepay_bank_details(latest.transaction_ref, latest.amount)
        if latest and latest.status == 'PENDING' and not is_simulated
        else None
    )
    return {
        'package': serialize(package, detailed=True),
        'payment': latest.to_dict() if latest else None,
        'paymentHistory': [p.to_dict() for p in history],
        'paymentProvider': provider,
        'paymentEnvironment': environment,
        'bank': bank,
        'simulated': is_simulated,
        'disclaimer': (
            'SIMULATED PAYMENT - NOT A REAL TRANSACTION'
            if is_simulated
            else ('SEPAY TEST MODE - SANDBOX TRANSACTION' if environment == 'test' else None)
        ),
    }


def _activate_paid_package(package, *, method, actor, now):
    from app.services import payment_service as unified_payment_service
    from app.services import weekly_package_service

    if package.package_type != 'weekly' and package.start_date < _today():
        package.start_date = _today()
        package.end_date = _term_end(package.start_date, package.plan_days, _skips(package))
    package.status = 'active'
    package.paid_at = now
    package.activated_at = now
    package.confirmed_by = actor
    package.payment_method = method

    # Mark the latest pending QR attempt as PAID when confirmed by SePay; supersede older ones.
    pending_attempts = PaymentAttempt.query.filter_by(package_id=package.id, status='PENDING').order_by(
        PaymentAttempt.attempt_number.desc()).all()
    for idx, attempt in enumerate(pending_attempts):
        if idx == 0 and str(actor).startswith('sepay'):
            attempt.status = 'PAID'
            attempt.processed_at = now
            attempt.failure_reason = None
        else:
            attempt.status = 'EXPIRED'

    if package.package_type == 'weekly':
        weekly_package_service.confirm_weekly_appointments(package, now)

    customer = db.session.get(Customer, package.customer_id)
    open_payment = Payment.query.filter_by(package_id=package.id).filter(
        Payment.status.in_(('pending', 'paid'))).first()
    if open_payment is None:
        tier = loyalty_service.current_tier(customer.id, now)
        open_payment = Payment(
            package_id=package.id,
            customer_id=customer.id,
            method=method,
            status='paid',
            subtotal=package.price,
            tier_name=tier['name'],
            tier_discount=0,
            points_used=0,
            points_discount=0,
            amount=package.price,
            reference=package.code,
            bill_number=unified_payment_service._next_bill_number(now),
            confirmed_by=actor,
            paid_at=now,
        )
        db.session.add(open_payment)
        db.session.flush()
    elif open_payment.status == 'pending':
        open_payment.method = method
        open_payment.status = 'paid'
        open_payment.confirmed_by = actor
        open_payment.paid_at = now
        if not open_payment.bill_number:
            open_payment.bill_number = unified_payment_service._next_bill_number(now)
        db.session.flush()

    loyalty_service.earn(customer, open_payment, now)


def get_payment_invoice(package_id):
    now = utc_now()
    package = get(package_id)
    pending_attempts = PaymentAttempt.query.filter_by(package_id=package.id, status='PENDING').all()
    expired_any = False
    for attempt in pending_attempts:
        if attempt.expires_at <= now:
            attempt.status = 'EXPIRED'
            expired_any = True
    if expired_any:
        db.session.commit()
    return _invoice_payload(package)


def create_qr_attempt(package_id, idempotency_key=None):
    now = utc_now()
    try:
        _lock_write()
        package = get(package_id)
        if idempotency_key:
            existing = PaymentAttempt.query.filter_by(idempotency_key=idempotency_key).first()
            if existing:
                if existing.package_id != package.id:
                    raise APIError('IDEMPOTENCY_CONFLICT', 'Payment idempotency key belongs to another package', 409)
                db.session.commit()
                payload = _invoice_payload(package)
                payload['idempotentReplay'] = True
                return payload
        if package.status == 'active' or package.paid_at is not None:
            raise APIError('ALREADY_PAID', 'Package is already paid', 409)
        if package.status != 'pending':
            raise BusinessRuleViolation('INVALID_PAYMENT_STATE', f'Package cannot be paid in status {package.status}')

        for attempt in PaymentAttempt.query.filter_by(package_id=package.id, status='PENDING').all():
            attempt.status = 'EXPIRED'

        last = PaymentAttempt.query.filter_by(package_id=package.id).order_by(
            PaymentAttempt.attempt_number.desc()).first()
        next_num = (last.attempt_number + 1) if last else 1
        plan = db.session.get(PackagePlan, package.plan_id) if package.plan_id else None
        _create_qr_attempt_row(
            package, plan.name if plan else f'{package.plan_days}-day package',
            attempt_number=next_num, now=now, idempotency_key=idempotency_key,
        )
        db.session.commit()
        return _invoice_payload(package)
    except APIError:
        db.session.rollback()
        raise


def simulate_qr_payment(package_id, outcome='success', amount=None, transaction_ref=None, idempotency_key=None, failure_reason=None):
    now = utc_now()
    try:
        _lock_write()
        package = get(package_id)
        if idempotency_key:
            existing = PaymentAttempt.query.filter_by(idempotency_key=idempotency_key).first()
            if existing:
                if existing.package_id != package.id:
                    raise APIError('IDEMPOTENCY_CONFLICT', 'Payment idempotency key belongs to another package', 409)
                if existing.status in ('PAID', 'FAILED', 'EXPIRED'):
                    db.session.commit()
                    payload = _invoice_payload(package)
                    payload['idempotentReplay'] = True
                    return payload

        if amount is not None and amount != package.price:
            raise ValidationError(f'Payment amount {amount} does not match package price {package.price}')

        if package.status == 'active' or package.paid_at is not None:
            paid_attempt = PaymentAttempt.query.filter_by(package_id=package.id, status='PAID').order_by(
                PaymentAttempt.id.desc()).first()
            if paid_attempt and transaction_ref and paid_attempt.transaction_ref == transaction_ref:
                db.session.commit()
                payload = _invoice_payload(package)
                payload['idempotentReplay'] = True
                return payload
            raise APIError('ALREADY_PAID', 'Package is already paid', 409)

        if package.status != 'pending':
            raise BusinessRuleViolation('INVALID_PAYMENT_STATE', f'Package cannot be paid in status {package.status}')

        if transaction_ref:
            attempt = PaymentAttempt.query.filter_by(package_id=package.id, transaction_ref=transaction_ref).first()
            if not attempt:
                raise ResourceNotFound('PaymentAttempt')
            if attempt.status == 'PAID':
                db.session.commit()
                payload = _invoice_payload(package)
                payload['idempotentReplay'] = True
                return payload
            if attempt.status != 'PENDING':
                raise BusinessRuleViolation('INVALID_PAYMENT_ATTEMPT', f'Payment attempt is already {attempt.status}')
        else:
            attempt = PaymentAttempt.query.filter_by(package_id=package.id, status='PENDING').order_by(
                PaymentAttempt.attempt_number.desc()).first()
            if attempt is None:
                last = PaymentAttempt.query.filter_by(package_id=package.id).order_by(
                    PaymentAttempt.attempt_number.desc()).first()
                next_num = (last.attempt_number + 1) if last else 1
                plan = db.session.get(PackagePlan, package.plan_id) if package.plan_id else None
                attempt = _create_qr_attempt_row(
                    package, plan.name if plan else f'{package.plan_days}-day package',
                    attempt_number=next_num, now=now,
                )

        if attempt.expires_at <= now:
            attempt.status = 'EXPIRED'
            if package.package_type == 'weekly':
                from app.services import weekly_package_service
                weekly_package_service.release_weekly_holds(package, now, expire_package=True)
            db.session.commit()
            raise BusinessRuleViolation('PAYMENT_EXPIRED', 'Simulated QR payment expired; please generate a new QR code')

        if idempotency_key and not attempt.idempotency_key:
            attempt.idempotency_key = idempotency_key

        if outcome == 'failure':
            attempt.status = 'FAILED'
            attempt.processed_at = now
            attempt.failure_reason = (failure_reason or 'Simulated payment failed').strip()[:255]
            db.session.commit()
            return _invoice_payload(package)

        if outcome != 'success':
            raise ValidationError('outcome must be success or failure')

        attempt.status = 'PAID'
        attempt.processed_at = now
        attempt.failure_reason = None
        _activate_paid_package(package, method='qr', actor='simulated_qr', now=now)
        db.session.commit()
    except APIError:
        db.session.rollback()
        raise

    if package.package_type == 'daily':
        materialize(package.id)
    return _invoice_payload(get(package_id))


def confirm(package_id, actor):
    """Admin confirms the money arrived: records payment, awards loyalty, starts package and books days."""
    _lock_write()
    package = get(package_id)
    if package.status == 'active' and package.paid_at is not None:
        return package
    if package.status != 'pending':
        raise APIError('INVALID_PACKAGE_STATUS', f'A {package.status} package cannot be confirmed', 409)
    now = utc_now()
    try:
        _activate_paid_package(package, method=package.payment_method or 'cash', actor=actor, now=now)
        db.session.commit()
    except APIError:
        db.session.rollback()
        raise
    if package.package_type == 'daily':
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


def check_hold_eligibility(package_id, from_date=None, days=None):
    """Check whether a package can be paused without mutating state."""
    package = get(package_id)
    hold_days_left = max(0, MAX_HOLD_DAYS - package.hold_days_used)
    min_start = (_today() + timedelta(days=1)).isoformat()
    base = {
        'packageId': package.id,
        'code': package.code,
        'planName': package.plan.name if getattr(package, 'plan', None) else f'{package.plan_days}-day package',
        'status': effective_status(package),
        'maxHoldDays': MAX_HOLD_DAYS,
        'holdDaysUsed': package.hold_days_used,
        'holdDaysLeft': hold_days_left,
        'minStartDate': min_start,
        'freeCancelWindowHours': int(FREE_CANCEL_WINDOW.total_seconds() // 3600),
    }
    if package.status != 'active' or _today() > package.end_date:
        return {**base, 'eligible': False, 'errorCode': 'PACKAGE_NOT_ACTIVE', 'reason': 'Only an active package can be held'}
    if hold_days_left <= 0:
        return {**base, 'eligible': False, 'errorCode': 'HOLD_LIMIT', 'reason': f'A package can be held for {MAX_HOLD_DAYS} days in total'}
    if from_date is None and days is None:
        return {**base, 'eligible': True, 'errorCode': None, 'reason': None}
    if type(days) is not int or days <= 0:
        return {**base, 'eligible': False, 'errorCode': 'VALIDATION_ERROR', 'reason': 'days must be a positive integer'}
    if package.hold_days_used + days > MAX_HOLD_DAYS:
        return {**base, 'eligible': False, 'errorCode': 'HOLD_LIMIT', 'reason': f'A package can be held for {MAX_HOLD_DAYS} days in total'}
    try:
        first = date.fromisoformat(from_date)
    except (TypeError, ValueError):
        return {**base, 'eligible': False, 'errorCode': 'VALIDATION_ERROR', 'reason': 'fromDate must be YYYY-MM-DD'}
    if first <= _today():
        return {**base, 'eligible': False, 'errorCode': 'VALIDATION_ERROR', 'reason': 'A hold must start after today'}
    held = {first + timedelta(days=i) for i in range(days)}
    targets = [b for b in _daily(package).filter(Booking.status == 'Booked').all() if b.booking_date in held]
    for booking in targets:
        start = datetime.combine(booking.booking_date, booking.start_time, tzinfo=booking_now().tzinfo)
        if start - booking_now() < FREE_CANCEL_WINDOW:
            return {**base, 'eligible': False, 'errorCode': 'HOLD_TOO_LATE', 'reason': 'A day starting within 2 hours cannot be held'}
    return {**base, 'eligible': True, 'errorCode': None, 'reason': None}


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


def on_booking_cancelled(booking_id, *, spa_caused=False):
    """A covered visit was cancelled: early gives the day, ticket, or makeup credit back; late forfeits it."""
    booking = db.session.get(Booking, booking_id)
    if booking is None or booking.package_id is None or booking.status not in ('Cancelled', 'CANCELLED'):
        return
    if booking.late_cancel and not spa_caused:
        return
    package = db.session.get(MembershipPackage, booking.package_id)
    if package is None or package.status != 'active':
        return
    if booking.package_kind == 'ticket':
        if package.bonus_tickets_used > 0:
            package.bonus_tickets_used -= 1
    elif booking.package_kind in ('weekly', 'makeup') or package.package_type == 'weekly':
        if package.allow_makeup and (package.makeup_sessions_used + package.makeup_credits) < package.max_makeup_sessions:
            package.makeup_credits += 1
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
