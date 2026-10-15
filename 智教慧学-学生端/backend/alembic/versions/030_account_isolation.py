"""个人资源归属与共享只读标记；私人旧数据不猜测归属。

Revision ID: 030
Revises: 029
"""
from alembic import op
import sqlalchemy as sa

revision = '030'
down_revision = '029'
branch_labels = None
depends_on = None
TABLES = ('kg_graphs', 'courses', 'questions', 'exam_papers', 'source_documents',
          'document_chunks', 'operation_questions')


def upgrade():
    for table in TABLES:
        op.add_column(table, sa.Column('owner_id', sa.BigInteger(), nullable=True))
        op.add_column(table, sa.Column('is_public', sa.Boolean(), nullable=False, server_default=sa.false()))
        op.create_index('ix_' + table + '_owner_id', table, ['owner_id'])
    op.drop_constraint('uq_source_doc_graph_filename', 'source_documents', type_='unique')
    op.create_unique_constraint('uq_source_doc_graph_filename_owner', 'source_documents', ['kg_graph_id', 'filename', 'owner_id'])
    # 已有课程、课程基准图和无来源卷的常规题保留公共教材语义；私卷/笔记待显式认领。
    op.execute('UPDATE courses SET is_public=true')
    op.execute('UPDATE kg_graphs SET is_public=true WHERE id IN (SELECT kg_id FROM courses WHERE kg_id IS NOT NULL)')
    op.execute('UPDATE questions SET is_public=true WHERE source_paper_id IS NULL')
    op.execute('UPDATE operation_questions SET is_public=true')
    op.execute("""UPDATE document_chunks d SET is_public=true FROM kg_graphs g
        WHERE d.kg_graph_id=g.id AND g.is_public=true
          AND d.metadata->>'source'=g.original_filename
          AND COALESCE(d.metadata->>'source_type','') <> 'exam'""")
    op.create_table('account_tasks', sa.Column('kind', sa.String(24), primary_key=True),
        sa.Column('task_id', sa.String(128), primary_key=True),
        sa.Column('owner_id', sa.BigInteger(), nullable=False),
        sa.Column('target_graph_id', sa.BigInteger(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()))
    op.create_index('ix_account_tasks_owner_id', 'account_tasks', ['owner_id'])


def downgrade():
    # 同图同名不同账号资料不能无损降回旧唯一键，存在即拒绝，避免丢资料。
    conn = op.get_bind()
    if conn.execute(sa.text('SELECT 1 FROM source_documents GROUP BY kg_graph_id,filename HAVING count(*)>1 LIMIT 1')).first():
        raise RuntimeError('存在跨账号同名资料，不能无损降级')
    op.drop_table('account_tasks')
    op.drop_constraint('uq_source_doc_graph_filename_owner', 'source_documents', type_='unique')
    op.create_unique_constraint('uq_source_doc_graph_filename', 'source_documents', ['kg_graph_id', 'filename'])
    for table in reversed(TABLES):
        op.drop_index('ix_' + table + '_owner_id', table_name=table)
        op.drop_column(table, 'is_public')
        op.drop_column(table, 'owner_id')
