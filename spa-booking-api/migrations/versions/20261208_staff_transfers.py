"""Temporary transfers of a therapist between branches.

Revision ID: 20261208_staff_transfers
Revises: 20261207_profile_links
"""
import sqlalchemy as sa
from alembic import op

revision = '20261208_staff_transfers'
down_revision = '20261207_profile_links'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'staff_transfers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('therapist_id', sa.Integer(), sa.ForeignKey('therapists.id'), nullable=False),
        sa.Column('from_shop_id', sa.Integer(), sa.ForeignKey('shops.id'), nullable=False),
        sa.Column('to_shop_id', sa.Integer(), sa.ForeignKey('shops.id'), nullable=False),
        sa.Column('transfer_date', sa.Date(), nullable=False),
        sa.Column('start_time', sa.Time(), nullable=False),
        sa.Column('end_time', sa.Time(), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('hold_expires_at', sa.DateTime(), nullable=True),
        sa.Column('requested_by', sa.String(100), nullable=True),
        sa.Column('decided_by', sa.String(100), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled')", name='check_transfer_status'),
        sa.CheckConstraint('end_time > start_time', name='check_transfer_time'),
        sa.CheckConstraint('from_shop_id != to_shop_id', name='check_transfer_shops'),
    )
    op.create_index('ix_staff_transfers_therapist_id', 'staff_transfers', ['therapist_id'])
    op.create_index('ix_staff_transfers_from_shop_id', 'staff_transfers', ['from_shop_id'])
    op.create_index('ix_staff_transfers_to_shop_id', 'staff_transfers', ['to_shop_id'])
    op.create_index('ix_staff_transfers_transfer_date', 'staff_transfers', ['transfer_date'])


def downgrade():
    op.drop_table('staff_transfers')
