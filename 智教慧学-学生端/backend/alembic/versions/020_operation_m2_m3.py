"""结构操作 M2/M3：卡点来源扩 operation + 树遍历种子题

前置：019。设计见 docs/plans/一人一课-结构操作交互题-过程性知识载体.md：
① stuck_points.source 枚举扩 'operation'（错步卡点候选确认制落库的载体）；
② 树遍历种子题 3 道（前/中/后序各一）迁移内置——期望序列均 === 树本身算出的
遍历序（operation_service 校验器强制），upgrade head 即有题、随库走。
"""
from alembic import op
import sqlalchemy as sa

from app.services.operation_seeds import TREE_SEEDS

revision = "020"
down_revision = "019"
branch_labels = None
depends_on = None


def _seed_table():
    """bulk_insert 轻量表形（与 019 同款）。"""
    return sa.table(
        "operation_questions",
        sa.column("id", sa.BigInteger),
        sa.column("course_id", sa.BigInteger),
        sa.column("structure_type", sa.String),
        sa.column("title", sa.String),
        sa.column("initial_state", sa.JSON),
        sa.column("expected_ops", sa.JSON),
        sa.column("values_pool", sa.JSON),
        sa.column("hint", sa.Text),
        sa.column("difficulty", sa.SmallInteger),
        sa.column("kg_node_name", sa.String),
        sa.column("enabled", sa.Boolean),
    )


def upgrade() -> None:
    op.drop_constraint("ck_stuck_source", "stuck_points", type_="check")
    op.create_check_constraint("ck_stuck_source", "stuck_points",
                               "source IN ('chat','review','operation')")
    op.bulk_insert(_seed_table(), TREE_SEEDS)
    # bulk_insert 显式 id 不推进 serial 序列，后续自增 INSERT 会撞主键——对齐到当前最大 id
    op.execute(
        "SELECT setval(pg_get_serial_sequence('operation_questions', 'id'), "
        "GREATEST((SELECT COALESCE(MAX(id), 0) FROM operation_questions), 1))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM operation_questions WHERE id IN (7, 8, 9)")
    op.drop_constraint("ck_stuck_source", "stuck_points", type_="check")
    op.create_check_constraint("ck_stuck_source", "stuck_points",
                               "source IN ('chat','review')")
