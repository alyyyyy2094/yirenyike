"""学习记忆节点：检查点坐标、证据引用与 active 结论唯一约束。

- 新增 anchor_level/section_uid/method/detail_key/node_uid/evidence_refs；
- fact/abstract 在 section_uid + method + detail_key 上只保留一条 active；
- SQLite 测试库跳过 PostgreSQL 专用 check constraint，模型层仍保留约束。

Revision ID: 057
Revises: 056
"""
import sqlalchemy as sa

from alembic import op

revision = "057"
down_revision = "056"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "learning_memory_nodes",
        sa.Column("anchor_level", sa.String(16), nullable=False, server_default="course"),
    )
    op.add_column("learning_memory_nodes", sa.Column("section_uid", sa.String(160), nullable=True))
    op.add_column("learning_memory_nodes", sa.Column("method", sa.String(40), nullable=True))
    op.add_column("learning_memory_nodes", sa.Column("detail_key", sa.String(120), nullable=True))
    op.add_column("learning_memory_nodes", sa.Column("node_uid", sa.String(160), nullable=True))
    op.add_column("learning_memory_nodes", sa.Column("evidence_refs", sa.JSON(), nullable=True))

    if op.get_bind().dialect.name == "postgresql":
        op.create_check_constraint(
            "ck_memory_anchor_level",
            "learning_memory_nodes",
            "anchor_level IN ('course','section','method','checkpoint','micro_topic','node')",
        )

    op.create_index(
        "ix_learning_memory_nodes_anchor",
        "learning_memory_nodes",
        ["stu_id", "course_id", "section_uid", "method", "detail_key"],
    )
    op.create_index(
        "ix_learning_memory_nodes_node",
        "learning_memory_nodes",
        ["stu_id", "course_id", "node_uid"],
    )
    op.create_index(
        "uq_learning_memory_nodes_active_claim",
        "learning_memory_nodes",
        ["stu_id", "course_id", "section_uid", "method", "detail_key", "node_type"],
        unique=True,
        postgresql_where=sa.text(
            "status = 'active' AND node_type IN ('fact','abstract') "
            "AND section_uid IS NOT NULL AND method IS NOT NULL AND detail_key IS NOT NULL"
        ),
        sqlite_where=sa.text(
            "status = 'active' AND node_type IN ('fact','abstract') "
            "AND section_uid IS NOT NULL AND method IS NOT NULL AND detail_key IS NOT NULL"
        ),
    )


def downgrade():
    op.drop_index("uq_learning_memory_nodes_active_claim", table_name="learning_memory_nodes")
    op.drop_index("ix_learning_memory_nodes_node", table_name="learning_memory_nodes")
    op.drop_index("ix_learning_memory_nodes_anchor", table_name="learning_memory_nodes")
    if op.get_bind().dialect.name == "postgresql":
        op.drop_constraint("ck_memory_anchor_level", "learning_memory_nodes", type_="check")
    op.drop_column("learning_memory_nodes", "evidence_refs")
    op.drop_column("learning_memory_nodes", "node_uid")
    op.drop_column("learning_memory_nodes", "detail_key")
    op.drop_column("learning_memory_nodes", "method")
    op.drop_column("learning_memory_nodes", "section_uid")
    op.drop_column("learning_memory_nodes", "anchor_level")
