"""取得规划所需最小事实；只查询本人及可见课程/资源，不生成教学准入结论。"""
from collections import Counter
from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import load_only

from app.core.account_scope import visible
from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.kg_graph import KgGraph
from app.models.question import Question
from app.models.source_document import SourceDocument
from app.schemas.agent_facts import AgentFactsResponse
from app.services.consolidation_service import PreferenceService
from app.services.course_scope import load_scope, matches


def _owned(row):
    return {"owner_id": row.owner_id, "is_public": row.is_public}


class AgentFactsService:
    async def read(self, stu_id: int, course_id: int, db) -> AgentFactsResponse:
        if type(stu_id) is not int or stu_id <= 0:
            raise HTTPException(403, "缺少已认证学生")
        course = (await db.execute(select(Course).where(
            Course.course_id == course_id, visible(Course, stu_id),
        ))).scalars().first()
        if course is None or course.course_name != "数据结构":
            raise HTTPException(404, "课程不存在或不可访问")
        graph = (await db.execute(select(KgGraph).where(
            KgGraph.id == course.kg_id, visible(KgGraph, stu_id),
        ))).scalars().first()
        if graph is None:
            raise HTTPException(404, "课程图谱不存在或不可访问")
        if graph.status != "completed":
            raise HTTPException(409, "课程图谱尚未就绪")
        try:
            scope_course, _, nodes = await load_scope(db, course_id)
        except (ValueError, RuntimeError, TimeoutError):
            raise HTTPException(503, "课程图谱事实暂不可读取") from None
        if scope_course.kg_id != graph.id:
            raise HTTPException(409, "读取期间课程图谱已变化")

        question_page = list((await db.execute(select(Question).options(load_only(
            Question.question_id, Question.course_id, Question.kg_id, Question.kg_node_name,
            Question.kg_node_uid, Question.owner_id, Question.is_public,
            Question.question_description, Question.question_difficulty,
        )).where(
            Question.course_id == course_id, Question.kg_id == graph.id, visible(Question, stu_id),
        ).order_by(Question.question_id).limit(61))).scalars().all())
        material_page = list((await db.execute(select(SourceDocument).options(load_only(
            SourceDocument.id, SourceDocument.kg_graph_id, SourceDocument.owner_id,
            SourceDocument.is_public, SourceDocument.filename, SourceDocument.content,
        )).where(
            SourceDocument.kg_graph_id == graph.id, visible(SourceDocument, stu_id),
        ).order_by(SourceDocument.id).limit(41))).scalars().all())
        # 原课程图出口已归一化名字；这里只做既有身份核验，不创建名字挂接规则。
        uid_counts = Counter(node.get("uid") for node in nodes.values() if node.get("uid"))
        questions = [row for row in question_page[:60] if row.kg_node_uid
                     and nodes.get(row.kg_node_name, {}).get("uid") == row.kg_node_uid
                     and uid_counts[row.kg_node_uid] == 1 and matches(row, scope_course, nodes)]
        materials = material_page[:40]
        question_ids = [row.question_id for row in questions]
        # 既有题目作答由学生×题目覆盖；空课程旧记录仅按本批真实题目保守排除已见。
        records = list((await db.execute(select(ExerciseRecord).options(load_only(
            ExerciseRecord.do_id, ExerciseRecord.question_id, ExerciseRecord.stu_id,
            ExerciseRecord.course_id, ExerciseRecord.assisted,
        )).where(
            ExerciseRecord.stu_id == stu_id,
            ExerciseRecord.question_id.in_(question_ids),
            or_(ExerciseRecord.course_id == course_id, ExerciseRecord.course_id.is_(None)),
        ).order_by(ExerciseRecord.do_id).limit(1001))).scalars().all())
        preference = await PreferenceService().get(stu_id, db)
        briefs = [dict(source_kind="question", source_id=row.question_id,
                       summary=row.question_description[:600], difficulty=row.question_difficulty) for row in questions]
        briefs += [dict(source_kind="source_document", source_id=row.id,
                        summary=row.filename[:255], difficulty=None) for row in materials]
        gaps = ["VERSIONS_UNAVAILABLE", "RESOURCE_ADMISSION_UNAVAILABLE", "EXPOSURE_HISTORY_INCOMPLETE", "ASSISTANCE_HISTORY_PARTIAL"]
        if len(questions) != len(question_page[:60]):
            gaps.append("QUESTION_IDENTITY_UNVERIFIED")
        limited = len(question_page) > 60 or len(material_page) > 40
        if limited:
            gaps.append("RESOURCE_PAGE_LIMITED")
        return AgentFactsResponse.model_validate(dict(
            rows=dict(
                course=dict(course_id=course.course_id, course_name=course.course_name, kg_id=course.kg_id, **_owned(course)),
                graph=dict(id=graph.id, status=graph.status, **_owned(graph)),
                preference=dict(stu_id=stu_id, personalization=preference.personalization),
                history=dict(student_id=stu_id, course_id=course_id,
                             coverage="partial" if len(records) > 1000 else "submissions_only",
                             records=[dict(do_id=row.do_id, question_id=row.question_id, stu_id=row.stu_id,
                                           course_id=row.course_id, assisted=row.assisted) for row in records[:1000]]),
                questions=[dict(question_id=row.question_id, course_id=row.course_id, kg_id=row.kg_id,
                                kg_node_uid=row.kg_node_uid, **_owned(row)) for row in questions],
                materials=[dict(id=row.id, kg_graph_id=row.kg_graph_id,
                                content_available=isinstance(row.content, str) and bool(row.content.strip()), **_owned(row)) for row in materials],
            ), resource_briefs=briefs, resource_page_limited=limited, gaps=gaps,
        ))
