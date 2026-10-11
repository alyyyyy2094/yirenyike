"""闪卡名字唯一约束补NULL漏洞；已有重复行拒绝升级，不自动删除学习记录。"""
from alembic import op
import sqlalchemy as sa

revision = "024"
down_revision = "023"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT count(*) FROM (SELECT stu_id, kg_node_name FROM review_items "
                           "WHERE target_type='card' AND kg_node_name IS NOT NULL "
                           "GROUP BY stu_id, kg_node_name HAVING count(*)>1) duplicates")):
        raise RuntimeError("存在重复闪卡，须先备份并核对历史内容；禁止自动覆盖或删记录")
    op.create_index("uq_review_card_name", "review_items", ["stu_id", "kg_node_name"],
                    unique=True, postgresql_where=sa.text("target_type='card' AND kg_node_name IS NOT NULL"))


def downgrade():
    op.drop_index("uq_review_card_name", table_name="review_items")
