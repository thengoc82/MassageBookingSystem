from datetime import datetime

from app.extensions import db


class Customer(db.Model):
    __tablename__ = 'customers'

    id = db.Column(db.Integer, primary_key=True)
    phone_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    member_rank = db.Column(db.String(20), nullable=False, default='Bronze')
    visit_count = db.Column(db.Integer, nullable=False, default=0)
    is_blocked = db.Column(db.Boolean, nullable=False, default=False)
    # Set when this phone was linked into another customer's profile (shared points and rank).
    profile_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    bookings = db.relationship('Booking', back_populates='customer', lazy='dynamic')
    restrictions = db.relationship('CustomerRestriction', back_populates='customer', lazy='dynamic')
