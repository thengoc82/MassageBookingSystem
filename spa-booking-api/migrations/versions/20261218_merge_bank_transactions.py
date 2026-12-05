"""Merge the bank transaction migration with the current main migration chain.

Revision ID: 20261218_merge_bank_transactions
Revises: 20261209_bank_transactions, 20261217_booking_loyalty_discounts
"""

revision = '20261218_merge_bank_transactions'
down_revision = ('20261209_bank_transactions', '20261217_booking_loyalty_discounts')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
