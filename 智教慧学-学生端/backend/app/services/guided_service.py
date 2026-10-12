"""只读题目引导上下文；复用作答账本，不写成绩或学习状态。"""
import math
from fastapi import HTTPException
from sqlalchemy import select
from app.models.question import Question
from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.source_document import SourceDocument
from app.services.practice_service import OBJECTIVE_TYPES, FILL_TYPES, QA_TYPES


class GuidedService:
    async def prepare(self, req, student_id, db):
        q = (await db.execute(select(Question).where(
            Question.question_id == req.question_id))).scalar_one_or_none()
        if q is None:
            raise HTTPException(404, "题目不存在")
        course = (await db.execute(select(Course).where(
            Course.course_id == q.course_id))).scalar_one_or_none()
        if course is None or course.course_name != "数据结构" or q.question_type not in (
            OBJECTIVE_TYPES | FILL_TYPES | QA_TYPES
        ):
            raise HTTPException(422, "引导练习仅支持数据结构现有题型")
        if q.kg_id != course.kg_id:
            raise HTTPException(409, "题目属于旧图谱，请重新选题")
        source_ids = list(dict.fromkeys(req.source_document_ids))
        names = []
        if source_ids:
            docs = (await db.execute(select(SourceDocument).where(
                SourceDocument.id.in_(source_ids), SourceDocument.kg_graph_id == q.kg_id
            ))).scalars().all()
            if q.kg_id is None or len(docs) != len(source_ids):
                raise HTTPException(422, "指定资料不存在或不属于题目图谱")
            names = [doc.filename for doc in docs]
        record = (await db.execute(select(ExerciseRecord).where(
            ExerciseRecord.stu_id == student_id, ExerciseRecord.question_id == q.question_id
        ).order_by(ExerciseRecord.do_id.desc()).limit(1))).scalar_one_or_none()
        judge = "unsubmitted"
        if record is not None and (
            record.course_id, record.kg_id, record.kg_node_name
        ) == (q.course_id, q.kg_id, q.kg_node_name):
            if q.question_type in OBJECTIVE_TYPES and record.do_isTrue is not None:
                judge = "passed" if record.do_isTrue else "failed"
            elif q.question_type in FILL_TYPES | QA_TYPES:
                score = record.do_score
                if not isinstance(score, bool) and isinstance(score, (int, float)) and math.isfinite(score) and 0 <= score <= 10:
                    judge = "passed" if score >= 6 else "failed"
        # 填空判分规则含正确答案别名，不能作为选项进入未提交提示。
        raw = q.question_options if q.question_type in OBJECTIVE_TYPES else None
        options = [f"{key}. {value}" for key, value in raw.items()] if isinstance(raw, dict) else (
            [str(value) for value in raw] if isinstance(raw, list) else []
        )
        payload = dict(question_description=q.question_description, question_type=q.question_type,
            question_options=options, kg_node_name=q.kg_node_name, judge_status=judge,
            student_answer=req.student_answer, level=req.level, unveil=req.unveil, repeat=req.repeat,
            history=[item.model_dump() for item in req.history],
            retrieval_scope="graph" if q.kg_id is not None else "none",
            kg_graph_ids=[q.kg_id] if q.kg_id is not None else [], source_names=names)
        # 主线产品契约：本人最新有效判分或主动揭晓后进入讲解态。
        if req.unveil or judge != "unsubmitted":
            payload.update(reference_answer=q.question_answer, question_explanation=q.question_explanation)
        return payload
