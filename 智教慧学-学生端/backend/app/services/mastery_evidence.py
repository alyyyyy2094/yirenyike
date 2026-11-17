"""使用现有分值口径解释已核验的本人学习证据。"""
from fastapi import HTTPException
from sqlalchemy import func, or_, select

from app.core.account_scope import visible
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery
from app.models.learning_receipt import LearningReceipt
from app.models.learning_run import LearningActivity, LearningAttempt, LearningRun, LearningTopic
from app.models.operation import OperationQuestion, OperationRecord
from app.models.question import Question
from app.services.course_scope import load_scope
from app.services.learning_run_service import LearningRunService
from app.services.mastery_service import MasteryService


async def read_mastery_evidence(db, student, course_id, node_uid, limit):
    course = await LearningRunService()._course(db, student, course_id)
    try:
        _, graph, nodes = await load_scope(db, course_id)
    except (ValueError, RuntimeError, TimeoutError):
        raise HTTPException(503, "课程图事实暂不可读") from None
    names = [name for name, node in nodes.items() if node.get("uid") == node_uid]
    if len(names) != 1 or sum(node.get("uid") == node_uid for node in graph.get("nodes", [])) != 1:
        raise HTTPException(404, "知识点不存在或身份无法唯一核验")
    name, kg_id = names[0], course.kg_id
    mastery = await MasteryService().get_mastery_batch(student, course_id, [name], db)
    state = mastery["node_states"].get(name)
    if state and (state["kg_id"] != kg_id or state["kg_node_uid"] != node_uid):
        state = None
    ledger = await db.get(StudentKnowledgeMastery, (student, course_id, name))
    records = select(ExerciseRecord).join(Question, Question.question_id == ExerciseRecord.question_id).where(
        ExerciseRecord.stu_id == student, ExerciseRecord.course_id == course_id,
        ExerciseRecord.kg_id == kg_id, ExerciseRecord.kg_node_name == name,
        or_(ExerciseRecord.do_isTrue.is_not(None), ExerciseRecord.do_score.is_not(None)),
        Question.course_id == course_id, Question.kg_id == kg_id, Question.kg_node_uid == node_uid,
        Question.kg_node_name == name, visible(Question, student))
    count = await db.scalar(records.with_only_columns(func.count(func.distinct(ExerciseRecord.question_id))))
    exercises = (await db.scalars(records.order_by(ExerciseRecord.do_id.desc()).limit(limit))).all()
    task_rows = (await db.execute(select(LearningAttempt, LearningActivity.mode).join(
        LearningActivity, LearningActivity.id == LearningAttempt.activity_id).join(
        LearningRun, LearningRun.id == LearningAttempt.run_id).where(
        LearningAttempt.stu_id == student, LearningActivity.stu_id == student, LearningRun.stu_id == student,
        LearningRun.course_id == course_id, LearningRun.kg_id == kg_id, LearningRun.node_uid == node_uid,
        LearningAttempt.status.in_(("graded", "synced"))).order_by(
        LearningAttempt.submitted_at.desc(), LearningAttempt.id.desc()).limit(limit))).all()
    operation_rows = (await db.scalars(select(OperationRecord).join(
        OperationQuestion, OperationQuestion.id == OperationRecord.question_id).where(
        OperationRecord.stu_id == student, OperationQuestion.course_id == course_id,
        OperationQuestion.kg_node_name == name, visible(OperationQuestion, student),
        OperationRecord.learning_source["course_id"].as_integer() == course_id,
        OperationRecord.learning_source["kg_id"].as_integer() == kg_id,
        OperationRecord.learning_source["node_uid"].as_string() == node_uid
    ).order_by(OperationRecord.id.desc()).limit(limit))).all()
    receipts = (await db.scalars(select(LearningReceipt).where(
        LearningReceipt.stu_id == student, LearningReceipt.kind == "practice",
        LearningReceipt.result["course_id"].as_integer() == course_id,
        LearningReceipt.result["kg_id"].as_integer() == kg_id,
        LearningReceipt.context["node_uid"].as_string() == node_uid,
        or_(*(LearningReceipt.effects[effect].as_string().in_(("pending", "blocked"))
              for effect in ("mastery", "review", "profile"))),
    ).order_by(LearningReceipt.created_at.desc(), LearningReceipt.request_id.desc()).limit(limit))).all()
    pending = [dict(request_id=row.request_id, effects=row.effects)
               for row in receipts if {"pending", "blocked"}.intersection(row.effects.values())]
    independent_passes = await db.scalar(select(func.count()).select_from(LearningAttempt).join(
        LearningActivity, LearningActivity.id == LearningAttempt.activity_id).join(
        LearningRun, LearningRun.id == LearningAttempt.run_id).where(
        LearningAttempt.stu_id == student, LearningActivity.stu_id == student, LearningRun.stu_id == student,
        LearningRun.course_id == course_id, LearningRun.kg_id == kg_id, LearningRun.node_uid == node_uid,
        LearningAttempt.status == "synced", LearningAttempt.correct.is_(True), LearningAttempt.assisted.is_(False),
        LearningActivity.mode == "independent_check", LearningActivity.status == "completed"))
    scopes = list((await db.scalars(select(LearningTopic.scope).where(
        LearningTopic.course_id == course_id, LearningTopic.kg_id == kg_id, LearningTopic.node_uid == node_uid
    ).order_by(LearningTopic.scope))).all())
    return dict(course_id=course_id, kg_id=kg_id, node_uid=node_uid, node_name=name,
                mastery=state, answered_question_coverage=count or 0, independent_passes=independent_passes or 0,
                review_count=int(ledger.review_count or 0) if ledger is not None and state is not None else 0,
                last_evidence_at=ledger.last_answered_at if ledger is not None and state is not None else None,
                verification_scopes=scopes, pending_receipts=pending, limit_per_source=limit,
                exercises=[dict(record_id=row.do_id, question_id=row.question_id, correct=row.do_isTrue,
                                score=row.do_score, difficulty=row.question_difficulty,
                                assisted=row.assisted, first_recorded_at=row.created_at) for row in exercises],
                task_attempts=[dict(attempt_id=row.id, run_id=row.run_id, mode=mode, status=row.status,
                                    correct=row.correct, score=row.score, assisted=row.assisted,
                                    submitted_at=row.submitted_at, effects=row.effects) for row, mode in task_rows],
                operation_attempts=[dict(record_id=row.id, question_id=row.question_id, correct=row.is_correct,
                                         retried=row.first_wrong_idx is not None, created_at=row.created_at)
                                    for row in operation_rows])
