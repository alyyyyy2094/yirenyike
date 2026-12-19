"""课程学情、学习路线草案与导航的只读/轻量持久化服务。

边界（2026-11-16 产品决策）：
- 计划只提供导航；不创建任务、不写任务外键、不参与判分/完成校验；
- 证据从现有掌握度、作答、卡点、错题共性、复习项和任务状态读取；
- 读取时按当前证据重算进展；调整推荐顺序必须另生成草案；
- 未匹配到任务时只返回目标入口所需身份，由现有目标确认流程创建任务。
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.models.consolidation import ReviewGradeLog, ReviewItem
from app.models.exam import ExamPaper, ExamQuestion
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery
from app.models.learning_process_event import LearningProcessEvent
from app.models.learning_run import (
    LearningReflection, LearningRun, LearningStrategyAttempt,
)
from app.models.mistake_pattern import MistakePattern
from app.models.operation import OperationQuestion, OperationRecord
from app.models.personal_attachment import PersonalKgAttachment
from app.models.question import Question
from app.models.source_document import SourceDocument
from app.models.stuck_point import StuckPoint
from app.models.study_plan import LearningStudyPlan, LearningStudyPlanStep
from app.models.study_time import StudyTimeLog
from app.core.account_scope import visible
from app.services.learning_result_rules import result_from_fields
from app.core.unit_of_work import commit_or_flush, reset_session_after_error
from app.schemas.learning_chapter import ChapterEvidence, ChapterProgress, ChapterSectionProgress
from app.schemas.learning_course_status import (
    ChapterStatus, CheckpointFeedback, CourseStatus, CourseStatusLearner, CourseStatusRequest,
    EvidenceFlags, EvidenceItem, EvidenceSource, MethodProgress, NavigationAction, NavigationExistingRun,
    NavigationRequest, NavigationResponse, NavigationSection, NavigationStage,
    NavigationTarget, NodeMastery, SectionEvidence, SectionRecommendation,
    SectionStatus, SectionStatusKind, StudyCategoryCounts, StudyPlanDiff, StudyPlanDraftRequest,
    StudyPlanHistoryItem, StudyPlanHistoryResponse, StudyPlanListResponse,
    StudyPlanProgress, StudyPlanRead, StudyPlanStep, StudyPlanStepEvidence,
    StudySchedule, StudyScheduleWeek,
)
from app.schemas.learning_target import TargetReadiness
from app.services.course_scope import load_scope
from app.services.learning_capabilities import Capability, capability_for_section
from app.services.learning_course_attention import build_course_attention
from app.services.learning_catalog import digest
from app.services.learning_checkpoint_coaching import CAPABILITY_METHODS
from app.services.learning_chapter_service import (
    ACTIVE_RUN_STATUSES, RunSnapshot, _chapter_rows, _load_runs, _node_names,
    _section_summary, build_course_data_index, resolve_chapter, section_progress,
    sections_for_chapter,
)
from app.services.learning_run_service import LearningRunService, now
from app.services.learning_goal_capabilities import METHOD_IDS
from app.services.learning_goal_focus import METHOD_CAPABILITIES, METHOD_NAMES, READING_ONLY_METHODS
from app.services.learning_goal_plan import METHOD_SECTION, METHODS, NEG
from app.services.learning_target_service import (
    GraphIndex, build_index, explicit_section_titles,
)
from app.services.learning_verification_rules import has_verification_rule, method_rule_id

STAGE_RANK: dict[str, int] = {"continue": 0, "weak": 1, "new": 2, "verify": 3}
WEEKLY_DEFAULT = 120
WEEKLY_MIN = 20
WEEKLY_MAX = 1200
STEP_MINUTES = 20
REVIEW_MINUTES = 15
MAX_SUGGESTIONS = 5
MAX_REFS_PER_KIND = 3
MAX_WEEK_STEPS = 5
EVIDENCE_WINDOW_DEFAULT = 30

def _naive(value: datetime | None) -> datetime | None:
    """证据表存在 aware/naive 混用；统一成与账本一致的 naive UTC。"""
    if value is None:
        return None
    return value.replace(tzinfo=None) if value.tzinfo is not None else value


def _max_dt(values: list[datetime | None]) -> datetime | None:
    clean = [item for item in (_naive(value) for value in values) if item is not None]
    return max(clean) if clean else None


def _min_dt(values: list[datetime | None]) -> datetime | None:
    clean = [item for item in (_naive(value) for value in values) if item is not None]
    return min(clean) if clean else None


def _iso(value: datetime | None) -> str | None:
    value = _naive(value)
    return value.isoformat() if value else None


@dataclass
class EvidenceRowSet:
    """按源读取的整课证据明细；按节点名字/小节 UID 分组，保留少量可核对引用。

    `records` 为全部已判分且非跳过的作答（不只错题），用于近期正确率；
    `wrong` 等明细只保留展示所需的截断标题/说明，不返回作答正文。
    """

    mastery: dict[str, list[tuple[int, int, float, datetime | None, datetime | None, str | None]]] = field(default_factory=dict)
    records: dict[str, list[tuple[int, int, str, bool | None, datetime | None]]] = field(default_factory=dict)
    stuck: dict[str, list[tuple[int, str, datetime | None, datetime | None]]] = field(default_factory=dict)
    mistakes: dict[str, list[tuple[int, str, str, datetime | None, datetime | None]]] = field(default_factory=dict)
    mistake_lifecycle: dict[str, tuple[datetime | None, datetime | None]] = field(default_factory=dict)
    review: dict[str, list[tuple[int, datetime | None, datetime | None]]] = field(default_factory=dict)
    # EP-2 统一证据总线新增来源；均按课程/本人/节点归属，单源上限见下方常量。
    operations: dict[str, list[tuple[int, bool, int | None, datetime | None, str]]] = field(default_factory=dict)
    exam_questions: dict[str, list[tuple[int, int, str, datetime | None]]] = field(default_factory=dict)
    study_time: dict[str, list[tuple[int, int, datetime | None, bool]]] = field(default_factory=dict)
    review_grades: dict[str, list[tuple[int, str, datetime | None]]] = field(default_factory=dict)
    reflections: dict[str, list[tuple[int, str, datetime | None]]] = field(default_factory=dict)
    strategy_attempts: dict[str, list[tuple[int, str, str, datetime | None]]] = field(default_factory=dict)
    process_events: dict[str, list[tuple[int, str, str, datetime | None]]] = field(default_factory=dict)
    attachments: dict[str, list[tuple[int, str, str, datetime | None, int | None]]] = field(default_factory=dict)
    source_counts: dict[str, int] = field(default_factory=dict)
    truncated_sources: list[str] = field(default_factory=list)
    source_last: dict[str, datetime | None] = field(default_factory=dict)
    study_time_days: dict[str, int] = field(default_factory=dict)
    study_time_seconds: int = 0
    study_time_capped_total: int = 0

    @property
    def truncated(self) -> bool:
        return bool(self.truncated_sources)


@dataclass
class CourseContext:
    course: object
    index: GraphIndex
    status: CourseStatus
    section_map: dict[str, tuple[ChapterStatus, SectionStatus]] = field(default_factory=dict)
    chapter_map: dict[str, ChapterStatus] = field(default_factory=dict)


# 单课证据读取边界：按源分别查询并设置上限，超大历史不整课拉入内存。
# 保留原常量名；测试/调用方仍可 patch 这两个上限验证截断行为。
EVIDENCE_RECORD_LIMIT = 5000
EVIDENCE_LIST_LIMIT = 2000

_SOURCE_KEYS = (
    "mastery", "exercise_record", "stuck_point", "mistake_pattern", "review_item",
    "learning_run", "operation_record", "exam_question", "study_time_log",
    "review_grade_log", "learning_reflection", "learning_strategy_attempt",
    "learning_process_event", "personal_kg_attachment", "source_document",
)


def _take_source(rows: list, limit: int, name: str, counts: dict[str, int],
                 truncated: list[str]) -> list:
    rows = list(rows)
    if len(rows) > limit:
        if name not in truncated:
            truncated.append(name)
        rows = rows[:limit]
    counts[name] = len(rows)
    return rows


def _track_last(last: dict[str, datetime | None], name: str, value) -> None:
    value = _naive(value)
    if value is not None and (last.get(name) is None or value > last[name]):
        last[name] = value


async def _load_evidence_rows(db, student: int, course) -> EvidenceRowSet:
    """按来源只读整课证据；每个来源只取本人当前可见/所属记录，并设单源上限。"""
    from app.services.learning_ability_dimensions import known_complete_nodes

    known_nodes = known_complete_nodes()
    counts: dict[str, int] = {key: 0 for key in _SOURCE_KEYS}
    truncated: list[str] = []
    last: dict[str, datetime | None] = {}
    days: dict[str, int] = {}
    total_study_seconds = 0
    capped_study_total = 0

    raw_mastery = (await db.execute(select(
        StudentKnowledgeMastery.kg_node_name,
        StudentKnowledgeMastery.answered_count,
        StudentKnowledgeMastery.correct_count,
        StudentKnowledgeMastery.kg_degree,
        StudentKnowledgeMastery.last_answered_at,
        StudentKnowledgeMastery.updated_at,
        StudentKnowledgeMastery.kg_node_uid,
    ).where(
        StudentKnowledgeMastery.stu_id == student,
        StudentKnowledgeMastery.course_id == course.course_id,
    ).order_by(StudentKnowledgeMastery.kg_node_name).limit(EVIDENCE_LIST_LIMIT + 1))).all()
    mastery_rows = _take_source(raw_mastery, EVIDENCE_LIST_LIMIT, "mastery", counts, truncated)
    mastery: dict[str, list[tuple[int, int, float, datetime | None, datetime | None, str | None]]] = {}
    for name, answered, correct, degree, last_answered, updated, node_uid in mastery_rows:
        _track_last(last, "mastery", last_answered or updated)
        if name:
            mastery.setdefault(str(name), []).append(
                (int(answered or 0), int(correct or 0), float(degree or 0),
                 _naive(last_answered), _naive(updated), str(node_uid) if node_uid else None)
            )

    raw_records = (await db.execute(select(
        ExerciseRecord.do_id, ExerciseRecord.question_id, ExerciseRecord.kg_node_name,
        ExerciseRecord.do_isTrue, ExerciseRecord.do_score, ExerciseRecord.do_stu_answer,
        ExerciseRecord.created_at, Question.question_description,
    ).join(Question, Question.question_id == ExerciseRecord.question_id).where(
        ExerciseRecord.stu_id == student,
        ExerciseRecord.course_id == course.course_id,
        visible(Question, student),
        or_(ExerciseRecord.do_isTrue.is_not(None), ExerciseRecord.do_score.is_not(None)),
    ).order_by(ExerciseRecord.do_id.desc()).limit(EVIDENCE_RECORD_LIMIT + 1))).all()
    records: dict[str, list[tuple[int, int, str, bool | None, datetime | None]]] = {}
    valid_record_rows = []
    for do_id, question_id, name, is_true, score, answer, created, description in raw_records:
        result = result_from_fields(is_true, score, answer)
        if result not in ("right", "wrong"):
            continue  # 跳过记录与未判分行不进入作答/正确统计
        valid_record_rows.append((do_id, question_id, name, result == "right", created, description))
    record_rows = _take_source(
        valid_record_rows, EVIDENCE_RECORD_LIMIT, "exercise_record", counts, truncated)
    for do_id, question_id, name, is_correct, created, description in record_rows:
        _track_last(last, "exercise_record", created)
        if name:
            records.setdefault(str(name), []).append(
                (int(do_id), int(question_id), str(description or "")[:160],
                 is_correct, _naive(created))
            )

    raw_stuck = (await db.execute(select(
        StuckPoint.id, StuckPoint.kg_node_name, StuckPoint.description,
        StuckPoint.created_at, StuckPoint.updated_at,
    ).where(
        StuckPoint.stu_id == student,
        StuckPoint.status == "open",
    ).order_by(StuckPoint.id.desc()).limit(EVIDENCE_LIST_LIMIT + 1))).all()
    stuck_rows = _take_source(raw_stuck, EVIDENCE_LIST_LIMIT, "stuck_point", counts, truncated)
    stuck: dict[str, list[tuple[int, str, datetime | None, datetime | None]]] = {}
    for stuck_id, name, description, created, updated in stuck_rows:
        _track_last(last, "stuck_point", updated or created)
        if name:
            stuck.setdefault(str(name), []).append(
                (int(stuck_id), str(description or "")[:160], _naive(created), _naive(updated))
            )

    # 生命周期保留 resolved 记录；当前错题列表仍只取 active。
    raw_mistakes = (await db.execute(select(
        MistakePattern.id, MistakePattern.kg_node_name, MistakePattern.description,
        MistakePattern.suggestion, MistakePattern.created_at, MistakePattern.updated_at,
        MistakePattern.first_seen, MistakePattern.last_seen, MistakePattern.status,
    ).where(
        MistakePattern.stu_id == student,
        MistakePattern.course_id == course.course_id,
    ).order_by(MistakePattern.id.desc()).limit(EVIDENCE_LIST_LIMIT + 1))).all()
    mistake_rows = _take_source(raw_mistakes, EVIDENCE_LIST_LIMIT, "mistake_pattern", counts, truncated)
    mistakes: dict[str, list[tuple[int, str, str, datetime | None, datetime | None]]] = {}
    mistake_lifecycle: dict[str, tuple[datetime | None, datetime | None]] = {}
    for (mistake_id, name, description, suggestion, created, updated,
         first_seen, last_seen, status) in mistake_rows:
        _track_last(last, "mistake_pattern", updated or created)
        if name:
            key = str(name)
            if status == "active":
                mistakes.setdefault(key, []).append(
                    (int(mistake_id), str(description or "")[:160],
                     str(suggestion or "")[:160], _naive(created), _naive(updated))
                )
            first = _naive(first_seen) or _naive(created)
            l = _naive(last_seen) or _naive(updated) or first
            old = mistake_lifecycle.get(key)
            lifecycle_first = _min_dt([old[0] if old else None, first])
            lifecycle_last = _max_dt([old[1] if old else None, l])
            mistake_lifecycle[key] = (lifecycle_first, lifecycle_last)

    raw_review = (await db.execute(select(
        ReviewItem.id, ReviewItem.kg_node_name, ReviewItem.due_date, ReviewItem.created_at,
        ReviewItem.card_meta, ReviewItem.target_type, ReviewItem.question_id,
    ).where(ReviewItem.stu_id == student).order_by(ReviewItem.id.desc()).limit(EVIDENCE_LIST_LIMIT + 1))).all()
    review_filtered = []
    for item_id, name, due, created, card_meta, target_type, question_id in raw_review:
        meta = card_meta if isinstance(card_meta, dict) else {}
        identity = meta.get("identity") if isinstance(meta.get("identity"), dict) else {}
        raw_course = meta.get("course_id") if meta.get("course_id") is not None else identity.get("course_id")
        try:
            item_course = int(raw_course) if raw_course is not None else None
        except (TypeError, ValueError):
            item_course = None
        if item_course is not None and item_course != course.course_id:
            continue
        review_filtered.append((item_id, name, due, created))
    if len(raw_review) > EVIDENCE_LIST_LIMIT and "review_item" not in truncated:
        truncated.append("review_item")
    review_rows = _take_source(review_filtered, EVIDENCE_LIST_LIMIT, "review_item", counts, truncated)
    review: dict[str, list[tuple[int, datetime | None, datetime | None]]] = {}
    for item_id, name, due, created in review_rows:
        _track_last(last, "review_item", created)
        if name:
            review.setdefault(str(name), []).append(
                (int(item_id), _naive(due), _naive(created))
            )

    # 操作题：按本人 + 可见操作题读取；课程归属优先 learning_source，旧记录回退题目课程。
    raw_ops = (await db.execute(select(
        OperationRecord.id, OperationRecord.is_correct, OperationRecord.first_wrong_idx,
        OperationRecord.learning_source, OperationRecord.created_at,
        OperationQuestion.kg_node_name, OperationQuestion.course_id, OperationQuestion.title,
    ).join(OperationQuestion, OperationQuestion.id == OperationRecord.question_id).where(
        OperationRecord.stu_id == student, visible(OperationQuestion, student),
    ).order_by(OperationRecord.id.desc()).limit(EVIDENCE_LIST_LIMIT + 1))).all()
    op_filtered = []
    for op_id, is_correct, first_wrong, source_meta, created, q_node, q_course, title in raw_ops:
        meta = source_meta if isinstance(source_meta, dict) else {}
        own_course = meta.get("course_id") if meta.get("course_id") is not None else q_course
        try:
            own_course = int(own_course) if own_course is not None else None
        except (TypeError, ValueError):
            own_course = None
        if own_course != course.course_id:
            continue
        node_name = meta.get("node_name") or q_node
        if not node_name and meta.get("node_uid"):
            node_name = known_nodes.get(str(meta.get("node_uid")).strip())
        op_filtered.append((int(op_id), bool(is_correct), first_wrong, _naive(created),
                            str(title or "")[:160], str(node_name) if node_name else None))
    if len(raw_ops) > EVIDENCE_LIST_LIMIT and "operation_record" not in truncated:
        truncated.append("operation_record")
    op_rows = _take_source(op_filtered, EVIDENCE_LIST_LIMIT, "operation_record", counts, truncated)
    operations: dict[str, list[tuple[int, bool, int | None, datetime | None, str]]] = {}
    for op_id, is_correct, first_wrong, created, title, node_name in op_rows:
        _track_last(last, "operation_record", created)
        if node_name:
            operations.setdefault(node_name, []).append(
                (op_id, is_correct, int(first_wrong) if first_wrong is not None else None,
                 created, title)
            )

    # 试卷：只取本人可见且已确认（completed）的试卷题目；按图谱与知识点名挂接。
    exam_rows = []
    if course.kg_id is not None:
        raw_exam = (await db.execute(select(
            ExamQuestion.id, ExamQuestion.paper_id, ExamQuestion.kg_node_name,
            ExamQuestion.content, ExamQuestion.created_at,
        ).join(ExamPaper, ExamPaper.id == ExamQuestion.paper_id).where(
            ExamPaper.status == "completed",
            ExamPaper.kg_graph_id == course.kg_id,
            visible(ExamPaper, student),
        ).order_by(ExamQuestion.id.desc()).limit(EVIDENCE_LIST_LIMIT + 1))).all()
        exam_rows = _take_source(raw_exam, EVIDENCE_LIST_LIMIT, "exam_question", counts, truncated)
    exam_questions: dict[str, list[tuple[int, int, str, datetime | None]]] = {}
    for exam_id, paper_id, name, content, created in exam_rows:
        _track_last(last, "exam_question", created)
        if name:
            exam_questions.setdefault(str(name), []).append(
                (int(exam_id), int(paper_id), str(content or "")[:160], _naive(created))
            )

    # 学习时长：effective_seconds 优先，兼容旧 duration_seconds；映射不到课程的旧行保留课程级统计。
    raw_time = (await db.execute(select(
        StudyTimeLog.id, StudyTimeLog.question_id, StudyTimeLog.scene,
        StudyTimeLog.duration_seconds, StudyTimeLog.effective_seconds,
        StudyTimeLog.effective_capped, StudyTimeLog.started_at, StudyTimeLog.meta,
    ).where(StudyTimeLog.stu_id == student).order_by(StudyTimeLog.id.desc()).limit(EVIDENCE_RECORD_LIMIT + 1))).all()
    time_rows = _take_source(raw_time, EVIDENCE_RECORD_LIMIT, "study_time_log", counts, truncated)
    qids = {int(row[1]) for row in time_rows if isinstance(row[1], int) and not isinstance(row[1], bool)}
    question_course: dict[int, tuple[int | None, str | None]] = {}
    operation_course: dict[int, tuple[int | None, str | None]] = {}
    if qids:
        for qid, cid, node_name in (await db.execute(select(
            Question.question_id, Question.course_id, Question.kg_node_name,
        ).where(Question.question_id.in_(qids)))).all():
            question_course[int(qid)] = (cid, node_name)
        for oid, cid, node_name in (await db.execute(select(
            OperationQuestion.id, OperationQuestion.course_id, OperationQuestion.kg_node_name,
        ).where(OperationQuestion.id.in_(qids)))).all():
            operation_course[int(oid)] = (cid, node_name)
    study_time: dict[str, list[tuple[int, int, datetime | None, bool]]] = {}
    included_time = 0
    for log_id, qid, scene, duration, effective, capped, started, meta in time_rows:
        meta = meta if isinstance(meta, dict) else {}
        meta_course = meta.get("course_id")
        try:
            meta_course = int(meta_course) if meta_course is not None else None
        except (TypeError, ValueError):
            meta_course = None
        if meta_course is not None and meta_course != course.course_id:
            continue
        qkey = int(qid) if isinstance(qid, int) and not isinstance(qid, bool) else None
        node_name = None
        known_other_course = False
        course_matches = False
        if qkey is not None:
            for mapping in (question_course, operation_course):
                if qkey in mapping:
                    cid, mapped_node = mapping[qkey]
                    if cid == course.course_id:
                        course_matches = True
                        if mapped_node:
                            node_name = str(mapped_node)
                    elif cid is not None:
                        known_other_course = True
            if known_other_course and not course_matches:
                continue
        if meta_course == course.course_id and meta.get("kg_node_name"):
            node_name = str(meta["kg_node_name"])
        started_at = _naive(started)
        is_capped = bool(capped)
        if is_capped:
            capped_study_total += 1
            effective_seconds = 0
        else:
            try:
                effective_seconds = int(effective) if effective is not None else int(duration or 0)
            except (TypeError, ValueError):
                effective_seconds = 0
            effective_seconds = max(0, effective_seconds)
        included_time += 1
        total_study_seconds += effective_seconds if not is_capped else 0
        if started_at is not None and not is_capped and effective_seconds > 0:
            day_key = started_at.date().isoformat()
            days[day_key] = days.get(day_key, 0) + effective_seconds
        _track_last(last, "study_time_log", started_at)
        if node_name:
            study_time.setdefault(node_name, []).append(
                (int(log_id), effective_seconds, started_at, is_capped)
            )
    counts["study_time_log"] = included_time

    # 复习评分流水：按课程 + 关联复习项的节点名归属（旧流水缺课程则不入课程证据）。
    raw_review_grades = (await db.execute(select(
        ReviewGradeLog.id, ReviewGradeLog.grade, ReviewGradeLog.created_at,
        ReviewItem.kg_node_name,
    ).outerjoin(ReviewItem, (ReviewItem.id == ReviewGradeLog.review_item_id)
                            & (ReviewItem.stu_id == student)).where(
        ReviewGradeLog.stu_id == student,
        ReviewGradeLog.course_id == course.course_id,
    ).order_by(ReviewGradeLog.id.desc()).limit(EVIDENCE_LIST_LIMIT + 1))).all()
    review_grade_rows = _take_source(
        raw_review_grades, EVIDENCE_LIST_LIMIT, "review_grade_log", counts, truncated)
    review_grades: dict[str, list[tuple[int, str, datetime | None]]] = {}
    for grade_id, grade, created, node_name in review_grade_rows:
        _track_last(last, "review_grade_log", created)
        if node_name:
            review_grades.setdefault(str(node_name), []).append(
                (int(grade_id), str(grade or ""), _naive(created))
            )

    # 反思与策略尝试：课程级记录，按 section_uid 归到小节。
    raw_reflections = (await db.execute(select(
        LearningReflection.id, LearningReflection.section_uid,
        LearningReflection.phase, LearningReflection.created_at,
    ).where(
        LearningReflection.stu_id == student,
        LearningReflection.course_id == course.course_id,
    ).order_by(LearningReflection.id.desc()).limit(EVIDENCE_LIST_LIMIT + 1))).all()
    reflection_rows = _take_source(
        raw_reflections, EVIDENCE_LIST_LIMIT, "learning_reflection", counts, truncated)
    reflections: dict[str, list[tuple[int, str, datetime | None]]] = {}
    for reflection_id, section_uid, phase, created in reflection_rows:
        _track_last(last, "learning_reflection", created)
        if section_uid:
            reflections.setdefault(str(section_uid), []).append(
                (int(reflection_id), str(phase or ""), _naive(created))
            )

    raw_strategy = (await db.execute(select(
        LearningStrategyAttempt.id, LearningStrategyAttempt.section_uid,
        LearningStrategyAttempt.strategy, LearningStrategyAttempt.outcome,
        LearningStrategyAttempt.created_at,
    ).where(
        LearningStrategyAttempt.stu_id == student,
        LearningStrategyAttempt.course_id == course.course_id,
    ).order_by(LearningStrategyAttempt.id.desc()).limit(EVIDENCE_LIST_LIMIT + 1))).all()
    strategy_rows = _take_source(
        raw_strategy, EVIDENCE_LIST_LIMIT, "learning_strategy_attempt", counts, truncated)
    strategy_attempts: dict[str, list[tuple[int, str, str, datetime | None]]] = {}
    for attempt_id, section_uid, strategy, outcome, created in strategy_rows:
        _track_last(last, "learning_strategy_attempt", created)
        if section_uid:
            strategy_attempts.setdefault(str(section_uid), []).append(
                (int(attempt_id), str(strategy or ""), str(outcome or "")[:80], _naive(created))
            )

    # 过程事件：按课程 + 当前图谱归属；只保留计数/最近时间，不把 payload 放进学情。
    raw_process = (await db.execute(select(
        LearningProcessEvent.id, LearningProcessEvent.event_type,
        LearningProcessEvent.source_type, LearningProcessEvent.kg_node_name,
        LearningProcessEvent.kg_node_uid, LearningProcessEvent.kg_id,
        LearningProcessEvent.occurred_at,
    ).where(
        LearningProcessEvent.stu_id == student,
        LearningProcessEvent.course_id == course.course_id,
    ).order_by(LearningProcessEvent.id.desc()).limit(EVIDENCE_LIST_LIMIT + 1))).all()
    process_filtered = []
    for raw_id, event_type, source_type, node_name, node_uid, kg_id, occurred_at in raw_process:
        if kg_id is not None:
            if course.kg_id is None or int(kg_id) != int(course.kg_id):
                continue
        resolved_name = node_name
        if not resolved_name and node_uid:
            resolved_name = known_nodes.get(str(node_uid).strip())
        process_filtered.append((int(raw_id), str(event_type or ""), str(source_type or ""),
                                 str(resolved_name) if resolved_name else None, _naive(occurred_at)))
    if len(raw_process) > EVIDENCE_LIST_LIMIT and "learning_process_event" not in truncated:
        truncated.append("learning_process_event")
    process_rows = _take_source(
        process_filtered, EVIDENCE_LIST_LIMIT, "learning_process_event", counts, truncated)
    process_events: dict[str, list[tuple[int, str, str, datetime | None]]] = {}
    for event_id, event_type, source_type, node_name, occurred_at in process_rows:
        _track_last(last, "learning_process_event", occurred_at)
        if node_name:
            process_events.setdefault(node_name, []).append(
                (event_id, event_type, source_type, occurred_at)
            )

    # 个人资料：只认本人已确认挂接 + 本人合并存档；未挂接/未合并的视频笔记不在此查询。
    attachments: dict[str, list[tuple[int, str, str, datetime | None, int | None]]] = {}
    if course.kg_id is not None:
        raw_attachments = (await db.execute(select(
            PersonalKgAttachment.id, PersonalKgAttachment.base_node_name,
            PersonalKgAttachment.base_node_uid, PersonalKgAttachment.entity_text,
            PersonalKgAttachment.quote, PersonalKgAttachment.source_document_id,
            PersonalKgAttachment.material_graph_id, PersonalKgAttachment.confirmed_at,
            PersonalKgAttachment.created_at,
        ).where(
            PersonalKgAttachment.owner_id == student,
            PersonalKgAttachment.course_id == course.course_id,
            PersonalKgAttachment.base_graph_id == course.kg_id,
            PersonalKgAttachment.status == "confirmed",
        ).order_by(PersonalKgAttachment.id.desc()).limit(EVIDENCE_LIST_LIMIT + 1))).all()
        attachment_rows = _take_source(
            raw_attachments, EVIDENCE_LIST_LIMIT, "personal_kg_attachment", counts, truncated)
        docs: dict[int, tuple[str, int, datetime | None]] = {}
        if attachment_rows:
            doc_ids = {int(row[5]) for row in attachment_rows if isinstance(row[5], int) and not isinstance(row[5], bool)}
            if doc_ids:
                for doc_id, filename, graph_id, created in (await db.execute(select(
                    SourceDocument.id, SourceDocument.filename,
                    SourceDocument.kg_graph_id, SourceDocument.created_at,
                ).where(
                    SourceDocument.id.in_(doc_ids),
                    SourceDocument.owner_id == student,
                ))).all():
                    docs[int(doc_id)] = (str(filename or ""), int(graph_id), _naive(created))
            for (att_id, node_name, node_uid, entity_text, quote, doc_id, material_graph_id,
                 confirmed_at, created_at) in attachment_rows:
                matched_doc = None
                doc_title = None
                if isinstance(doc_id, int) and not isinstance(doc_id, bool):
                    doc = docs.get(int(doc_id))
                    if doc is not None and doc[1] == material_graph_id:
                        # 只认已合并到该挂接材料图的原文存档。
                        matched_doc = int(doc_id)
                        doc_title = doc[0] or None
                created = _naive(confirmed_at) or _naive(created_at)
                resolved_name = node_name
                if not resolved_name and node_uid:
                    resolved_name = known_nodes.get(str(node_uid).strip())
                title = (doc_title or entity_text or resolved_name or "个人资料")[:160]
                detail = (str(quote or "")[:100] or str(entity_text or "")[:100]
                          or "已确认个人资料")
                _track_last(last, "personal_kg_attachment", created)
                if matched_doc is not None:
                    _track_last(last, "source_document", docs[matched_doc][2] or created)
                if resolved_name:
                    attachments.setdefault(str(resolved_name), []).append(
                        (int(att_id), title, detail, created, matched_doc)
                    )
            counts["source_document"] = sum(
                1 for row in attachment_rows
                if isinstance(row[5], int) and not isinstance(row[5], bool)
                and row[5] in docs and docs[row[5]][1] == row[6]
            )

    return EvidenceRowSet(
        mastery=mastery, records=records, stuck=stuck, mistakes=mistakes,
        mistake_lifecycle=mistake_lifecycle, review=review,
        operations=operations, exam_questions=exam_questions, study_time=study_time,
        review_grades=review_grades, reflections=reflections,
        strategy_attempts=strategy_attempts, process_events=process_events,
        attachments=attachments, source_counts=counts,
        truncated_sources=truncated, source_last=last, study_time_days=days,
        study_time_seconds=total_study_seconds,
        study_time_capped_total=capped_study_total,
    )


def _mastery_band(degree: float, tracked: bool) -> tuple[str, str]:
    """5 分制账本分档；只作证据解释，不是教学判定。"""
    if not tracked:
        return "untracked", "暂无掌握度记录"
    if degree < 1.5:
        return "weak", "薄弱"
    if degree < 3.0:
        return "developing", "发展中"
    if degree < 4.0:
        return "solid", "基本掌握"
    return "proficient", "熟练"


def _pct(value: float | None) -> str:
    return f"{round(value * 100)}%" if value is not None else "暂无"


def _recent_accuracy(answered: int, correct: int) -> float | None:
    return round(correct / answered, 4) if answered > 0 else None


def _trend_suffix(delta: float | None) -> str:
    """把正确率变化写成可核对的中文；不足 1 个百分点按持平处理。"""
    if delta is None:
        return ""
    points = round(delta * 100)
    if abs(points) < 1:
        return "，较前一时段基本持平"
    return f"，较前一时段{'提升' if points > 0 else '下降'} {abs(points)} 个百分点"


def _problem_counts(evidence: SectionEvidence) -> str:
    parts = []
    if evidence.wrong_total:
        parts.append(f"错题 {evidence.wrong_total}")
    if evidence.open_stuck:
        parts.append(f"开放卡点 {evidence.open_stuck}")
    if evidence.active_mistakes:
        parts.append(f"错题共性 {evidence.active_mistakes}")
    if evidence.review_due:
        parts.append(f"到期复习 {evidence.review_due}")
    return "；".join(parts)


def _top_problem(evidence: SectionEvidence) -> str:
    # 错题共性/卡点是已归纳的“为什么错”，优先于单道题的题干。
    for items in (evidence.mistake_items, evidence.stuck_items, evidence.wrong_items):
        if items:
            return items[0].title
    return ""


def _section_conclusion(evidence: SectionEvidence, flags: EvidenceFlags,
                        progress: ChapterSectionProgress) -> str:
    """把状态和证据转成一句可核对的结论；不写回掌握度或评级。"""
    if flags.missing_records:
        return "证据不足：当前没有该小节的作答、任务或复习记录，暂不能判断掌握程度。"
    mastery = (f"掌握度 {evidence.mastery_degree}/5（{evidence.mastery_label}）"
               if evidence.mastery_band != "untracked" else "暂无掌握度记录")
    recent = (f"近期正确率 {_pct(evidence.recent_accuracy)}"
              f"（{evidence.recent_answered} 题）{_trend_suffix(evidence.accuracy_delta)}"
              if evidence.recent_answered else "近期无判分作答")
    problem = _problem_counts(evidence)
    top = _top_problem(evidence)
    if flags.verified:
        text = f"已独立通过，{mastery}；{recent}。"
        if problem:
            text += f"仍需留意：{top + '；' if top else ''}{problem}。"
        return text
    if flags.in_progress:
        text = f"有进行中的任务，尚未形成独立验证证据；{mastery}；{recent}。"
        if progress.status == "completed":
            text = f"任务已完成但尚未独立验证；{mastery}；{recent}。"
        if problem:
            text += f"仍需留意：{top + '；' if top else ''}{problem}。"
        return text
    if flags.observed_difficulty:
        text = f"主要问题集中在「{top or '当前薄弱小节'}」；{problem}；{mastery}；{recent}。"
        return text
    if flags.pending_verification:
        return f"有练习/阅读记录，但缺少独立验证；{mastery}；{recent}。目前只能说明接触过，不能判定已掌握。"
    if evidence.mastery_band != "untracked":
        return f"{mastery}；有少量记录，证据强度不足，建议完成一次练习或任务后再判断。"
    return "有少量记录，证据强度不足，暂不能判断掌握程度。"


def _evidence_strength(evidence: SectionEvidence, flags: EvidenceFlags,
                       progress: ChapterSectionProgress) -> str:
    if flags.missing_records:
        return "insufficient"
    if flags.verified:
        return "strong"
    if evidence.recent_answered >= 3 or evidence.mastery_degree >= 3.0 or progress.status == "completed":
        return "medium"
    return "weak"


def _section_evidence(rows: EvidenceRowSet, section: dict, capability: Capability | None,
                      runs: list[RunSnapshot], captured_at: datetime,
                      window_days: int) -> tuple[SectionEvidence, EvidenceFlags, float]:
    """把节点级来源聚合为单节证据；同一记录只按自身主键计一次。"""
    from app.services.mastery_service import effective_degree

    nodes = _node_names(section, capability)
    section_uid = str(section.get("uid") or "")
    mastery_rows = [row for name in nodes for row in rows.mastery.get(name, [])]
    records = [row for name in nodes for row in rows.records.get(name, [])]
    operation_rows = [row for name in nodes for row in rows.operations.get(name, [])]
    exam_rows = [row for name in nodes for row in rows.exam_questions.get(name, [])]
    study_rows = [row for name in nodes for row in rows.study_time.get(name, [])]
    review_grade_rows = [row for name in nodes for row in rows.review_grades.get(name, [])]
    reflection_rows = rows.reflections.get(section_uid, [])
    strategy_rows = rows.strategy_attempts.get(section_uid, [])
    process_rows = [row for name in nodes for row in rows.process_events.get(name, [])]
    personal_rows = [row for name in nodes for row in rows.attachments.get(name, [])]
    operation_total = len(operation_rows)
    operation_correct = sum(1 for row in operation_rows if row[1])
    operation_wrong = operation_total - operation_correct
    operation_independent_correct = sum(
        1 for row in operation_rows if row[1] and row[2] is None)
    operation_helped_correct = sum(
        1 for row in operation_rows if row[1] and row[2] is not None)
    operation_first_wrong_total = sum(1 for row in operation_rows if row[2] is not None)
    operation_last_at = _max_dt([row[3] for row in operation_rows])
    study_time_seconds = sum(row[1] for row in study_rows if not row[3])
    study_time_capped_total = sum(1 for row in study_rows if row[3])
    process_event_counts = dict(Counter(row[1] for row in process_rows if row[1]))
    personal_doc_count = sum(1 for row in personal_rows if row[4] is not None)
    personal_items = [
        EvidenceItem(id=f"personal:{row[0]}", title=(row[1] or "个人资料")[:80],
                     detail=(row[2] or "已确认个人资料")[:100])
        for row in sorted(personal_rows, key=lambda item: item[3] or datetime.min,
                          reverse=True)[:MAX_REFS_PER_KIND]
    ]
    graded = [row for row in records if row[3] is not None]
    answered = sum(row[0] for row in mastery_rows) or len(graded)
    correct = sum(row[1] for row in mastery_rows) if mastery_rows else sum(1 for row in graded if row[3] is True)
    degree = (round(sum(effective_degree(row[2], row[0], row[3]) for row in mastery_rows)
                    / len(mastery_rows), 2) if mastery_rows else 0.0)
    band, label = _mastery_band(degree, bool(mastery_rows))

    recent_cut = _naive(captured_at) - timedelta(days=window_days)
    previous_cut = recent_cut - timedelta(days=window_days)
    recent = [row for row in graded if row[4] is not None and row[4] >= recent_cut]
    previous = [row for row in graded
                if row[4] is not None and previous_cut <= row[4] < recent_cut]
    recent_answered = len(recent)
    recent_correct = sum(1 for row in recent if row[3] is True)
    recent_accuracy = _recent_accuracy(recent_answered, recent_correct)
    previous_answered = len(previous)
    previous_correct = sum(1 for row in previous if row[3] is True)
    previous_accuracy = _recent_accuracy(previous_answered, previous_correct)
    accuracy_delta = (round(recent_accuracy - previous_accuracy, 4)
                      if recent_accuracy is not None and previous_accuracy is not None else None)

    # 知识点级账本：同一节点名只保留一行，展示掌握度、作答与最近作答时间。
    node_entries: list[NodeMastery] = []
    for name in nodes:
        node_mastery = rows.mastery.get(name, [])
        node_records = [row for row in rows.records.get(name, []) if row[3] is not None]
        if not node_mastery and not node_records:
            continue
        n_answered = sum(row[0] for row in node_mastery) or len(node_records)
        n_correct = (sum(row[1] for row in node_mastery) if node_mastery
                     else sum(1 for row in node_records if row[3] is True))
        n_degree = (round(sum(effective_degree(row[2], row[0], row[3])
                              for row in node_mastery) / len(node_mastery), 2)
                    if node_mastery else 0.0)
        n_band, n_label = _mastery_band(n_degree, bool(node_mastery))
        n_last = _max_dt([
            *[row[3] or row[4] for row in node_mastery],
            *[row[4] for row in node_records],
        ])
        uids = {row[5] for row in node_mastery if row[5]}
        node_entries.append(NodeMastery(
            node_name=name, node_uid=next(iter(uids)) if len(uids) == 1 else None,
            mastery_degree=n_degree, mastery_band=n_band,
            mastery_label=n_label, answered=n_answered, correct=n_correct,
            accuracy=_recent_accuracy(n_answered, n_correct),
            last_answered_at=n_last,
        ))
    node_entries.sort(key=lambda item: (item.mastery_degree, -item.answered, item.node_name))
    weak_nodes = [item for item in node_entries
                  if item.mastery_band in ("weak", "developing")
                  or (item.mastery_band == "untracked" and item.answered > 0)][:3]
    strong_nodes = sorted(
        [item for item in node_entries if item.mastery_band in ("solid", "proficient")],
        key=lambda item: (-item.mastery_degree, -item.answered),
    )[:3]

    wrong_rows = sorted(
        [row for row in graded if row[3] is False],
        key=lambda item: item[4] or datetime.min, reverse=True,
    )
    wrong_total = len(wrong_rows)
    wrong_recent = sum(1 for row in wrong_rows if row[4] is not None and row[4] >= recent_cut)

    # 同一道题多次答错合并成一条，保留最近一次 do_id 作为引用。
    grouped_wrong: dict[int, dict] = {}
    for do_id, question_id, description, _, created in wrong_rows:
        row = grouped_wrong.setdefault(question_id, {
            "id": do_id, "title": description or "未命名错题",
            "count": 0, "last": created,
        })
        row["count"] += 1
        if created and (row["last"] is None or created > row["last"]):
            row["last"] = created
    wrong_items = [
        EvidenceItem(id=f"wrong:{row['id']}", title=row["title"][:80],
                     detail=f"答错 {row['count']} 次", count=row["count"])
        for row in sorted(grouped_wrong.values(),
                          key=lambda item: (-item["count"], item["last"] or datetime.min))[:MAX_REFS_PER_KIND]
    ]

    stuck_rows = sorted(
        [row for name in nodes for row in rows.stuck.get(name, [])],
        key=lambda item: (item[3] or item[2] or datetime.min), reverse=True,
    )
    stuck_items = [
        EvidenceItem(id=f"stuck:{row[0]}", title=row[1][:80] or "开放卡点",
                     detail="开放卡点")
        for row in stuck_rows[:MAX_REFS_PER_KIND]
    ]
    mistake_rows = sorted(
        [row for name in nodes for row in rows.mistakes.get(name, [])],
        key=lambda item: (item[4] or item[3] or datetime.min), reverse=True,
    )
    mistake_items = [
        EvidenceItem(id=f"mistake:{row[0]}", title=row[1][:80] or "错题共性",
                     detail=row[2][:100] or "活跃错题共性")
        for row in mistake_rows[:MAX_REFS_PER_KIND]
    ]
    review_rows = [row for name in nodes for row in rows.review.get(name, [])]
    review_due = sum(1 for _, due, _ in review_rows if due is not None and due <= captured_at)

    run_last = _max_dt([run.updated_at for run in runs])
    new_first_candidates = [
        *[row[3] for row in operation_rows],
        *[row[3] for row in exam_rows],
        *[row[2] for row in study_rows],
        *[row[2] for row in review_grade_rows],
        *[row[2] for row in reflection_rows],
        *[row[3] for row in strategy_rows],
        *[row[3] for row in process_rows],
        *[row[3] for row in personal_rows],
    ]
    first_at = _min_dt([
        *[row[4] for row in records],
        *[created for _, _, created, _ in stuck_rows],
        *[rows.mistake_lifecycle.get(name, (None, None))[0] for name in nodes],
        *[created for _, _, created in review_rows],
        *new_first_candidates,
    ])
    last_at = _max_dt([
        *[row[4] or row[3] for row in mastery_rows],
        *[row[4] for row in records],
        *[updated or created for _, _, created, updated in stuck_rows],
        *[updated or created for _, _, _, created, updated in mistake_rows],
        *[rows.mistake_lifecycle.get(name, (None, None))[1] for name in nodes],
        *[created for _, _, created in review_rows],
        *new_first_candidates,
        run_last,
    ])
    first_at = first_at or last_at

    refs: list[str] = []
    for run in sorted(runs, key=lambda item: item.updated_at or datetime.min, reverse=True)[:MAX_REFS_PER_KIND]:
        refs.append(f"run:{run.id}")
    for item in wrong_items:
        refs.append(item.id)
    for item_id, _, _ in review_rows[:MAX_REFS_PER_KIND]:
        refs.append(f"review:{item_id}")
    refs.extend(item.id for item in stuck_items)
    refs.extend(item.id for item in mistake_items)
    for row in sorted(operation_rows, key=lambda item: item[3] or datetime.min, reverse=True)[:MAX_REFS_PER_KIND]:
        refs.append(f"operation:{row[0]}")
    for row in sorted(exam_rows, key=lambda item: item[3] or datetime.min, reverse=True)[:MAX_REFS_PER_KIND]:
        refs.append(f"exam:{row[0]}")
    for row in sorted(study_rows, key=lambda item: item[2] or datetime.min, reverse=True)[:MAX_REFS_PER_KIND]:
        refs.append(f"study_time:{row[0]}")
    for row in sorted(review_grade_rows, key=lambda item: item[2] or datetime.min, reverse=True)[:MAX_REFS_PER_KIND]:
        refs.append(f"review_grade:{row[0]}")
    for row in sorted(reflection_rows, key=lambda item: item[2] or datetime.min, reverse=True)[:MAX_REFS_PER_KIND]:
        refs.append(f"reflection:{row[0]}")
    for row in sorted(strategy_rows, key=lambda item: item[3] or datetime.min, reverse=True)[:MAX_REFS_PER_KIND]:
        refs.append(f"strategy:{row[0]}")
    for row in sorted(process_rows, key=lambda item: item[3] or datetime.min, reverse=True)[:MAX_REFS_PER_KIND]:
        refs.append(f"process:{row[0]}")
    refs.extend(item.id for item in personal_items)

    sources = []
    if mastery_rows:
        sources.append("mastery")
    if records:
        sources.append("exercise_record")
    if stuck_rows:
        sources.append("stuck_point")
    if mistake_rows:
        sources.append("mistake_pattern")
    if review_rows:
        sources.append("review_item")
    if operation_rows:
        sources.append("operation_record")
    if exam_rows:
        sources.append("exam_question")
    if study_rows:
        sources.append("study_time_log")
    if review_grade_rows:
        sources.append("review_grade_log")
    if reflection_rows:
        sources.append("learning_reflection")
    if strategy_rows:
        sources.append("learning_strategy_attempt")
    if process_rows:
        sources.append("learning_process_event")
    if personal_rows:
        sources.append("personal_kg_attachment")
    if personal_doc_count:
        sources.append("source_document")
    if runs:
        sources.append("learning_run")

    source_counts: dict[str, int] = {}
    if mastery_rows:
        source_counts["mastery"] = len(mastery_rows)
    if records:
        source_counts["exercise_record"] = len(records)
    if stuck_rows:
        source_counts["stuck_point"] = len(stuck_rows)
    if mistake_rows:
        source_counts["mistake_pattern"] = len(mistake_rows)
    if review_rows:
        source_counts["review_item"] = len(review_rows)
    if operation_rows:
        source_counts["operation_record"] = len(operation_rows)
    if exam_rows:
        source_counts["exam_question"] = len(exam_rows)
    if study_rows:
        source_counts["study_time_log"] = len(study_rows)
    if review_grade_rows:
        source_counts["review_grade_log"] = len(review_grade_rows)
    if reflection_rows:
        source_counts["learning_reflection"] = len(reflection_rows)
    if strategy_rows:
        source_counts["learning_strategy_attempt"] = len(strategy_rows)
    if process_rows:
        source_counts["learning_process_event"] = len(process_rows)
    if personal_rows:
        source_counts["personal_kg_attachment"] = len(personal_rows)
    if personal_doc_count:
        source_counts["source_document"] = personal_doc_count
    if runs:
        source_counts["learning_run"] = len(runs)

    evidence = SectionEvidence(
        answered=answered, correct=correct, wrong_total=wrong_total,
        wrong_recent=wrong_recent, recent_answered=recent_answered,
        recent_correct=recent_correct, recent_accuracy=recent_accuracy,
        previous_answered=previous_answered, previous_correct=previous_correct,
        previous_accuracy=previous_accuracy, accuracy_delta=accuracy_delta,
        open_stuck=len(stuck_rows), active_mistakes=len(mistake_rows),
        review_total=len(review_rows), review_due=review_due,
        mastery_degree=degree, mastery_band=band, mastery_label=label,
        nodes=node_entries, weak_nodes=weak_nodes, strong_nodes=strong_nodes,
        wrong_items=wrong_items, stuck_items=stuck_items, mistake_items=mistake_items,
        operation_total=operation_total, operation_correct=operation_correct,
        operation_wrong=operation_wrong,
        operation_independent_correct=operation_independent_correct,
        operation_helped_correct=operation_helped_correct,
        operation_first_wrong_total=operation_first_wrong_total,
        operation_last_at=operation_last_at, exam_question_total=len(exam_rows),
        study_time_seconds=study_time_seconds,
        study_time_capped_total=study_time_capped_total,
        review_grade_total=len(review_grade_rows),
        reflection_total=len(reflection_rows),
        strategy_attempt_total=len(strategy_rows),
        process_event_total=len(process_rows),
        process_event_counts=process_event_counts,
        personal_evidence_total=len(personal_rows),
        personal_items=personal_items,
        source_counts=source_counts,
        first_evidence_at=first_at, last_evidence_at=last_at, run_ids=[run.id for run in runs],
        refs=refs, sources=sources,
    )
    flags = EvidenceFlags(
        verified=False, in_progress=False,
        observed_difficulty=bool(wrong_total or stuck_rows or mistake_rows or review_due or operation_wrong),
        pending_verification=bool(
            answered or runs or operation_rows or exam_rows or study_rows
            or review_grade_rows or reflection_rows or strategy_rows or process_rows or personal_rows
        ),
        missing_records=not bool(
            mastery_rows or records or stuck_rows or mistake_rows or review_rows or runs
            or operation_rows or exam_rows or study_rows or review_grade_rows
            or reflection_rows or strategy_rows or process_rows or personal_rows
        ),
    )
    priority = round((1 - min(degree / 5, 1)) * 2 + wrong_total * 2
                     + len(stuck_rows) * 3 + len(mistake_rows) * 2 + review_due, 2)
    return evidence, flags, priority


def _status_and_flags(evidence: SectionEvidence, progress: ChapterSectionProgress) -> tuple[str, EvidenceFlags]:
    verified = progress.verification_status == "verified"
    in_progress = progress.status == "in_progress"
    extra_presence = bool(
        evidence.operation_total or evidence.exam_question_total or evidence.study_time_seconds
        or evidence.study_time_capped_total or evidence.review_grade_total
        or evidence.reflection_total or evidence.strategy_attempt_total
        or evidence.process_event_total or evidence.personal_evidence_total
    )
    difficulty = bool(
        evidence.wrong_total or evidence.open_stuck or evidence.active_mistakes
        or evidence.review_due or evidence.operation_wrong
    )
    pending = (progress.status == "completed" and not verified) or (
        bool(evidence.answered or evidence.run_ids or extra_presence)
        and not in_progress and not verified
    )
    missing = not bool(evidence.answered or evidence.wrong_total or evidence.open_stuck
                       or evidence.active_mistakes or evidence.review_total or evidence.run_ids
                       or extra_presence)
    flags = EvidenceFlags(
        verified=verified, in_progress=in_progress, observed_difficulty=difficulty,
        pending_verification=pending, missing_records=missing,
    )
    if verified:
        return "verified", flags
    if in_progress:
        return "in_progress", flags
    if difficulty:
        return "observed_difficulty", flags
    if pending:
        return "pending_verification", flags
    return "unevaluated", flags


def _recommendation(flags: EvidenceFlags, progress: ChapterSectionProgress,
                    evidence: SectionEvidence, can_verify: bool) -> SectionRecommendation | None:
    if flags.verified or (progress.status == "completed" and not can_verify):
        return None
    if flags.in_progress:
        action, stage, reason = "continue", "continue", "continue_active"
    elif progress.status == "completed":
        # 已学但未验证且证据显示困难时，仍需优先验证，但归入薄弱阶段而不是最后。
        action = "verify"
        stage = "weak" if flags.observed_difficulty else "verify"
        reason = "review_due" if evidence.review_due else "learned"
    elif evidence.review_due:
        action, stage, reason = "review", "weak", "review_due"
    elif flags.observed_difficulty:
        action, stage, reason = "start", "weak", "weak_evidence"
    elif flags.pending_verification:
        action, stage, reason = "start", "weak", "history_without_verification"
    else:
        action, stage, reason = "start", "new", "not_started"
    reason_text = {
        "continue_active": "已有进行中的任务，先继续当前小节，避免多线切换。",
        "learned": "已有学习记录，但还没有独立验证；先完成 2 道未受助变式。",
        "review_due": "有到期复习项，先用短时复习巩固，再回到新内容。",
        "weak_evidence": "本人错题、卡点或错题共性集中在这里，优先补齐。",
        "history_without_verification": "有历史作答，但还没有完成独立验证。",
        "not_started": "尚无该小节记录；按章节顺序从这里开始。",
    }.get(reason, "按当前证据安排。")
    if evidence.checkpoint_feedback and stage in ("continue", "weak", "verify"):
        checkpoint = evidence.checkpoint_feedback
        reason_text += f"上次可定位的偏差在{checkpoint.label}。{checkpoint.hint}"
    minutes = REVIEW_MINUTES if action == "review" else STEP_MINUTES
    return SectionRecommendation(
        action=action, stage=stage, reason_code=reason, reason_text=reason_text,
        priority=0, estimated_minutes=minutes, can_verify=can_verify,
    )


def method_progress(section_uid: str, capability: Capability | None, runs: list[RunSnapshot]) -> list[MethodProgress]:
    """方法证据按冻结身份核对，小节汇总仍保持原口径。"""
    if not capability:
        return []
    result = []
    for method in METHOD_NAMES:
        reading_only = method in READING_ONLY_METHODS
        parent = METHOD_CAPABILITIES.get(method)
        if reading_only:
            parent = f"section.{METHOD_SECTION[method]}"
        if parent != capability.capability_id:
            continue
        rule = None if reading_only else method_rule_id(parent, method)
        if not rule and not reading_only:
            continue
        identity = METHOD_IDS.get(method, f"{parent}:{method}")
        matched = []
        for run in runs:
            data = run.planning_input or {}
            frozen = data.get("goal_capability") or {}
            if (data.get("general_method") == method and
                tuple(frozen.get(key) for key in ("capability_id", "version", "section_uid", "method", "rule_id", "reading_only"))
                    == (identity, capability.version, section_uid, method, rule, reading_only)):
                matched.append(run)
        result.append(MethodProgress(method=method, label=METHOD_NAMES[method], capability_id=identity,
                                     can_verify=not reading_only, progress=section_progress(
                                         matched, capability if rule else None, method_specific=True)))
    return result


def build_section_status(section: dict, chapter: dict, capability: Capability | None,
                         readiness: TargetReadiness, evidence: SectionEvidence,
                         progress: ChapterSectionProgress, priority: float) -> SectionStatus:
    """纯函数：把单节来源证据、任务进展和能力就绪组装为可展示状态。"""
    status, flags = _status_and_flags(evidence, progress)
    evidence = evidence.model_copy(update={
        "evidence_strength": _evidence_strength(evidence, flags, progress),
    })
    recommendation = _recommendation(flags, progress, evidence, readiness.can_verify)
    if recommendation is not None:
        recommendation = recommendation.model_copy(update={"priority": round(priority, 2)})
    return SectionStatus(
        section_uid=str(section.get("uid") or ""),
        section_name=str(section.get("name") or ""),
        chapter_uid=str(chapter.get("uid") or ""),
        chapter_name=str(chapter.get("name") or ""),
        capability_id=capability.capability_id if capability else None,
        readiness=readiness, status=status, flags=flags, evidence=evidence,
        progress=progress, conclusion=_section_conclusion(evidence, flags, progress),
        recommendation=recommendation,
    )


def _recent_checkpoint_feedback(runs, capability, captured_at, window_days):
    method = CAPABILITY_METHODS.get(capability.capability_id) if capability else None
    if not method:
        return None
    cutoff = _naive(captured_at) - timedelta(days=window_days)
    records = []
    for run in runs:
        feedback = (run.planning_input or {}).get("checkpoint_feedback")
        if not feedback or feedback.get("method") != method:
            continue
        record = CheckpointFeedback.model_validate(feedback)
        if _naive(record.submitted_at) >= cutoff:
            records.append(record)
    return max(records, key=lambda item: _naive(item.submitted_at), default=None)


def _category_counts(sections: list[SectionStatus]) -> StudyCategoryCounts:
    """概览按主状态互斥计数；`flags` 仍保留重叠证据供单节详情使用。"""
    return StudyCategoryCounts(
        total=len(sections),
        verified=sum(section.status == "verified" for section in sections),
        in_progress=sum(section.status == "in_progress" for section in sections),
        observed_difficulty=sum(section.status == "observed_difficulty" for section in sections),
        pending_verification=sum(section.status == "pending_verification" for section in sections),
        unevaluated=sum(section.status == "unevaluated" for section in sections),
    )


def _ordered_recommendations(sections: list[SectionStatus]) -> list[SectionStatus]:
    """继续 > 薄弱 > 新内容 > 验证；同阶段按证据优先级，再按章节自然顺序。"""
    indexed = list(enumerate(sections))
    with_rec = [(index, section) for index, section in indexed if section.recommendation]
    with_rec.sort(key=lambda item: (
        STAGE_RANK.get(item[1].recommendation.stage, 9),
        -item[1].recommendation.priority,
        item[0],
    ))
    return [section for _, section in with_rec]


def _focus_label(section: SectionStatus) -> str:
    parts = []
    if section.evidence.wrong_total:
        parts.append(f"错题 {section.evidence.wrong_total}")
    if section.evidence.open_stuck:
        parts.append(f"卡点 {section.evidence.open_stuck}")
    if section.evidence.active_mistakes:
        parts.append(f"错题共性 {section.evidence.active_mistakes}")
    if section.evidence.review_due:
        parts.append(f"到期复习 {section.evidence.review_due}")
    if not parts and section.flags.in_progress:
        parts.append("任务进行中")
    return f"{section.section_name}：{' / '.join(parts)}" if parts else section.section_name


def _chapter_metrics(sections: list[SectionStatus]) -> dict:
    evidence_sections = sum(not section.flags.missing_records for section in sections)
    recent_answered = sum(section.evidence.recent_answered for section in sections)
    recent_correct = sum(section.evidence.recent_correct for section in sections)
    recent_accuracy = _recent_accuracy(recent_answered, recent_correct)
    previous_answered = sum(section.evidence.previous_answered for section in sections)
    previous_correct = sum(section.evidence.previous_correct for section in sections)
    previous_accuracy = _recent_accuracy(previous_answered, previous_correct)
    accuracy_delta = (round(recent_accuracy - previous_accuracy, 4)
                      if recent_accuracy is not None and previous_accuracy is not None else None)
    tracked = [section for section in sections if section.evidence.mastery_band != "untracked"]
    average_mastery = (round(sum(section.evidence.mastery_degree for section in tracked) / len(tracked), 2)
                       if tracked else None)
    verified = sum(section.flags.verified for section in sections)
    if not evidence_sections:
        strength = "insufficient"
    elif verified:
        strength = "strong"
    elif evidence_sections >= max(1, len(sections) // 2):
        strength = "medium"
    else:
        strength = "weak"
    recorded = [section for section in sections if not section.flags.missing_records]
    focus = [_focus_label(section) for section in _ordered_recommendations(recorded)
             if section.flags.observed_difficulty or section.flags.in_progress][:3]
    if not focus:
        focus = [_focus_label(section) for section in _ordered_recommendations(recorded)[:3]]
    return {
        "evidence_sections": evidence_sections,
        "recent_answered": recent_answered,
        "recent_correct": recent_correct,
        "recent_accuracy": recent_accuracy,
        "previous_answered": previous_answered,
        "previous_correct": previous_correct,
        "previous_accuracy": previous_accuracy,
        "accuracy_delta": accuracy_delta,
        "average_mastery": average_mastery,
        "mastery_sections": len(tracked),
        "evidence_strength": strength,
        "focus_items": focus,
    }


def _chapter_conclusion(chapter_name: str, sections: list[SectionStatus], metrics: dict) -> str:
    if not metrics["evidence_sections"]:
        return "本章尚无作答、任务或复习记录，暂不能判断掌握程度。"
    verified = sum(section.flags.verified for section in sections)
    total = len(sections)
    recent = (f"近期正确率 {_pct(metrics['recent_accuracy'])}"
              f"（{metrics['recent_answered']} 题）{_trend_suffix(metrics['accuracy_delta'])}"
              if metrics["recent_answered"] else "近期无判分作答")
    mastery = (f"掌握度账本覆盖 {metrics['mastery_sections']} 节，平均 {metrics['average_mastery']}/5"
               if metrics["average_mastery"] is not None else "暂无掌握度记录")
    head = (f"本章 {metrics['evidence_sections']}/{total} 节有记录，{verified} 节独立通过；"
            f"{mastery}；{recent}。")
    if metrics["focus_items"]:
        head += f"主要问题：{'；'.join(metrics['focus_items'][:2])}。"
    verified_methods = sum(item.progress.verification_status == "verified"
                           for section in sections for item in section.methods)
    if verified_methods:
        head += f"另有 {verified_methods} 个方法独立通过，方法进展单独记录。"
    if verified == total and not metrics["focus_items"]:
        head += "整章已有独立验证证据，可做综合题巩固。"
    elif not verified:
        head += "本章尚无整节独立通过，暂不能判定整节已掌握。"
    return head


def _course_strength(learner: CourseStatusLearner) -> str:
    if not learner.has_records:
        return "insufficient"
    if learner.verified:
        return "strong"
    if learner.total and learner.evidence_coverage >= max(1, learner.total // 2):
        return "medium"
    if learner.evidence_coverage:
        return "weak"
    return "insufficient"


def _course_conclusions(learner: CourseStatusLearner, chapters: list[ChapterStatus]) -> list[str]:
    if not learner.has_records:
        return [
            "整门课尚无作答、任务或复习记录，暂时不能判断任何小节的掌握程度。",
            "这不是“基础差”，而是证据不足；先完成一次阅读/练习或从学习路线开始。",
        ]
    conclusions = [
        f"独立验证覆盖 {learner.verified}/{learner.total} 个小节；"
        + ("目前还不能确认任何小节的稳定掌握。" if not learner.verified
           else "已通过的小节可作为当前掌握依据，其余仍需补证据。"),
        f"有记录的小节 {learner.evidence_coverage}/{learner.total}；"
        f"近期作答 {learner.recent_answered} 题，正确率 {_pct(learner.recent_accuracy)}"
        f"{_trend_suffix(learner.accuracy_delta)}。",
    ]
    if learner.verified_methods:
        conclusions.append(
            f"另有 {learner.verified_methods} 个具体方法独立通过；"
            "方法级进度单独记录，不等同整节 verified。"
        )
    if learner.mastery_sections:
        conclusions.append(
            f"掌握度账本覆盖 {learner.mastery_sections} 节，平均 {learner.average_mastery}/5；"
            "这是账本口径，不等于教学结论。"
        )
    else:
        conclusions.append("暂无可用的掌握度账本记录；现有作答只能说明接触过，不能判定掌握。")
    focus = []
    for chapter in chapters:
        # 只有真正出现错题/卡点/错题共性/到期复习或进行中任务，才算“集中问题”；
        # 仅因共享知识点带出掌握度的小节留在章节画像里，不冒充整课主要问题。
        if not any(section.flags.observed_difficulty or section.flags.in_progress
                   for section in chapter.sections):
            continue
        if chapter.focus_items:
            focus.append(f"{chapter.chapter_name}（{chapter.focus_items[0]}）")
    if focus:
        conclusions.append("主要问题集中在：" + "；".join(focus[:3]) + "。")
    elif learner.mastery_sections:
        conclusions.append("目前没有集中的错题、卡点或到期复习；可优先补齐掌握度较低的小节。")
    if learner.unevaluated:
        conclusions.append(f"仍有 {learner.unevaluated} 个小节证据不足，暂不能评估。")
    return conclusions[:4]


def build_course_status(course, chapters: list[ChapterStatus], captured_at: datetime,
                        window_days: int, *, source_counts: dict[str, int] | None = None,
                        truncated_sources: list[str] | None = None,
                        source_last: dict[str, datetime | None] | None = None,
                        study_time_days: dict[str, int] | None = None,
                        study_time_seconds: int | None = None,
                        study_time_capped_total: int | None = None) -> CourseStatus:
    """纯函数：聚合章节为整课学情；证据版本覆盖新旧来源、计数与截断状态。"""
    sections = [section for chapter in chapters for section in chapter.sections]
    tracked = [section for section in sections if section.evidence.mastery_band != "untracked"]
    recent_answered = sum(section.evidence.recent_answered for section in sections)
    recent_correct = sum(section.evidence.recent_correct for section in sections)
    previous_answered = sum(section.evidence.previous_answered for section in sections)
    previous_correct = sum(section.evidence.previous_correct for section in sections)
    previous_accuracy = _recent_accuracy(previous_answered, previous_correct)
    recent_accuracy = _recent_accuracy(recent_answered, recent_correct)
    review_total = sum(section.evidence.review_total for section in sections)
    review_due = sum(section.evidence.review_due for section in sections)
    source_counts = dict(source_counts or {})
    truncated_sources = list(truncated_sources or [])
    source_last = dict(source_last or {})
    counts = _category_counts(sections).model_dump()
    counts.pop("verified_methods", None)
    operation_total = sum(section.evidence.operation_total for section in sections)
    exam_question_total = sum(section.evidence.exam_question_total for section in sections)
    process_event_total = sum(section.evidence.process_event_total for section in sections)
    review_grade_total = sum(section.evidence.review_grade_total for section in sections)
    reflection_total = sum(section.evidence.reflection_total for section in sections)
    strategy_attempt_total = sum(section.evidence.strategy_attempt_total for section in sections)
    personal_evidence_total = sum(section.evidence.personal_evidence_total for section in sections)
    section_study_seconds = sum(section.evidence.study_time_seconds for section in sections)
    section_study_capped = sum(section.evidence.study_time_capped_total for section in sections)
    total_study_seconds = (section_study_seconds if study_time_seconds is None
                           else int(study_time_seconds))
    total_study_capped = (section_study_capped if study_time_capped_total is None
                          else int(study_time_capped_total))
    learner = CourseStatusLearner(
        **counts,
        verified_methods=sum(
            item.progress.verification_status == "verified"
            for section in sections for item in section.methods
        ),
        answered=sum(section.evidence.answered for section in sections),
        correct=sum(section.evidence.correct for section in sections),
        wrong_total=sum(section.evidence.wrong_total for section in sections),
        wrong_recent=sum(section.evidence.wrong_recent for section in sections),
        recent_answered=recent_answered, recent_correct=recent_correct,
        recent_accuracy=recent_accuracy,
        previous_answered=previous_answered, previous_correct=previous_correct,
        previous_accuracy=previous_accuracy,
        accuracy_delta=(round(recent_accuracy - previous_accuracy, 4)
                        if recent_accuracy is not None and previous_accuracy is not None else None),
        open_stuck=sum(section.evidence.open_stuck for section in sections),
        active_mistakes=sum(section.evidence.active_mistakes for section in sections),
        review_total=review_total, review_due=review_due,
        review_stability=(round((review_total - review_due) / review_total, 4)
                          if review_total else None),
        evidence_coverage=sum(not section.flags.missing_records for section in sections),
        average_mastery=(round(sum(section.evidence.mastery_degree for section in tracked) / len(tracked), 2)
                         if tracked else None),
        mastery_sections=len(tracked),
        has_records=any(section.evidence.sources for section in sections) or any(
            source_counts.get(key, 0) for key in (
                "operation_record", "exam_question", "study_time_log", "learning_process_event",
                "personal_kg_attachment", "learning_reflection", "learning_strategy_attempt",
            )
        ),
        operation_total=operation_total, operation_correct=sum(
            section.evidence.operation_correct for section in sections),
        operation_wrong=sum(section.evidence.operation_wrong for section in sections),
        operation_independent_correct=sum(
            section.evidence.operation_independent_correct for section in sections),
        operation_helped_correct=sum(
            section.evidence.operation_helped_correct for section in sections),
        operation_first_wrong_total=sum(
            section.evidence.operation_first_wrong_total for section in sections),
        exam_question_total=exam_question_total,
        study_time_seconds=total_study_seconds,
        study_time_capped_total=total_study_capped,
        review_grade_total=review_grade_total,
        reflection_total=reflection_total,
        strategy_attempt_total=strategy_attempt_total,
        process_event_total=process_event_total,
        personal_evidence_total=personal_evidence_total,
    )
    learner.evidence_strength = _course_strength(learner)
    suggestions = _ordered_recommendations(sections)[:MAX_SUGGESTIONS]
    version_payload = [
        {
            "uid": section.section_uid, "status": section.status,
            "flags": section.flags.model_dump(),
            "counts": [
                section.evidence.answered, section.evidence.correct,
                section.evidence.wrong_total, section.evidence.wrong_recent,
                section.evidence.recent_answered, section.evidence.recent_correct,
                section.evidence.open_stuck, section.evidence.active_mistakes,
                section.evidence.review_total, section.evidence.review_due,
                section.evidence.mastery_band, section.evidence.evidence_strength,
                section.evidence.run_ids,
                section.evidence.operation_total, section.evidence.operation_correct,
                section.evidence.operation_wrong,
                section.evidence.operation_independent_correct,
                section.evidence.operation_helped_correct,
                section.evidence.operation_first_wrong_total,
                _iso(section.evidence.operation_last_at),
                section.evidence.exam_question_total, section.evidence.study_time_seconds,
                section.evidence.study_time_capped_total, section.evidence.review_grade_total,
                section.evidence.reflection_total, section.evidence.strategy_attempt_total,
                section.evidence.process_event_total, section.evidence.process_event_counts,
                section.evidence.personal_evidence_total, section.evidence.source_counts,
            ],
            "checkpoint": (section.evidence.checkpoint_feedback.attempt_id
                           if section.evidence.checkpoint_feedback else None),
            "last": _iso(section.evidence.last_evidence_at),
        }
        for section in sorted(sections, key=lambda item: item.section_uid)
    ]
    evidence_version = "sha256:" + digest({
        "course_id": course.course_id, "kg_id": course.kg_id,
        "window_days": window_days, "sections": version_payload,
        "source_counts": source_counts, "truncated_sources": truncated_sources,
        "study_time_days": dict(sorted((study_time_days or {}).items())),
    })

    def _last_for(source_id: str) -> datetime | None:
        if source_id in source_last:
            return _naive(source_last[source_id])
        return _max_dt([
            section.evidence.last_evidence_at for section in sections
            if source_id in section.evidence.sources
        ])

    def _count_for(source_id: str, fallback: int) -> int:
        if source_id in source_counts and source_counts[source_id]:
            return int(source_counts[source_id])
        return fallback

    def _source(source_id: str, label: str, count: int) -> EvidenceSource:
        return EvidenceSource(
            id=source_id, label=label, count=count,
            last_at=_last_for(source_id),
            truncated=source_id in truncated_sources,
        )

    sources = [
        _source("mastery", "掌握度账本", learner.answered),
        _source("exercise_record", "作答记录", learner.answered),
        _source("stuck_point", "开放卡点", learner.open_stuck),
        _source("mistake_pattern", "错题共性", learner.active_mistakes),
        _source("review_item", "复习排期",
                _count_for("review_item", sum(section.evidence.review_total for section in sections))),
        _source("learning_run", "学习任务",
                _count_for("learning_run", sum(len(section.evidence.run_ids) for section in sections))),
        _source("operation_record", "操作题记录",
                _count_for("operation_record", operation_total)),
        _source("exam_question", "试卷题目",
                _count_for("exam_question", exam_question_total)),
        _source("study_time_log", "学习时长",
                _count_for("study_time_log", sum(section.evidence.source_counts.get("study_time_log", 0)
                                                  for section in sections))),
        _source("review_grade_log", "复习评分流水",
                _count_for("review_grade_log", review_grade_total)),
        _source("learning_reflection", "学习反思",
                _count_for("learning_reflection", reflection_total)),
        _source("learning_strategy_attempt", "策略尝试",
                _count_for("learning_strategy_attempt", strategy_attempt_total)),
        _source("learning_process_event", "过程事件",
                _count_for("learning_process_event", process_event_total)),
        _source("personal_kg_attachment", "个人资料挂接",
                _count_for("personal_kg_attachment", personal_evidence_total)),
        _source("source_document", "个人资料存档",
                _count_for("source_document", sum(
                    section.evidence.source_counts.get("source_document", 0) for section in sections))),
    ]
    if not chapters:
        return CourseStatus(
            status="rejected", message="课程图谱中没有可安排的章节。",
            course_id=int(course.course_id), course_name=str(course.course_name),
            captured_at=captured_at, evidence_version=evidence_version,
            window_days=window_days, learner=learner, sources=sources,
            source_counts=source_counts, truncated=bool(truncated_sources),
            truncated_sources=truncated_sources, study_time_days=dict(study_time_days or {}),
            headline="课程图谱中没有可安排的章节。",
        )
    next_step = suggestions[0] if suggestions else None
    conclusions = _course_conclusions(learner, chapters)
    headline, attention = build_course_attention(learner, chapters)
    message = (
        f"已读取 {len(chapters)} 章 {len(sections)} 个小节；"
        f"已验证 {learner.verified}、进行中 {learner.in_progress}、"
        f"观察到困难 {learner.observed_difficulty}、待验证 {learner.pending_verification}、"
        f"尚无记录 {learner.unevaluated}。"
    )
    if conclusions:
        message += conclusions[0]
    return CourseStatus(
        status="resolved", message=message,
        course_id=int(course.course_id), course_name=str(course.course_name),
        captured_at=captured_at, evidence_version=evidence_version,
        window_days=window_days, learner=learner, sources=sources,
        source_counts=source_counts, truncated=bool(truncated_sources),
        truncated_sources=truncated_sources, study_time_days=dict(study_time_days or {}),
        chapters=chapters, conclusions=conclusions,
        suggestions=suggestions, next_step=next_step,
        headline=headline, attention=attention,
    )


async def _load_context(db, student: int, course_id: int,
                        window_days: int = EVIDENCE_WINDOW_DEFAULT) -> CourseContext:
    course = await LearningRunService()._course(db, student, course_id)
    try:
        _, graph_data, _ = await load_scope(db, course.course_id)
    except RuntimeError:
        raise HTTPException(503, "课程图谱暂不可用，稍后重试") from None
    index = build_index(graph_data)
    # 证据明细已单独读取；这里只取教材/题库可见性，避免同一批账本查询跑两遍。
    data_index = await build_course_data_index(db, student, course, include_evidence=False)
    runs_by_section = await _load_runs(db, student, course, index)
    rows = await _load_evidence_rows(db, student, course)
    all_runs = [run for section_runs in runs_by_section.values() for run in section_runs]
    rows.source_counts["learning_run"] = len(all_runs)
    rows.source_last["learning_run"] = _max_dt([run.updated_at for run in all_runs])
    captured_at = now()
    chapters: list[ChapterStatus] = []
    section_map: dict[str, tuple[ChapterStatus, SectionStatus]] = {}
    chapter_map: dict[str, ChapterStatus] = {}

    for _, _, chapter in _chapter_rows(index):
        chapter_sections: list[SectionStatus] = []
        for section in sections_for_chapter(index, chapter):
            section_uid = str(section.get("uid") or "")
            section_name = str(section.get("name") or "")
            capability = capability_for_section(section_name)
            counts = data_index.counts_for(section, capability)
            section_runs = runs_by_section.get(section_uid, [])
            evidence, _flags, priority = _section_evidence(
                rows, section, capability, section_runs, captured_at, window_days,
            )
            evidence.checkpoint_feedback = _recent_checkpoint_feedback(section_runs, capability, captured_at, window_days)
            progress = section_progress(section_runs, capability)
            chapter_evidence = ChapterEvidence(
                mastery_degree=evidence.mastery_degree,
                answered=evidence.answered, correct=evidence.correct,
                wrong_count=evidence.wrong_total, open_stuck=evidence.open_stuck,
                active_mistakes=evidence.active_mistakes,
                review_total=evidence.review_total, review_due=evidence.review_due,
                plan_pending=0,
                runs_completed=sum(run.status == "completed" for run in section_runs),
                runs_active=sum(run.status in ACTIVE_RUN_STATUSES for run in section_runs),
            )
            summary = _section_summary(
                section, capability, counts, chapter_evidence, priority, progress,
            )
            status = build_section_status(
                section, chapter, capability, summary.readiness, evidence, progress, priority,
            )
            status.methods = method_progress(section_uid, capability, section_runs)
            chapter_sections.append(status)
            section_map[status.section_uid] = (ChapterStatus(
                chapter_uid=str(chapter.get("uid") or ""),
                chapter_name=str(chapter.get("name") or ""),
            ), status)

        counts = _category_counts(chapter_sections)
        recommended = _ordered_recommendations(chapter_sections)
        metrics = _chapter_metrics(chapter_sections)
        chapter_name = str(chapter.get("name") or "")
        chapter_status = ChapterStatus(
            chapter_uid=str(chapter.get("uid") or ""),
            chapter_name=chapter_name,
            progress=summary_progress(chapter_sections),
            counts=counts, sections=chapter_sections,
            recommended_section_uid=recommended[0].section_uid if recommended else None,
            **metrics,
            conclusion=_chapter_conclusion(chapter_name, chapter_sections, metrics),
        )
        chapters.append(chapter_status)
        chapter_map[chapter_status.chapter_uid] = chapter_status
        for section in chapter_sections:
            section_map[section.section_uid] = (chapter_status, section)

    status = build_course_status(
        course, chapters, captured_at, window_days,
        source_counts=rows.source_counts,
        truncated_sources=rows.truncated_sources,
        source_last=rows.source_last,
        study_time_days=rows.study_time_days,
        study_time_seconds=rows.study_time_seconds,
        study_time_capped_total=rows.study_time_capped_total,
    )
    return CourseContext(course=course, index=index, status=status,
                         section_map=section_map, chapter_map=chapter_map)


def summary_progress(sections: list[SectionStatus]) -> ChapterProgress:
    return ChapterProgress(
        total=len(sections),
        completed=sum(section.progress.status == "completed" for section in sections),
        in_progress=sum(section.progress.status == "in_progress" for section in sections),
        not_started=sum(section.progress.status == "not_started" for section in sections),
        verified=sum(section.progress.verification_status == "verified" for section in sections),
    )


def _navigation_section(section: SectionStatus) -> NavigationSection:
    return NavigationSection(
        section_uid=section.section_uid, section_name=section.section_name,
        status=section.status, capability_id=section.capability_id,
        progress=section.progress,
        has_run=bool(section.progress.run_id),
        run_id=section.progress.run_id,
    )


def _goal_text(action: NavigationAction, section_name: str) -> str:
    if action == "verify":
        return f"完成{section_name}的独立验证"
    if action == "continue":
        return f"继续学习{section_name}"
    if action == "review":
        return f"复习{section_name}"
    return f"学习{section_name}"


def _has_usable_verification(capability_id: str | None) -> bool:
    return bool(capability_id and has_verification_rule(capability_id))


def _is_step_complete(section: SectionStatus, method: MethodProgress | None = None) -> bool:
    if method:
        return method.progress.verification_status == "verified" if method.can_verify else method.progress.status == "completed"
    if section.progress.verification_status == "verified":
        return True
    if section.progress.status != "completed":
        return False
    return not _has_usable_verification(section.capability_id)


def _method_target(section: SectionStatus, capability_id: str | None,
                   method_name: str | None = None) -> MethodProgress | None:
    if not method_name and capability_id in (None, section.capability_id):
        return None
    method = next((item for item in section.methods
                   if (not method_name or item.method == method_name)
                   and (not capability_id or item.capability_id == capability_id)), None)
    if method is None:
        raise HTTPException(409, "方法与当前小节的能力不一致，请重新选择或生成路线")
    return method


def _method_state(method: MethodProgress) -> tuple[SectionStatusKind, EvidenceFlags, SectionRecommendation | None]:
    # 小节的错题和掌握度不能代替方法证据。
    evidence = SectionEvidence()
    status, flags = _status_and_flags(evidence, method.progress)
    recommendation = _recommendation(flags, method.progress, evidence, method.can_verify)
    if recommendation and not method.can_verify and method.progress.status == "not_started":
        recommendation = recommendation.model_copy(update={"reason_text": "已有匹配教材，可以先完成阅读。"})
    return status, flags, recommendation


def _step_from_status(section: SectionStatus, *, position: int, action: NavigationAction,
                      stage: NavigationStage, reason_code: str, reason_text: str,
                      estimated_minutes: int, snapshot: StudyPlanStepEvidence | None,
                      method: MethodProgress | None = None) -> StudyPlanStep:
    status, flags, _ = _method_state(method) if method else (section.status, section.flags, section.recommendation)
    progress = method.progress if method else section.progress
    return StudyPlanStep(
        id=0, position=position,
        chapter_uid=section.chapter_uid, chapter_name=section.chapter_name,
        section_uid=section.section_uid, section_name=section.section_name,
        capability_id=method.capability_id if method else section.capability_id,
        method=method.method if method else None, method_label=method.label if method else None,
        reading_only=bool(method and not method.can_verify), action=action, stage=stage,
        reason_code=reason_code, reason_text=reason_text,
        estimated_minutes=estimated_minutes, status=status,
        flags=flags, progress=progress,
        run_id=progress.run_id, completed=_is_step_complete(section, method),
        evidence_snapshot=snapshot,
    )


def _filter_sections(status: CourseStatus, index: GraphIndex, goal: str) -> tuple[list[SectionStatus], str]:
    """按学生目标做确定性范围收窄；不调用模型，不猜图外节点。"""
    goal = (goal or "").strip()
    if not goal:
        return [section for chapter in status.chapters for section in chapter.sections], "整门课"
    sections = explicit_section_titles(index, goal)
    if sections:
        wanted = {str(section.get("uid") or "") for section in sections}
        rows = [section for chapter in status.chapters for section in chapter.sections
                if section.section_uid in wanted]
        return rows, "、".join(row.section_name for row in rows)
    chapter, candidates, reason = resolve_chapter(index, goal)
    if chapter is not None:
        rows = [section for chapter_status in status.chapters
                if chapter_status.chapter_uid == str(chapter.get("uid") or "")
                for section in chapter_status.sections]
        return rows, str(chapter.get("name") or "")
    if candidates:
        names = []
        for row in candidates:
            if isinstance(row, tuple):
                names.append(str(row[1] or (row[2].get("name") if len(row) > 2 else "") or ""))
            else:
                names.append(str(row.get("name") or ""))
        raise HTTPException(422, f"目标对应多个章节，请补充具体章节：{'、'.join(names)}")
    return [section for chapter in status.chapters for section in chapter.sections], "整门课"


def build_plan_steps(status: CourseStatus, index: GraphIndex, goal: str,
                     weekly_minutes: int = WEEKLY_DEFAULT, diagnostics: list[dict] | None = None) -> tuple[list[StudyPlanStep], str]:
    """按学情生成确定性草案步骤；已独立验证的小节不再排入。"""
    sections, scope_label = _filter_sections(status, index, goal)
    requested = {name for name, pattern in METHODS.items() if pattern.search(goal or "")} if not NEG.search(goal or "") else set()
    if "floyd_each" in requested:
        requested.discard("floyd")
    if scope_label == "整门课" and requested:
        matched = [section for section in sections if any(item.method in requested for item in section.methods)]
        if matched:
            sections = matched
            scope_label = "、".join(section.section_name for section in matched)
    candidates = []
    for section in sections:
        explicit = [item for item in section.methods if item.method in requested]
        if explicit:
            methods = explicit
        elif _is_step_complete(section):
            continue
        elif section.progress.status == "in_progress":
            methods = [None]
        elif len(section.methods) > 1 and section.readiness.can_study:
            methods = section.methods
        else:
            methods = [None]
        for method in methods:
            if not _is_step_complete(section, method):
                recommendation = _method_state(method)[2] if method else section.recommendation
                candidates.append((section, method, recommendation))
    from app.services.learning_skill_diagnostics import section_targets

    diagnostic_targets = section_targets(diagnostics or [], sections)
    indexed = list(enumerate(candidates))
    indexed.sort(key=lambda item: (
        0 if item[1][2] and item[1][2].stage == "continue" else 1,
        0 if item[1][0].section_uid in diagnostic_targets else 1,
        STAGE_RANK.get(item[1][2].stage if item[1][2] else "new", 9),
        -(item[1][2].priority if item[1][2] else 0),
        item[0],
    ))
    steps: list[StudyPlanStep] = []
    for position, (_, (section, method, recommendation)) in enumerate(indexed, start=1):
        action = recommendation.action if recommendation else "start"
        stage = recommendation.stage if recommendation else "new"
        reason_code = recommendation.reason_code if recommendation else "not_started"
        reason_text = recommendation.reason_text if recommendation else "按当前目标开始。"
        minutes = recommendation.estimated_minutes if recommendation else STEP_MINUTES
        if check := diagnostic_targets.get(section.section_uid):
            reason_text = f"「{check['label']}」曾在不同题目结构出现差异。{reason_text}"
        kind, flags, _ = _method_state(method) if method else (section.status, section.flags, recommendation)
        snapshot = StudyPlanStepEvidence(captured_at=status.captured_at, status=kind, flags=flags,
                                        evidence=SectionEvidence() if method else section.evidence)
        steps.append(_step_from_status(
            section, position=position, action=action, stage=stage,
            reason_code=reason_code, reason_text=reason_text,
            estimated_minutes=min(minutes, weekly_minutes), snapshot=snapshot, method=method,
        ))
    return steps, scope_label


def split_week_steps(remaining: list[StudyPlanStep], weekly_minutes: int,
                     max_steps: int = MAX_WEEK_STEPS) -> tuple[list[StudyPlanStep], list[StudyPlanStep]]:
    """本周只排 3～5 步，宁少不挤；剩余步骤留到后续周。"""
    this_week: list[StudyPlanStep] = []
    later: list[StudyPlanStep] = []
    used = 0
    for step in remaining:
        if len(this_week) >= max_steps:
            later.append(step)
            continue
        if not this_week or used + step.estimated_minutes <= weekly_minutes:
            this_week.append(step)
            used += step.estimated_minutes
        else:
            later.append(step)
    return this_week, later


def _plan_schedule(remaining: list[StudyPlanStep], weekly_minutes: int,
                    deadline: date | None, today: date) -> StudySchedule:
    """按每周可用时间推算剩余路线；只预测，不改步骤或完成状态。"""
    total_minutes = sum(step.estimated_minutes for step in remaining)
    if not remaining:
        return StudySchedule(
            deadline=deadline,
            note="当前路线没有待推进步骤。",
        )
    weekly = max(1, int(weekly_minutes))
    weeks: list[StudyScheduleWeek] = []
    buckets: list[list[StudyPlanStep]] = []
    current: list[StudyPlanStep] = []
    used = 0
    for step in remaining:
        if current and used + step.estimated_minutes > weekly:
            buckets.append(current)
            current = []
            used = 0
        current.append(step)
        used += step.estimated_minutes
    if current:
        buckets.append(current)
    for index, bucket in enumerate(buckets, start=1):
        weeks.append(StudyScheduleWeek(
            week=index, start_date=today + timedelta(days=7 * (index - 1)),
            minutes=sum(step.estimated_minutes for step in bucket),
            step_positions=[step.position for step in bucket],
            focus=[step.section_name for step in bucket[:3]],
        ))
    finish = today + timedelta(days=7 * len(weeks))
    on_time = finish <= deadline if deadline is not None else None
    margin = (deadline - finish).days if deadline is not None else None
    if deadline is None:
        note = (f"未设置期限；按每周 {weekly_minutes} 分钟预计 {len(weeks)} 周完成"
                f"（约 {finish.isoformat()}）。")
    elif on_time:
        note = (f"按每周 {weekly_minutes} 分钟预计 {finish.isoformat()} 完成，"
                f"比期限早 {max(0, margin or 0)} 天。")
    else:
        note = (f"按当前每周时间，预计 {finish.isoformat()} 完成，"
                f"比期限晚 {abs(margin or 0)} 天；可增加每周时间或调整期限。")
    return StudySchedule(
        remaining_steps=len(remaining), remaining_minutes=total_minutes,
        weeks_needed=len(weeks), estimated_finish_date=finish,
        deadline=deadline, on_time=on_time, margin_days=margin,
        weeks=weeks, note=note,
    )


def _step_evidence_snapshot(raw: dict | None) -> StudyPlanStepEvidence | None:
    if not isinstance(raw, dict):
        return None
    try:
        return StudyPlanStepEvidence.model_validate(raw)
    except Exception:
        return None


def _plan_read(plan: LearningStudyPlan, rows: list[LearningStudyPlanStep],
               context: CourseContext) -> StudyPlanRead:
    steps: list[StudyPlanStep] = []
    for row in sorted(rows, key=lambda item: item.position):
        found = context.section_map.get(row.section_uid)
        method = None
        if found:
            try:
                method = _method_target(found[1], row.capability_id)
            except HTTPException:
                found = None
        if found is None:
            steps.append(StudyPlanStep(
                id=row.id, position=row.position,
                chapter_uid=row.chapter_uid, chapter_name=row.chapter_name,
                section_uid=row.section_uid, section_name=row.section_name,
                capability_id=row.capability_id, action=row.action, stage=row.stage,
                reason_code=row.reason_code, reason_text=row.reason_text,
                estimated_minutes=row.estimated_minutes, status="unevaluated",
                flags=EvidenceFlags(), progress=ChapterSectionProgress(),
                run_id=None, completed=False, available=False,
                evidence_snapshot=_step_evidence_snapshot(row.evidence_snapshot),
            ))
            continue
        _, current = found
        recommendation = _method_state(method)[2] if method else current.recommendation
        step = _step_from_status(
            current, position=row.position,
            action=recommendation.action if recommendation else row.action,
            stage=row.stage,
            reason_code=recommendation.reason_code if recommendation else row.reason_code,
            reason_text=recommendation.reason_text if recommendation else row.reason_text,
            estimated_minutes=row.estimated_minutes,
            snapshot=_step_evidence_snapshot(row.evidence_snapshot), method=method,
        )
        step.id = row.id
        steps.append(step)

    total = len(steps)
    completed = sum(step.completed for step in steps)
    in_progress = sum(step.progress.status == "in_progress" for step in steps)
    pending = total - completed
    progress = StudyPlanProgress(total=total, completed=completed,
                                 in_progress=in_progress, pending=pending)
    remaining = [step for step in steps if not step.completed and step.available]
    next_step = next((step for step in remaining if step.progress.status == "in_progress"), None)
    if next_step is None:
        next_step = remaining[0] if remaining else None

    this_week, later = split_week_steps(remaining, plan.weekly_minutes)

    schedule = _plan_schedule(remaining, plan.weekly_minutes, plan.deadline, now().date())
    evidence_changed = bool(plan.evidence_version and plan.evidence_version != context.status.evidence_version)
    if plan.status == "active":
        message = (
            f"已确认 {total} 步路线；已完成 {completed} 步，"
            f"本周建议 {len(this_week)} 步。"
        )
        if evidence_changed:
            message += "学情已有更新，进展会按新证据重算；调整顺序请重新生成草案。"
    elif plan.status == "draft":
        message = f"已生成 {total} 步学习路线草案；确认后才会保存为当前计划。"
    else:
        message = f"该计划已{ {'superseded': '被新草案替代', 'archived': '归档', 'ended': '结束'}.get(plan.status, '不可用') }。"
    if any(not step.available for step in steps):
        message += "部分小节已不在当前课程图，需重新生成草案。"
    return StudyPlanRead(
        plan_id=plan.id, status=plan.status,
        plan_version=plan.plan_version, course_id=plan.course_id,
        course_name=str(context.course.course_name),
        goal_text=plan.goal_text or "", deadline=plan.deadline,
        weekly_minutes=plan.weekly_minutes, summary=plan.summary,
        rationale=plan.rationale, evidence_version=plan.evidence_version,
        evidence_captured_at=plan.evidence_captured_at,
        confirmed_at=plan.confirmed_at, ended_at=plan.ended_at,
        evidence_changed=evidence_changed,
        steps=steps, progress=progress, schedule=schedule,
        this_week=this_week, later=later,
        next_step=next_step, message=message,
    )


def build_explanation_payload(status: CourseStatus) -> dict:
    """把学情压成模型解释所需的最小证据；不含作答正文，不写回。"""
    learner = status.learner
    chapters = []
    for chapter in status.chapters:
        if not chapter.evidence_sections:
            continue
        sections = []
        for section in chapter.sections:
            if section.flags.missing_records:
                continue
            issues = [item.title for item in (
                section.evidence.mistake_items + section.evidence.stuck_items
                + section.evidence.wrong_items
            )][:2]
            sections.append({
                "name": section.section_name,
                "status": section.status,
                "mastery": section.evidence.mastery_degree,
                "mastery_label": section.evidence.mastery_label,
                "recent_accuracy": section.evidence.recent_accuracy,
                "recent_answered": section.evidence.recent_answered,
                "evidence_strength": section.evidence.evidence_strength,
                "issues": issues,
                "weak_nodes": [node.node_name for node in section.evidence.weak_nodes],
                "conclusion": section.conclusion,
            })
        chapters.append({
            "name": chapter.chapter_name,
            "conclusion": chapter.conclusion,
            "focus_items": chapter.focus_items,
            "sections": sections[:4],
        })
        if len(chapters) >= 8:
            break
    return {
        "course_name": status.course_name,
        "window_days": status.window_days,
        "conclusions": status.conclusions[:6],
        "learner": {
            "total": learner.total,
            "verified": learner.verified,
            "evidence_coverage": learner.evidence_coverage,
            "recent_answered": learner.recent_answered,
            "recent_accuracy": learner.recent_accuracy,
            "previous_accuracy": learner.previous_accuracy,
            "average_mastery": learner.average_mastery,
            "mastery_sections": learner.mastery_sections,
            "review_stability": learner.review_stability,
            "evidence_strength": learner.evidence_strength,
        },
        "chapters": chapters,
    }


class LearningCourseStatusService:
    """课程学情与导航只读服务。"""

    async def status(self, db, student: int, data: CourseStatusRequest) -> CourseStatus:
        context = await _load_context(db, student, data.course_id, data.window_days)
        return context.status

    async def navigation(self, db, student: int, data: NavigationRequest) -> NavigationResponse:
        context = await _load_context(db, student, data.course_id)
        chapter_uid = (data.chapter_uid or "").strip()
        section_uid = (data.section_uid or "").strip()
        if data.method and not section_uid:
            raise HTTPException(422, "请选择方法所属的小节")
        if not chapter_uid and not section_uid:
            return NavigationResponse(
                status="needs_selection", message="请选择要进入的章节或小节。",
                course_id=context.status.course_id,
                course_name=context.status.course_name,
            )
        chapter = context.chapter_map.get(chapter_uid) if chapter_uid else None
        if chapter_uid and chapter is None:
            raise HTTPException(409, "章节不在当前课程图或身份已变化")
        if section_uid:
            found = context.section_map.get(section_uid)
            if found is None:
                raise HTTPException(409, "小节不在当前课程图或身份已变化")
            chapter, section = found
            if chapter_uid and chapter.chapter_uid != chapter_uid:
                raise HTTPException(409, "章节与小节归属不一致，请重新选择")
            method = _method_target(section, data.capability_id, data.method)
            recommendation = _method_state(method)[2] if method else section.recommendation
            progress = method.progress if method else section.progress
            action = recommendation.action if recommendation else "start"
            existing = None
            complete = _is_step_complete(section, method) if method else progress.verification_status == "verified"
            if progress.run_id and (progress.status == "in_progress" or complete):
                existing = NavigationExistingRun(
                    id=progress.run_id,
                    status=progress.run_status or "",
                    updated_at=None if method else section.evidence.last_evidence_at,
                )
            title = f"{section.section_name} · {method.label}" if method else section.section_name
            reading_only = bool(method and not method.can_verify)
            return NavigationResponse(
                status="resolved",
                message=f"已定位 {chapter.chapter_name} {title}。",
                course_id=context.status.course_id,
                course_name=context.status.course_name,
                chapter_uid=chapter.chapter_uid, chapter_name=chapter.chapter_name,
                section=_navigation_section(section),
                chapter_sections=[_navigation_section(item) for item in chapter.sections],
                target=NavigationTarget(
                    section_uid=section.section_uid, section_name=section.section_name,
                    chapter_uid=chapter.chapter_uid, chapter_name=chapter.chapter_name,
                    capability_id=method.capability_id if method else section.capability_id, action=action,
                    method=method.method if method else None, method_label=method.label if method else None,
                    reading_only=reading_only,
                    goal_text=f"阅读{title}" if reading_only else _goal_text(action, title),
                ),
                existing_run=existing,
            )

        assert chapter is not None
        recommended = chapter.recommended_section_uid
        message = f"已定位 {chapter.chapter_name}，请选择小节。"
        if recommended:
            name = next((item.section_name for item in chapter.sections
                         if item.section_uid == recommended), "")
            if name:
                message += f"当前建议从 {name} 开始。"
        return NavigationResponse(
            status="needs_selection", message=message,
            course_id=context.status.course_id,
            course_name=context.status.course_name,
            chapter_uid=chapter.chapter_uid, chapter_name=chapter.chapter_name,
            chapter_sections=[_navigation_section(item) for item in chapter.sections],
        )


class LearningStudyPlanService:
    """学习路线草案/确认/读取；只写计划表，不写任务或学习账本。"""

    async def draft_from_contract(self, db, student: int, contract) -> StudyPlanRead | None:
        """把已确认目标合同冻结的路线落成学习路线草案。

        只在本人该课程还没有 active/draft 路线时写入，避免每次开始任务都
        覆盖学生在路线页手工生成的草案；已有路线时保持原样。
        """
        request_id = f"contract:{contract.id}"[:80]
        existing = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.stu_id == student,
            LearningStudyPlan.course_id == contract.course_id,
            LearningStudyPlan.status.in_(("active", "draft")),
        ))).scalars().first()
        if existing is not None:
            return None
        duplicate = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.stu_id == student,
            LearningStudyPlan.course_id == contract.course_id,
            LearningStudyPlan.request_id == request_id,
        ))).scalars().first()
        if duplicate is not None:
            return None
        context = await _load_context(db, student, contract.course_id)
        anchors = {item.get("anchor_id"): item for item in (contract.anchors or [])}
        raw_steps = (contract.route or {}).get("steps") or []
        steps: list[StudyPlanStep] = []
        for position, raw in enumerate(raw_steps, start=1):
            if raw.get("status") == "blocked":
                continue
            anchor = anchors.get(raw.get("anchor_id")) or {}
            found = context.section_map.get(str(anchor.get("section_uid") or ""))
            if found is None:
                continue
            _, section = found
            method = str(anchor.get("method") or "")
            method_progress = None
            if method:
                method_progress = next((item for item in section.methods if item.method == method), None)
                if method_progress is None:
                    continue
            capability = raw.get("capability") or "practice"
            action = ("review" if capability == "review" else
                      "start" if raw.get("status") == "reading_only" else
                      "continue" if capability == "practice" else "start")
            stage = "verify" if raw.get("can_verify") else "new"
            minutes = max(1, min(int(raw.get("estimated_minutes") or 20), 120))
            snapshot = StudyPlanStepEvidence(
                captured_at=context.status.captured_at, status=section.status,
                flags=section.flags, evidence=section.evidence,
            )
            steps.append(_step_from_status(
                section, position=len(steps) + 1, action=action, stage=stage,
                reason_code="contract_route",
                reason_text=str(raw.get("action") or raw.get("note") or "按已确认目标合同推进")[:500],
                estimated_minutes=minutes, snapshot=snapshot, method=method_progress,
            ))
        if not steps:
            return None
        summary = (
            f"按已确认目标合同生成 {len(steps)} 步路线；"
            "只提供导航，学习任务、独立验证和进展仍由现有账本决定。"
        )
        plan = LearningStudyPlan(
            stu_id=student, course_id=context.course.course_id, kg_id=context.course.kg_id,
            status="draft", goal_text=contract.outcome, weekly_minutes=WEEKLY_DEFAULT,
            summary=summary,
            rationale="依据目标合同、锚点和当前学情生成；不自动激活，需在路线页确认。",
            evidence_version=context.status.evidence_version,
            evidence_captured_at=context.status.captured_at,
            request_id=request_id,
        )
        db.add(plan)
        await db.flush()
        rows = []
        for step in steps:
            row = LearningStudyPlanStep(
                plan_id=plan.id, position=step.position,
                chapter_uid=step.chapter_uid, chapter_name=step.chapter_name,
                section_uid=step.section_uid, section_name=step.section_name,
                capability_id=step.capability_id, action=step.action, stage=step.stage,
                reason_code=step.reason_code, reason_text=step.reason_text,
                estimated_minutes=step.estimated_minutes,
                evidence_snapshot=(
                    step.evidence_snapshot.model_dump(mode="json")
                    if step.evidence_snapshot else None
                ),
            )
            db.add(row)
            rows.append(row)
        await db.flush()
        return _plan_read(plan, rows, context)

    async def draft(self, db, student: int, data: StudyPlanDraftRequest) -> StudyPlanRead:
        weekly = max(WEEKLY_MIN, min(int(data.weekly_minutes), WEEKLY_MAX))
        request_id = (data.request_id or "").strip() or None
        if request_id:
            existing = (await db.execute(select(LearningStudyPlan).where(
                LearningStudyPlan.stu_id == student,
                LearningStudyPlan.course_id == data.course_id,
                LearningStudyPlan.request_id == request_id,
            ))).scalars().first()
            if existing is not None:
                rows = (await db.execute(select(LearningStudyPlanStep).where(
                    LearningStudyPlanStep.plan_id == existing.id,
                ).order_by(LearningStudyPlanStep.position))).scalars().all()
                context = await _load_context(db, student, data.course_id)
                return _plan_read(existing, list(rows), context)
        context = await _load_context(db, student, data.course_id)
        from app.services.learning_skill_diagnostics import open_diagnostics

        diagnostics = await open_diagnostics(db, student, data.course_id)
        steps, scope_label = build_plan_steps(context.status, context.index, data.goal, weekly, diagnostics)
        if not steps:
            raise HTTPException(422, "当前课程没有可安排的小节；课程图或资源可能尚未就绪。")
        await db.execute(
            LearningStudyPlan.__table__.update()
            .where(
                LearningStudyPlan.stu_id == student,
                LearningStudyPlan.course_id == data.course_id,
                LearningStudyPlan.status == "draft",
            )
            .values(status="superseded")
        )
        week_count = 0
        week_minutes = 0
        for step in steps:
            if week_count == 0 or week_minutes + step.estimated_minutes <= weekly:
                week_count += 1
                week_minutes += step.estimated_minutes
            else:
                break
        summary = (
            f"按「{scope_label}」生成 {len(steps)} 步路线；"
            f"每周可用 {weekly} 分钟，本周建议先推进 {week_count} 步（约 {week_minutes} 分钟）。"
        )
        rationale = (
            "依据当前掌握度、错题、开放卡点、错题共性、到期复习与任务状态生成；"
            "按小节或指定方法的证据计算完成。计划只提供导航，学习任务和进展仍由对话工作台与现有学习账本决定。"
        )
        plan = LearningStudyPlan(
            stu_id=student, course_id=context.course.course_id, kg_id=context.course.kg_id,
            status="draft", goal_text=data.goal.strip(), deadline=data.deadline,
            weekly_minutes=weekly, summary=summary, rationale=rationale,
            evidence_version=context.status.evidence_version,
            evidence_captured_at=context.status.captured_at,
            request_id=request_id,
        )
        db.add(plan)
        await db.flush()
        persisted = []
        for step in steps:
            row = LearningStudyPlanStep(
                plan_id=plan.id, position=step.position,
                chapter_uid=step.chapter_uid, chapter_name=step.chapter_name,
                section_uid=step.section_uid, section_name=step.section_name,
                capability_id=step.capability_id, action=step.action, stage=step.stage,
                reason_code=step.reason_code, reason_text=step.reason_text,
                estimated_minutes=step.estimated_minutes,
                evidence_snapshot=(
                    step.evidence_snapshot.model_dump(mode="json")
                    if step.evidence_snapshot else None
                ),
            )
            db.add(row)
            persisted.append(row)
        await commit_or_flush(db)
        for row in persisted:
            await db.refresh(row)
        return _plan_read(plan, persisted, context)

    async def confirm(self, db, student: int, plan_id: int) -> StudyPlanRead:
        plan = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.id == plan_id,
        ).with_for_update())).scalars().first()
        if plan is None or plan.stu_id != student:
            raise HTTPException(404, "学习路线不存在或无权访问")
        rows = (await db.execute(select(LearningStudyPlanStep).where(
            LearningStudyPlanStep.plan_id == plan.id,
        ).order_by(LearningStudyPlanStep.position))).scalars().all()
        if plan.status == "active":
            context = await _load_context(db, student, plan.course_id)
            return _plan_read(plan, list(rows), context)
        if plan.status != "draft":
            raise HTTPException(409, "仅草案可以确认；请重新生成学习路线")
        if not rows:
            raise HTTPException(422, "学习路线草案没有可确认的小节")
        context = await _load_context(db, student, plan.course_id)
        for row in rows:
            if row.section_uid not in context.section_map:
                raise HTTPException(409, "课程图已变化，部分小节不在当前课程；请重新生成草案")
            _, section = context.section_map[row.section_uid]
            _method_target(section, row.capability_id)
        previous = (await db.execute(select(LearningStudyPlan.plan_version).where(
            LearningStudyPlan.stu_id == student,
            LearningStudyPlan.course_id == plan.course_id,
            LearningStudyPlan.status.in_(("active", "superseded")),
            LearningStudyPlan.plan_version.isnot(None),
        ).order_by(LearningStudyPlan.plan_version.desc()).limit(1))).scalar()
        # 锁住当前 active 行，避免并发确认产生两条 active；数据库部分唯一索引兜底。
        (await db.execute(select(LearningStudyPlan.id).where(
            LearningStudyPlan.stu_id == student,
            LearningStudyPlan.course_id == plan.course_id,
            LearningStudyPlan.status == "active",
        ).with_for_update())).all()
        await db.execute(
            LearningStudyPlan.__table__.update()
            .where(
                LearningStudyPlan.stu_id == student,
                LearningStudyPlan.course_id == plan.course_id,
                LearningStudyPlan.status == "active",
            )
            .values(status="superseded")
        )
        plan.status = "active"
        plan.plan_version = int(previous or 0) + 1
        plan.confirmed_at = now()
        try:
            await commit_or_flush(db)
        except IntegrityError:
            await reset_session_after_error(db)
            raise HTTPException(409, "当前课程已有其他路线生效；请刷新后重试") from None
        await db.refresh(plan)
        for row in rows:
            await db.refresh(row)
        return _plan_read(plan, list(rows), context)

    async def current(self, db, student: int, course_id: int) -> StudyPlanListResponse:
        await LearningRunService()._course(db, student, course_id)
        active = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.stu_id == student,
            LearningStudyPlan.course_id == course_id,
            LearningStudyPlan.status == "active",
        ).order_by(LearningStudyPlan.plan_version.desc()).limit(1))).scalars().first()
        draft = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.stu_id == student,
            LearningStudyPlan.course_id == course_id,
            LearningStudyPlan.status == "draft",
        ).order_by(LearningStudyPlan.id.desc()).limit(1))).scalars().first()
        context = None
        current = None
        if active is not None:
            rows = (await db.execute(select(LearningStudyPlanStep).where(
                LearningStudyPlanStep.plan_id == active.id,
            ).order_by(LearningStudyPlanStep.position))).scalars().all()
            context = context or await _load_context(db, student, course_id)
            current = _plan_read(active, list(rows), context)
        draft_read = None
        if draft is not None:
            rows = (await db.execute(select(LearningStudyPlanStep).where(
                LearningStudyPlanStep.plan_id == draft.id,
            ).order_by(LearningStudyPlanStep.position))).scalars().all()
            context = context or await _load_context(db, student, course_id)
            draft_read = _plan_read(draft, list(rows), context)
        if current is None and draft_read is None:
            return StudyPlanListResponse(status="none", message="尚未生成学习路线。")
        return StudyPlanListResponse(status="resolved", current=current, draft=draft_read)

    async def history(self, db, student: int, course_id: int,
                      limit: int = 20) -> StudyPlanHistoryResponse:
        """读取路线版本历史与相邻版本步骤差异；只读，不改变当前路线。"""
        await LearningRunService()._course(db, student, course_id)
        plans = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.stu_id == student,
            LearningStudyPlan.course_id == course_id,
        ).order_by(LearningStudyPlan.id.desc()).limit(max(1, min(limit, 50))))).scalars().all()
        if not plans:
            return StudyPlanHistoryResponse(status="none", message="尚无学习路线版本。")
        plan_ids = [plan.id for plan in plans]
        rows = (await db.execute(select(LearningStudyPlanStep).where(
            LearningStudyPlanStep.plan_id.in_(plan_ids),
        ).order_by(LearningStudyPlanStep.plan_id, LearningStudyPlanStep.position))).scalars().all()
        grouped: dict[int, list[LearningStudyPlanStep]] = {}
        for row in rows:
            grouped.setdefault(row.plan_id, []).append(row)
        context = await _load_context(db, student, course_id)
        # 按创建顺序比较相邻版本；草案没有版本号，不能按 plan_version=0 排到最前。
        chronological = sorted(plans, key=lambda item: item.id)
        items: list[StudyPlanHistoryItem] = []
        for index, plan in enumerate(chronological):
            steps = grouped.get(plan.id, [])
            completed = _plan_read(plan, steps, context).progress.completed
            previous = chronological[index - 1] if index > 0 else None
            previous_steps = grouped.get(previous.id, []) if previous is not None else []
            def step_key(row):
                return row.section_uid, row.capability_id

            def step_name(row):
                found = context.section_map.get(row.section_uid)
                method = next((item for item in found[1].methods if item.capability_id == row.capability_id), None) if found else None
                return f"{row.section_name} · {method.label}" if method else row.section_name

            current_uids = {step_key(row) for row in steps}
            previous_uids = {step_key(row) for row in previous_steps}
            added = [step_name(row) for row in steps if step_key(row) not in previous_uids]
            removed = [step_name(row) for row in previous_steps if step_key(row) not in current_uids]
            kept = len(current_uids & previous_uids)
            if previous is None:
                diff_summary = "首个版本"
            elif not added and not removed:
                diff_summary = "与上一版本步骤一致"
            else:
                diff_summary = (f"较上一版本新增 {len(added)} 步、"
                                f"移除 {len(removed)} 步、保留 {kept} 步")
            items.append(StudyPlanHistoryItem(
                plan_id=plan.id, status=plan.status, plan_version=plan.plan_version,
                goal_text=plan.goal_text or "", deadline=plan.deadline,
                weekly_minutes=plan.weekly_minutes, created_at=plan.created_at,
                confirmed_at=plan.confirmed_at, ended_at=plan.ended_at,
                step_count=len(steps), completed_count=completed,
                diff=StudyPlanDiff(
                    against_plan_id=previous.id if previous is not None else None,
                    against_version=previous.plan_version if previous is not None else None,
                    added=added[:12], removed=removed[:12], kept=kept,
                    summary=diff_summary,
                ),
            ))
        items.reverse()
        return StudyPlanHistoryResponse(
            status="resolved", message=f"共 {len(items)} 个路线版本。", items=items,
        )

    async def end(self, db, student: int, plan_id: int) -> StudyPlanRead:
        """结束当前 active 路线；不删除版本，历史中保留。"""
        plan = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.id == plan_id,
        ).with_for_update())).scalars().first()
        if plan is None or plan.stu_id != student:
            raise HTTPException(404, "学习路线不存在或无权访问")
        if plan.status != "active":
            raise HTTPException(409, "只有当前使用中的路线可以结束")
        plan.status = "ended"
        plan.ended_at = now()
        await commit_or_flush(db)
        await db.refresh(plan)
        rows = (await db.execute(select(LearningStudyPlanStep).where(
            LearningStudyPlanStep.plan_id == plan.id,
        ).order_by(LearningStudyPlanStep.position))).scalars().all()
        context = await _load_context(db, student, plan.course_id)
        return _plan_read(plan, list(rows), context)

    async def read(self, db, student: int, plan_id: int) -> StudyPlanRead:
        plan = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.id == plan_id,
        ))).scalars().first()
        if plan is None or plan.stu_id != student:
            raise HTTPException(404, "学习路线不存在或无权访问")
        rows = (await db.execute(select(LearningStudyPlanStep).where(
            LearningStudyPlanStep.plan_id == plan.id,
        ).order_by(LearningStudyPlanStep.position))).scalars().all()
        context = await _load_context(db, student, plan.course_id)
        return _plan_read(plan, list(rows), context)

    async def archive(self, db, student: int, plan_id: int) -> StudyPlanRead:
        plan = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.id == plan_id,
        ))).scalars().first()
        if plan is None or plan.stu_id != student:
            raise HTTPException(404, "学习路线不存在或无权访问")
        if plan.status == "active":
            raise HTTPException(409, "当前使用中的路线不能直接归档；请先确认新草案")
        plan.status = "archived"
        await commit_or_flush(db)
        await db.refresh(plan)
        rows = (await db.execute(select(LearningStudyPlanStep).where(
            LearningStudyPlanStep.plan_id == plan.id,
        ).order_by(LearningStudyPlanStep.position))).scalars().all()
        context = await _load_context(db, student, plan.course_id)
        return _plan_read(plan, list(rows), context)
