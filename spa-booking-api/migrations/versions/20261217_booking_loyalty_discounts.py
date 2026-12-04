"""Add loyalty discount snapshot columns to bookings.

Revision ID: 20261217_booking_loyalty_discounts
Revises: 20261216_drop_days_unique
"""
import sqlalchemy as sa
from alembic import op

revision = '20261217_booking_loyalty_discounts'
down_revision = '20261216_drop_days_unique'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('bookings') as batch:
        batch.add_column(sa.Column('original_amount', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('loyalty_rank', sa.String(length=20), nullable=True))
        batch.add_column(sa.Column('discount_percent', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('discount_amount', sa.Integer(), nullable=True))


def downgrade():
    with op.batch_alter_table('bookings') as batch:
        batch.drop_column('discount_amount')
        batch.drop_column('discount_percent')
        batch.drop_column('loyalty_rank')
        batch.drop_column('original_amount')
