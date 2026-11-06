"""新任务冻结调用策略；历史NULL沿用旧额度，不改调用与学习账本。"""
from alembic import op
import sqlalchemy as sa

revision = '037'
down_revision = '036'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('learning_runs', sa.Column('agent_policy', sa.JSON(), nullable=True))


def downgrade():
    op.drop_column('learning_runs', 'agent_policy')
