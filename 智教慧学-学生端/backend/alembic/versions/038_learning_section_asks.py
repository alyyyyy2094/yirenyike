"""章节级自由问答独立预算与模型审计表。"""
from alembic import op
import sqlalchemy as sa

revision = '038'
down_revision = '037'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'learning_section_asks',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('stu_id', sa.BigInteger(), sa.ForeignKey('students.stu_id'), nullable=False),
        sa.Column('course_id', sa.BigInteger(), sa.ForeignKey('courses.course_id'), nullable=False),
        sa.Column('section_uid', sa.String(160), nullable=False),
        sa.Column('request_id', sa.String(100), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('status', sa.String(24), nullable=False, server_default='pending'),
        sa.Column('model_reserved', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('evidence_digest', sa.String(64), nullable=False),
        sa.Column('model_input', sa.JSON(), nullable=True),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('call_record', sa.JSON(), nullable=True),
        sa.Column('error_code', sa.String(80), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('stu_id', 'request_id', name='uq_section_ask_request'),
        sa.CheckConstraint("status IN ('pending','completed','failed','deferred')", name='ck_section_ask_status'),
    )
    op.create_index('ix_learning_section_asks_stu_id', 'learning_section_asks', ['stu_id'])
    op.create_index('ix_learning_section_asks_section_uid', 'learning_section_asks', ['section_uid'])


def downgrade():
    op.drop_index('ix_learning_section_asks_section_uid', table_name='learning_section_asks')
    op.drop_index('ix_learning_section_asks_stu_id', table_name='learning_section_asks')
    op.drop_table('learning_section_asks')
