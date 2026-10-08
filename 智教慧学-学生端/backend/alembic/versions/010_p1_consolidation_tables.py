"""P1 巩固闭环三表 — 卡点本 / SM-2 复习队列 / 用户偏好

落地方案（docs/plans/智教慧学-个性化落地方案.md）方向三 3.1 与方向四 4.2：
- stuck_points：对话/点评中暴露的困惑结构化沉淀（open/resolved），按节点名弱挂接；
- review_items：SM-2 间隔重复队列（question/node 两类目标，ease/interval/due）；
- user_preferences：偏好档位（备考日期/目标/解释风格/严格度/个性化总开关），
  缺失走默认档（直答优先、风格中性），个性化安静降级。

Revision ID: 010
Revises: 009
Create Date: 2026-10-08
"""
import sqlalchemy as sa
from alembic import op

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stuck_points",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("kg_id", sa.BigInteger(), nullable=True),
        sa.Column("kg_node_name", sa.String(128), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("source", sa.String(16), nullable=False, server_default="chat"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.CheckConstraint("status IN ('open','resolved')", name="ck_stuck_status"),
        sa.CheckConstraint("source IN ('chat','review')", name="ck_stuck_source"),
    )
    op.create_index("ix_stuck_points_stu", "stuck_points", ["stu_id", "status"])
    op.create_index("ix_stuck_points_node", "stuck_points", ["kg_node_name"])

    op.create_table(
        "review_items",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("target_type", sa.String(16), nullable=False),
        sa.Column("question_id", sa.BigInteger(), sa.ForeignKey("questions.question_id"), nullable=True),
        sa.Column("kg_node_name", sa.String(128), nullable=True),
        sa.Column("ease_factor", sa.Float(), nullable=False, server_default="2.5"),
        sa.Column("interval_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("due_date", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("last_result", sa.String(16), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.CheckConstraint("target_type IN ('question','node')", name="ck_review_target"),
        sa.CheckConstraint("ease_factor >= 1.3", name="ck_review_ease"),
        sa.UniqueConstraint("stu_id", "target_type", "question_id", "kg_node_name", name="uq_review_target"),
    )
    op.create_index("ix_review_items_due", "review_items", ["stu_id", "due_date"])

    op.create_table(
        "user_preferences",
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), primary_key=True),
        sa.Column("exam_date", sa.DateTime(), nullable=True),
        sa.Column("goal", sa.String(255), nullable=True),
        sa.Column("explanation_style", sa.String(16), nullable=False, server_default="neutral"),
        sa.Column("strictness", sa.String(16), nullable=False, server_default="direct"),
        sa.Column("personalization", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.CheckConstraint(
            "explanation_style IN ('neutral','example','exam')", name="ck_pref_style"
        ),
        sa.CheckConstraint("strictness IN ('direct','socratic')", name="ck_pref_strictness"),
    )


def downgrade() -> None:
    op.drop_table("user_preferences")
    op.drop_table("review_items")
    op.drop_table("stuck_points")
