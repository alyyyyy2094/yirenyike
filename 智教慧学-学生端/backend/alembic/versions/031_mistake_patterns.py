"""错题共性入账：新增 mistake_patterns 表（知识点×题型的共性误区，按 stu_id 隔离）。

Revision ID: 031
Revises: 030
"""
from alembic import op
import sqlalchemy as sa

revision = '031'
down_revision = '030'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'mistake_patterns',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), primary_key=True, autoincrement=True),
        sa.Column('stu_id', sa.BigInteger(), sa.ForeignKey('students.stu_id', ondelete='CASCADE'), nullable=False),
        sa.Column('course_id', sa.BigInteger(), sa.ForeignKey('courses.course_id', ondelete='SET NULL'), nullable=True),
        sa.Column('kg_id', sa.BigInteger(), sa.ForeignKey('kg_graphs.id', ondelete='SET NULL'), nullable=True),
        sa.Column('kg_node_name', sa.String(128), nullable=True),
        sa.Column('kg_node_uid', sa.String(36), nullable=True),
        sa.Column('question_type', sa.String(32), nullable=True),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('suggestion', sa.Text(), nullable=False, server_default=''),
        sa.Column('evidence', sa.Text(), nullable=False, server_default=''),
        sa.Column('source', sa.String(16), nullable=False, server_default='insight'),
        sa.Column('status', sa.String(16), nullable=False, server_default='active'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('active', 'resolved')", name='ck_mistake_pattern_status'),
        sa.CheckConstraint("source IN ('insight', 'manual')", name='ck_mistake_pattern_source'),
        sa.CheckConstraint("(status = 'active' AND resolved_at IS NULL) OR "
                           "(status = 'resolved' AND resolved_at IS NOT NULL)",
                           name='ck_mistake_pattern_resolved_at'),
    )
    op.create_index('ix_mistake_patterns_stu_status', 'mistake_patterns', ['stu_id', 'status'])
    op.create_index('ix_mistake_patterns_node', 'mistake_patterns', ['kg_node_name'])


def downgrade():
    op.drop_index('ix_mistake_patterns_node', table_name='mistake_patterns')
    op.drop_index('ix_mistake_patterns_stu_status', table_name='mistake_patterns')
    op.drop_table('mistake_patterns')
