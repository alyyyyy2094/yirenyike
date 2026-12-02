"""学生主动核验试点：路线步骤短题证据。

只新增运行时证据表，不改动任务、判分、掌握度或复习账本。

Revision ID: 059
Revises: 058
"""
import sqlalchemy as sa

from alembic import op

revision = "059"
down_revision = "058"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_route_verifications",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan_id", sa.BigInteger(), sa.ForeignKey("learning_study_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan_version", sa.Integer(), nullable=False),
        sa.Column("step_id", sa.BigInteger(), sa.ForeignKey("learning_study_plan_steps.id", ondelete="CASCADE"), nullable=False),
        sa.Column("section_uid", sa.String(length=160), nullable=False),
        sa.Column("topic", sa.String(length=80), nullable=False),
        sa.Column("question_shape", sa.String(length=200), nullable=False),
        sa.Column("question", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
        sa.Column("hinted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("answer_digest", sa.String(length=64), nullable=True),
        sa.Column("request_id", sa.String(length=100), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.CheckConstraint(
            "status IN ('open','passed','failed','assisted','exited','stale')",
            name="ck_route_verification_status",
        ),
        sa.UniqueConstraint("stu_id", "request_id", name="uq_route_verification_request"),
    )
    op.create_index(
        "ix_route_verifications_owner", "learning_route_verifications",
        ["stu_id", "course_id", "created_at"],
    )
    op.create_index(
        "ix_route_verifications_plan_step", "learning_route_verifications",
        ["plan_id", "step_id", "created_at"],
    )


def downgrade():
    op.drop_index("ix_route_verifications_plan_step", table_name="learning_route_verifications")
    op.drop_index("ix_route_verifications_owner", table_name="learning_route_verifications")
    op.drop_table("learning_route_verifications")
