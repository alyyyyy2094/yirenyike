"""修复空库历史链遗漏的掌握度课程主键维度，不改名字主键或另建账本。

002创建学生/名字主键，e009仅新增course_id却未替换主键；ORM已使用三列主键。
对已正确建表的库保持不变，不推断历史course_id、不合并或覆盖数据。
"""
from alembic import op
import sqlalchemy as sa

revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None


def upgrade():
    pk = sa.inspect(op.get_bind()).get_pk_constraint("student_knowledge_mastery")
    columns = set(pk["constrained_columns"])
    if columns == {"stu_id", "course_id", "kg_node_name"}:
        return
    if columns != {"stu_id", "kg_node_name"}:
        raise RuntimeError("掌握度主键结构未知，请先核对实际表，不自动重建")
    op.drop_constraint(pk["name"], "student_knowledge_mastery", type_="primary")
    op.create_primary_key(pk["name"], "student_knowledge_mastery", ["stu_id", "course_id", "kg_node_name"])


def downgrade():
    bind = op.get_bind()
    # 多课程同名账本不能无损退回旧主键，拒绝丢数据或静默合并。
    if bind.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM student_knowledge_mastery "
        "GROUP BY stu_id, kg_node_name HAVING count(*) > 1)")):
        raise RuntimeError("存在跨课程同名掌握度，不能无损降级，请先备份并人工处理")
    pk = sa.inspect(bind).get_pk_constraint("student_knowledge_mastery")
    if set(pk["constrained_columns"]) != {"stu_id", "course_id", "kg_node_name"}:
        raise RuntimeError("掌握度主键结构未知，拒绝自动降级")
    op.drop_constraint(pk["name"], "student_knowledge_mastery", type_="primary")
    op.create_primary_key(pk["name"], "student_knowledge_mastery", ["stu_id", "kg_node_name"])
