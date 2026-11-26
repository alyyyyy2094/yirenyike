"""个性化教学补全：策略尝试、弱点异议、记忆生命周期、偏好与题目误区。

只新增读模型/审计/偏好字段，不改判分、掌握度账本和正式命令。
"""

from alembic import op
import sqlalchemy as sa

revision = "054"
down_revision = "053"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_strategy_attempts",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False),
        sa.Column("anchor_id", sa.String(64), nullable=True),
        sa.Column("section_uid", sa.String(160), nullable=True),
        sa.Column("strategy", sa.String(40), nullable=False),
        sa.Column("scaffold_level", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hint_rung", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("outcome", sa.String(40), nullable=False, server_default=""),
        sa.Column("evidence_ref", sa.String(160), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("scaffold_level >= 0 AND scaffold_level <= 5", name="ck_strategy_attempt_scaffold"),
        sa.CheckConstraint("hint_rung >= 0 AND hint_rung <= 5", name="ck_strategy_attempt_rung"),
    )
    op.create_index("ix_learning_strategy_attempts_owner", "learning_strategy_attempts",
                    ["stu_id", "course_id", "created_at"])
    op.create_index("ix_learning_strategy_attempts_anchor", "learning_strategy_attempts",
                    ["stu_id", "anchor_id", "created_at"])

    op.create_table(
        "learning_weakness_contests",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False),
        sa.Column("weakness_id", sa.String(80), nullable=False),
        sa.Column("section_uid", sa.String(160), nullable=True),
        sa.Column("claim", sa.Text(), nullable=False, server_default=""),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("resolution", sa.String(40), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('open','verified','upheld','rejected')", name="ck_weakness_contest_status"),
    )
    op.create_index("ix_learning_weakness_contests_owner", "learning_weakness_contests",
                    ["stu_id", "course_id", "created_at"])
    op.create_index("ix_learning_weakness_contests_weakness", "learning_weakness_contests",
                    ["stu_id", "weakness_id"])

    op.create_table(
        "learning_memory_nodes",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False),
        sa.Column("node_type", sa.String(16), nullable=False),
        sa.Column("claim", sa.Text(), nullable=False),
        sa.Column("source_ref", sa.String(160), nullable=False, server_default=""),
        sa.Column("confidence", sa.String(16), nullable=False, server_default="low"),
        sa.Column("valid_from", sa.DateTime(), nullable=True),
        sa.Column("valid_to", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("supersedes_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("node_type IN ('evidence','fact','abstract')", name="ck_memory_node_type"),
        sa.CheckConstraint("status IN ('active','superseded','deleted')", name="ck_memory_node_status"),
        sa.CheckConstraint("confidence IN ('low','medium','high')", name="ck_memory_node_confidence"),
    )
    op.create_index("ix_learning_memory_nodes_owner", "learning_memory_nodes",
                    ["stu_id", "course_id", "updated_at"])

    op.add_column("user_preferences", sa.Column("answer_policy", sa.String(16), nullable=False, server_default="full"))
    op.add_column("user_preferences", sa.Column("examples_first", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("user_preferences", sa.Column("pace", sa.String(16), nullable=False, server_default="normal"))
    op.create_check_constraint("ck_pref_answer_policy", "user_preferences",
                               "answer_policy IN ('full','hints_only')")
    op.create_check_constraint("ck_pref_pace", "user_preferences", "pace IN ('slow','normal','fast')")

    op.add_column("questions", sa.Column("option_misconceptions", sa.JSON(), nullable=True))
    op.add_column("mistake_patterns", sa.Column("first_seen", sa.DateTime(timezone=True), nullable=True))
    op.add_column("mistake_patterns", sa.Column("last_seen", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE mistake_patterns SET first_seen = created_at, last_seen = updated_at "
               "WHERE first_seen IS NULL")


def downgrade():
    op.drop_column("mistake_patterns", "last_seen")
    op.drop_column("mistake_patterns", "first_seen")
    op.drop_column("questions", "option_misconceptions")
    op.drop_constraint("ck_pref_pace", "user_preferences", type_="check")
    op.drop_constraint("ck_pref_answer_policy", "user_preferences", type_="check")
    op.drop_column("user_preferences", "pace")
    op.drop_column("user_preferences", "examples_first")
    op.drop_column("user_preferences", "answer_policy")
    op.drop_index("ix_learning_memory_nodes_owner", table_name="learning_memory_nodes")
    op.drop_table("learning_memory_nodes")
    op.drop_index("ix_learning_weakness_contests_weakness", table_name="learning_weakness_contests")
    op.drop_index("ix_learning_weakness_contests_owner", table_name="learning_weakness_contests")
    op.drop_table("learning_weakness_contests")
    op.drop_index("ix_learning_strategy_attempts_anchor", table_name="learning_strategy_attempts")
    op.drop_index("ix_learning_strategy_attempts_owner", table_name="learning_strategy_attempts")
    op.drop_table("learning_strategy_attempts")
