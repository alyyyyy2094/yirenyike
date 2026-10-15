"""掌握度账本加 review_count（P4：SM-2 复习自评回流次数，与做题次数分离）。"""
from alembic import op
import sqlalchemy as sa

revision = '029'
down_revision = '028'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('student_knowledge_mastery',
                  sa.Column('review_count', sa.Integer(), nullable=False, server_default='0'))


def downgrade():
    op.drop_column('student_knowledge_mastery', 'review_count')
