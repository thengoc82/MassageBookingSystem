from datetime import datetime, timezone

from app.extensions import db


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


PAYMENT_STATUSES = ('PENDING', 'PAID', 'FAILED', 'EXPIRED', 'REFUND_PENDING', 'REFUNDED')


class PaymentAttempt(db.Model):
    """Auditable simulated payment attempt linked to a booking or package."""

    __tablename__ = 'payment_attempts'

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id', ondelete='CASCADE'), nullable=True, index=True)
    package_id = db.Column(db.Integer, db.ForeignKey('membership_packages.id', ondelete='CASCADE'), nullable=True, index=True)
    hold_id = db.Column(db.Integer, db.ForeignKey('appointment_holds.id', ondelete='SET NULL'), nullable=True, index=True)
    transaction_ref = db.Column(db.String(64), unique=True, nullable=False, index=True)
    idempotency_key = db.Column(db.String(36), unique=True, nullable=True)
    amount = db.Column(db.Integer, nullable=False)
    currency = db.Column(db.String(10), nullable=False, default='VND')
    status = db.Column(db.String(20), nullable=False, default='PENDING', index=True)
    attempt_number = db.Column(db.Integer, nullable=False, default=1)
    qr_payload = db.Column(db.Text, nullable=False)
    failure_reason = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    processed_at = db.Column(db.DateTime, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=False)

    booking = db.relationship('Booking', back_populates='payment_attempts')
    hold = db.relationship('AppointmentHold')

    __table_args__ = (
        db.CheckConstraint('booking_id IS NOT NULL OR package_id IS NOT NULL', name='check_payment_attempt_target'),
        db.CheckConstraint('amount >= 0', name='check_payment_amount'),
        db.CheckConstraint('attempt_number >= 1', name='check_payment_attempt_number'),
        db.CheckConstraint(
            "status IN ('PENDING', 'PAID', 'FAILED', 'EXPIRED', 'REFUND_PENDING', 'REFUNDED')",
            name='check_payment_status',
        ),
    )

    def to_dict(self):
        return {
            'paymentId': self.id,
            'bookingId': self.booking_id,
            'packageId': self.package_id,
            'holdId': self.hold_id,
            'transactionRef': self.transaction_ref,
            'amount': self.amount,
            'currency': self.currency,
            'status': self.status,
            'attemptNumber': self.attempt_number,
            'qrPayload': self.qr_payload,
            'failureReason': self.failure_reason,
            'simulated': True,
            'disclaimer': 'SIMULATED PAYMENT - NOT A REAL TRANSACTION',
            'createdAt': self.created_at.isoformat() + 'Z',
            'processedAt': self.processed_at.isoformat() + 'Z' if self.processed_at else None,
            'expiresAt': self.expires_at.isoformat() + 'Z',
        }
