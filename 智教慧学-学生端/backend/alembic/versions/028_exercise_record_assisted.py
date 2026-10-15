"""做题记录标注"是否用了提示/讲解"（P3 过程信号，仅标注不进 kg_degree）。"""
from alembic import op
import sqlalchemy as sa

revision = '028'
down_revision = '027'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('exercise_records', sa.Column('assisted', sa.Boolean(), nullable=True))


def downgrade():
    op.drop_column('exercise_records', 'assisted')
