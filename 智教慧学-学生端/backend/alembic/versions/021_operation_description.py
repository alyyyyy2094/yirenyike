"""结构操作题面陈述列 description — 模拟执行型题面（回应"期望序列不可推导"缺陷）

前置：020。2026-10-11 拍板（用户反馈："push 和 pop 都合法却必须按规则，和猜有什么区别"）：
原种子题/AI 题的题面只有短标题，期望序列是出题人私定剧本、题面不可推导——学生只能猜。
修复：① operation_questions 加 description 列（题面陈述）；
② 种子题统一改写为**模拟执行型题面**——description 明示完整操作序列，学生照题面
精确执行并观察结构变化（教材"画出依次操作后结果"的数字化），expected 与题面
一一对应零猜测；AI 出题 prompt 同步要求生成题面陈述（validate_draft 强制非空）。
"""
from alembic import op
import sqlalchemy as sa

from app.services.operation_seeds import SEED_DESCRIPTIONS

revision = "021"
down_revision = "020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("operation_questions", sa.Column("description", sa.Text(), nullable=True))
    # 种子题题面统一补写（已应用 019/020 的库与新库走同一补写路径，不改历史迁移）
    for pid, desc in SEED_DESCRIPTIONS.items():
        op.execute(
            sa.text("UPDATE operation_questions SET description = :d WHERE id = :i")
            .bindparams(d=desc, i=pid)
        )


def downgrade() -> None:
    op.drop_column("operation_questions", "description")
