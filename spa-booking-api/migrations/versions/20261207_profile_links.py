"""Link several phone numbers into one customer profile.

Revision ID: 20261207_profile_links
Revises: 20261206_packages
"""
import sqlalchemy as sa
from alembic import op

revision = '20261207_profile_links'
down_revision = '20261206_packages'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('customers') as batch:
        batch.add_column(sa.Column('profile_id', sa.Integer(), nullable=True))
        batch.create_foreign_key('fk_customers_profile', 'customers', ['profile_id'], ['id'])
        batch.create_index('ix_customers_profile_id', ['profile_id'])


def downgrade():
    with op.batch_alter_table('customers') as batch:
        batch.drop_index('ix_customers_profile_id')
        batch.drop_constraint('fk_customers_profile', type_='foreignkey')
        batch.drop_column('profile_id')
