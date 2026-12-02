"""add beds, per-guest bed assignment, staff profile and shop display fields

Revision ID: 20261202_beds_profiles
Revises: 20261201_booking_write_operations
Create Date: 2026-12-02 00:00:00.000000

"""
import sqlalchemy as sa
from alembic import op

revision = '20261202_beds_profiles'
down_revision = '20261201_booking_write_operations'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'beds',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('shop_id', sa.Integer(), sa.ForeignKey('shops.id'), nullable=False, index=True),
        sa.Column('name', sa.String(50), nullable=False),
        sa.Column('status', sa.String(10), nullable=False, server_default='active'),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('shop_id', 'name', name='uq_bed_shop_name'),
        sa.CheckConstraint("status IN ('active', 'inactive')", name='check_bed_status'),
    )

    with op.batch_alter_table('booking_therapists') as batch:
        batch.add_column(sa.Column('bed_id', sa.Integer(), nullable=True))
        batch.create_index('ix_booking_therapists_bed_id', ['bed_id'])
        batch.create_foreign_key('fk_booking_therapists_bed', 'beds', ['bed_id'], ['id'], ondelete='SET NULL')

    with op.batch_alter_table('therapists') as batch:
        batch.add_column(sa.Column('employee_code', sa.String(20), nullable=True))
        batch.add_column(sa.Column('photo_url', sa.String(255), nullable=True))
        batch.add_column(sa.Column('languages', sa.String(200), nullable=True))
        batch.add_column(sa.Column('bio', sa.Text(), nullable=True))
        batch.create_unique_constraint('uq_therapists_employee_code', ['employee_code'])

    with op.batch_alter_table('shops') as batch:
        batch.add_column(sa.Column('image_url', sa.String(255), nullable=True))
        batch.add_column(sa.Column('description', sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table('shops') as batch:
        batch.drop_column('description')
        batch.drop_column('image_url')

    with op.batch_alter_table('therapists') as batch:
        batch.drop_constraint('uq_therapists_employee_code', type_='unique')
        batch.drop_column('bio')
        batch.drop_column('languages')
        batch.drop_column('photo_url')
        batch.drop_column('employee_code')

    with op.batch_alter_table('booking_therapists') as batch:
        batch.drop_constraint('fk_booking_therapists_bed', type_='foreignkey')
        batch.drop_index('ix_booking_therapists_bed_id')
        batch.drop_column('bed_id')

    op.drop_table('beds')
