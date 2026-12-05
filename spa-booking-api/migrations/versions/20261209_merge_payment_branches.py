"""Merge payment-holds and membership-package migration histories.

Revision ID: 20261209_merge_payments
Revises: 20261204_payment_holds, 20261208_staff_transfers
"""

revision = '20261209_merge_payments'
down_revision = ('20261204_payment_holds', '20261208_staff_transfers')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
