"""已确认目标合同、锚点和路线；任务引用合同与当前锚点。"""

from alembic import op
import sqlalchemy as sa

revision = "053"
down_revision = "052"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_goal_contracts",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False),
        sa.Column("goal_id", sa.String(80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="confirmed"),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("contract", sa.JSON(), nullable=False),
        sa.Column("anchors", sa.JSON(), nullable=False),
        sa.Column("route", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("stu_id", "goal_id", "version", name="uq_learning_goal_contract_version"),
    )
    op.create_index("ix_learning_goal_contracts_stu_id", "learning_goal_contracts", ["stu_id"])
    op.create_index("ix_learning_goal_contracts_course_id", "learning_goal_contracts", ["course_id"])
    op.create_index(
        "ix_learning_goal_contracts_owner", "learning_goal_contracts", ["stu_id", "course_id", "updated_at"],
    )
    op.add_column("learning_runs", sa.Column("goal_contract_id", sa.String(64), nullable=True))
    op.add_column("learning_runs", sa.Column("goal_anchor_id", sa.String(64), nullable=True))
    op.create_foreign_key(
        "fk_learning_runs_goal_contract", "learning_runs", "learning_goal_contracts",
        ["goal_contract_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_learning_runs_goal_contract_id", "learning_runs", ["goal_contract_id"])


def downgrade():
    op.drop_index("ix_learning_runs_goal_contract_id", table_name="learning_runs")
    op.drop_constraint("fk_learning_runs_goal_contract", "learning_runs", type_="foreignkey")
    op.drop_column("learning_runs", "goal_anchor_id")
    op.drop_column("learning_runs", "goal_contract_id")
    op.drop_index("ix_learning_goal_contracts_owner", table_name="learning_goal_contracts")
    op.drop_index("ix_learning_goal_contracts_course_id", table_name="learning_goal_contracts")
    op.drop_index("ix_learning_goal_contracts_stu_id", table_name="learning_goal_contracts")
    op.drop_table("learning_goal_contracts")
