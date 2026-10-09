"""学习计划表 — 结构化计划项挂图谱坐标 + 做题自动核销（个性化落地方案方向五）

前置：012。downgrade 按定义回滚。
"""
from alembic import op
import sqlalchemy as sa

revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "learning_plans",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id"), nullable=False),
        sa.Column("kg_id", sa.BigInteger(), nullable=True),
        sa.Column("week_label", sa.String(16), nullable=False),
        sa.Column("overall_goal", sa.Text(), nullable=True),
        sa.Column("plan_detail", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('active','superseded')", name="ck_plan_status"),
    )
    op.create_index("ix_learning_plans_stu", "learning_plans", ["stu_id", "status"])
    op.create_index("ix_learning_plans_course", "learning_plans", ["stu_id", "course_id", "status"])

    op.create_table(
        "plan_items",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("plan_id", sa.BigInteger(), sa.ForeignKey("learning_plans.id"), nullable=False),
        sa.Column("kg_node_name", sa.String(128), nullable=False),
        sa.Column("current_mastery", sa.Float(), nullable=False, server_default="0"),
        sa.Column("target_mastery", sa.Float(), nullable=False, server_default="0.7"),
        sa.Column("actions", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("done_at", sa.DateTime(), nullable=True),
        sa.Column("done_reason", sa.String(16), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('pending','done')", name="ck_plan_item_status"),
        sa.CheckConstraint("target_mastery >= 0 AND target_mastery <= 1", name="ck_plan_item_target"),
        sa.CheckConstraint("current_mastery >= 0 AND current_mastery <= 1", name="ck_plan_item_current"),
    )
    op.create_index("ix_plan_items_plan", "plan_items", ["plan_id", "status"])
    op.create_index("ix_plan_items_node", "plan_items", ["kg_node_name"])


def downgrade() -> None:
    op.drop_index("ix_plan_items_node", table_name="plan_items")
    op.drop_index("ix_plan_items_plan", table_name="plan_items")
    op.drop_table("plan_items")
    op.drop_index("ix_learning_plans_course", table_name="learning_plans")
    op.drop_index("ix_learning_plans_stu", table_name="learning_plans")
    op.drop_table("learning_plans")
