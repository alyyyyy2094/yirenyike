"""课程学情导航计划：计划步骤与生成时证据快照，不绑定学习任务。"""
from alembic import op
import sqlalchemy as sa

revision = '041'
down_revision = '040'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'learning_study_plans',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('stu_id', sa.BigInteger(), sa.ForeignKey('students.stu_id'), nullable=False),
        sa.Column('course_id', sa.BigInteger(), sa.ForeignKey('courses.course_id'), nullable=False),
        sa.Column('kg_id', sa.BigInteger(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='draft'),
        sa.Column('plan_version', sa.Integer(), nullable=True),
        sa.Column('goal_text', sa.Text(), nullable=True),
        sa.Column('deadline', sa.Date(), nullable=True),
        sa.Column('weekly_minutes', sa.Integer(), nullable=False, server_default='120'),
        sa.Column('summary', sa.Text(), nullable=False, server_default=''),
        sa.Column('rationale', sa.Text(), nullable=False, server_default=''),
        sa.Column('evidence_version', sa.String(80), nullable=False, server_default=''),
        sa.Column('evidence_captured_at', sa.DateTime(), nullable=True),
        sa.Column('confirmed_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('draft','active','superseded','archived')",
                           name='ck_study_plan_status'),
        sa.CheckConstraint('weekly_minutes >= 20 AND weekly_minutes <= 1200',
                           name='ck_study_plan_weekly_minutes'),
    )
    op.create_index('ix_learning_study_plans_stu_course_status',
                    'learning_study_plans', ['stu_id', 'course_id', 'status'])

    op.create_table(
        'learning_study_plan_steps',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('plan_id', sa.BigInteger(),
                  sa.ForeignKey('learning_study_plans.id'), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('chapter_uid', sa.String(160), nullable=False),
        sa.Column('chapter_name', sa.String(160), nullable=False),
        sa.Column('section_uid', sa.String(160), nullable=False),
        sa.Column('section_name', sa.String(160), nullable=False),
        sa.Column('capability_id', sa.String(120), nullable=True),
        sa.Column('action', sa.String(16), nullable=False, server_default='start'),
        sa.Column('stage', sa.String(16), nullable=False, server_default='new'),
        sa.Column('reason_code', sa.String(48), nullable=False, server_default=''),
        sa.Column('reason_text', sa.Text(), nullable=False, server_default=''),
        sa.Column('estimated_minutes', sa.Integer(), nullable=False, server_default='20'),
        sa.Column('evidence_snapshot', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint('plan_id', 'position', name='uq_study_plan_step_position'),
        sa.CheckConstraint("action IN ('start','continue','review','verify')",
                           name='ck_study_plan_step_action'),
        sa.CheckConstraint("stage IN ('continue','weak','new','verify')",
                           name='ck_study_plan_step_stage'),
        sa.CheckConstraint('estimated_minutes >= 1 AND estimated_minutes <= 120',
                           name='ck_study_plan_step_minutes'),
    )
    op.create_index('ix_learning_study_plan_steps_plan',
                    'learning_study_plan_steps', ['plan_id', 'position'])
    op.create_index('ix_learning_study_plan_steps_section',
                    'learning_study_plan_steps', ['section_uid'])


def downgrade():
    op.drop_index('ix_learning_study_plan_steps_section', table_name='learning_study_plan_steps')
    op.drop_index('ix_learning_study_plan_steps_plan', table_name='learning_study_plan_steps')
    op.drop_table('learning_study_plan_steps')
    op.drop_index('ix_learning_study_plans_stu_course_status', table_name='learning_study_plans')
    op.drop_table('learning_study_plans')
