"""Add payment_method to bookings and remove bank_transfer from payment method check.

Revision ID: 20261213_payment_method
Revises: 20261212_transfer_periods
"""
import sqlalchemy as sa
from alembic import op

revision = '20261213_payment_method'
down_revision = '20261212_transfer_periods'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('bookings') as batch:
        batch.add_column(sa.Column('payment_method', sa.String(30), nullable=True))

    op.execute("UPDATE payments SET method = 'qr' WHERE method = 'bank_transfer'")
    with op.batch_alter_table('payments') as batch:
        batch.drop_constraint('check_payment_method', type_='check')
        batch.create_check_constraint('check_payment_method', "method IN ('cash', 'qr')")


def downgrade():
    with op.batch_alter_table('payments') as batch:
        batch.drop_constraint('check_payment_method', type_='check')
        batch.create_check_constraint('check_payment_method', "method IN ('cash', 'qr', 'bank_transfer')")

    with op.batch_alter_table('bookings') as batch:
        batch.drop_column('payment_method')
