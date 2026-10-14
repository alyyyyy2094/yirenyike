"""卷题人工核验绑定题面指纹，不改历史题目或学习记录。"""
from alembic import op
import sqlalchemy as sa

revision = '025'
down_revision = '024'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('exam_questions', sa.Column('source_review_hash', sa.String(64), nullable=True))
    op.add_column('exam_questions', sa.Column('source_reviewed_by', sa.BigInteger(), nullable=True))
    op.add_column('exam_questions', sa.Column('source_reviewed_at', sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column('exam_questions', 'source_reviewed_at')
    op.drop_column('exam_questions', 'source_reviewed_by')
    op.drop_column('exam_questions', 'source_review_hash')
