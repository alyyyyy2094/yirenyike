"""持续学习首链：资源准入、任务与幂等执行证据。"""
from alembic import op
import sqlalchemy as sa

revision = "032"
down_revision = "031"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('learning_catalogs',
    sa.Column('course_id', sa.BigInteger(), nullable=False),
    sa.Column('kg_id', sa.BigInteger(), nullable=False),
    sa.Column('node_name', sa.String(length=128), nullable=False),
    sa.Column('node_uid', sa.String(length=160), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.course_id'], ),
    sa.PrimaryKeyConstraint('course_id')
    )
    op.create_table('learning_resources',
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('course_id', sa.BigInteger(), nullable=False),
    sa.Column('code', sa.String(length=80), nullable=False),
    sa.Column('title', sa.String(length=255), nullable=False),
    sa.Column('kind', sa.String(length=24), nullable=False),
    sa.Column('scope', sa.String(length=80), nullable=False),
    sa.Column('version', sa.String(length=80), nullable=False),
    sa.Column('content', sa.JSON(), nullable=False),
    sa.Column('modes', sa.JSON(), nullable=False),
    sa.Column('tree_shape_id', sa.String(length=160), nullable=True),
    sa.Column('difficulty', sa.Integer(), nullable=True),
    sa.Column('estimated_minutes', sa.Integer(), nullable=False),
    sa.Column('reviewed', sa.Boolean(), nullable=False),
    sa.Column('review_source', sa.String(length=160), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['learning_catalogs.course_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('course_id', 'code', name='uq_learning_resource_code')
    )
    op.create_index(op.f('ix_learning_resources_course_id'), 'learning_resources', ['course_id'], unique=False)
    op.create_table('learner_course_states',
    sa.Column('stu_id', sa.BigInteger(), nullable=False),
    sa.Column('course_id', sa.BigInteger(), nullable=False),
    sa.Column('evidence_version', sa.Integer(), nullable=False),
    sa.Column('snapshot_version', sa.Integer(), nullable=False),
    sa.Column('personalization', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.course_id'], ),
    sa.ForeignKeyConstraint(['stu_id'], ['students.stu_id'], ),
    sa.PrimaryKeyConstraint('stu_id', 'course_id')
    )
    op.create_table('learning_runs',
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('stu_id', sa.BigInteger(), nullable=False),
    sa.Column('course_id', sa.BigInteger(), nullable=False),
    sa.Column('goal', sa.Text(), nullable=False),
    sa.Column('scope', sa.String(length=80), nullable=False),
    sa.Column('minutes', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('goal_version', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('phase', sa.String(length=40), nullable=False),
    sa.Column('kg_id', sa.BigInteger(), nullable=False),
    sa.Column('node_name', sa.String(length=128), nullable=False),
    sa.Column('node_uid', sa.String(length=160), nullable=False),
    sa.Column('planning_requests', sa.Integer(), nullable=False),
    sa.Column('planning_started_at', sa.DateTime(), nullable=True),
    sa.Column('planning_input', sa.JSON(), nullable=True),
    sa.Column('proposal', sa.JSON(), nullable=True),
    sa.Column('call_record', sa.JSON(), nullable=True),
    sa.Column('gaps', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.course_id'], ),
    sa.ForeignKeyConstraint(['stu_id'], ['students.stu_id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_learning_runs_stu_id'), 'learning_runs', ['stu_id'], unique=False)
    op.create_table('learning_activities',
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('stu_id', sa.BigInteger(), nullable=False),
    sa.Column('run_id', sa.String(length=64), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('resource_id', sa.String(length=64), nullable=False),
    sa.Column('resource_version', sa.String(length=80), nullable=False),
    sa.Column('mode', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.ForeignKeyConstraint(['resource_id'], ['learning_resources.id'], ),
    sa.ForeignKeyConstraint(['run_id'], ['learning_runs.id'], ),
    sa.ForeignKeyConstraint(['stu_id'], ['students.stu_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('run_id', 'position', name='uq_learning_activity_position')
    )
    op.create_index(op.f('ix_learning_activities_run_id'), 'learning_activities', ['run_id'], unique=False)
    op.create_index(op.f('ix_learning_activities_stu_id'), 'learning_activities', ['stu_id'], unique=False)
    op.create_table('learning_exposures',
    sa.Column('stu_id', sa.BigInteger(), nullable=False),
    sa.Column('resource_id', sa.String(length=64), nullable=False),
    sa.Column('activity_id', sa.String(length=64), nullable=False),
    sa.Column('helped', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['activity_id'], ['learning_activities.id'], ),
    sa.ForeignKeyConstraint(['resource_id'], ['learning_resources.id'], ),
    sa.ForeignKeyConstraint(['stu_id'], ['students.stu_id'], ),
    sa.PrimaryKeyConstraint('stu_id', 'resource_id')
    )
    op.create_table('learning_attempts',
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('stu_id', sa.BigInteger(), nullable=False),
    sa.Column('run_id', sa.String(length=64), nullable=False),
    sa.Column('activity_id', sa.String(length=64), nullable=False),
    sa.Column('resource_id', sa.String(length=64), nullable=False),
    sa.Column('resource_version', sa.String(length=80), nullable=False),
    sa.Column('question_id', sa.BigInteger(), nullable=True),
    sa.Column('exercise_record_id', sa.BigInteger(), nullable=True),
    sa.Column('answer', sa.Text(), nullable=True),
    sa.Column('correct', sa.Boolean(), nullable=True),
    sa.Column('score', sa.Float(), nullable=True),
    sa.Column('assisted', sa.Boolean(), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('effects', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
    sa.Column('submitted_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['activity_id'], ['learning_activities.id'], ),
    sa.ForeignKeyConstraint(['exercise_record_id'], ['exercise_records.do_id'], ),
    sa.ForeignKeyConstraint(['question_id'], ['questions.question_id'], ),
    sa.ForeignKeyConstraint(['resource_id'], ['learning_resources.id'], ),
    sa.ForeignKeyConstraint(['run_id'], ['learning_runs.id'], ),
    sa.ForeignKeyConstraint(['stu_id'], ['students.stu_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('activity_id')
    )
    op.create_index(op.f('ix_learning_attempts_run_id'), 'learning_attempts', ['run_id'], unique=False)
    op.create_index(op.f('ix_learning_attempts_stu_id'), 'learning_attempts', ['stu_id'], unique=False)
    op.create_table('learning_commands',
    sa.Column('stu_id', sa.BigInteger(), nullable=False),
    sa.Column('request_id', sa.String(length=100), nullable=False),
    sa.Column('run_id', sa.String(length=64), nullable=False),
    sa.Column('kind', sa.String(length=100), nullable=False),
    sa.Column('payload_hash', sa.String(length=64), nullable=False),
    sa.Column('result', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['run_id'], ['learning_runs.id'], ),
    sa.ForeignKeyConstraint(['stu_id'], ['students.stu_id'], ),
    sa.PrimaryKeyConstraint('stu_id', 'request_id')
    )


def downgrade():
    op.drop_table('learning_commands')
    op.drop_table('learning_attempts')
    op.drop_table('learning_exposures')
    op.drop_table('learning_activities')
    op.drop_table('learning_runs')
    op.drop_table('learner_course_states')
    op.drop_table('learning_resources')
    op.drop_table('learning_catalogs')
