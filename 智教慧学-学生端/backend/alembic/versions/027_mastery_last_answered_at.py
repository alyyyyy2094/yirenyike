"""掌握度时间衰减锚点：加 last_answered_at（存量回填 updated_at），不改历史分值或学习记录。"""
from alembic import op
import sqlalchemy as sa

revision = '027'
down_revision = '026'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('student_knowledge_mastery', sa.Column('last_answered_at', sa.DateTime(), nullable=True))
    # 存量回填：以 updated_at 近似"最近一次作答时间"，避免老行无锚点而永不衰减
    op.execute("UPDATE student_knowledge_mastery SET last_answered_at = updated_at WHERE last_answered_at IS NULL")


def downgrade():
    op.drop_column('student_knowledge_mastery', 'last_answered_at')
