"""持久保存活动内辅导、帮助预留与提交后讲解，不新增学习账本。

Revision ID: 035
Revises: 034
"""
from alembic import op
import sqlalchemy as sa

revision = '035'
down_revision = '034'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('learning_tutorings',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('stu_id', sa.BigInteger(), sa.ForeignKey('students.stu_id'), nullable=False),
        sa.Column('run_id', sa.String(64), sa.ForeignKey('learning_runs.id'), nullable=False),
        sa.Column('activity_id', sa.String(64), sa.ForeignKey('learning_activities.id'), nullable=False),
        sa.Column('attempt_id', sa.String(64), sa.ForeignKey('learning_attempts.id'), nullable=True),
        sa.Column('target_kind', sa.String(24), nullable=False),
        sa.Column('request_kind', sa.String(24), nullable=False),
        sa.Column('student_question', sa.Text(), nullable=False),
        sa.Column('answer_permission', sa.String(24), nullable=False),
        sa.Column('evidence_digest', sa.String(64), nullable=False),
        sa.Column('status', sa.String(24), nullable=False),
        sa.Column('model_reserved', sa.Boolean(), nullable=False),
        sa.Column('model_input', sa.JSON(), nullable=True),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('call_record', sa.JSON(), nullable=True),
        sa.Column('error_code', sa.String(80), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint("target_kind IN ('current_activity','submitted_attempt') AND request_kind IN ('hint','explanation') AND (target_kind != 'submitted_attempt' OR (attempt_id IS NOT NULL AND request_kind = 'explanation'))", name='ck_tutoring_target'))
    for field in ('stu_id', 'run_id', 'activity_id'):
        op.create_index('ix_learning_tutorings_' + field, 'learning_tutorings', [field])


def downgrade():
    op.drop_table('learning_tutorings')
