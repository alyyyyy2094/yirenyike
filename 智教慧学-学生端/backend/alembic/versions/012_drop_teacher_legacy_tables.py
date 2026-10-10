"""drop 教师端遗留表（teachers / classes / teacher_class / teacher_course / interaction_messages / interaction_answers）

Revision ID: 012
Revises: 011
Create Date: 2026-10-09

历史沿革：本迁移原样 drop 上述六表与 students.class_id 死列（2026-10-09 执行，
实库已完成清理）。2026-10-10 历史迁移收敛——002 与 e009f41224c9 的遗留建表段
已移除，空库重建路径不再先建后删，本迁移随之转为 no-op；revision 锚点保留
（013 的 down_revision 指向它）。已部署库无需任何动作（upgrade 只重放锚点
之后的 diff，本文件不会再执行）。
"""

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # no-op：遗留结构已不再由历史迁移创建（2026-10-10 收敛）
    pass


def downgrade() -> None:
    # no-op：回滚到 011 不需要重建已从历史迁移中移除的遗留结构
    pass
