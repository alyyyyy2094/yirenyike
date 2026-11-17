"""保存按作答回执隔离的工作台错因对话。"""
from alembic import op
import sqlalchemy as sa

revision = "045"
down_revision = "044"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_coaching_turns",
        sa.Column("attempt_id", sa.String(64), sa.ForeignKey("learning_attempts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("request_id", sa.String(36), primary_key=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("attempt_id", "position", name="uq_learning_coaching_position"),
    )


def downgrade():
    op.drop_table("learning_coaching_turns")
