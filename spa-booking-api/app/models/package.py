from datetime import datetime

from app.extensions import db


class MembershipPackage(db.Model):
    """A prepaid block of daily 60-minute massages at a fixed time, with bonus tickets."""
    __tablename__ = 'membership_packages'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False, index=True)
    plan_id = db.Column(db.Integer, db.ForeignKey('package_plans.id'), nullable=True, index=True)
    phone_number = db.Column(db.String(20), nullable=False, index=True)
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id'), nullable=False)
    plan_days = db.Column(db.Integer, nullable=False)
    slot_time = db.Column(db.Time, nullable=False)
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
    # Days that do not consume a session (holds and days returned by an early cancel), ISO dates.
    skip_dates_json = db.Column(db.Text, nullable=False, default='[]')
    transfer_count = db.Column(db.Integer, nullable=False, default=0)
    original_phone = db.Column(db.String(20), nullable=True)
    payment_method = db.Column(db.String(20), nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    confirmed_by = db.Column(db.String(100), nullable=True)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    refund_amount = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.CheckConstraint("status IN ('pending', 'active', 'cancelled')", name='check_package_status'),
        db.CheckConstraint('plan_days > 0 AND price >= 0', name='check_package_amounts'),
        db.CheckConstraint('bonus_tickets_used >= 0 AND bonus_tickets_used <= bonus_tickets_total',
                           name='check_package_tickets'),
    )
