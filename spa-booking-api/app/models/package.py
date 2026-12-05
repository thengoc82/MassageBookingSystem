from datetime import datetime

from app.extensions import db


class MembershipPackage(db.Model):
    """A prepaid block of daily 60-minute massages at a fixed time, with bonus tickets."""
    __tablename__ = 'membership_packages'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False, index=True)
    plan_id = db.Column(db.Integer, db.ForeignKey('package_plans.id'), nullable=True, index=True)
    package_type = db.Column(db.String(20), nullable=False, default='daily')
    phone_number = db.Column(db.String(20), nullable=False, index=True)
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id'), nullable=False)
    plan_days = db.Column(db.Integer, nullable=False)
    total_sessions = db.Column(db.Integer, nullable=False, default=0)
    slot_time = db.Column(db.Time, nullable=False)
    fixed_weekday = db.Column(db.Integer, nullable=True)
    duration_value = db.Column(db.Integer, nullable=True)
    duration_unit = db.Column(db.String(10), nullable=True)
    service_duration = db.Column(db.Integer, nullable=False, default=60)
    therapist_id = db.Column(db.Integer, db.ForeignKey('therapists.id'), nullable=True)
    therapist_gender = db.Column(db.String(10), nullable=True)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    base_day_price = db.Column(db.Integer, nullable=False)
    discount_percent = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(12), nullable=False, default='pending')
    bonus_tickets_total = db.Column(db.Integer, nullable=False, default=0)
    bonus_tickets_used = db.Column(db.Integer, nullable=False, default=0)
    hold_days_used = db.Column(db.Integer, nullable=False, default=0)
    cancel_deadline_hours = db.Column(db.Integer, nullable=False, default=2)
    allow_makeup = db.Column(db.Boolean, nullable=False, default=True)
    max_makeup_sessions = db.Column(db.Integer, nullable=False, default=2)
    makeup_sessions_used = db.Column(db.Integer, nullable=False, default=0)
    makeup_credits = db.Column(db.Integer, nullable=False, default=0)
    expire_unused_sessions = db.Column(db.Boolean, nullable=False, default=True)
    # Days that do not consume a session (holds and days returned by an early cancel), ISO dates.
    addons_json = db.Column(db.Text, nullable=False, default='[]', server_default='[]')
    addon_total = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    skip_dates_json = db.Column(db.Text, nullable=False, default='[]')
    transfer_count = db.Column(db.Integer, nullable=False, default=0)
    original_phone = db.Column(db.String(20), nullable=True)
    payment_method = db.Column(db.String(20), nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    activated_at = db.Column(db.DateTime, nullable=True)
    confirmed_by = db.Column(db.String(100), nullable=True)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    refund_amount = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.CheckConstraint("package_type IN ('standard', 'daily', 'weekly')", name='check_package_type'),
        db.CheckConstraint("status IN ('pending', 'active', 'cancelled', 'expired')", name='check_package_status'),
        db.CheckConstraint('plan_days > 0 AND price >= 0', name='check_package_amounts'),
        db.CheckConstraint('bonus_tickets_used >= 0 AND bonus_tickets_used <= bonus_tickets_total',
                           name='check_package_tickets'),
        db.CheckConstraint('makeup_sessions_used >= 0 AND makeup_credits >= 0', name='check_package_makeup'),
    )
