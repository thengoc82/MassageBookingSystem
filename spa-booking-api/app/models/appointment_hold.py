from datetime import datetime, timezone
from uuid import uuid4

from app.extensions import db


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


HOLD_STATUSES = ('ACTIVE', 'CONVERTED', 'RELEASED', 'EXPIRED')


class AppointmentHold(db.Model):
    """Temporary capacity reservation created before payment."""

    __tablename__ = 'appointment_holds'

    id = db.Column(db.Integer, primary_key=True)
    hold_uid = db.Column(db.String(36), unique=True, nullable=False, default=lambda: str(uuid4()))
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id', ondelete='CASCADE'), nullable=False, index=True)
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False, index=True)
    booking_date = db.Column(db.Date, nullable=False)
    start_at = db.Column(db.DateTime, nullable=False)
    end_at = db.Column(db.DateTime, nullable=False)
    therapist_ids_json = db.Column(db.Text, nullable=True)
    bed_ids_json = db.Column(db.Text, nullable=True)
    number_of_people = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='ACTIVE', index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    converted_at = db.Column(db.DateTime, nullable=True)
    released_at = db.Column(db.DateTime, nullable=True)

    booking = db.relationship('Booking', back_populates='holds')
    shop = db.relationship('Shop')

    __table_args__ = (
        db.CheckConstraint('end_at > start_at', name='check_hold_interval'),
        db.CheckConstraint('number_of_people > 0', name='check_hold_people'),
        db.CheckConstraint("status IN ('ACTIVE', 'CONVERTED', 'RELEASED', 'EXPIRED')", name='check_hold_status'),
        db.Index('ix_holds_shop_date_status', 'shop_id', 'booking_date', 'status'),
    )

    def to_dict(self):
        return {
            'holdId': self.id,
            'holdUid': self.hold_uid,
            'bookingId': self.booking_id,
            'shopId': self.shop_id,
            'bookingDate': self.booking_date.isoformat(),
            'startAt': self.start_at.isoformat(),
            'endAt': self.end_at.isoformat(),
            'numberOfPeople': self.number_of_people,
            'status': self.status,
            'createdAt': self.created_at.isoformat() + 'Z',
            'expiresAt': self.expires_at.isoformat() + 'Z',
            'convertedAt': self.converted_at.isoformat() + 'Z' if self.converted_at else None,
            'releasedAt': self.released_at.isoformat() + 'Z' if self.released_at else None,
        }
