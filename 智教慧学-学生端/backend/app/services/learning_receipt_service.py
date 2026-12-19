"""复用原判分及账本服务，按本人请求号保存结果和可恢复效果。"""
import logging

from fastapi import HTTPException
from sqlalchemy import select

from app.core.account_scope import visible
from app.core.unit_of_work import UnitOfWork
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning_receipt import LearningReceipt
from app.models.question import Question
from app.models.user import Student
from app.services.consolidation_service import ReviewService
from app.services.daily_service import DailyService
from app.services.learning_catalog import digest
from app.services.mastery_service import MasteryService
from app.services.practice_service import PracticeService

logger = logging.getLogger(__name__)


def question_version(question):
    fields = ("question_id", "course_id", "kg_id", "kg_node_name", "kg_node_uid",
              "question_description", "question_answer", "question_options", "question_explanation",
              "question_type", "question_difficulty")
    return digest({field: getattr(question, field) for field in fields})


class LearningReceiptService:
    async def _lock(self, db, student):
        row = await db.scalar(select(Student.stu_id).where(Student.stu_id == student).with_for_update())
        if row is None:
            raise HTTPException(401, "学生不存在")

    async def _get(self, db, student, request_id):
        return await db.get(LearningReceipt, (student, request_id), populate_existing=True)

    @staticmethod
    def _response(row):
        status = "synced"
        if "blocked" in row.effects.values():
            status = "blocked"
        elif "pending" in row.effects.values():
            status = "pending"
        receipt = dict(request_id=row.request_id, kind=row.kind, status=status,
                       effects=row.effects, reason=row.context.get("reason"))
        return dict(result=row.result, receipt=receipt)

    async def _begin(self, db, student, request_id, kind, payload):
        await self._lock(db, student)
        fingerprint = digest(dict(kind=kind, payload=payload))
        row = await self._get(db, student, request_id)
        if row is not None and row.fingerprint != fingerprint:
            raise HTTPException(409, "该请求号已用于其他提交，请使用原请求体恢复")
        return row, fingerprint

    async def read(self, db, student, request_id):
        row = await self._get(db, student, request_id)
        if row is None:
            raise HTTPException(404, "学习结果回执不存在")
        return self._response(row)

    async def atomic(self, db, student, request_id, kind, payload, execute, *, context=None):
        """操作题和自评由本入口统一持有事务，回执保存同一结果快照。"""
        row, fingerprint = await self._begin(db, student, request_id, kind, payload)
        async with UnitOfWork.join(db) as uow:
            if row is None:
                result, effects = await execute(uow.deferred)
                row = LearningReceipt(stu_id=student, request_id=request_id, kind=kind,
                                      fingerprint=fingerprint, result=result, effects=effects, context=context or {})
                db.add(row)
        return self._response(row)

    async def submit_practice(self, db, student, request_id, data):
        row, fingerprint = await self._begin(db, student, request_id, "practice", data.model_dump())
        async with UnitOfWork.join(db) as uow:
            if row is None:
                question = await db.scalar(select(Question).where(
                    Question.question_id == data.question_id, visible(Question, student)))
                if question is None:
                    raise HTTPException(404, "题目不存在或不可访问")
                pending = await db.scalar(select(LearningReceipt.request_id).where(
                    LearningReceipt.stu_id == student, LearningReceipt.kind == "practice",
                    LearningReceipt.result["course_id"].as_integer() == question.course_id,
                    LearningReceipt.result["kg_id"].as_integer() == question.kg_id,
                    LearningReceipt.result["kg_node_name"].as_string() == question.kg_node_name,
                    LearningReceipt.effects["mastery"].as_string() == "pending",
                ).limit(1))
                if pending is not None:
                    raise HTTPException(409, "此知识点已有待同步作答，请先核对并恢复原结果")
                version, node_uid = question_version(question), question.kg_node_uid
                result = await PracticeService().submit_exercise(student, data, db, commit=False, apply_effects=False)
                scoped = bool(result.course_id and result.kg_node_name)
                row = LearningReceipt(
                    stu_id=student, request_id=request_id, kind="practice", fingerprint=fingerprint,
                    result=result.model_dump(mode="json"),
                    context=dict(node_uid=node_uid, question_version=version),
                    effects=dict(answer_saved="success", grading="success",
                                 mastery="pending" if scoped else "not_applicable",
                                 review="pending", profile="pending",
                                 plan="not_applicable", task_progress="not_applicable"),
                )
                db.add(row)
                # 判分快照先持久化；后续效果失败只回滚本阶段，保留回执供恢复。
                await uow.checkpoint()
        return await self.recover(db, student, request_id)

    async def recover(self, db, student, request_id):
        async with UnitOfWork.join(db) as uow:
            await self._lock(db, student)
            row = await self._get(db, student, request_id)
            if row is None:
                raise HTTPException(404, "学习结果回执不存在")
            if row.kind == "practice" and "pending" in row.effects.values():
                await self._sync_practice(db, student, row, uow)
        return self._response(row)

    async def _sync_practice(self, db, student, row, uow):
        result, effects = row.result, dict(row.effects)
        question_id, course_id = result["question_id"], result["course_id"]
        node, graph, node_uid = result["kg_node_name"], result["kg_id"], row.context["node_uid"]
        correct, score = result["do_isTrue"], result["do_score"]
        question = await db.scalar(select(Question).where(
            Question.question_id == question_id, visible(Question, student)))
        source_valid = question is not None and question_version(question) == row.context["question_version"]
        if graph is not None:
            course = await db.scalar(select(Course).join(KgGraph, KgGraph.id == Course.kg_id).where(
                Course.course_id == course_id, Course.kg_id == graph,
                visible(Course, student), visible(KgGraph, student)))
            source_valid = source_valid and course is not None
        if not source_valid:
            row.effects = {name: "blocked" if value == "pending" else value for name, value in effects.items()}
            row.context = dict(row.context, reason="source_changed")
            return
        different_shape = False
        if correct is True or (correct is None and score is not None and score >= 6):
            if not bool(result.get("assisted")):
                different_shape = await PracticeService.other_ability_problem_exists(
                    db, student, course_id, question_id, node_uid, node)
        operations = {
            "mastery": lambda: MasteryService().update_knowledge_mastery(
                student, course_id, node, result["question_type"], score, correct, db,
                kg_id=graph, kg_node_uid=node_uid, difficulty=result["question_difficulty"], commit=False, strict=True,
                ability_dimensions=("understand", "operate"),
                ability_assisted=bool(result.get("assisted")),
                ability_different_shape=bool(different_shape),
                ability_source_id=question_id),
            "review": lambda: ReviewService().enqueue(
                student, db, question_id=question_id, kg_node_name=node,
                wrong=correct is False or (score is not None and score < 6), transactional=True),
            "profile": lambda: DailyService().invalidate_today(student, db, commit=False),
        }
        for name, operation in operations.items():
            if effects[name] != "pending":
                continue
            try:
                async with uow.savepoint():
                    await operation()
            except Exception:
                logger.warning("学习回执效果待恢复：%s", name, exc_info=True)
            else:
                effects[name] = "success"
        row.effects = effects
