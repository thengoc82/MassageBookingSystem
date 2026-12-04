from datetime import datetime

from app.extensions import db


class BankTransaction(db.Model):
    """One incoming-money notification from the bank gateway, kept as received for reconciliation."""
    __tablename__ = 'bank_transactions'

    id = db.Column(db.Integer, primary_key=True)
    provider = db.Column(db.String(20), nullable=False, default='sepay')
    # The gateway's own id; unique so a retried notification is recognised.
    external_id = db.Column(db.String(64), nullable=False, unique=True)
    amount = db.Column(db.Integer, nullable=False)
    content = db.Column(db.String(500), nullable=True)
    bank_reference = db.Column(db.String(64), nullable=True)
    account_number = db.Column(db.String(30), nullable=True)
    transaction_time = db.Column(db.String(30), nullable=True)
    # matched / amount_mismatch / unmatched; resolved_by is set when an admin handled it by hand.
    result = db.Column(db.String(20), nullable=False)
    payment_id = db.Column(db.Integer, db.ForeignKey('payments.id'), nullable=True)
    package_id = db.Column(db.Integer, db.ForeignKey('membership_packages.id'), nullable=True)
    resolved_by = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
