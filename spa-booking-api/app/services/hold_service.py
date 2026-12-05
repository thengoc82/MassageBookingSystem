import json
from datetime import timedelta

from flask import current_app
from sqlalchemy import and_, or_

from app.extensions import db
from app.models.appointment_hold import AppointmentHold, utc_now
from app.models.booking import Booking
from app.models.payment_attempt import PaymentAttempt


ACTIVE_BOOKING_STATUSES = ('CONFIRMED', 'CHECKED_IN', 'IN_SERVICE', 'Booked', 'CheckedIn')
CONFIRMED_BOOKING_STATUSES = ('CONFIRMED', 'Booked')
CHECKED_IN_BOOKING_STATUSES = ('CHECKED_IN', 'IN_SERVICE', 'CheckedIn')
COMPLETED_BOOKING_STATUSES = ('COMPLETED', 'CheckedOut')
CANCELLED_BOOKING_STATUSES = ('CANCELLED', 'Cancelled')


def active_occupancy_filter(now=None):
    """SQLAlchemy filter for bookings that currently occupy therapist/bed capacity."""
    current = now or utc_now()
    return or_(
        Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        and_(
            Booking.status == 'PENDING_PAYMENT',
            Booking.holds.any(
                and_(
                    AppointmentHold.status == 'ACTIVE',
                    AppointmentHold.expires_at > current,
                )
            ),
        ),
    )


class HoldService:
    @staticmethod
    def hold_minutes():
        try:
            minutes = int(current_app.config.get('APPOINTMENT_HOLD_MINUTES', 10))
            return max(1, minutes)
        except (RuntimeError, TypeError, ValueError):
            return 10

    @staticmethod
    def create_hold(booking, therapist_ids, bed_ids, now=None, expires_at=None):
        current = now or utc_now()
        expires_at = expires_at or (current + timedelta(minutes=HoldService.hold_minutes()))
        start_at = booking.booking_date and booking.start_time
        from datetime import datetime
        hold = AppointmentHold(
            booking_id=booking.id,
            shop_id=booking.shop_id,
            booking_date=booking.booking_date,
            start_at=datetime.combine(booking.booking_date, booking.start_time),
            end_at=datetime.combine(booking.booking_date, booking.end_time),
            therapist_ids_json=json.dumps(therapist_ids),
            bed_ids_json=json.dumps([bid for bid in bed_ids if bid is not None]),
            number_of_people=booking.number_of_people,
            status='ACTIVE',
            created_at=current,
            expires_at=expires_at,
        )
        db.session.add(hold)
        db.session.flush()
        return hold

    @staticmethod
    def expire_stale_holds(shop_id=None, booking_date=None, now=None):
        """Expire overdue ACTIVE holds inside the caller's transaction."""
        current = now or utc_now()
        query = AppointmentHold.query.filter(
            AppointmentHold.status == 'ACTIVE',
            AppointmentHold.expires_at <= current,
        )
        if shop_id is not None:
            query = query.filter(AppointmentHold.shop_id == shop_id)
        if booking_date is not None:
            query = query.filter(AppointmentHold.booking_date == booking_date)
        if db.engine.dialect.name != 'sqlite':
            query = query.with_for_update(skip_locked=True)

        expired_holds = query.all()
        for hold in expired_holds:
            HoldService._mark_hold_expired(hold, current)
        if expired_holds:
            db.session.flush()
        return len(expired_holds)

    @staticmethod
    def _mark_hold_expired(hold, now):
        hold.status = 'EXPIRED'
        hold.released_at = now
        booking = hold.booking
        if booking and booking.status == 'PENDING_PAYMENT':
            booking.status = 'EXPIRED'
        pending_payments = PaymentAttempt.query.filter(
            PaymentAttempt.booking_id == hold.booking_id,
            PaymentAttempt.status == 'PENDING',
        ).all()
        for payment in pending_payments:
            payment.status = 'EXPIRED'
            payment.processed_at = now
            if not payment.failure_reason:
                payment.failure_reason = 'Payment deadline expired'

    @staticmethod
    def release_for_booking(booking, now=None):
        current = now or utc_now()
        holds = AppointmentHold.query.filter_by(booking_id=booking.id, status='ACTIVE').all()
        for hold in holds:
            hold.status = 'RELEASED'
            hold.released_at = current
        pending_payments = PaymentAttempt.query.filter_by(booking_id=booking.id, status='PENDING').all()
        for payment in pending_payments:
            payment.status = 'EXPIRED'
            payment.processed_at = current
            if not payment.failure_reason:
                payment.failure_reason = 'Booking cancelled before payment'

    @staticmethod
    def cleanup_expired_holds():
        """Safe standalone cleanup for background tasks or manual sweeps."""
        try:
            count = HoldService.expire_stale_holds()
            db.session.commit()
            return count
        except Exception:
            db.session.rollback()
            raise
