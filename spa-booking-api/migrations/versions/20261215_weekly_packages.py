"""Add weekly recurring package configuration, policies, and makeup tracking.

Revision ID: 20261215_weekly_packages
Revises: 20261214_package_qr_payments
"""
import sqlalchemy as sa
from alembic import op

revision = '20261215_weekly_packages'
down_revision = '20261214_package_qr_payments'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('package_plans') as batch:
        batch.add_column(sa.Column('package_type', sa.String(20), nullable=False, server_default='daily'))
        batch.add_column(sa.Column('sessions_per_week', sa.Integer(), nullable=True, server_default='1'))
        batch.add_column(sa.Column('fixed_weekday', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('fixed_time', sa.Time(), nullable=True))
        batch.add_column(sa.Column('duration_value', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('duration_unit', sa.String(10), nullable=True))
        batch.add_column(sa.Column('shop_id', sa.Integer(), sa.ForeignKey('shops.id', name='fk_package_plan_shop'), nullable=True))
        batch.add_column(sa.Column('course_id', sa.Integer(), sa.ForeignKey('courses.id', name='fk_package_plan_course'), nullable=True))
        batch.add_column(sa.Column('service_duration', sa.Integer(), nullable=False, server_default='60'))
        batch.add_column(sa.Column('cancel_deadline_hours', sa.Integer(), nullable=False, server_default='2'))
        batch.add_column(sa.Column('allow_makeup', sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.add_column(sa.Column('max_makeup_sessions', sa.Integer(), nullable=False, server_default='2'))
        batch.add_column(sa.Column('expire_unused_sessions', sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.drop_constraint('check_package_plan_session', type_='check')
        batch.create_check_constraint('check_package_plan_session', 'session_minutes > 0 AND service_duration > 0')
        batch.create_check_constraint('check_package_plan_type', "package_type IN ('standard', 'daily', 'weekly')")
        batch.create_check_constraint('check_package_plan_weekday', 'fixed_weekday IS NULL OR (fixed_weekday >= 0 AND fixed_weekday <= 6)')
        batch.create_check_constraint('check_package_plan_duration_unit', "duration_unit IS NULL OR duration_unit IN ('weeks', 'months')")
        batch.create_check_constraint('check_package_plan_policies', 'cancel_deadline_hours >= 0 AND max_makeup_sessions >= 0')

    with op.batch_alter_table('membership_packages') as batch:
        batch.add_column(sa.Column('package_type', sa.String(20), nullable=False, server_default='daily'))
        batch.add_column(sa.Column('total_sessions', sa.Integer(), nullable=False, server_default='0'))
        batch.add_column(sa.Column('fixed_weekday', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('duration_value', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('duration_unit', sa.String(10), nullable=True))
        batch.add_column(sa.Column('service_duration', sa.Integer(), nullable=False, server_default='60'))
        batch.add_column(sa.Column('cancel_deadline_hours', sa.Integer(), nullable=False, server_default='2'))
        batch.add_column(sa.Column('allow_makeup', sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.add_column(sa.Column('max_makeup_sessions', sa.Integer(), nullable=False, server_default='2'))
        batch.add_column(sa.Column('makeup_sessions_used', sa.Integer(), nullable=False, server_default='0'))
        batch.add_column(sa.Column('makeup_credits', sa.Integer(), nullable=False, server_default='0'))
        batch.add_column(sa.Column('expire_unused_sessions', sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.add_column(sa.Column('activated_at', sa.DateTime(), nullable=True))
        batch.drop_constraint('check_package_status', type_='check')
        batch.create_check_constraint('check_package_status', "status IN ('pending', 'active', 'cancelled', 'expired')")
        batch.create_check_constraint('check_package_type', "package_type IN ('standard', 'daily', 'weekly')")
        batch.create_check_constraint('check_package_makeup', 'makeup_sessions_used >= 0 AND makeup_credits >= 0')

    op.execute("UPDATE membership_packages SET total_sessions = plan_days WHERE total_sessions = 0")


def downgrade():
    with op.batch_alter_table('membership_packages') as batch:
        batch.drop_constraint('check_package_makeup', type_='check')
        batch.drop_constraint('check_package_type', type_='check')
        batch.drop_constraint('check_package_status', type_='check')
        batch.create_check_constraint('check_package_status', "status IN ('pending', 'active', 'cancelled')")
        for col in ('activated_at', 'expire_unused_sessions', 'makeup_credits', 'makeup_sessions_used',
                    'max_makeup_sessions', 'allow_makeup', 'cancel_deadline_hours', 'service_duration',
                    'duration_unit', 'duration_value', 'fixed_weekday', 'total_sessions', 'package_type'):
            batch.drop_column(col)

    with op.batch_alter_table('package_plans') as batch:
        batch.drop_constraint('check_package_plan_policies', type_='check')
        batch.drop_constraint('check_package_plan_duration_unit', type_='check')
        batch.drop_constraint('check_package_plan_weekday', type_='check')
        batch.drop_constraint('check_package_plan_type', type_='check')
        batch.drop_constraint('check_package_plan_session', type_='check')
        batch.create_check_constraint('check_package_plan_session', 'session_minutes = 60')
        for col in ('expire_unused_sessions', 'max_makeup_sessions', 'allow_makeup', 'cancel_deadline_hours',
                    'service_duration', 'course_id', 'shop_id', 'duration_unit', 'duration_value',
                    'fixed_time', 'fixed_weekday', 'sessions_per_week', 'package_type'):
            batch.drop_column(col)
