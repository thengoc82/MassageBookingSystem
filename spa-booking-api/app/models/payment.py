from datetime import datetime

from app.extensions import db


class Payment(db.Model):
    """One payment attempt for a booking or package. At most one pending-or-paid payment exists per target."""
    __tablename__ = 'payments'

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=True, index=True)
    package_id = db.Column(db.Integer, db.ForeignKey('membership_packages.id'), nullable=True, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False, index=True)
    method = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(12), nullable=False, default='pending')
    # Money snapshot taken when the payment is created, in VND.
    subtotal = db.Column(db.Integer, nullable=False)
    tier_name = db.Column(db.String(20), nullable=False, default='Bronze')
    tier_discount = db.Column(db.Integer, nullable=False, default=0)
    points_used = db.Column(db.Integer, nullable=False, default=0)
    points_discount = db.Column(db.Integer, nullable=False, default=0)
    amount = db.Column(db.Integer, nullable=False)
    reference = db.Column(db.String(40), nullable=False)
    bill_number = db.Column(db.String(24), unique=True, nullable=True)
    idempotency_key = db.Column(db.String(36), unique=True, nullable=True)
    confirmed_by = db.Column(db.String(100), nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    refunded_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    booking = db.relationship('Booking', back_populates='payments')

    __table_args__ = (
        db.CheckConstraint('booking_id IS NOT NULL OR package_id IS NOT NULL', name='check_payment_target'),
        db.CheckConstraint("method IN ('cash', 'qr')", name='check_payment_method'),
        db.CheckConstraint("status IN ('pending', 'paid', 'refunded', 'cancelled')", name='check_payment_status'),
        db.CheckConstraint('subtotal >= 0 AND amount >= 0 AND points_used >= 0', name='check_payment_amounts'),
        db.Index(
            'ux_payments_one_open_per_booking', 'booking_id', unique=True,
            sqlite_where=db.text("status IN ('pending', 'paid') AND booking_id IS NOT NULL"),
            postgresql_where=db.text("status IN ('pending', 'paid') AND booking_id IS NOT NULL"),
        ),
        db.Index(
            'ux_payments_one_open_per_package', 'package_id', unique=True,
            sqlite_where=db.text("status IN ('pending', 'paid') AND package_id IS NOT NULL"),
            postgresql_where=db.text("status IN ('pending', 'paid') AND package_id IS NOT NULL"),
        ),
    )


class LoyaltyEntry(db.Model):
    """Append-only member ledger. An 'earn' row is also a reward-point lot that is spent first-in-first-out."""
    __tablename__ = 'loyalty_entries'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False, index=True)
    payment_id = db.Column(db.Integer, db.ForeignKey('payments.id'), nullable=True, index=True)
    payment_attempt_id = db.Column(db.Integer, db.ForeignKey('payment_attempts.id'), nullable=True, index=True)
    kind = db.Column(db.String(20), nullable=False)
    reward_points = db.Column(db.Integer, nullable=False, default=0)
    spend = db.Column(db.Integer, nullable=False, default=0)
    remaining = db.Column(db.Integer, nullable=False, default=0)
    expires_at = db.Column(db.DateTime, nullable=True)
    note = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    __table_args__ = (
        db.CheckConstraint(
            "kind IN ('earn', 'redeem', 'reverse_earn', 'restore_redeem')", name='check_loyalty_kind'),
        db.CheckConstraint('remaining >= 0', name='check_loyalty_remaining'),
        db.Index('ux_loyalty_earn_payment', 'payment_id', unique=True,
                 sqlite_where=db.text("kind = 'earn' AND payment_id IS NOT NULL"),
                 postgresql_where=db.text("kind = 'earn' AND payment_id IS NOT NULL")),
        db.Index('ux_loyalty_earn_attempt', 'payment_attempt_id', unique=True,
                 sqlite_where=db.text("kind = 'earn' AND payment_attempt_id IS NOT NULL"),
                 postgresql_where=db.text("kind = 'earn' AND payment_attempt_id IS NOT NULL")),
    )
