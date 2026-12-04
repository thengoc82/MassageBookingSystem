"""Allow payment_attempts and payments to link to membership_packages.

Revision ID: 20261214_package_qr_payments
Revises: 20261213_payment_method
"""
import sqlalchemy as sa
from alembic import op

revision = '20261214_package_qr_payments'
down_revision = '20261213_payment_method'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('payment_attempts') as batch:
        batch.alter_column('booking_id', existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column('package_id', sa.Integer(), sa.ForeignKey('membership_packages.id', name='fk_payment_attempts_package', ondelete='CASCADE'), nullable=True))
        batch.create_index('ix_payment_attempts_package_id', ['package_id'])
        batch.create_check_constraint('check_payment_attempt_target', 'booking_id IS NOT NULL OR package_id IS NOT NULL')

    with op.batch_alter_table('payments') as batch:
        batch.alter_column('booking_id', existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column('package_id', sa.Integer(), sa.ForeignKey('membership_packages.id', name='fk_payments_package'), nullable=True))
        batch.create_index('ix_payments_package_id', ['package_id'])
        batch.create_check_constraint('check_payment_target', 'booking_id IS NOT NULL OR package_id IS NOT NULL')

    op.create_index(
        'ux_payments_one_open_per_package',
        'payments',
        ['package_id'],
        unique=True,
        sqlite_where=sa.text("status IN ('pending', 'paid') AND package_id IS NOT NULL"),
        postgresql_where=sa.text("status IN ('pending', 'paid') AND package_id IS NOT NULL"),
    )


def downgrade():
    op.drop_index('ux_payments_one_open_per_package', table_name='payments')

    with op.batch_alter_table('payments') as batch:
        batch.drop_constraint('check_payment_target', type_='check')
        batch.drop_index('ix_payments_package_id')
        batch.drop_column('package_id')
        batch.alter_column('booking_id', existing_type=sa.Integer(), nullable=False)

    with op.batch_alter_table('payment_attempts') as batch:
        batch.drop_constraint('check_payment_attempt_target', type_='check')
        batch.drop_index('ix_payment_attempts_package_id')
        batch.drop_column('package_id')
        batch.alter_column('booking_id', existing_type=sa.Integer(), nullable=False)
