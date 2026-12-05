from datetime import datetime

from app.extensions import db


class Booking(db.Model):
    __tablename__ = 'bookings'

    id = db.Column(db.Integer, primary_key=True)
    booking_code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    idempotency_key = db.Column(db.String(36), unique=True, nullable=True)
    idempotency_fingerprint = db.Column(db.String(64), nullable=True)
    creation_response_json = db.Column(db.Text, nullable=True)
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False)
    phone_number = db.Column(db.String(20), nullable=False, index=True)
    booking_date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    number_of_people = db.Column(db.Integer, nullable=False)
    therapist_id = db.Column(db.Integer, db.ForeignKey('therapists.id'), nullable=True)
    therapist_gender = db.Column(db.String(10), nullable=True)
    status = db.Column(db.String(20), nullable=False, default='PENDING_PAYMENT')
    original_amount = db.Column(db.Integer, nullable=True)
    loyalty_rank = db.Column(db.String(20), nullable=True)
    discount_percent = db.Column(db.Integer, nullable=True)
    discount_amount = db.Column(db.Integer, nullable=True)
    total_amount = db.Column(db.Integer, nullable=True)
    currency = db.Column(db.String(10), nullable=False, default='VND')
    payment_method = db.Column(db.String(30), nullable=True)
    internal_notes = db.Column(db.Text, nullable=True)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    late_cancel = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # Set when the visit is covered by a membership package: 'daily' (fixed slot) or 'ticket' (bonus).
    package_id = db.Column(db.Integer, db.ForeignKey('membership_packages.id'), nullable=True, index=True)
    package_kind = db.Column(db.String(10), nullable=True)
    preferences_json = db.Column(db.Text, nullable=True)
    created_by = db.Column(db.String(20), default='customer')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    shop = db.relationship('Shop', back_populates='bookings')
    customer = db.relationship('Customer', back_populates='bookings')
    therapist = db.relationship('Therapist', back_populates='bookings')
    services = db.relationship('BookingService', back_populates='booking', cascade='all, delete-orphan')
    addons = db.relationship('BookingAddon', back_populates='booking', cascade='all, delete-orphan')
    booking_therapists = db.relationship('BookingTherapist', back_populates='booking', cascade='all, delete-orphan')
    holds = db.relationship('AppointmentHold', back_populates='booking', cascade='all, delete-orphan')
    payment_attempts = db.relationship('PaymentAttempt', back_populates='booking', cascade='all, delete-orphan')
    payments = db.relationship('Payment', back_populates='booking', order_by='Payment.id')

    __table_args__ = (
        db.CheckConstraint('number_of_people > 0', name='check_number_of_people'),
        db.CheckConstraint(
            "status IN ('PENDING_PAYMENT', 'CONFIRMED', 'CHECKED_IN', 'IN_SERVICE', 'COMPLETED', 'CANCELLED', 'NO_SHOW', 'EXPIRED', 'Booked', 'CheckedIn', 'CheckedOut', 'Cancelled')",
            name='check_status',
        ),
        db.Index('ix_bookings_customer', 'customer_id'),
        db.Index('ix_bookings_shop_date', 'shop_id', 'booking_date'),
        db.Index('ix_bookings_status', 'status'),
    )


class BookingWriteOperation(db.Model):
    """Result committed atomically with a keyed modify or cancel request."""

    __tablename__ = 'booking_write_operations'

    operation_id = db.Column(db.String(36), primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=False, index=True)
    action = db.Column(db.String(10), nullable=False)
    fingerprint = db.Column(db.String(64), nullable=False)
    response_json = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

class BookingService(db.Model):
    __tablename__ = 'booking_services'

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=False, index=True)
    person_index = db.Column(db.Integer, nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id'), nullable=False)

    booking = db.relationship('Booking', back_populates='services')
    course = db.relationship('Course')

    __table_args__ = (
        db.CheckConstraint('person_index > 0', name='check_person_index'),
    )

class BookingAddon(db.Model):
    __tablename__ = 'booking_addons'

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=False, index=True)
    person_index = db.Column(db.Integer, nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id'), nullable=False)

    booking = db.relationship('Booking', back_populates='addons')
    course = db.relationship('Course')

    __table_args__ = (
        db.CheckConstraint('person_index > 0', name='check_addon_person_index'),
    )

class BookingTherapist(db.Model):
    __tablename__ = 'booking_therapists'

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id', ondelete='CASCADE'), nullable=False, index=True)
    person_index = db.Column(db.Integer, nullable=False)
    therapist_id = db.Column(db.Integer, db.ForeignKey('therapists.id', ondelete='CASCADE'), nullable=False, index=True)
    bed_id = db.Column(db.Integer, db.ForeignKey('beds.id', ondelete='SET NULL'), nullable=True, index=True)

    booking = db.relationship('Booking', back_populates='booking_therapists')
    therapist = db.relationship('Therapist')
    bed = db.relationship('Bed')

    __table_args__ = (
        db.UniqueConstraint('booking_id', 'person_index', name='uq_booking_person'),
    )
