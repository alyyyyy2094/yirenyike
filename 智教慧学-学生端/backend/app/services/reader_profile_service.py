"""只读学习画像：按登录身份及选中图谱查询，不创建第二套学习账本。"""
from sqlalchemy import select
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.services.mastery_service import _apply_decay, _utcnow


class ReaderProfileService:
    async def build(self, student_id, graph_ids, db):
        if not graph_ids:
            return {}
        query = select(KgGraph.graph_name, StudentKnowledgeMastery).join(
            Course, Course.kg_id == KgGraph.id
        ).join(StudentKnowledgeMastery, StudentKnowledgeMastery.course_id == Course.course_id).where(
            KgGraph.id.in_(graph_ids), StudentKnowledgeMastery.stu_id == student_id,
            # 课程换绑不能把旧图记录搬到新图；缺少图身份时也不猜测。
            StudentKnowledgeMastery.kg_id == KgGraph.id,
            StudentKnowledgeMastery.answered_count > 0,
        )
        rows = (await db.execute(query)).all()
        now = _utcnow()
        profile = {}
        for graph_name, row in rows:
            profile.setdefault(graph_name, {})[row.kg_node_name] = {
                # 与图谱染色/掌握度层级同口径：P2 时间衰减在读取层实时生效
                "mastery": round(_apply_decay(float(row.kg_degree or 0),
                                              getattr(row, "last_answered_at", None), now) / 5, 2),
                "answered_count": int(row.answered_count),
                "uid": row.kg_node_uid,
            }
        return profile
