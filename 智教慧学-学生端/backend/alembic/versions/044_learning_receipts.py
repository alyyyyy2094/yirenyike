"""保存学习结果回执与操作题判分时的来源快照。"""
from alembic import op
import sqlalchemy as sa

revision = "044"
down_revision = "043"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_receipts",
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("request_id", sa.String(100), primary_key=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("effects", sa.JSON(), nullable=False),
        sa.Column("context", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.add_column("operation_records", sa.Column("learning_source", sa.JSON(), nullable=True))
    op.create_table(
        "learning_review_exposures",
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("resource_id", sa.String(64), sa.ForeignKey("learning_resources.id"), primary_key=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("learning_review_exposures")
    op.drop_column("operation_records", "learning_source")
    op.drop_table("learning_receipts")
