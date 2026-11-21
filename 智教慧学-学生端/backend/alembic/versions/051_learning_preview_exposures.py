"""A503：讨论/自测/回执预览的结构曝光账本。

只记录结构签名和来源，不保存题面、选项、答案或解析；独立验证排除复用本表。
降级只移除本表。
"""
from alembic import op
import sqlalchemy as sa

revision = "051"
down_revision = "050"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_preview_exposures",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_kind", sa.String(24), nullable=False),
        sa.Column("source_id", sa.String(80), nullable=True),
        sa.Column("section_uid", sa.String(160), nullable=True),
        sa.Column("resource_id", sa.String(64), sa.ForeignKey("learning_resources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("variant_signature", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "source_kind IN ('discussion_preview','coaching_preview','self_test_preview','runtime_preview')",
            name="ck_learning_preview_source",
        ),
        sa.UniqueConstraint(
            "stu_id", "course_id", "source_kind", "source_id", "variant_signature",
            name="uq_learning_preview_exposure",
        ),
    )
    op.create_index(
        "ix_learning_preview_exposures_student",
        "learning_preview_exposures",
        ["stu_id", "course_id", "created_at"],
    )


def downgrade():
    op.drop_index("ix_learning_preview_exposures_student", table_name="learning_preview_exposures")
    op.drop_table("learning_preview_exposures")
