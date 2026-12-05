"""Link loyalty earnings to simulated payment attempts.

Revision ID: 20261210_loyalty_attempts
Revises: 20261209_merge_payments
"""
import sqlalchemy as sa
from alembic import op

revision = '20261210_loyalty_attempts'
down_revision = '20261209_merge_payments'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('loyalty_entries') as batch:
        batch.add_column(sa.Column('payment_attempt_id', sa.Integer(),
                                   sa.ForeignKey('payment_attempts.id', name='fk_loyalty_attempt'), nullable=True))
    op.create_index('ix_loyalty_entries_payment_attempt_id', 'loyalty_entries', ['payment_attempt_id'])
    op.create_index('ux_loyalty_earn_payment', 'loyalty_entries', ['payment_id'], unique=True,
                    sqlite_where=sa.text("kind = 'earn' AND payment_id IS NOT NULL"),
                    postgresql_where=sa.text("kind = 'earn' AND payment_id IS NOT NULL"))
    op.create_index('ux_loyalty_earn_attempt', 'loyalty_entries', ['payment_attempt_id'], unique=True,
                    sqlite_where=sa.text("kind = 'earn' AND payment_attempt_id IS NOT NULL"),
                    postgresql_where=sa.text("kind = 'earn' AND payment_attempt_id IS NOT NULL"))


def downgrade():
    op.drop_index('ux_loyalty_earn_attempt', table_name='loyalty_entries')
    op.drop_index('ux_loyalty_earn_payment', table_name='loyalty_entries')
    op.drop_index('ix_loyalty_entries_payment_attempt_id', table_name='loyalty_entries')
    with op.batch_alter_table('loyalty_entries') as batch:
        batch.drop_column('payment_attempt_id')
