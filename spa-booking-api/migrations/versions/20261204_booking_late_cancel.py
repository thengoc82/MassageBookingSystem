"""Record when and how a booking was cancelled (late cancellations are tracked).

Revision ID: 20261204_late_cancel
Revises: 20261202_course_descriptions
"""
import sqlalchemy as sa
from alembic import op

revision = '20261204_late_cancel'
down_revision = '20261202_course_descriptions'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('bookings') as batch:
        batch.add_column(sa.Column('cancelled_at', sa.DateTime(), nullable=True))
        batch.add_column(sa.Column('late_cancel', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    with op.batch_alter_table('bookings') as batch:
        batch.drop_column('late_cancel')
        batch.drop_column('cancelled_at')
