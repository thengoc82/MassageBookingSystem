from datetime import datetime

from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db

therapist_courses = db.Table(
    'therapist_courses',
    db.Column('therapist_id', db.Integer, db.ForeignKey('therapists.id', ondelete='CASCADE'), primary_key=True),
    db.Column('course_id', db.Integer, db.ForeignKey('courses.id', ondelete='CASCADE'), primary_key=True),
)


class Therapist(db.Model):
    __tablename__ = 'therapists'

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    gender = db.Column(db.String(10), nullable=False)
    phone_number = db.Column(db.String(20), unique=True, nullable=True)
    username = db.Column(db.String(50), unique=True, nullable=True)
    password = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(10), nullable=False, default='active')
    experience_years = db.Column(db.Integer, nullable=True)
    specialties = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    shop = db.relationship('Shop', back_populates='therapists')
    shifts = db.relationship('TherapistShift', back_populates='therapist', lazy='dynamic')
    bookings = db.relationship('Booking', back_populates='therapist', lazy='dynamic')
    qualified_courses = db.relationship('Course', secondary=therapist_courses)

    __table_args__ = (
        db.CheckConstraint("gender IN ('Male', 'Female')", name='check_gender'),
    )

    def set_password(self, password):
        self.password = generate_password_hash(password, method='pbkdf2:sha256')

    def check_password(self, password):
        return check_password_hash(self.password, password) if self.password else False
