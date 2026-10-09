"""改善项 3/5：kg_graphs 加 scope 分级标记与构建质量报告

- scope：base 基准图 / material 资料图（改善项 3，默认 material——随手建的都是资料图）；
  存量回填：被 courses.kg_id 绑定的图视为基准图（基准库的唯一事实来源是课程绑定）
- quality_report：构建完成后的质量报告 JSON（改善项 5，失败 chunk 数/剪枝数/孤立点数/
  章节覆盖率/耗时），构建完成轮询回写时落库，供基准库管理页展示

Revision ID: 011
Revises: 010
"""
from alembic import op
import sqlalchemy as sa

revision = "011"
down_revision = "010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "kg_graphs",
        sa.Column("scope", sa.String(16), nullable=False, server_default="material"),
    )
    op.add_column("kg_graphs", sa.Column("quality_report", sa.JSON(), nullable=True))
    # 存量回填：课程绑定的图 = 基准图（单人场景唯一可靠的事实来源）
    op.execute(
        "UPDATE kg_graphs SET scope = 'base' "
        "WHERE id IN (SELECT kg_id FROM courses WHERE kg_id IS NOT NULL)"
    )


def downgrade() -> None:
    op.drop_column("kg_graphs", "quality_report")
    op.drop_column("kg_graphs", "scope")
