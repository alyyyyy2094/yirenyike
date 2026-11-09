"""目标澄清会话：原始目标、问答轮次、理解结果与独立轮次预算。"""
from alembic import op
import sqlalchemy as sa

revision = '040'
down_revision = '039'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'learning_goal_sessions',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('stu_id', sa.BigInteger(), sa.ForeignKey('students.stu_id'), nullable=False),
        sa.Column('course_id', sa.BigInteger(), sa.ForeignKey('courses.course_id'), nullable=False),
        sa.Column('request_id', sa.String(100), nullable=False),
        sa.Column('original_goal', sa.Text(), nullable=False),
        sa.Column('status', sa.String(24), nullable=False, server_default='clarify'),
        sa.Column('current_turn', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('stu_id', 'request_id', name='uq_goal_session_request'),
        sa.CheckConstraint("status IN ('intent','clarify','reject','failed')", name='ck_goal_session_status'),
    )
    op.create_index('ix_learning_goal_sessions_stu_id', 'learning_goal_sessions', ['stu_id'])

    op.create_table(
        'learning_goal_session_turns',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('session_id', sa.String(64), sa.ForeignKey('learning_goal_sessions.id'), nullable=False),
        sa.Column('stu_id', sa.BigInteger(), sa.ForeignKey('students.stu_id'), nullable=False),
        sa.Column('request_id', sa.String(100), nullable=False),
        sa.Column('turn_index', sa.Integer(), nullable=False),
        sa.Column('question', sa.Text(), nullable=False, server_default=''),
        sa.Column('answer', sa.Text(), nullable=False, server_default=''),
        sa.Column('status', sa.String(24), nullable=False, server_default='pending'),
        sa.Column('model_reserved', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('call_record', sa.JSON(), nullable=True),
        sa.Column('error_code', sa.String(80), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('stu_id', 'request_id', name='uq_goal_turn_request'),
        sa.UniqueConstraint('session_id', 'turn_index', name='uq_goal_turn_index'),
        sa.CheckConstraint("status IN ('pending','completed','failed')", name='ck_goal_turn_status'),
    )
    op.create_index('ix_learning_goal_session_turns_session_id', 'learning_goal_session_turns', ['session_id'])
    op.create_index('ix_learning_goal_session_turns_stu_id', 'learning_goal_session_turns', ['stu_id'])
    op.create_index('ix_learning_goal_session_turns_stu_created', 'learning_goal_session_turns',
                    ['stu_id', 'created_at'])


def downgrade():
    op.drop_index('ix_learning_goal_session_turns_stu_created', table_name='learning_goal_session_turns')
    op.drop_index('ix_learning_goal_session_turns_stu_id', table_name='learning_goal_session_turns')
    op.drop_index('ix_learning_goal_session_turns_session_id', table_name='learning_goal_session_turns')
    op.drop_table('learning_goal_session_turns')
    op.drop_index('ix_learning_goal_sessions_stu_id', table_name='learning_goal_sessions')
    op.drop_table('learning_goal_sessions')
