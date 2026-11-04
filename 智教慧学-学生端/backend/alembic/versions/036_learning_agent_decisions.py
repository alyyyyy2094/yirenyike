"""新增调用预算审计及受阻决策待办，原学习账本不变。"""
from alembic import op
import sqlalchemy as sa

revision = '036'
down_revision = '035'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('learning_agent_calls',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('stu_id', sa.BigInteger(), sa.ForeignKey('students.stu_id'), nullable=False),
        sa.Column('run_id', sa.String(64), sa.ForeignKey('learning_runs.id'), nullable=False),
        sa.Column('role', sa.String(24), nullable=False),
        sa.Column('call_key', sa.String(160), nullable=False),
        sa.Column('source', sa.String(24), nullable=False),
        sa.Column('status', sa.String(24), nullable=False),
        sa.Column('usage', sa.JSON(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('run_id', 'call_key', name='uq_agent_call_key'),
        sa.CheckConstraint("role IN ('planning','diagnosis','tutoring')", name='ck_agent_call_role'))
    op.create_table('learning_agent_decisions',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('stu_id', sa.BigInteger(), sa.ForeignKey('students.stu_id'), nullable=False),
        sa.Column('run_id', sa.String(64), sa.ForeignKey('learning_runs.id'), nullable=False),
        sa.Column('trigger_key', sa.String(64), nullable=False),
        sa.Column('evidence_ids', sa.JSON(), nullable=False),
        sa.Column('task_version', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('diagnosis_id', sa.String(64), sa.ForeignKey('learning_diagnoses.id'), nullable=True),
        sa.Column('proposal', sa.JSON(), nullable=True),
        sa.Column('basis_digest', sa.String(64), nullable=True),
        sa.Column('return_activity_id', sa.String(64), nullable=True),
        sa.Column('error_code', sa.String(80), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('run_id', 'trigger_key', name='uq_agent_decision_trigger'))
    for table in ('learning_agent_calls', 'learning_agent_decisions'):
        for field in ('stu_id', 'run_id'):
            op.create_index(f'ix_{table}_{field}', table, [field])
    # 历史占用没有可靠实际用量，保留unknown；不重置原字段，也不双计。
    connection = op.get_bind()
    from datetime import datetime, timezone
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    calls = sa.table('learning_agent_calls', *[sa.column(k) for k in
        ('id', 'stu_id', 'run_id', 'role', 'call_key', 'source', 'status', 'started_at')])
    for row in connection.execute(sa.text('SELECT id, stu_id, planning_requests FROM learning_runs')).mappings():
        for index in range(row['planning_requests'] or 0):
            key = f'legacy:planning:{index}'
            connection.execute(calls.insert().values(id=f"{row['id']}:{index}", stu_id=row['stu_id'],
                run_id=row['id'], role='planning', call_key=key, source='legacy', status='unknown', started_at=stamp))
    for role, table in (('diagnosis', 'learning_diagnoses'), ('tutoring', 'learning_tutorings')):
        for row in connection.execute(sa.text(f'SELECT id, stu_id, run_id, model_reserved FROM {table}')).mappings():
            if row['model_reserved']:
                connection.execute(calls.insert().values(id=f"legacy:{row['id']}", stu_id=row['stu_id'],
                    run_id=row['run_id'], role=role, call_key=f"legacy:{role}:{row['id']}",
                    source='legacy', status='unknown', started_at=stamp))


def downgrade():
    op.drop_table('learning_agent_decisions')
    op.drop_table('learning_agent_calls')
