"""新增学生确认卡点表，接在主线009之后，不修改现有学习账本。

原B卡点迁移005曾调整为007，均未合入主线；现调整为010，保留主线
007试卷、008来源列、009全文列。已应用旧B迁移的库须另行核对，不得stamp猜测版本。
"""
from alembic import op
import sqlalchemy as sa

revision = "010"
down_revision = "009"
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
