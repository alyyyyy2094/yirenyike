"""删除旧版 AI 规划与旧分析表。

旧版 AI 规划（`learning_plans`/`plan_items`）及其分析来源
（`evaluation_analysis`）已由新学习路线 `learning_study_plans` 和课程学情取代。
本迁移只删除旧表；新路线表、掌握度账本、任务与复习数据不受影响。
"""
from alembic import op
import sqlalchemy as sa

revision = '043'
down_revision = '042'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_index('ix_plan_items_node', table_name='plan_items')
    op.drop_index('ix_plan_items_plan', table_name='plan_items')
    op.drop_table('plan_items')
    op.drop_index('ix_learning_plans_course', table_name='learning_plans')
    op.drop_index('ix_learning_plans_stu', table_name='learning_plans')
    op.drop_table('learning_plans')
    op.drop_index('ix_evaluation_analysis_publisher_id', table_name='evaluation_analysis')
    op.drop_index('ix_evaluation_analysis_stu_id', table_name='evaluation_analysis')
    op.drop_table('evaluation_analysis')


def downgrade():
    op.create_table(
        'evaluation_analysis',
        sa.Column('ea_id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('stu_id', sa.BigInteger(), nullable=False),
        sa.Column('publisher_id', sa.BigInteger(), nullable=True),
        sa.Column('publisher_name', sa.String(length=64), nullable=False),
        sa.Column('ea_description', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['stu_id'], ['students.stu_id']),
        sa.PrimaryKeyConstraint('ea_id'),
    )
    op.create_index('ix_evaluation_analysis_publisher_id', 'evaluation_analysis',
                    ['publisher_id'], unique=False)
    op.create_index('ix_evaluation_analysis_stu_id', 'evaluation_analysis',
                    ['stu_id'], unique=False)

    op.create_table(
        'learning_plans',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('stu_id', sa.BigInteger(), sa.ForeignKey('students.stu_id'), nullable=False),
        sa.Column('course_id', sa.BigInteger(), sa.ForeignKey('courses.course_id'), nullable=False),
        sa.Column('kg_id', sa.BigInteger(), nullable=True),
        sa.Column('week_label', sa.String(16), nullable=False),
        sa.Column('overall_goal', sa.Text(), nullable=True),
        sa.Column('plan_detail', sa.JSON(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='active'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('active','superseded')", name='ck_plan_status'),
    )
    op.create_index('ix_learning_plans_stu', 'learning_plans', ['stu_id', 'status'])
    op.create_index('ix_learning_plans_course', 'learning_plans',
                    ['stu_id', 'course_id', 'status'])

    op.create_table(
        'plan_items',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('plan_id', sa.BigInteger(), sa.ForeignKey('learning_plans.id'), nullable=False),
        sa.Column('kg_node_name', sa.String(128), nullable=False),
        sa.Column('current_mastery', sa.Float(), nullable=False, server_default='0'),
        sa.Column('target_mastery', sa.Float(), nullable=False, server_default='0.7'),
        sa.Column('actions', sa.JSON(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='pending'),
        sa.Column('done_at', sa.DateTime(), nullable=True),
        sa.Column('done_reason', sa.String(16), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('pending','done')", name='ck_plan_item_status'),
        sa.CheckConstraint('target_mastery >= 0 AND target_mastery <= 1', name='ck_plan_item_target'),
        sa.CheckConstraint('current_mastery >= 0 AND current_mastery <= 1', name='ck_plan_item_current'),
    )
    op.create_index('ix_plan_items_plan', 'plan_items', ['plan_id', 'status'])
    op.create_index('ix_plan_items_node', 'plan_items', ['kg_node_name'])
