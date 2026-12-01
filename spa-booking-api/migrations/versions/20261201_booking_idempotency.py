"""Store the original result of keyed booking creation requests."""

import sqlalchemy as sa
from alembic import op

revision = '20261201_booking_idempotency'
down_revision = '20261201_therapist_courses'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('bookings') as batch:
        batch.add_column(sa.Column('idempotency_key', sa.String(length=36), nullable=True))
        batch.add_column(sa.Column('idempotency_fingerprint', sa.String(length=64), nullable=True))
        batch.add_column(sa.Column('creation_response_json', sa.Text(), nullable=True))
        batch.create_unique_constraint('uq_bookings_idempotency_key', ['idempotency_key'])


def downgrade():
    with op.batch_alter_table('bookings') as batch:
        batch.drop_constraint('uq_bookings_idempotency_key', type_='unique')
        batch.drop_column('creation_response_json')
        batch.drop_column('idempotency_fingerprint')
        batch.drop_column('idempotency_key')
