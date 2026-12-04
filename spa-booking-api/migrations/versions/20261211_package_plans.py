"""Manage saleable package definitions separately from immutable purchase snapshots.

Revision ID: 20261211_package_plans
Revises: 20261210_loyalty_attempts
"""
import sqlalchemy as sa
from alembic import op

revision = '20261211_package_plans'
down_revision = '20261210_loyalty_attempts'
branch_labels = None
depends_on = None


def upgrade():
    table = op.create_table(
        'package_plans',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('description', sa.String(500), nullable=False, server_default=''),
        sa.Column('days', sa.Integer(), nullable=False, unique=True),
        sa.Column('base_day_price', sa.Integer(), nullable=False),
        sa.Column('discount_percent', sa.Integer(), nullable=False),
        sa.Column('price', sa.Integer(), nullable=False),
        sa.Column('bonus_tickets', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('session_minutes', sa.Integer(), nullable=False, server_default='60'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint('days > 0 AND base_day_price >= 0 AND price >= 0 AND bonus_tickets >= 0',
                           name='check_package_plan_values'),
        sa.CheckConstraint('discount_percent >= 0 AND discount_percent <= 100', name='check_package_plan_discount'),
        sa.CheckConstraint('session_minutes = 60', name='check_package_plan_session'),
    )
    op.bulk_insert(table, [
        {'name': f'{days}-day package', 'description': '', 'days': days, 'base_day_price': 300000,
         'discount_percent': discount, 'price': 300000 * days * (100 - discount) // 100,
         'bonus_tickets': tickets, 'session_minutes': 60, 'is_active': True}
        for days, discount, tickets in ((30, 20, 1), (90, 25, 5), (180, 30, 15), (365, 35, 40))
    ])
    with op.batch_alter_table('membership_packages') as batch:
        batch.add_column(sa.Column('plan_id', sa.Integer(), sa.ForeignKey('package_plans.id', name='fk_membership_package_plan'), nullable=True))
    op.create_index('ix_membership_packages_plan_id', 'membership_packages', ['plan_id'])
    op.execute('UPDATE membership_packages SET plan_id = (SELECT id FROM package_plans WHERE days = membership_packages.plan_days)')


def downgrade():
    op.drop_index('ix_membership_packages_plan_id', table_name='membership_packages')
    with op.batch_alter_table('membership_packages') as batch:
        batch.drop_column('plan_id')
    op.drop_table('package_plans')
