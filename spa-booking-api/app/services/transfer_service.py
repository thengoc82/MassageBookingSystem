"""Lending a therapist to another branch for one service window.

The system suggests therapists from other branches who are free for the service and for the 45
minutes of travel on each side. A manager requests one, which *holds* them for 30 minutes (their home
branch stops offering them), and then approves or rejects. Once approved, the destination branch
offers the therapist for exactly that window like any local therapist.

A request counts as active while it is approved, or pending with an unexpired hold; an expired hold
simply stops mattering, so nothing has to clean it up.
"""
from datetime import date as date_type, datetime, timedelta

from sqlalchemy import or_
from sqlalchemy.exc import OperationalError

from app.extensions import db
from app.models.booking import Booking, BookingTherapist
from app.models.course import Course
from app.services.hold_service import active_occupancy_filter
from app.models.shop import Shop
from app.models.staff_transfer import StaffTransfer
from app.models.therapist import Therapist
from app.models.therapist_shift import TherapistShift
from app.utils.booking_clock import booking_now
from app.utils.errors import APIError, BusinessRuleViolation, ResourceNotFound, ValidationError

TRAVEL = timedelta(minutes=45)
HOLD = timedelta(minutes=30)


def _now():
    return datetime.utcnow()


def _bounds(day, start, end):
    return datetime.combine(day, start), datetime.combine(day, end)


def _padded(day, start, end):
    """The service window widened by travel time before and after."""
    begin, finish = _bounds(day, start, end)
    return begin - TRAVEL, finish + TRAVEL


def _is_active(transfer, now=None):
    now = now or _now()
    return transfer.status == 'approved' or (
        transfer.status == 'pending' and transfer.hold_expires_at is not None and transfer.hold_expires_at > now)


def _active_on(day, **filters):
    rows = StaffTransfer.query.filter_by(**filters).filter(
        StaffTransfer.transfer_date <= day, StaffTransfer.end_date >= day,
        StaffTransfer.status.in_(('approved', 'pending'))).all()
    now = _now()
    return [row for row in rows if _is_active(row, now)]


def _overlaps(a_start, a_end, b_start, b_end):
    return a_start < b_end and a_end > b_start


def blocked_therapist_ids(shop_id, day, start, end):
    """Home therapists who are away (or being held for a transfer) during this window at ``shop_id``."""
    begin, finish = _bounds(day, start, end)
    blocked = set()
    for row in _active_on(day, from_shop_id=shop_id):
        pad_start, pad_end = _padded(day, row.start_time, row.end_time)
        if _overlaps(begin, finish, pad_start, pad_end):
            blocked.add(row.therapist_id)
    return blocked


def transferred_in_ids(shop_id, day, start, end):
    """Approved visitors who cover this whole window at ``shop_id``."""
    return {row.therapist_id for row in StaffTransfer.query.filter_by(
        to_shop_id=shop_id, status='approved').filter(
            StaffTransfer.transfer_date <= day, StaffTransfer.end_date >= day).all()
        if row.start_time <= start and row.end_time >= end}


def _busy_with_bookings(therapist_id, window_start, window_end):
    """Bookings (at any branch) that overlap the padded window for this therapist."""
    query = Booking.query.outerjoin(BookingTherapist).filter(
        Booking.booking_date.in_({window_start.date(), window_end.date()}),
        active_occupancy_filter(),
        or_(Booking.therapist_id == therapist_id, BookingTherapist.therapist_id == therapist_id),
    )
    for booking in query.all():
        b_start, b_end = _bounds(booking.booking_date, booking.start_time, booking.end_time)
        if _overlaps(window_start, window_end, b_start, b_end):
            return booking
    return None


def _shift_covers(therapist, window_start, window_end):
    if window_start.date() != window_end.date():
        return False
    day = window_start.date()
    return db.session.query(TherapistShift.id).filter(
        TherapistShift.therapist_id == therapist.id,
        TherapistShift.day_of_week == day.strftime('%A'),
        TherapistShift.effective_from <= day,
        TherapistShift.start_time <= window_start.time(),
        TherapistShift.end_time >= window_end.time(),
    ).first() is not None


def _assert_free(therapist, to_shop_id, day, start, end, exclude_transfer_id=None):
    if therapist.status != 'active':
        raise BusinessRuleViolation('THERAPIST_INACTIVE', 'This therapist is not active')
    if therapist.shop_id == to_shop_id:
        raise ValidationError('The therapist already works at this branch')
    pad_start, pad_end = _padded(day, start, end)
    if pad_start.date() != day or pad_end.date() != day:
        raise BusinessRuleViolation('TRANSFER_OUT_OF_HOURS', 'Travel time would run past midnight')
    if not _shift_covers(therapist, pad_start, pad_end):
        raise BusinessRuleViolation(
            'NOT_ON_SHIFT', 'The therapist is not on shift for the service and the travel time around it')
    if _busy_with_bookings(therapist.id, pad_start, pad_end):
        raise BusinessRuleViolation('THERAPIST_BUSY', 'The therapist has a booking during that time')
    for row in _active_on(day, therapist_id=therapist.id):
        if row.id == exclude_transfer_id:
            continue
        other_start, other_end = _padded(day, row.start_time, row.end_time)
        if _overlaps(pad_start, pad_end, other_start, other_end):
            raise BusinessRuleViolation('ALREADY_TRANSFERRED', 'The therapist is already lent out at that time')


def _parse(day, start, duration):
    try:
        parsed_day = date_type.fromisoformat(day)
        parsed_start = datetime.strptime(start, '%H:%M').time()
    except (TypeError, ValueError):
        raise ValidationError('date must be YYYY-MM-DD and startTime must be HH:MM')
    if type(duration) is not int or duration <= 0:
        raise ValidationError('duration must be a positive integer')
    parsed_end = (datetime.combine(parsed_day, parsed_start) + timedelta(minutes=duration))
    if parsed_end.date() != parsed_day:
        raise ValidationError('The service must end on the same day')
    if datetime.combine(parsed_day, parsed_start) <= booking_now().replace(tzinfo=None):
        raise ValidationError('The service must start in the future')
    return parsed_day, parsed_start, parsed_end.time()


def _days(first, last):
    for offset in range((last - first).days + 1):
        yield first + timedelta(days=offset)


def suggestions(shop_id, day, start, duration, course_id=None):
    """Therapists from other branches who could cover this window at ``shop_id``."""
    from app.services.therapist_service import TherapistService
    if db.session.get(Shop, shop_id) is None:
        raise ResourceNotFound('Shop')
    parsed_day, parsed_start, parsed_end = _parse(day, start, duration)
    candidates = Therapist.query.filter(Therapist.shop_id != shop_id, Therapist.status == 'active').order_by(Therapist.id).all()
    if course_id is not None:
        candidates = TherapistService.qualified_for(candidates, {course_id})
    found = []
    for therapist in candidates:
        try:
            _assert_free(therapist, shop_id, parsed_day, parsed_start, parsed_end)
        except APIError:
            continue
        found.append({
            'therapistId': therapist.id, 'name': therapist.name, 'gender': therapist.gender,
            'fromShopId': therapist.shop_id, 'fromShopName': therapist.shop.name if therapist.shop else None,
            'travelMinutes': int(TRAVEL.total_seconds() // 60),
        })
    return found


def _lock_write():
    if db.engine.dialect.name == 'sqlite':
        db.session.connection().exec_driver_sql('BEGIN IMMEDIATE')


def _lock_shops(*shop_ids):
    if db.engine.dialect.name != 'sqlite':
        Shop.query.filter(Shop.id.in_(set(shop_ids))).order_by(Shop.id).with_for_update().all()


def _conflict(error):
    db.session.rollback()
    if db.engine.dialect.name == 'sqlite' and any(m in str(error.orig).lower() for m in ('locked', 'busy')):
        raise APIError('TRANSFER_CONFLICT', 'Transfers are busy; please try again', 409) from error
    raise error


def _get(transfer_id):
    transfer = db.session.get(StaffTransfer, transfer_id)
    if transfer is None:
        raise ResourceNotFound('Transfer')
    return transfer


def effective_status(transfer):
    if transfer.status == 'pending' and not _is_active(transfer):
        return 'expired'
    return transfer.status


def serialize(transfer):
    therapist = transfer.therapist
    from_shop, to_shop = db.session.get(Shop, transfer.from_shop_id), db.session.get(Shop, transfer.to_shop_id)
    return {
        'transferId': transfer.id,
        'therapistId': transfer.therapist_id, 'therapistName': therapist.name, 'therapistGender': therapist.gender,
        'fromShopId': transfer.from_shop_id, 'fromShopName': from_shop.name if from_shop else None,
        'toShopId': transfer.to_shop_id, 'toShopName': to_shop.name if to_shop else None,
        'date': transfer.transfer_date.isoformat(),
        'endDate': transfer.end_date.isoformat(), 'reason': transfer.reason,
        'courseId': transfer.course_id,
        'period': ('completed' if transfer.end_date < booking_now().date() else
                   'active' if transfer.transfer_date <= booking_now().date() else 'upcoming'),
        'startTime': transfer.start_time.strftime('%H:%M'), 'endTime': transfer.end_time.strftime('%H:%M'),
        'travelMinutes': int(TRAVEL.total_seconds() // 60),
        'status': effective_status(transfer),
        'holdExpiresAt': transfer.hold_expires_at.isoformat() + 'Z' if transfer.hold_expires_at else None,
        'requestedBy': transfer.requested_by, 'decidedBy': transfer.decided_by,
    }


def list_transfers(status=None, shop_id=None):
    query = StaffTransfer.query
    if shop_id:
        query = query.filter(or_(StaffTransfer.to_shop_id == shop_id, StaffTransfer.from_shop_id == shop_id))
    rows = query.order_by(StaffTransfer.id.desc()).limit(200).all()
    if status:
        rows = [row for row in rows if effective_status(row) == status]
    return rows


def request(data, actor):
    if not isinstance(data, dict):
        raise ValidationError('A JSON transfer request is required')
    therapist_id, to_shop_id = data.get('therapistId'), data.get('toShopId')
    if type(therapist_id) is not int or type(to_shop_id) is not int:
        raise ValidationError('therapistId and toShopId must be integers')
    day, start, end = _parse(data.get('date'), data.get('startTime'), data.get('duration'))
    try:
        end_date = date_type.fromisoformat(data.get('endDate', day.isoformat()))
    except (TypeError, ValueError):
        raise ValidationError('endDate must be YYYY-MM-DD')
    if end_date < day or (end_date - day).days > 30:
        raise ValidationError('Assignment must last 1–31 days')
    reason = data.get('reason', 'Staff shortage')
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ValidationError('reason must be 1–500 characters')
    course_id = data.get('courseId')
    if course_id is not None and type(course_id) is not int:
        raise ValidationError('courseId must be an integer')
    try:
        _lock_write()
        shop = db.session.get(Shop, to_shop_id)
        if shop is None:
            raise ResourceNotFound('Shop')
        home_id = db.session.query(Therapist.shop_id).filter_by(id=therapist_id).scalar()
        if home_id is None:
            raise ResourceNotFound('Therapist')
        _lock_shops(home_id, to_shop_id)
        therapist_query = Therapist.query.filter_by(id=therapist_id)
        if db.engine.dialect.name != 'sqlite':
            therapist_query = therapist_query.with_for_update()
        therapist = therapist_query.first()
        if therapist is None:
            raise ResourceNotFound('Therapist')
        if shop.status != 'Open' or start < shop.open_time or end > shop.close_time:
            raise BusinessRuleViolation('SHOP_CLOSED', 'The destination branch is not open at that time')
        if course_id is not None:
            course = db.session.get(Course, course_id)
            if course is None or course.shop_id != to_shop_id or course_id not in {c.id for c in therapist.qualified_courses}:
                raise BusinessRuleViolation('NOT_QUALIFIED', 'Therapist is not qualified for this branch service')
        for assignment_day in _days(day, end_date):
            _assert_free(therapist, to_shop_id, assignment_day, start, end)
        transfer = StaffTransfer(
            therapist_id=therapist.id, from_shop_id=therapist.shop_id, to_shop_id=to_shop_id,
            transfer_date=day, end_date=end_date, start_time=start, end_time=end, status='pending',
            reason=reason.strip(), course_id=course_id,
            hold_expires_at=_now() + HOLD, requested_by=actor,
        )
        db.session.add(transfer)
        db.session.commit()
        return transfer
    except OperationalError as error:
        _conflict(error)
    except Exception:
        db.session.rollback()
        raise


def approve(transfer_id, actor):
    try:
        _lock_write()
        transfer = _get(transfer_id)
        if transfer.status == 'approved':
            db.session.commit()
            return transfer
        if transfer.status != 'pending':
            raise APIError('INVALID_TRANSFER_STATUS', f'A {transfer.status} request cannot be approved', 409)
        _lock_shops(transfer.from_shop_id, transfer.to_shop_id)
        if db.engine.dialect.name != 'sqlite':
            Therapist.query.filter_by(id=transfer.therapist_id).with_for_update().first()
        if transfer.therapist.shop_id != transfer.from_shop_id:
            raise BusinessRuleViolation('HOME_BRANCH_CHANGED', 'Therapist home branch changed after request')
        if transfer.course_id is not None and transfer.course_id not in {c.id for c in transfer.therapist.qualified_courses}:
            raise BusinessRuleViolation('NOT_QUALIFIED', 'Therapist is no longer qualified for the requested service')
        # Recheck every date, including while a hold is live; bookings can be edited meanwhile.
        for assignment_day in _days(transfer.transfer_date, transfer.end_date):
            if assignment_day < booking_now().date():
                continue
            _assert_free(transfer.therapist, transfer.to_shop_id, assignment_day,
                         transfer.start_time, transfer.end_time, exclude_transfer_id=transfer.id)
        transfer.status = 'approved'
        transfer.hold_expires_at = None
        transfer.decided_by, transfer.decided_at = actor, _now()
        db.session.commit()
        return transfer
    except OperationalError as error:
        _conflict(error)
    except Exception:
        db.session.rollback()
        raise


def _close(transfer_id, actor, new_status, allowed):
    _lock_write()
    transfer = _get(transfer_id)
    _lock_shops(transfer.from_shop_id, transfer.to_shop_id)
    if transfer.status == new_status:
        return transfer
    if transfer.status not in allowed:
        raise APIError('INVALID_TRANSFER_STATUS', f'A {transfer.status} request cannot be {new_status}', 409)
    if transfer.status == 'approved':
        used = Booking.query.outerjoin(BookingTherapist).filter(
            Booking.shop_id == transfer.to_shop_id,
            Booking.booking_date >= transfer.transfer_date, Booking.booking_date <= transfer.end_date,
            active_occupancy_filter(),
            or_(Booking.therapist_id == transfer.therapist_id, BookingTherapist.therapist_id == transfer.therapist_id),
        ).all()
        if any(_overlaps(*_bounds(b.booking_date, transfer.start_time, transfer.end_time),
                         *_bounds(b.booking_date, b.start_time, b.end_time)) for b in used):
            raise BusinessRuleViolation('TRANSFER_IN_USE', 'A booking already uses this therapist; cancel it first')
    transfer.status = new_status
    transfer.hold_expires_at = None
    transfer.decided_by, transfer.decided_at = actor, _now()
    db.session.commit()
    return transfer


def reject(transfer_id, actor):
    return _close(transfer_id, actor, 'rejected', ('pending',))


def cancel(transfer_id, actor):
    return _close(transfer_id, actor, 'cancelled', ('pending', 'approved'))
