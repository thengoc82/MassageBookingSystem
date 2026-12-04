from datetime import datetime

from app.extensions import db


class PackagePlan(db.Model):
    """The saleable offer; purchases snapshot its terms in membership_packages."""
    __tablename__ = 'package_plans'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(500), nullable=False, default='')
    days = db.Column(db.Integer, nullable=False, unique=True)
    base_day_price = db.Column(db.Integer, nullable=False)
    discount_percent = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Integer, nullable=False)
    bonus_tickets = db.Column(db.Integer, nullable=False, default=0)
    session_minutes = db.Column(db.Integer, nullable=False, default=60)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.CheckConstraint('days > 0 AND base_day_price >= 0 AND price >= 0 AND bonus_tickets >= 0',
                           name='check_package_plan_values'),
        db.CheckConstraint('discount_percent >= 0 AND discount_percent <= 100',
                           name='check_package_plan_discount'),
        db.CheckConstraint('session_minutes = 60', name='check_package_plan_session'),
    )
