from flask import Blueprint

admin_bp = Blueprint('admin', __name__)

from app.blueprints.admin import bank_transactions, beds, booking_slots, bookings, courses, customer_restrictions, customers, packages, payments, profile_links, shops, uploads, staff_transfers, therapist_shifts, therapists
