"""统一卡点锚点与生命周期；保留主线015到021，022接021。

仅适用于正式主线迁移结构；旧B的独立建表库须另行对账，不可直接stamp。
历史无图或失效图保留名字作为线索，UID不伪造；原时间按UTC解释。
"""
from alembic import op
import sqlalchemy as sa

revision = "022"
down_revision = "021"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("stuck_points", sa.Column("kg_node_uid", sa.String(36), nullable=True))
    op.add_column("stuck_points", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE stuck_points SET evidence = '' WHERE evidence IS NULL")
    op.execute("UPDATE stuck_points SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL")
    op.execute("UPDATE stuck_points SET updated_at = created_at WHERE updated_at IS NULL")
    for col in ("created_at", "updated_at"):
        op.alter_column("stuck_points", col, existing_type=sa.DateTime(),
            type_=sa.DateTime(timezone=True), nullable=False,
            postgresql_using=f"{col} AT TIME ZONE 'UTC'")
    op.execute("UPDATE stuck_points SET resolved_at = updated_at WHERE status = 'resolved'")
    op.execute("UPDATE stuck_points SET kg_id = NULL WHERE kg_id IS NOT NULL "
               "AND NOT EXISTS (SELECT 1 FROM kg_graphs WHERE kg_graphs.id = stuck_points.kg_id)")
    op.alter_column("stuck_points", "evidence", existing_type=sa.Text(), nullable=False, server_default="")
    op.alter_column("stuck_points", "source", existing_type=sa.String(16), server_default="manual")
    op.drop_constraint("ck_stuck_source", "stuck_points", type_="check")
    op.create_check_constraint("ck_stuck_source", "stuck_points", "source IN ('manual','chat','feedback','review','operation')")
    op.create_check_constraint("ck_stuck_points_resolved_at", "stuck_points",
        "(status = 'open' AND resolved_at IS NULL) OR (status = 'resolved' AND resolved_at IS NOT NULL)")
    op.drop_constraint("stuck_points_stu_id_fkey", "stuck_points", type_="foreignkey")
    op.create_foreign_key("stuck_points_stu_id_fkey", "stuck_points", "students", ["stu_id"], ["stu_id"], ondelete="CASCADE")
    op.create_foreign_key("stuck_points_kg_id_fkey", "stuck_points", "kg_graphs", ["kg_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_stuck_points_student_graph_status", "stuck_points", ["stu_id", "kg_id", "status"])


def downgrade():
    # 新来源无法无损映射到主线旧来源，明确拒绝有数据的破坏性降级。
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT count(*) FROM stuck_points WHERE source NOT IN ('chat','review','operation')")):
        raise RuntimeError("存在manual/feedback来源，请先备份并人工处理后再降级")
    op.drop_index("ix_stuck_points_student_graph_status", table_name="stuck_points")
    op.drop_constraint("stuck_points_kg_id_fkey", "stuck_points", type_="foreignkey")
    op.drop_constraint("stuck_points_stu_id_fkey", "stuck_points", type_="foreignkey")
    op.create_foreign_key("stuck_points_stu_id_fkey", "stuck_points", "students", ["stu_id"], ["stu_id"])
    op.drop_constraint("ck_stuck_points_resolved_at", "stuck_points", type_="check")
    op.drop_constraint("ck_stuck_source", "stuck_points", type_="check")
    op.create_check_constraint("ck_stuck_source", "stuck_points", "source IN ('chat','review','operation')")
    for col in ("created_at", "updated_at"):
        op.alter_column("stuck_points", col, existing_type=sa.DateTime(timezone=True),
            type_=sa.DateTime(), nullable=True, postgresql_using=f"{col} AT TIME ZONE 'UTC'")
    op.alter_column("stuck_points", "evidence", existing_type=sa.Text(), nullable=True, server_default=None)
    op.alter_column("stuck_points", "source", existing_type=sa.String(16), server_default="chat")
    op.drop_column("stuck_points", "resolved_at")
    op.drop_column("stuck_points", "kg_node_uid")
