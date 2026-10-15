"""结构操作交互题表 operation_questions / operation_records — 过程性知识载体 M1

前置：018。设计见 docs/plans/一人一课-结构操作交互题-过程性知识载体.md（拍板记录见文档五·二节）：
独立小表不并入五题型判分口径；种子题 6 道（栈 3 / 队列 3）迁移内置 bulk_insert，
upgrade head 即有题、随库走；course_id 可空 = 通用题（不依赖任何课程存在）。
种子题的期望序列均已通过 operation_service.validate_question_payload 状态机走通验证。
"""
from alembic import op
import sqlalchemy as sa

from app.services.operation_seeds import OPERATION_SEEDS

revision = "019"
down_revision = "018"
branch_labels = None
depends_on = None


def _seed_table():
    """bulk_insert 轻量表形（不建真实约束，列型仅作渲染提示）。"""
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
    op.create_table(
        "operation_questions",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id"), nullable=True),
        sa.Column("structure_type", sa.String(16), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("initial_state", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("expected_ops", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("values_pool", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=True),
        sa.Column("hint", sa.Text(), nullable=True),
        sa.Column("difficulty", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("kg_node_name", sa.String(128), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_check_constraint("ck_operation_structure", "operation_questions",
                               "structure_type IN ('stack','queue','linked_list','tree_traversal')")
    op.create_index("ix_operation_questions_enabled", "operation_questions", ["enabled"])

    op.create_table(
        "operation_records",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("question_id", sa.BigInteger(), sa.ForeignKey("operation_questions.id"), nullable=False),
        sa.Column("action_log", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("step_results", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("first_wrong_idx", sa.SmallInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_operation_records_stu_q", "operation_records", ["stu_id", "question_id", "created_at"])

    op.bulk_insert(_seed_table(), OPERATION_SEEDS)


def downgrade() -> None:
    op.drop_index("ix_operation_records_stu_q", table_name="operation_records")
    op.drop_table("operation_records")
    op.drop_index("ix_operation_questions_enabled", table_name="operation_questions")
    op.drop_constraint("ck_operation_structure", "operation_questions", type_="check")
    op.drop_table("operation_questions")
