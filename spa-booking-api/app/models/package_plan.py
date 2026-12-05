from datetime import datetime

from app.extensions import db


class PackagePlan(db.Model):
    """The saleable offer; purchases snapshot its terms in membership_packages."""
    __tablename__ = 'package_plans'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(500), nullable=False, default='')
    package_type = db.Column(db.String(20), nullable=False, default='daily')
    days = db.Column(db.Integer, nullable=False)
    base_day_price = db.Column(db.Integer, nullable=False)
    discount_percent = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Integer, nullable=False)
    bonus_tickets = db.Column(db.Integer, nullable=False, default=0)
    session_minutes = db.Column(db.Integer, nullable=False, default=60)
    sessions_per_week = db.Column(db.Integer, nullable=True, default=1)
    fixed_weekday = db.Column(db.Integer, nullable=True)
    fixed_time = db.Column(db.Time, nullable=True)
    duration_value = db.Column(db.Integer, nullable=True)
    duration_unit = db.Column(db.String(10), nullable=True)
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id', name='fk_package_plan_shop'), nullable=True)
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id', name='fk_package_plan_course'), nullable=True)
    service_duration = db.Column(db.Integer, nullable=False, default=60)
    cancel_deadline_hours = db.Column(db.Integer, nullable=False, default=2)
    allow_makeup = db.Column(db.Boolean, nullable=False, default=True)
    max_makeup_sessions = db.Column(db.Integer, nullable=False, default=2)
    expire_unused_sessions = db.Column(db.Boolean, nullable=False, default=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.CheckConstraint("package_type IN ('standard', 'daily', 'weekly')", name='check_package_plan_type'),
        db.CheckConstraint('days > 0 AND base_day_price >= 0 AND price >= 0 AND bonus_tickets >= 0',
                           name='check_package_plan_values'),
        db.CheckConstraint('discount_percent >= 0 AND discount_percent <= 100',
                           name='check_package_plan_discount'),
        db.CheckConstraint('session_minutes > 0 AND service_duration > 0', name='check_package_plan_session'),
        db.CheckConstraint('fixed_weekday IS NULL OR (fixed_weekday >= 0 AND fixed_weekday <= 6)',
                           name='check_package_plan_weekday'),
        db.CheckConstraint("duration_unit IS NULL OR duration_unit IN ('weeks', 'months')",
                           name='check_package_plan_duration_unit'),
        db.CheckConstraint('cancel_deadline_hours >= 0 AND max_makeup_sessions >= 0',
                           name='check_package_plan_policies'),
    )
