from flask import Blueprint

public_bp = Blueprint('public', __name__)

from app.blueprints.public import booking_access, courses, eligibility, invoices, loyalty, packages, payments, profile, shops, slots, therapists  # noqa F401
