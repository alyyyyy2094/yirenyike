"""教学运行时 P5：正式命令效果账本。

只新增一张表，不修改 P3 回合/事件或 P4 教学状态；业务任务、作答、判分、
掌握度和复习仍由原表保存。降级只移除本迁移新增表。
"""
from alembic import op
import sqlalchemy as sa

revision = "050"
down_revision = "049"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_turn_effects",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("turn_id", sa.String(64), sa.ForeignKey("learning_turns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("execution_id", sa.String(64), nullable=True),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("target_ref", sa.String(120), nullable=False, server_default=""),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="reserved"),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('reserved','applied','failed','unknown')",
            name="ck_learning_turn_effect_status",
        ),
        sa.UniqueConstraint("stu_id", "id", name="uq_learning_turn_effect_student"),
    )
    op.create_index(
        "ix_learning_turn_effects_turn",
        "learning_turn_effects",
        ["turn_id", "created_at"],
    )
    op.create_index(
        "ix_learning_turn_effects_student",
        "learning_turn_effects",
        ["stu_id", "created_at"],
    )
    op.create_index("ix_learning_turn_effects_status", "learning_turn_effects", ["status"])


def downgrade():
    op.drop_index("ix_learning_turn_effects_status", table_name="learning_turn_effects")
    op.drop_index("ix_learning_turn_effects_student", table_name="learning_turn_effects")
    op.drop_index("ix_learning_turn_effects_turn", table_name="learning_turn_effects")
    op.drop_table("learning_turn_effects")
