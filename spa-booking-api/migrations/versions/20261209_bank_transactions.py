"""bank transactions

Revision ID: 20261209_bank_transactions
Revises: 20261208_staff_transfers
"""
from alembic import op
import sqlalchemy as sa

revision = '20261209_bank_transactions'
down_revision = '20261208_staff_transfers'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'bank_transactions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('provider', sa.String(20), nullable=False, server_default='sepay'),
        sa.Column('external_id', sa.String(64), nullable=False, unique=True),
        sa.Column('amount', sa.Integer(), nullable=False),
        sa.Column('content', sa.String(500)),
        sa.Column('bank_reference', sa.String(64)),
        sa.Column('account_number', sa.String(30)),
        sa.Column('transaction_time', sa.String(30)),
        sa.Column('result', sa.String(20), nullable=False),
        sa.Column('payment_id', sa.Integer(), sa.ForeignKey('payments.id')),
        sa.Column('package_id', sa.Integer(), sa.ForeignKey('membership_packages.id')),
        sa.Column('resolved_by', sa.String(100)),
        sa.Column('created_at', sa.DateTime()),
    )


def downgrade():
    op.drop_table('bank_transactions')
