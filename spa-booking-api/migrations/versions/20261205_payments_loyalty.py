"""Payments, bills, the loyalty ledger and a price snapshot on bookings.

Revision ID: 20261205_payments_loyalty
Revises: 20261204_late_cancel
"""
import sqlalchemy as sa
from alembic import op

revision = '20261205_payments_loyalty'
down_revision = '20261204_late_cancel'
branch_labels = None
depends_on = None


def upgrade():
    if 'total_amount' not in {column['name'] for column in sa.inspect(op.get_bind()).get_columns('bookings')}:
        with op.batch_alter_table('bookings') as batch:
            batch.add_column(sa.Column('total_amount', sa.Integer(), nullable=True))

    op.create_table(
        'payments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('booking_id', sa.Integer(), sa.ForeignKey('bookings.id'), nullable=False),
        sa.Column('customer_id', sa.Integer(), sa.ForeignKey('customers.id'), nullable=False),
        sa.Column('method', sa.String(20), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('subtotal', sa.Integer(), nullable=False),
        sa.Column('tier_name', sa.String(20), nullable=False, server_default='Bronze'),
        sa.Column('tier_discount', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('points_used', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('points_discount', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('amount', sa.Integer(), nullable=False),
        sa.Column('reference', sa.String(40), nullable=False),
        sa.Column('bill_number', sa.String(24), nullable=True, unique=True),
        sa.Column('idempotency_key', sa.String(36), nullable=True, unique=True),
        sa.Column('confirmed_by', sa.String(100), nullable=True),
        sa.Column('paid_at', sa.DateTime(), nullable=True),
        sa.Column('refunded_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint("method IN ('cash', 'qr', 'bank_transfer')", name='check_payment_method'),
        sa.CheckConstraint("status IN ('pending', 'paid', 'refunded', 'cancelled')", name='check_payment_status'),
        sa.CheckConstraint('subtotal >= 0 AND amount >= 0 AND points_used >= 0', name='check_payment_amounts'),
    )
    op.create_index('ix_payments_booking_id', 'payments', ['booking_id'])
    op.create_index('ix_payments_customer_id', 'payments', ['customer_id'])
    open_clause = sa.text("status IN ('pending', 'paid')")
    op.create_index(
        'ux_payments_one_open_per_booking', 'payments', ['booking_id'], unique=True,
        sqlite_where=open_clause, postgresql_where=open_clause,
    )

    op.create_table(
        'loyalty_entries',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('customer_id', sa.Integer(), sa.ForeignKey('customers.id'), nullable=False),
        sa.Column('payment_id', sa.Integer(), sa.ForeignKey('payments.id'), nullable=True),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('reward_points', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('spend', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('remaining', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('expires_at', sa.DateTime(), nullable=True),
        sa.Column('note', sa.String(200), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "kind IN ('earn', 'redeem', 'reverse_earn', 'restore_redeem')", name='check_loyalty_kind'),
        sa.CheckConstraint('remaining >= 0', name='check_loyalty_remaining'),
    )
    op.create_index('ix_loyalty_entries_customer_id', 'loyalty_entries', ['customer_id'])
    op.create_index('ix_loyalty_entries_payment_id', 'loyalty_entries', ['payment_id'])
    op.create_index('ix_loyalty_entries_created_at', 'loyalty_entries', ['created_at'])

    # Ranks now follow rolling 12-month spend. Nobody has paid yet, so everyone starts at Bronze.
    op.execute("UPDATE customers SET member_rank = 'Bronze'")


def downgrade():
    op.drop_table('loyalty_entries')
    op.drop_index('ux_payments_one_open_per_booking', table_name='payments')
    op.drop_table('payments')
    # The payment-holds branch may still need this shared column.
