"""Weekly recurring massage package recurrence, availability validation, atomic reservation, and makeup logic."""
import calendar
import uuid
from datetime import date, datetime, timedelta

from app.extensions import db
from app.models.appointment_hold import AppointmentHold, utc_now
from app.models.booking import Booking
from app.models.course import Course
from app.models.shop import Shop
from app.services.bed_service import BedService
from app.services.hold_service import HoldService
from app.services.therapist_service import TherapistService
from app.utils.booking_clock import booking_now
from app.utils.errors import APIError, BusinessRuleViolation, ResourceNotFound, ValidationError

_NAMESPACE = uuid.UUID('8c4b2e10-9a3f-4b88-b102-4f9e2d11c055')


def add_months(start: date, months: int) -> date:
    """Calendar month addition clamping day to the target month's last day (handles month-end and leap years)."""
    total_months = (start.year * 12 + (start.month - 1)) + months
    year = total_months // 12
    month = (total_months % 12) + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start.day, last_day))


def compute_expiration(start: date, duration_value: int, duration_unit: str) -> date:
    """Inclusive end date for a weekly package starting on ``start``."""
    if duration_value <= 0:
        raise ValidationError('durationValue must be a positive integer')
    if duration_unit == 'weeks':
        return start + timedelta(weeks=duration_value) - timedelta(days=1)
    if duration_unit == 'months':
        return add_months(start, duration_value) - timedelta(days=1)
    raise ValidationError('durationUnit must be weeks or months')


def generate_weekly_occurrences(
    start: date,
    fixed_weekday: int,
    duration_value: int,
    duration_unit: str,
) -> tuple[date, list[date]]:
    """Return ``(end_date, occurrences)`` for every ``fixed_weekday`` in ``[start, end_date]``."""
    if fixed_weekday < 0 or fixed_weekday > 6:
        raise ValidationError('fixedWeekday must be between 0 (Monday) and 6 (Sunday)')
    if start.weekday() != fixed_weekday:
        raise ValidationError('Start date must match the configured package weekday')
    end_date = compute_expiration(start, duration_value, duration_unit)
    occurrences = []
    current = start
    while current <= end_date:
        occurrences.append(current)
        current += timedelta(days=7)
    return end_date, occurrences


def _check_single_occurrence(shop, course, service_duration, day, slot, phone_number=None, now=None):
    from app.services.booking_service import BookingService

    current = now or booking_now()
    if day < current.date():
        return False, 'Date is in the past'
    if day == current.date() and slot <= current.time():
        return False, 'Time is in the past'
    start_dt = datetime.combine(day, slot)
    end_dt = start_dt + timedelta(minutes=service_duration)
    end_time = end_dt.time()
    if shop.status != 'Open' or slot < shop.open_time or end_dt.date() != day or end_time > shop.close_time:
        return False, 'Branch is closed at this time'
    if course is None or course.shop_id != shop.id or course.status != 'active':
        return False, 'Service is not available at this branch'
    if not any(opt['duration'] == service_duration for opt in course.get_bookable_durations()):
        return False, f'Service does not support {service_duration}-minute duration'

    if phone_number:
        try:
            BookingService._assert_customer_free(phone_number, day, slot, end_time, 1)
        except APIError as err:
            return False, err.message

    available_therapists = TherapistService.find_available_therapists(shop.id, day, slot, end_time)
    qualified = TherapistService.qualified_for(available_therapists, {course.id})
    if not qualified:
        return False, 'No qualified therapist available'

    active_beds = BedService.active_beds(shop.id)
    if active_beds:
        free_beds = BedService.free_beds(shop.id, day, slot, end_time, beds=active_beds)
        if not free_beds:
            return False, 'No bed available'

    return True, None


def preview_schedule(
    plan,
    start_date_str,
    shop_id=None,
    course_id=None,
    phone_number=None,
    slot_time_str=None,
    fixed_weekday=None,
):
    pkg_type = plan.package_type or 'daily'
    if pkg_type not in ('daily', 'weekly'):
        raise ValidationError('Schedule preview is only available for daily or weekly recurring packages')
    try:
        start = date.fromisoformat(start_date_str or '')
    except (TypeError, ValueError):
        raise ValidationError('startDate must be YYYY-MM-DD')

    target_shop_id = shop_id or plan.shop_id
    target_course_id = course_id or plan.course_id
    if not target_shop_id or not target_course_id:
        raise ValidationError('shopId and courseId are required')

    shop = db.session.get(Shop, target_shop_id)
    if shop is None:
        raise ResourceNotFound('Shop')
    course = db.session.get(Course, target_course_id)
    if course is None:
        raise ResourceNotFound('Course')

    if slot_time_str:
        try:
            slot = datetime.strptime(slot_time_str, '%H:%M').time()
        except (TypeError, ValueError):
            raise ValidationError('slotTime must be HH:MM')
    elif plan.fixed_time is not None:
        slot = plan.fixed_time
    else:
        raise ValidationError('slotTime is required')

    service_duration = plan.service_duration or 60
    if pkg_type == 'weekly':
        weekday = fixed_weekday if fixed_weekday is not None else (
            plan.fixed_weekday if plan.fixed_weekday is not None else start.weekday()
        )
        end_date, occurrences = generate_weekly_occurrences(
            start, weekday, plan.duration_value, plan.duration_unit
        )
    else:
        weekday = None
        end_date = start + timedelta(days=plan.days - 1)
        occurrences = [start + timedelta(days=i) for i in range(plan.days)]

    now = booking_now()
    for day in occurrences:
        HoldService.expire_stale_holds(shop_id=shop.id, booking_date=day)

    results = []
    unavailable = []
    for day in occurrences:
        ok, reason = _check_single_occurrence(
            shop, course, service_duration, day, slot, phone_number=phone_number, now=now
        )
        entry = {'date': day.isoformat(), 'time': slot.strftime('%H:%M'), 'available': ok}
        if not ok:
            entry['reason'] = reason
            unavailable.append({'date': day.isoformat(), 'reason': reason})
        results.append(entry)

    return {
        'planId': plan.id,
        'packageType': pkg_type,
        'shopId': shop.id,
        'courseId': course.id,
        'startDate': start.isoformat(),
        'endDate': end_date.isoformat(),
        'fixedWeekday': weekday,
        'fixedTime': slot.strftime('%H:%M'),
        'serviceDuration': service_duration,
        'totalSessions': len(occurrences),
        'allAvailable': len(unavailable) == 0,
        'occurrences': results,
        'unavailableDates': unavailable,
    }


def reserve_weekly_appointments(package, occurrences, hold_expires_at):
    """Atomically reserve every weekly occurrence as PENDING_PAYMENT + ACTIVE AppointmentHold.

    Must be called inside an active transaction that already holds the shop lock.
    """
    from app.services.booking_service import BookingService

    course = db.session.get(Course, package.course_id)
    option = next((o for o in course.get_bookable_durations() if o['duration'] == package.service_duration), None)
    if option is None:
        raise ValidationError(f'Course does not support {package.service_duration}-minute duration')

    unavailable = []
    created_bookings = []
    slot_str = package.slot_time.strftime('%H:%M')

    for day in occurrences:
        data = {
            'phoneNumber': package.phone_number,
            'shopId': package.shop_id,
            'bookingDate': day.isoformat(),
            'startTime': slot_str,
            'duration': package.service_duration,
            'numberOfPeople': 1,
            'courseId': package.course_id,
            'services': [{'personIndex': 1, 'courseId': package.course_id}],
            'paymentMethod': 'QR',
            'idempotencyKey': str(uuid.uuid5(
                _NAMESPACE, f'{package.code}:weekly:{day.isoformat()}:{package.phone_number}'
            )),
        }
        try:
            booking = BookingService.create(
                data,
                commit=False,
                lock_shop=False,
                create_initial_attempt=False,
                hold_expires_at=hold_expires_at,
            )
            booking.package_id = package.id
            booking.package_kind = 'weekly'
            booking.total_amount = 0
            booking.payment_method = 'QR' if package.payment_method == 'qr' else 'PAY_AT_COUNTER'
            booking.created_by = 'package'
            created_bookings.append(booking)
        except APIError as err:
            unavailable.append({'date': day.isoformat(), 'reason': err.message, 'code': err.code})
            raise BusinessRuleViolation(
                'SCHEDULE_UNAVAILABLE',
                f'Weekly schedule is unavailable on {day.isoformat()}: {err.message}',
                details={'unavailableDates': unavailable},
            ) from err

    db.session.flush()
    return created_bookings


def confirm_weekly_appointments(package, now=None):
    """Confirm all reserved PENDING_PAYMENT bookings and CONVERT their holds when payment succeeds."""
    current = now or utc_now()
    bookings = Booking.query.filter_by(package_id=package.id, package_kind='weekly').all()
    if not bookings:
        return 0
    confirmed_count = 0
    for booking in bookings:
        if booking.status in ('CONFIRMED', 'Booked', 'CHECKED_IN', 'IN_SERVICE', 'COMPLETED', 'CheckedIn', 'CheckedOut'):
            confirmed_count += 1
            continue
        if booking.status == 'EXPIRED':
            raise BusinessRuleViolation('HOLD_EXPIRED', 'Package reservation has expired; please create a new purchase')
        if booking.status != 'PENDING_PAYMENT':
            raise BusinessRuleViolation('INVALID_PAYMENT_STATE', f'Appointment {booking.booking_code} is {booking.status}')
        hold = AppointmentHold.query.filter_by(booking_id=booking.id, status='ACTIVE').first()
        if not hold or hold.expires_at <= current:
            release_weekly_holds(package, current, expire_package=True)
            raise BusinessRuleViolation('HOLD_EXPIRED', 'Package reservation hold has expired')
        hold.status = 'CONVERTED'
        hold.converted_at = current
        booking.status = 'CONFIRMED'
        booking.payment_method = 'QR' if package.payment_method == 'qr' else 'PAY_AT_COUNTER'
        confirmed_count += 1
    db.session.flush()
    return confirmed_count


def release_weekly_holds(package, now=None, *, expire_package=True):
    """Release all ACTIVE holds and expire PENDING_PAYMENT bookings for a weekly package."""
    current = now or utc_now()
    bookings = Booking.query.filter_by(package_id=package.id, package_kind='weekly').all()
    for booking in bookings:
        if booking.status == 'PENDING_PAYMENT':
            booking.status = 'EXPIRED'
        for hold in AppointmentHold.query.filter_by(booking_id=booking.id, status='ACTIVE').all():
            hold.status = 'EXPIRED'
            hold.released_at = current
    if expire_package and package.status == 'pending':
        package.status = 'expired'
    db.session.flush()


def book_makeup_session(package, booking_date_str, start_time_str):
    """Book a separately tracked makeup appointment without altering the fixed weekly schedule."""
    from app.services.booking_service import BookingService

    if package.package_type != 'weekly':
        raise ValidationError('Makeup sessions are only available for weekly recurring packages')
    if package.status != 'active':
        raise BusinessRuleViolation('PACKAGE_NOT_ACTIVE', 'Only an active package can book a makeup session')
    if not package.allow_makeup:
        raise BusinessRuleViolation('MAKEUP_NOT_ALLOWED', 'Makeup sessions are not enabled for this package')
    if package.makeup_credits <= 0 or package.makeup_sessions_used >= package.max_makeup_sessions:
        raise BusinessRuleViolation('NO_MAKEUP_CREDITS', 'No makeup sessions remaining')
    try:
        day = date.fromisoformat(booking_date_str)
        datetime.strptime(start_time_str, '%H:%M')
    except (TypeError, ValueError):
        raise ValidationError('bookingDate must be YYYY-MM-DD and startTime must be HH:MM')
    if package.expire_unused_sessions and day > package.end_date:
        raise BusinessRuleViolation('PACKAGE_EXPIRED', 'Makeup sessions must be used before the package expires',
                                    details={'endDate': package.end_date.isoformat()})

    package.makeup_credits -= 1
    package.makeup_sessions_used += 1
    db.session.commit()
    try:
        booking = BookingService.create({
            'phoneNumber': package.phone_number,
            'shopId': package.shop_id,
            'bookingDate': day.isoformat(),
            'startTime': start_time_str,
            'duration': package.service_duration,
            'numberOfPeople': 1,
            'courseId': package.course_id,
            'services': [{'personIndex': 1, 'courseId': package.course_id}],
            'paymentMethod': 'PAY_AT_COUNTER',
            'idempotencyKey': str(uuid.uuid5(
                _NAMESPACE, f'{package.code}:makeup:{package.makeup_sessions_used}:{day.isoformat()}:{start_time_str}'
            )),
        })
        booking.package_id = package.id
        booking.package_kind = 'makeup'
        booking.total_amount = 0
        booking.status = 'CONFIRMED'
        booking.created_by = 'package'
        db.session.commit()
        return booking
    except Exception:
        db.session.rollback()
        pkg = db.session.get(type(package), package.id)
        pkg.makeup_credits += 1
        pkg.makeup_sessions_used -= 1
        db.session.commit()
        raise
