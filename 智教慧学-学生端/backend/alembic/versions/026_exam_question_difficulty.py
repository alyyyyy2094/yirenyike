"""卷题入库携带拆题难度（不按题型一刀切），不改历史题目或学习记录。"""
from alembic import op
import sqlalchemy as sa

revision = '026'
down_revision = '025'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('exam_questions', sa.Column('question_difficulty', sa.SmallInteger(), nullable=True))


def downgrade():
    op.drop_column('exam_questions', 'question_difficulty')
