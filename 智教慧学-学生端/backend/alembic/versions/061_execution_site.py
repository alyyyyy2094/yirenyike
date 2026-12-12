"""按受理入口隔离教学回合和自动诊断待办。"""
import sqlalchemy as sa
from alembic import op

revision = "061"
down_revision = "060"
branch_labels = None
depends_on = None


def upgrade():
    # 历史记录保持空值，沿用常驻端恢复规则，不能推断当时在哪里运行。
    for table in ("learning_turns", "learning_agent_decisions"):
        op.add_column(table, sa.Column("execution_site", sa.String(16), nullable=True))
    op.add_column("learning_agent_decisions", sa.Column("source_turn_id", sa.String(64), nullable=True))
    op.add_column("learning_agent_decisions", sa.Column("dispatch_trace", sa.JSON(), nullable=True))
    op.create_index("ix_decision_source_turn", "learning_agent_decisions", ["source_turn_id"])


def downgrade():
    op.drop_index("ix_decision_source_turn", table_name="learning_agent_decisions")
    for field in ("dispatch_trace", "source_turn_id", "execution_site"):
        op.drop_column("learning_agent_decisions", field)
    op.drop_column("learning_turns", "execution_site")
