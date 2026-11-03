"""保存本人提交证据的按需诊断与模型预留，不写学习账本。

Revision ID: 034
Revises: 033
"""
from alembic import op
import sqlalchemy as sa

revision = '034'
down_revision = '033'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('learning_diagnoses',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('stu_id', sa.BigInteger(), sa.ForeignKey('students.stu_id'), nullable=False),
        sa.Column('run_id', sa.String(64), sa.ForeignKey('learning_runs.id'), nullable=False),
        sa.Column('attempt_id', sa.String(64), sa.ForeignKey('learning_attempts.id'), nullable=False),
        sa.Column('status', sa.String(24), nullable=False),
        sa.Column('evidence_digest', sa.String(64), nullable=False),
        sa.Column('model_reserved', sa.Boolean(), nullable=False),
        sa.Column('model_input', sa.JSON(), nullable=True),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('call_record', sa.JSON(), nullable=True),
        sa.Column('error_code', sa.String(80), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True))
    for field in ('stu_id', 'run_id', 'attempt_id'):
        op.create_index('ix_learning_diagnoses_' + field, 'learning_diagnoses', [field])


def downgrade():
    op.drop_table('learning_diagnoses')
