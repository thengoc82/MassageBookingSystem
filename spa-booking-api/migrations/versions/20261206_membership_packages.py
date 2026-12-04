"""Membership packages and the booking columns that link a visit to one.

Revision ID: 20261206_packages
Revises: 20261205_payments_loyalty
"""
import sqlalchemy as sa
from alembic import op

revision = '20261206_packages'
down_revision = '20261205_payments_loyalty'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'membership_packages',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('code', sa.String(20), nullable=False, unique=True),
        sa.Column('customer_id', sa.Integer(), sa.ForeignKey('customers.id'), nullable=False),
        sa.Column('phone_number', sa.String(20), nullable=False),
        sa.Column('shop_id', sa.Integer(), sa.ForeignKey('shops.id'), nullable=False),
        sa.Column('course_id', sa.Integer(), sa.ForeignKey('courses.id'), nullable=False),
        sa.Column('plan_days', sa.Integer(), nullable=False),
        sa.Column('slot_time', sa.Time(), nullable=False),
        sa.Column('therapist_id', sa.Integer(), sa.ForeignKey('therapists.id'), nullable=True),
        sa.Column('therapist_gender', sa.String(10), nullable=True),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=False),
        sa.Column('base_day_price', sa.Integer(), nullable=False),
        sa.Column('discount_percent', sa.Integer(), nullable=False),
        sa.Column('price', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('bonus_tickets_total', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('bonus_tickets_used', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('hold_days_used', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('skip_dates_json', sa.Text(), nullable=False, server_default='[]'),
        sa.Column('transfer_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('original_phone', sa.String(20), nullable=True),
        sa.Column('payment_method', sa.String(20), nullable=True),
        sa.Column('paid_at', sa.DateTime(), nullable=True),
        sa.Column('confirmed_by', sa.String(100), nullable=True),
        sa.Column('cancelled_at', sa.DateTime(), nullable=True),
        sa.Column('refund_amount', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint("status IN ('pending', 'active', 'cancelled')", name='check_package_status'),
        sa.CheckConstraint('plan_days > 0 AND price >= 0', name='check_package_amounts'),
        sa.CheckConstraint('bonus_tickets_used >= 0 AND bonus_tickets_used <= bonus_tickets_total',
                           name='check_package_tickets'),
    )
    op.create_index('ix_membership_packages_code', 'membership_packages', ['code'])
    op.create_index('ix_membership_packages_customer_id', 'membership_packages', ['customer_id'])
    op.create_index('ix_membership_packages_phone_number', 'membership_packages', ['phone_number'])

    with op.batch_alter_table('bookings') as batch:
        batch.add_column(sa.Column('package_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('package_kind', sa.String(10), nullable=True))
        batch.create_foreign_key('fk_bookings_package', 'membership_packages', ['package_id'], ['id'])
        batch.create_index('ix_bookings_package_id', ['package_id'])


def downgrade():
    with op.batch_alter_table('bookings') as batch:
        batch.drop_index('ix_bookings_package_id')
        batch.drop_constraint('fk_bookings_package', type_='foreignkey')
        batch.drop_column('package_kind')
        batch.drop_column('package_id')
    op.drop_table('membership_packages')
