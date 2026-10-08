"""只读引导上下文与解析授权；不写作答、掌握度或卡点。"""
from fastapi import HTTPException
from sqlalchemy import select
from app.models.question import Question
from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.source_document import SourceDocument
from app.schemas.recommendation import RecommendedQuestion
from app.services.practice_service import OBJECTIVE_TYPES


class GuidedService:
    async def prepare(self, req, student_id, db):
        row = (await db.execute(select(Question, Course).join(
            Course, Course.course_id == Question.course_id
        ).where(Question.question_id == req.question_id))).first()
        if row is None:
            raise HTTPException(404, "题目不存在")
        q, course = row
        if course.course_name != "数据结构" or q.question_type not in OBJECTIVE_TYPES:
            raise HTTPException(422, "引导练习当前仅支持数据结构客观题")
        if q.kg_id != course.kg_id:
            raise HTTPException(409, "题目属于旧图谱，请重新选题")
        source_ids = list(dict.fromkeys(req.source_document_ids))
        names = []
        if source_ids:
            docs = (await db.execute(select(SourceDocument).where(
                SourceDocument.id.in_(source_ids), SourceDocument.kg_graph_id == q.kg_id
            ))).scalars().all()
            if len(docs) != len(source_ids):
                raise HTTPException(422, "指定资料不存在或不属于题目图谱")
            names = [doc.filename for doc in docs]
        if req.action in ("reveal", "confirm"):
            # 先取最新行再核对身份，不借用较旧的匹配行授权。
            record = await db.scalar(select(ExerciseRecord).where(
                ExerciseRecord.stu_id == student_id,
                ExerciseRecord.question_id == q.question_id,
            ).order_by(ExerciseRecord.do_id.desc()).limit(1))
            if record is None or (record.course_id, record.kg_id, record.kg_node_name) != (
                q.course_id, q.kg_id, q.kg_node_name
            ) or record.do_isTrue is None:
                raise HTTPException(409, "请先提交这道客观题再查看解析或确认理解")
            if req.action == "reveal":
                return {"stage": "explained", "text": "已查看解析\n标准答案：" + q.question_answer +
                        "\n" + (q.question_explanation or "题库暂无解析。")}
            return {"stage": "finished", "text": "已确认理解。这是你的自述，掌握度仍以实际作答为准。"}
        if req.action == "hint" and req.hint_level == 3:
            return {"stage": "guiding", "text": "已到三级提示。可以回看定义、记录卡点或稍后重做；提交后可主动查看解析。"}
        return {"stage": "guiding", "payload": {
            "question": RecommendedQuestion.model_validate(q).model_dump(),
            "action": req.action,
            "hint_level": req.hint_level + (1 if req.action == "hint" else 0),
            "attempt": req.attempt,
            "history": [item.model_dump() for item in req.history],
            # 空图列表在其它入口可能表示全库；专用端必须显式区分禁止检索。
            "retrieval_scope": "graph" if q.kg_id is not None else "none",
            "kg_graph_ids": [q.kg_id] if q.kg_id is not None else [],
            "source_names": names,
        }}
