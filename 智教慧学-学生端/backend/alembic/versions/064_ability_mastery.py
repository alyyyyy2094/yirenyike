"""五格能力状态表（EP-3）。"""
import sqlalchemy as sa
from alembic import op

revision = "064"
down_revision = "063"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_ability_mastery",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), nullable=False),
        sa.Column("kg_id", sa.BigInteger(), nullable=True),
        sa.Column("kg_node_uid", sa.String(36), nullable=True),
        sa.Column("kg_node_name", sa.String(128), nullable=True),
        sa.Column("dimension", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="unseen"),
        sa.Column("evidence_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("independent_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("helped_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_evidence_at", sa.DateTime(), nullable=True),
        sa.Column("last_independent_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "stu_id", "course_id", "kg_node_uid", "dimension",
            name="uq_student_ability_node_dimension",
        ),
        sa.CheckConstraint(
            "dimension IN ('remember','understand','operate','transfer','explain')",
            name="ck_ability_dimension",
        ),
        sa.CheckConstraint(
            "status IN ('unseen','helped','just_learned','steady')",
            name="ck_ability_status",
        ),
    )
    op.create_index(
        "ix_student_ability_mastery_stu_course",
        "student_ability_mastery", ["stu_id", "course_id"],
    )
    op.create_index(
        "ix_student_ability_mastery_node",
        "student_ability_mastery", ["stu_id", "course_id", "kg_node_uid"],
    )


def downgrade():
    op.drop_index("ix_student_ability_mastery_node", table_name="student_ability_mastery")
    op.drop_index("ix_student_ability_mastery_stu_course", table_name="student_ability_mastery")
    op.drop_table("student_ability_mastery")
