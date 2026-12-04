"""Extend existing staff transfers to a dated assignment period.

Revision ID: 20261212_transfer_periods
Revises: 20261211_package_plans
"""
import sqlalchemy as sa
from alembic import op

revision = '20261212_transfer_periods'
down_revision = '20261211_package_plans'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('staff_transfers') as batch:
        batch.add_column(sa.Column('end_date', sa.Date(), nullable=True))
        batch.add_column(sa.Column('reason', sa.String(500), nullable=False, server_default='Staff shortage'))
        batch.add_column(sa.Column('course_id', sa.Integer(),
                                   sa.ForeignKey('courses.id', name='fk_transfer_course'), nullable=True))
    op.execute('UPDATE staff_transfers SET end_date = transfer_date WHERE end_date IS NULL')
    with op.batch_alter_table('staff_transfers') as batch:
        batch.alter_column('end_date', nullable=False)
        batch.create_check_constraint('check_transfer_dates', 'end_date >= transfer_date')
    op.create_index('ix_staff_transfers_end_date', 'staff_transfers', ['end_date'])


def downgrade():
    op.drop_index('ix_staff_transfers_end_date', table_name='staff_transfers')
    with op.batch_alter_table('staff_transfers') as batch:
        batch.drop_constraint('check_transfer_dates', type_='check')
        batch.drop_column('course_id')
        batch.drop_column('reason')
        batch.drop_column('end_date')
