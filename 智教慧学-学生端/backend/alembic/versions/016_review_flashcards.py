"""复习项支持概念闪卡 — review_items.target_type 扩展 'card' + card_meta 快照列

前置：015。知识点闪卡（docs/plans/智教慧学-知识点闪卡-SM2概念检索练习.md）：
- 不新增 kind 列：target_type 即判别符，枚举从 ('question','node') 扩展为
  ('question','node','card')——'node' 已有"去练知识点"语义（练习入队），闪卡
  独立为 'card' 避免语义混载；唯一约束 uq_review_target 天然保证每生每知识点一张卡；
- card_meta JSONB 存生成时内容快照（图谱描述 / 教材章节路径 / 教材文件名），
  到期清单零额外取数；快照为生成时点值，界面明牌。
downgrade 要求无 target_type='card' 存量行（有则人工清理后回滚）。
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "016"
down_revision = "015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "review_items",
        sa.Column("card_meta", JSONB().with_variant(sa.JSON(), "sqlite"), nullable=True),
    )
    op.drop_constraint("ck_review_target", "review_items", type_="check")
    op.create_check_constraint(
        "ck_review_target",
        "review_items",
        "target_type IN ('question','node','card')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_review_target", "review_items", type_="check")
    op.create_check_constraint(
        "ck_review_target",
        "review_items",
        "target_type IN ('question','node')",
    )
    op.drop_column("review_items", "card_meta")
