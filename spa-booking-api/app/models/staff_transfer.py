from datetime import datetime

from app.extensions import db


class StaffTransfer(db.Model):
    """A therapist lent to another branch for one service window, plus the travel time around it."""
    __tablename__ = 'staff_transfers'

    id = db.Column(db.Integer, primary_key=True)
    therapist_id = db.Column(db.Integer, db.ForeignKey('therapists.id'), nullable=False, index=True)
    from_shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False, index=True)
    to_shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False, index=True)
    transfer_date = db.Column(db.Date, nullable=False, index=True)
    end_date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    status = db.Column(db.String(12), nullable=False, default='pending')
    reason = db.Column(db.String(500), nullable=False, default='Staff shortage')
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id'), nullable=True)
    # A pending request holds the therapist until this moment; after it the hold lapses by itself.
    hold_expires_at = db.Column(db.DateTime, nullable=True)
    requested_by = db.Column(db.String(100), nullable=True)
    decided_by = db.Column(db.String(100), nullable=True)
    decided_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    therapist = db.relationship('Therapist')

    __table_args__ = (
        db.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled')", name='check_transfer_status'),
        db.CheckConstraint('end_time > start_time', name='check_transfer_time'),
        db.CheckConstraint('end_date >= transfer_date', name='check_transfer_dates'),
        db.CheckConstraint('from_shop_id != to_shop_id', name='check_transfer_shops'),
    )
