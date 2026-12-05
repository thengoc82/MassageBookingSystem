"""Store paid add-ons selected during package purchase.

Revision ID: 20261219_package_addons
Revises: 20261218_merge_bank_transactions
"""

import sqlalchemy as sa
from alembic import op

revision = '20261219_package_addons'
down_revision = '20261218_merge_bank_transactions'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('membership_packages') as batch:
        batch.add_column(sa.Column('addons_json', sa.Text(), nullable=False, server_default='[]'))
        batch.add_column(sa.Column('addon_total', sa.Integer(), nullable=False, server_default='0'))


def downgrade():
    with op.batch_alter_table('membership_packages') as batch:
        batch.drop_column('addon_total')
        batch.drop_column('addons_json')
