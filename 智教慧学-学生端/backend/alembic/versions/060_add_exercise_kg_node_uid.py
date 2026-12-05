"""补齐做题记录 UID，并为 UID 优先读取补索引。

AM-04：知识点身份收口。`exercise_records` 之前只有名字挂接，补 `kg_node_uid`
后可随题目/掌握度一起按稳定 UID 对齐；所有 UID 列保持可空，旧数据仍按名字回退。
本次不改变名字主键、课程内容、判分、掌握度公式或复习账本。

Revision ID: 060
Revises: 059
"""
import sqlalchemy as sa

from alembic import op

revision = "060"
down_revision = "059"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "exercise_records",
        sa.Column("kg_node_uid", sa.String(length=36), nullable=True),
    )
    op.create_index(
        "ix_exercise_records_kg_node_uid", "exercise_records", ["kg_node_uid"]
    )
    op.create_index(
        "ix_student_knowledge_mastery_kg_node_uid",
        "student_knowledge_mastery",
        ["kg_node_uid"],
    )
    op.create_index("ix_stuck_points_kg_node_uid", "stuck_points", ["kg_node_uid"])
    op.create_index(
        "ix_mistake_patterns_kg_node_uid", "mistake_patterns", ["kg_node_uid"]
    )
    op.create_index(
        "ix_exam_questions_kg_node_uid", "exam_questions", ["kg_node_uid"]
    )


def downgrade() -> None:
    op.drop_index("ix_exam_questions_kg_node_uid", table_name="exam_questions")
    op.drop_index("ix_mistake_patterns_kg_node_uid", table_name="mistake_patterns")
    op.drop_index("ix_stuck_points_kg_node_uid", table_name="stuck_points")
    op.drop_index(
        "ix_student_knowledge_mastery_kg_node_uid",
        table_name="student_knowledge_mastery",
    )
    op.drop_index("ix_exercise_records_kg_node_uid", table_name="exercise_records")
    op.drop_column("exercise_records", "kg_node_uid")
