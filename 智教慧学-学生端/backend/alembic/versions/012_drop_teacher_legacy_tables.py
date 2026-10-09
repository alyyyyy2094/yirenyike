"""drop 教师端遗留表（teachers / classes / teacher_class / teacher_course / interaction_messages / interaction_answers）

产品定位 2026-09-29 起去掉教师端与互动专区，ORM 早已不再映射这些表；
本迁移把库里的死表一并清掉，使 `alembic upgrade head` 后的库不含遗留结构。

drop 顺序按外键依赖：interaction_answers →（teachers, students, interaction_messages）等
引用 teachers / classes 的表先删；students.class_id 是 e009 遗留的死列（外键指向
classes，ORM 从未映射），随本迁移一并摘除外键并删列。
数据现状：仅 teachers 有 1 行历史测试数据，其余五表与 students.class_id 全空，
删除无数据损失。

Revision ID: 012
Revises: 011
Create Date: 2026-10-09
"""
from alembic import op
import sqlalchemy as sa

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # students.class_id：e009 遗留死列，外键指向 classes，先摘除才能删 classes
    op.drop_constraint("students_class_id_fkey", "students", type_="foreignkey")
    op.drop_column("students", "class_id")

    op.drop_table("interaction_answers")
    op.drop_table("interaction_messages")
    op.drop_table("teacher_class")
    op.drop_table("teacher_course")
    op.drop_table("classes")
    op.drop_table("teachers")


def downgrade() -> None:
    # 按原 002 / e009f41224c9 的定义重建（历史结构，仅供回滚链完整）
    op.create_table(
        "teachers",
        sa.Column("tea_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tea_name", sa.String(64), nullable=False),
        sa.Column("tea_email", sa.String(128), nullable=True, unique=True),
        sa.Column("tea_pwd", sa.String(256), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_table(
        "classes",
        sa.Column("class_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("class_name", sa.String(64), nullable=False, unique=True),
        sa.Column("classmates_num", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_table(
        "teacher_class",
        sa.Column("class_id", sa.BigInteger(), sa.ForeignKey("classes.class_id"), nullable=False),
        sa.Column("tea_id", sa.BigInteger(), sa.ForeignKey("teachers.tea_id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("class_id", "tea_id"),
    )
    op.create_index("ix_teacher_class_tea_id", "teacher_class", ["tea_id"])
    op.create_table(
        "teacher_course",
        sa.Column("tea_id", sa.BigInteger(), sa.ForeignKey("teachers.tea_id"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("tea_id", "course_id"),
    )
    op.create_table(
        "interaction_messages",
        sa.Column("msg_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("msg_texts", sa.Text(), nullable=False),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("answer_num", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_table(
        "interaction_answers",
        sa.Column("answer_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("msg_id", sa.BigInteger(), sa.ForeignKey("interaction_messages.msg_id"), nullable=False),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=True),
        sa.Column("tea_id", sa.BigInteger(), sa.ForeignKey("teachers.tea_id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.add_column("students", sa.Column("class_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key("students_class_id_fkey", "students", "classes", ["class_id"], ["class_id"])
