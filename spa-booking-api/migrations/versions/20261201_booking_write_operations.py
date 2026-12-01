"""Record modify and cancel results in the same booking transaction."""

import sqlalchemy as sa
from alembic import op

revision = '20261201_booking_write_operations'
down_revision = '20261201_booking_idempotency'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'booking_write_operations',
        sa.Column('operation_id', sa.String(length=36), primary_key=True),
        sa.Column('booking_id', sa.Integer(), sa.ForeignKey('bookings.id'), nullable=False),
        sa.Column('action', sa.String(length=10), nullable=False),
        sa.Column('fingerprint', sa.String(length=64), nullable=False),
        sa.Column('response_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_booking_write_operations_booking_id', 'booking_write_operations', ['booking_id'])


def downgrade():
    op.drop_index('ix_booking_write_operations_booking_id', table_name='booking_write_operations')
    op.drop_table('booking_write_operations')
