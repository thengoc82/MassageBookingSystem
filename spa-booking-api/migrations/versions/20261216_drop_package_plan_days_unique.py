"""Allow multiple package plans (e.g. weekly 3/6/12 months) to share days values.

Revision ID: 20261216_drop_days_unique
Revises: 20261215_weekly_packages
"""
import sqlalchemy as sa
from alembic import op

revision = '20261216_drop_days_unique'
down_revision = '20261215_weekly_packages'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    ucs = [uc for uc in inspector.get_unique_constraints('package_plans') if uc.get('column_names') == ['days']]
    if bind.dialect.name == 'sqlite':
        if ucs:
            naming = {'uq': 'uq_%(table_name)s_%(column_0_name)s'}
            with op.batch_alter_table('package_plans', naming_convention=naming, recreate='always') as batch:
                batch.drop_constraint('uq_package_plans_days', type_='unique')
    else:
        for uc in ucs:
            if uc.get('name'):
                op.drop_constraint(uc['name'], 'package_plans', type_='unique')


def downgrade():
    with op.batch_alter_table('package_plans') as batch:
        batch.create_unique_constraint('uq_package_plans_days', ['days'])
