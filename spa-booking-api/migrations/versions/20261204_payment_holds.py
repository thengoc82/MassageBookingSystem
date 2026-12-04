"""Add appointment holds, payment attempts, and booking payment statuses.

Revision ID: 20261204_payment_holds
Revises: 20261202_course_descriptions
Create Date: 2026-12-04 00:00:00.000000

"""
import sqlalchemy as sa
from alembic import op

revision = '20261204_payment_holds'
down_revision = '20261202_course_descriptions'
branch_labels = None
depends_on = None


def upgrade():
    if 'total_amount' not in {column['name'] for column in sa.inspect(op.get_bind()).get_columns('bookings')}:
        with op.batch_alter_table('bookings') as batch:
            batch.add_column(sa.Column('total_amount', sa.Integer(), nullable=True))
    with op.batch_alter_table('bookings') as batch:
        batch.add_column(sa.Column('currency', sa.String(10), nullable=False, server_default='VND'))
        batch.drop_constraint('check_status', type_='check')
        batch.create_check_constraint(
            'check_status',
            "status IN ('PENDING_PAYMENT', 'CONFIRMED', 'CHECKED_IN', 'IN_SERVICE', 'COMPLETED', "
            "'CANCELLED', 'NO_SHOW', 'EXPIRED', 'Booked', 'CheckedIn', 'CheckedOut', 'Cancelled')",
        )

    op.create_table(
        'appointment_holds',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('hold_uid', sa.String(36), nullable=False, unique=True),
        sa.Column('booking_id', sa.Integer(), sa.ForeignKey('bookings.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('shop_id', sa.Integer(), sa.ForeignKey('shops.id'), nullable=False, index=True),
        sa.Column('booking_date', sa.Date(), nullable=False),
        sa.Column('start_at', sa.DateTime(), nullable=False),
        sa.Column('end_at', sa.DateTime(), nullable=False),
        sa.Column('therapist_ids_json', sa.Text(), nullable=True),
        sa.Column('bed_ids_json', sa.Text(), nullable=True),
        sa.Column('number_of_people', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='ACTIVE', index=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False, index=True),
        sa.Column('converted_at', sa.DateTime(), nullable=True),
        sa.Column('released_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint('end_at > start_at', name='check_hold_interval'),
        sa.CheckConstraint('number_of_people > 0', name='check_hold_people'),
        sa.CheckConstraint("status IN ('ACTIVE', 'CONVERTED', 'RELEASED', 'EXPIRED')", name='check_hold_status'),
    )
    op.create_index('ix_holds_shop_date_status', 'appointment_holds', ['shop_id', 'booking_date', 'status'])

    op.create_table(
        'payment_attempts',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('booking_id', sa.Integer(), sa.ForeignKey('bookings.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('hold_id', sa.Integer(), sa.ForeignKey('appointment_holds.id', ondelete='SET NULL'), nullable=True, index=True),
        sa.Column('transaction_ref', sa.String(64), nullable=False, unique=True, index=True),
        sa.Column('idempotency_key', sa.String(36), nullable=True, unique=True),
        sa.Column('amount', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(10), nullable=False, server_default='VND'),
        sa.Column('status', sa.String(20), nullable=False, server_default='PENDING', index=True),
        sa.Column('attempt_number', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('qr_payload', sa.Text(), nullable=False),
        sa.Column('failure_reason', sa.String(255), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('processed_at', sa.DateTime(), nullable=True),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('amount >= 0', name='check_payment_amount'),
        sa.CheckConstraint('attempt_number >= 1', name='check_payment_attempt_number'),
        sa.CheckConstraint(
            "status IN ('PENDING', 'PAID', 'FAILED', 'EXPIRED', 'REFUND_PENDING', 'REFUNDED')",
            name='check_payment_status',
        ),
    )


def downgrade():
    op.drop_table('payment_attempts')
    op.drop_index('ix_holds_shop_date_status', table_name='appointment_holds')
    op.drop_table('appointment_holds')
    with op.batch_alter_table('bookings') as batch:
        batch.drop_constraint('check_status', type_='check')
        batch.create_check_constraint('check_status', "status IN ('Booked', 'CheckedIn', 'CheckedOut', 'Cancelled')")
        batch.drop_column('currency')
