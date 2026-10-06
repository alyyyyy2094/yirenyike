"""新增学生确认卡点表，不修改现有学习账本。"""
from alembic import op
import sqlalchemy as sa

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("stuck_points",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("kg_id", sa.BigInteger(), sa.ForeignKey("kg_graphs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("node_name", sa.String(128), nullable=True),
        sa.Column("kg_node_uid", sa.String(36), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False, server_default=""),
        sa.Column("source", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('open', 'resolved')", name="ck_stuck_points_status"),
        sa.CheckConstraint("source IN ('manual', 'chat', 'feedback')", name="ck_stuck_points_source"),
        sa.CheckConstraint("(status = 'open' AND resolved_at IS NULL) OR "
                           "(status = 'resolved' AND resolved_at IS NOT NULL)", name="ck_stuck_points_resolved_at"))
    op.create_index("ix_stuck_points_student_graph_status", "stuck_points", ["stu_id", "kg_id", "status"])


def downgrade():
    op.drop_index("ix_stuck_points_student_graph_status", table_name="stuck_points")
    op.drop_table("stuck_points")
