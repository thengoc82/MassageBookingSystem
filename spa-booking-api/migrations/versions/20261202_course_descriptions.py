"""Add optional, business-authored course descriptions.

Revision ID: 20261202_course_descriptions
Revises: 20261202_beds_profiles
"""
import sqlalchemy as sa
from alembic import op

revision = '20261202_course_descriptions'
down_revision = '20261202_beds_profiles'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('courses') as batch:
        batch.add_column(sa.Column('description', sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table('courses') as batch:
        batch.drop_column('description')
