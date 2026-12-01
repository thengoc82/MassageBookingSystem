"""Track therapist course qualifications and public profile details.

Existing staff retain their current ability to perform their shop's courses.
Admins can then narrow assignments explicitly.
"""
import sqlalchemy as sa
from alembic import op

revision = '20261201_therapist_courses'
down_revision = '20261126_customer_restrictions'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('therapists') as batch:
        batch.add_column(sa.Column('experience_years', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('specialties', sa.String(500), nullable=True))
    op.create_table(
        'therapist_courses',
        sa.Column('therapist_id', sa.Integer(), sa.ForeignKey('therapists.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('course_id', sa.Integer(), sa.ForeignKey('courses.id', ondelete='CASCADE'), primary_key=True),
    )
    connection = op.get_bind()
    connection.execute(sa.text(
        'INSERT INTO therapist_courses (therapist_id, course_id) '
        'SELECT therapists.id, courses.id FROM therapists JOIN courses ON courses.shop_id = therapists.shop_id'
    ))


def downgrade():
    op.drop_table('therapist_courses')
    with op.batch_alter_table('therapists') as batch:
        batch.drop_column('specialties')
        batch.drop_column('experience_years')
