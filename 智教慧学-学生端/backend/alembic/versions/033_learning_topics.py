"""扩展为课程内多专题目录，保留旧中序遍历锚点与资源版本。

Revision ID: 033
Revises: 032
"""
from alembic import op
import sqlalchemy as sa

revision = "033"
down_revision = "032"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("learning_topics",
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("learning_catalogs.course_id"), primary_key=True),
        sa.Column("scope", sa.String(80), primary_key=True),
        sa.Column("kg_id", sa.BigInteger(), nullable=False),
        sa.Column("node_name", sa.String(128), nullable=False),
        sa.Column("node_uid", sa.String(160), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False))
    op.execute(sa.text("INSERT INTO learning_topics (course_id,scope,kg_id,node_name,node_uid,revision) SELECT course_id,'binary_tree.inorder',kg_id,node_name,node_uid,revision FROM learning_catalogs"))


def downgrade():
    # 多专题已有任务/资源时拒绝破坏性降级，必须先明确处理相应数据。
    connection = op.get_bind()
    if (connection.execute(sa.text("SELECT count(*) FROM learning_resources WHERE scope <> 'binary_tree.inorder'")).scalar()
            or connection.execute(sa.text("SELECT count(*) FROM learning_runs WHERE scope <> 'binary_tree.inorder'")).scalar()):
        raise RuntimeError("存在其他专题资源，禁止直接降级以免丢失身份锚点")
    op.drop_table("learning_topics")
