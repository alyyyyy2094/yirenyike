"""课程学情、学习路线草案与导航的只读/轻量持久化服务。

边界（2026-11-16 产品决策）：
- 计划只提供导航；不创建任务、不写任务外键、不参与判分/完成校验；
- 证据从现有掌握度、作答、卡点、错题共性、复习项和任务状态读取；
- 读取时按当前证据重算进展；调整推荐顺序必须另生成草案；
- 未匹配到任务时只返回目标入口所需身份，由现有目标确认流程创建任务。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.models.consolidation import ReviewItem
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery
from app.models.learning_run import LearningRun
from app.models.mistake_pattern import MistakePattern
from app.models.stuck_point import StuckPoint
from app.models.study_plan import LearningStudyPlan, LearningStudyPlanStep
from app.schemas.learning_chapter import ChapterEvidence, ChapterProgress, ChapterSectionProgress
from app.schemas.learning_course_status import (
    ChapterStatus, CourseStatus, CourseStatusLearner, CourseStatusRequest,
    EvidenceFlags, EvidenceSource, NavigationAction, NavigationExistingRun,
    NavigationRequest, NavigationResponse, NavigationSection, NavigationStage,
    NavigationTarget, SectionEvidence, SectionRecommendation,
    SectionStatus, StudyCategoryCounts, StudyPlanDraftRequest, StudyPlanListResponse,
    StudyPlanProgress, StudyPlanRead, StudyPlanStep, StudyPlanStepEvidence,
)
from app.schemas.learning_target import TargetReadiness
from app.services.course_scope import load_scope
from app.services.learning_capabilities import Capability, capability_for_section
from app.services.learning_catalog import digest
from app.services.learning_chapter_service import (
    ACTIVE_RUN_STATUSES, RunSnapshot, _chapter_rows, _load_runs, _node_names,
    _section_summary, build_course_data_index, resolve_chapter, section_progress,
    sections_for_chapter,
)
from app.services.learning_run_service import LearningRunService, now
from app.services.learning_target_service import (
    GraphIndex, build_index, explicit_section_titles,
)
from app.services.learning_verification_rules import has_verification_rule

STAGE_RANK: dict[str, int] = {"continue": 0, "weak": 1, "new": 2, "verify": 3}
WEEKLY_DEFAULT = 120
WEEKLY_MIN = 20
WEEKLY_MAX = 1200
STEP_MINUTES = 20
REVIEW_MINUTES = 15
MAX_SUGGESTIONS = 5
MAX_REFS_PER_KIND = 3
EVIDENCE_WINDOW_DEFAULT = 30

def _naive(value: datetime | None) -> datetime | None:
    """证据表存在 aware/naive 混用；统一成与账本一致的 naive UTC。"""
    if value is None:
        return None
    return value.replace(tzinfo=None) if value.tzinfo is not None else value


def _max_dt(values: list[datetime | None]) -> datetime | None:
    clean = [item for item in (_naive(value) for value in values) if item is not None]
    return max(clean) if clean else None


def _iso(value: datetime | None) -> str | None:
    value = _naive(value)
    return value.isoformat() if value else None


@dataclass
class EvidenceRowSet:
    """一次性读取的整课证据明细；按节点名字分组，保留少量可核对引用。"""

    mastery: dict[str, list[tuple[int, int, float, datetime | None, datetime | None]]] = field(default_factory=dict)
    wrong: dict[str, list[tuple[int, datetime | None]]] = field(default_factory=dict)
    stuck: dict[str, list[tuple[int, datetime | None, datetime | None]]] = field(default_factory=dict)
    mistakes: dict[str, list[tuple[int, datetime | None, datetime | None]]] = field(default_factory=dict)
    review: dict[str, list[tuple[int, datetime | None, datetime | None]]] = field(default_factory=dict)


@dataclass
class CourseContext:
    course: object
    index: GraphIndex
    status: CourseStatus
    section_map: dict[str, tuple[ChapterStatus, SectionStatus]] = field(default_factory=dict)
    chapter_map: dict[str, ChapterStatus] = field(default_factory=dict)


async def _load_evidence_rows(db, student: int, course) -> EvidenceRowSet:
    """只读整课证据；每个来源只取本人当前可见/所属记录。"""
    mastery_rows = (await db.execute(select(
        StudentKnowledgeMastery.kg_node_name,
        StudentKnowledgeMastery.answered_count,
        StudentKnowledgeMastery.correct_count,
        StudentKnowledgeMastery.kg_degree,
        StudentKnowledgeMastery.last_answered_at,
        StudentKnowledgeMastery.updated_at,
    ).where(
        StudentKnowledgeMastery.stu_id == student,
        StudentKnowledgeMastery.course_id == course.course_id,
    ))).all()
    mastery: dict[str, list[tuple[int, int, float, datetime | None, datetime | None]]] = {}
    for name, answered, correct, degree, last_answered, updated in mastery_rows:
        if name:
            mastery.setdefault(str(name), []).append(
                (int(answered or 0), int(correct or 0), float(degree or 0),
                 _naive(last_answered), _naive(updated))
            )

    wrong_rows = (await db.execute(select(
        ExerciseRecord.do_id, ExerciseRecord.kg_node_name, ExerciseRecord.created_at,
    ).where(
        ExerciseRecord.stu_id == student,
        ExerciseRecord.course_id == course.course_id,
        ExerciseRecord.do_isTrue.is_(False),
    ).order_by(ExerciseRecord.do_id.desc()))).all()
    wrong: dict[str, list[tuple[int, datetime | None]]] = {}
    for do_id, name, created in wrong_rows:
        if name:
            wrong.setdefault(str(name), []).append((int(do_id), _naive(created)))

    stuck_rows = (await db.execute(select(
        StuckPoint.id, StuckPoint.kg_node_name, StuckPoint.created_at, StuckPoint.updated_at,
    ).where(
        StuckPoint.stu_id == student,
        StuckPoint.status == "open",
    ).order_by(StuckPoint.id.desc()))).all()
    stuck: dict[str, list[tuple[int, datetime | None, datetime | None]]] = {}
    for stuck_id, name, created, updated in stuck_rows:
        if name:
            stuck.setdefault(str(name), []).append(
                (int(stuck_id), _naive(created), _naive(updated))
            )

    mistake_rows = (await db.execute(select(
        MistakePattern.id, MistakePattern.kg_node_name,
        MistakePattern.created_at, MistakePattern.updated_at,
    ).where(
        MistakePattern.stu_id == student,
        MistakePattern.course_id == course.course_id,
        MistakePattern.status == "active",
    ).order_by(MistakePattern.id.desc()))).all()
    mistakes: dict[str, list[tuple[int, datetime | None, datetime | None]]] = {}
    for mistake_id, name, created, updated in mistake_rows:
        if name:
            mistakes.setdefault(str(name), []).append(
                (int(mistake_id), _naive(created), _naive(updated))
            )

    review_rows = (await db.execute(select(
        ReviewItem.id, ReviewItem.kg_node_name, ReviewItem.due_date, ReviewItem.created_at,
    ).where(ReviewItem.stu_id == student).order_by(ReviewItem.id.desc()))).all()
    review: dict[str, list[tuple[int, datetime | None, datetime | None]]] = {}
    for item_id, name, due, created in review_rows:
        if name:
            review.setdefault(str(name), []).append(
                (int(item_id), _naive(due), _naive(created))
            )
    return EvidenceRowSet(mastery=mastery, wrong=wrong, stuck=stuck, mistakes=mistakes, review=review)


def _section_evidence(rows: EvidenceRowSet, section: dict, capability: Capability | None,
                      runs: list[RunSnapshot], captured_at: datetime,
                      window_days: int) -> tuple[SectionEvidence, EvidenceFlags, float]:
    """把节点级来源聚合为单节证据；同一记录只按自身主键计一次。"""
    nodes = _node_names(section, capability)
    mastery_rows = [row for name in nodes for row in rows.mastery.get(name, [])]
    answered = sum(row[0] for row in mastery_rows)
    correct = sum(row[1] for row in mastery_rows)
    degree = round(sum(row[2] for row in mastery_rows) / len(mastery_rows), 2) if mastery_rows else 0.0

    wrong_rows = sorted(
        [row for name in nodes for row in rows.wrong.get(name, [])],
        key=lambda item: item[1] or datetime.min, reverse=True,
    )
    wrong_total = len(wrong_rows)
    recent_cut = _naive(captured_at) - timedelta(days=window_days)
    wrong_recent = sum(1 for _, created in wrong_rows if created and created >= recent_cut)

    stuck_rows = [row for name in nodes for row in rows.stuck.get(name, [])]
    mistake_rows = [row for name in nodes for row in rows.mistakes.get(name, [])]
    review_rows = [row for name in nodes for row in rows.review.get(name, [])]
    review_due = sum(1 for _, due, _ in review_rows if due is not None and due <= captured_at)

    run_last = _max_dt([run.updated_at for run in runs])
    last_at = _max_dt([
        *[row[4] or row[3] for row in mastery_rows],
        *[created for _, created in wrong_rows],
        *[updated or created for _, created, updated in stuck_rows],
        *[updated or created for _, created, updated in mistake_rows],
        *[created for _, _, created in review_rows],
        run_last,
    ])

    refs: list[str] = []
    for run in sorted(runs, key=lambda item: item.updated_at or datetime.min, reverse=True)[:MAX_REFS_PER_KIND]:
        refs.append(f"run:{run.id}")
    for do_id, _ in wrong_rows[:MAX_REFS_PER_KIND]:
        refs.append(f"wrong:{do_id}")
    for item_id, _, _ in review_rows[:MAX_REFS_PER_KIND]:
        refs.append(f"review:{item_id}")
    for stuck_id, _, _ in stuck_rows[:MAX_REFS_PER_KIND]:
        refs.append(f"stuck:{stuck_id}")
    for mistake_id, _, _ in mistake_rows[:MAX_REFS_PER_KIND]:
        refs.append(f"mistake:{mistake_id}")

    sources = []
    if mastery_rows:
        sources.append("mastery")
    if wrong_rows:
        sources.append("exercise_record")
    if stuck_rows:
        sources.append("stuck_point")
    if mistake_rows:
        sources.append("mistake_pattern")
    if review_rows:
        sources.append("review_item")
    if runs:
        sources.append("learning_run")

    evidence = SectionEvidence(
        answered=answered, correct=correct, wrong_total=wrong_total,
        wrong_recent=wrong_recent, open_stuck=len(stuck_rows),
        active_mistakes=len(mistake_rows), review_total=len(review_rows),
        review_due=review_due, mastery_degree=degree, last_evidence_at=last_at,
        run_ids=[run.id for run in runs], refs=refs, sources=sources,
    )
    flags = EvidenceFlags(
        verified=False, in_progress=False,
        observed_difficulty=bool(wrong_total or stuck_rows or mistake_rows or review_due),
        pending_verification=bool(answered or runs),
        missing_records=not bool(mastery_rows or wrong_rows or stuck_rows or mistake_rows or review_rows or runs),
    )
    priority = round((1 - min(degree / 5, 1)) * 2 + wrong_total * 2
                     + len(stuck_rows) * 3 + len(mistake_rows) * 2 + review_due, 2)
    return evidence, flags, priority


def _status_and_flags(evidence: SectionEvidence, progress: ChapterSectionProgress) -> tuple[str, EvidenceFlags]:
    verified = progress.verification_status == "verified"
    in_progress = progress.status == "in_progress"
    difficulty = bool(evidence.wrong_total or evidence.open_stuck or evidence.active_mistakes or evidence.review_due)
    pending = (progress.status == "completed" and not verified) or (
        bool(evidence.answered or evidence.run_ids) and not in_progress and not verified
    )
    missing = not bool(evidence.answered or evidence.wrong_total or evidence.open_stuck
                       or evidence.active_mistakes or evidence.review_total or evidence.run_ids)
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
    minutes = REVIEW_MINUTES if action == "review" else STEP_MINUTES
    return SectionRecommendation(
        action=action, stage=stage, reason_code=reason, reason_text=reason_text,
        priority=0, estimated_minutes=minutes, can_verify=can_verify,
    )


def build_section_status(section: dict, chapter: dict, capability: Capability | None,
                         readiness: TargetReadiness, evidence: SectionEvidence,
                         progress: ChapterSectionProgress, priority: float) -> SectionStatus:
    """纯函数：把单节来源证据、任务进展和能力就绪组装为可展示状态。"""
    status, flags = _status_and_flags(evidence, progress)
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
        progress=progress, recommendation=recommendation,
    )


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


def build_course_status(course, chapters: list[ChapterStatus], captured_at: datetime,
                        window_days: int) -> CourseStatus:
    """纯函数：聚合章节为整课学情；证据版本只依赖状态和计数。"""
    sections = [section for chapter in chapters for section in chapter.sections]
    learner = CourseStatusLearner(
        **_category_counts(sections).model_dump(),
        answered=sum(section.evidence.answered for section in sections),
        correct=sum(section.evidence.correct for section in sections),
        wrong_total=sum(section.evidence.wrong_total for section in sections),
        wrong_recent=sum(section.evidence.wrong_recent for section in sections),
        open_stuck=sum(section.evidence.open_stuck for section in sections),
        active_mistakes=sum(section.evidence.active_mistakes for section in sections),
        review_due=sum(section.evidence.review_due for section in sections),
        has_records=any(section.evidence.sources for section in sections),
    )
    suggestions = _ordered_recommendations(sections)[:MAX_SUGGESTIONS]
    version_payload = [
        {
            "uid": section.section_uid, "status": section.status,
            "flags": section.flags.model_dump(),
            "counts": [
                section.evidence.answered, section.evidence.correct,
                section.evidence.wrong_total, section.evidence.wrong_recent,
                section.evidence.open_stuck, section.evidence.active_mistakes,
                section.evidence.review_total, section.evidence.review_due,
                section.evidence.run_ids,
            ],
            "last": _iso(section.evidence.last_evidence_at),
        }
        for section in sorted(sections, key=lambda item: item.section_uid)
    ]
    evidence_version = "sha256:" + digest({
        "course_id": course.course_id, "kg_id": course.kg_id,
        "window_days": window_days, "sections": version_payload,
    })
    sources = [
        EvidenceSource(id="mastery", label="掌握度账本",
                       count=learner.answered,
                       last_at=_max_dt([section.evidence.last_evidence_at for section in sections
                                        if "mastery" in section.evidence.sources])),
        EvidenceSource(id="exercise_record", label="错题记录",
                       count=learner.wrong_total,
                       last_at=_max_dt([section.evidence.last_evidence_at for section in sections
                                        if "exercise_record" in section.evidence.sources])),
        EvidenceSource(id="stuck_point", label="开放卡点",
                       count=learner.open_stuck,
                       last_at=_max_dt([section.evidence.last_evidence_at for section in sections
                                        if "stuck_point" in section.evidence.sources])),
        EvidenceSource(id="mistake_pattern", label="错题共性",
                       count=learner.active_mistakes,
                       last_at=_max_dt([section.evidence.last_evidence_at for section in sections
                                        if "mistake_pattern" in section.evidence.sources])),
        EvidenceSource(id="review_item", label="复习排期",
                       count=sum(section.evidence.review_total for section in sections),
                       last_at=_max_dt([section.evidence.last_evidence_at for section in sections
                                        if "review_item" in section.evidence.sources])),
        EvidenceSource(id="learning_run", label="学习任务",
                       count=sum(len(section.evidence.run_ids) for section in sections),
                       last_at=_max_dt([section.evidence.last_evidence_at for section in sections
                                        if "learning_run" in section.evidence.sources])),
    ]
    if not chapters:
        return CourseStatus(
            status="rejected", message="课程图谱中没有可安排的章节。",
            course_id=int(course.course_id), course_name=str(course.course_name),
            captured_at=captured_at, evidence_version=evidence_version,
            window_days=window_days, learner=learner, sources=sources,
        )
    next_step = suggestions[0] if suggestions else None
    message = (
        f"已读取 {len(chapters)} 章 {len(sections)} 个小节；"
        f"已验证 {learner.verified}、进行中 {learner.in_progress}、"
        f"观察到困难 {learner.observed_difficulty}、待验证 {learner.pending_verification}、"
        f"尚无记录 {learner.unevaluated}。"
    )
    if next_step:
        message += f"下一步建议：{next_step.section_name}。"
    else:
        message += "当前没有待推进的小节。"
    return CourseStatus(
        status="resolved", message=message,
        course_id=int(course.course_id), course_name=str(course.course_name),
        captured_at=captured_at, evidence_version=evidence_version,
        window_days=window_days, learner=learner, sources=sources,
        chapters=chapters, suggestions=suggestions, next_step=next_step,
    )


async def _load_context(db, student: int, course_id: int,
                        window_days: int = EVIDENCE_WINDOW_DEFAULT) -> CourseContext:
    course = await LearningRunService()._course(db, student, course_id)
    try:
        _, graph_data, _ = await load_scope(db, course.course_id)
    except RuntimeError:
        raise HTTPException(503, "课程图谱暂不可用，稍后重试") from None
    index = build_index(graph_data)
    data_index = await build_course_data_index(db, student, course)
    runs_by_section = await _load_runs(db, student, course, index)
    rows = await _load_evidence_rows(db, student, course)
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
            chapter_sections.append(status)
            section_map[status.section_uid] = (ChapterStatus(
                chapter_uid=str(chapter.get("uid") or ""),
                chapter_name=str(chapter.get("name") or ""),
            ), status)

        counts = _category_counts(chapter_sections)
        recommended = _ordered_recommendations(chapter_sections)
        chapter_status = ChapterStatus(
            chapter_uid=str(chapter.get("uid") or ""),
            chapter_name=str(chapter.get("name") or ""),
            progress=summary_progress(chapter_sections),
            counts=counts, sections=chapter_sections,
            recommended_section_uid=recommended[0].section_uid if recommended else None,
        )
        chapters.append(chapter_status)
        chapter_map[chapter_status.chapter_uid] = chapter_status
        for section in chapter_sections:
            section_map[section.section_uid] = (chapter_status, section)

    status = build_course_status(course, chapters, captured_at, window_days)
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


def _is_step_complete(section: SectionStatus) -> bool:
    if section.progress.verification_status == "verified":
        return True
    if section.progress.status != "completed":
        return False
    return not _has_usable_verification(section.capability_id)


def _step_from_status(section: SectionStatus, *, position: int, action: NavigationAction,
                      stage: NavigationStage, reason_code: str, reason_text: str,
                      estimated_minutes: int, snapshot: StudyPlanStepEvidence | None) -> StudyPlanStep:
    return StudyPlanStep(
        id=0, position=position,
        chapter_uid=section.chapter_uid, chapter_name=section.chapter_name,
        section_uid=section.section_uid, section_name=section.section_name,
        capability_id=section.capability_id, action=action, stage=stage,
        reason_code=reason_code, reason_text=reason_text,
        estimated_minutes=estimated_minutes, status=section.status,
        flags=section.flags, progress=section.progress,
        run_id=section.progress.run_id, completed=_is_step_complete(section),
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
                     weekly_minutes: int = WEEKLY_DEFAULT) -> tuple[list[StudyPlanStep], str]:
    """按学情生成确定性草案步骤；已独立验证的小节不再排入。"""
    sections, scope_label = _filter_sections(status, index, goal)
    candidates = [section for section in sections if not _is_step_complete(section)]
    indexed = list(enumerate(candidates))
    indexed.sort(key=lambda item: (
        STAGE_RANK.get(item[1].recommendation.stage if item[1].recommendation else "new", 9),
        -(item[1].recommendation.priority if item[1].recommendation else 0),
        item[0],
    ))
    steps: list[StudyPlanStep] = []
    for position, (_, section) in enumerate(indexed, start=1):
        recommendation = section.recommendation
        action = recommendation.action if recommendation else "start"
        stage = recommendation.stage if recommendation else "new"
        reason_code = recommendation.reason_code if recommendation else "not_started"
        reason_text = recommendation.reason_text if recommendation else "按当前目标开始。"
        minutes = recommendation.estimated_minutes if recommendation else STEP_MINUTES
        snapshot = StudyPlanStepEvidence(
            captured_at=status.captured_at, status=section.status,
            flags=section.flags, evidence=section.evidence,
        )
        steps.append(_step_from_status(
            section, position=position, action=action, stage=stage,
            reason_code=reason_code, reason_text=reason_text,
            estimated_minutes=min(minutes, weekly_minutes), snapshot=snapshot,
        ))
    return steps, scope_label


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
        recommendation = current.recommendation
        step = _step_from_status(
            current, position=row.position,
            action=recommendation.action if recommendation else row.action,
            stage=row.stage,
            reason_code=recommendation.reason_code if recommendation else row.reason_code,
            reason_text=recommendation.reason_text if recommendation else row.reason_text,
            estimated_minutes=row.estimated_minutes,
            snapshot=_step_evidence_snapshot(row.evidence_snapshot),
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

    this_week: list[StudyPlanStep] = []
    later: list[StudyPlanStep] = []
    used = 0
    for step in remaining:
        if not this_week or used + step.estimated_minutes <= plan.weekly_minutes:
            this_week.append(step)
            used += step.estimated_minutes
        else:
            later.append(step)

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
        message = f"该计划已{ {'superseded': '被新草案替代', 'archived': '归档'}.get(plan.status, '不可用') }。"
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
        confirmed_at=plan.confirmed_at, evidence_changed=evidence_changed,
        steps=steps, progress=progress, this_week=this_week, later=later,
        next_step=next_step, message=message,
    )


class LearningCourseStatusService:
    """课程学情与导航只读服务。"""

    async def status(self, db, student: int, data: CourseStatusRequest) -> CourseStatus:
        context = await _load_context(db, student, data.course_id, data.window_days)
        return context.status

    async def navigation(self, db, student: int, data: NavigationRequest) -> NavigationResponse:
        context = await _load_context(db, student, data.course_id)
        chapter_uid = (data.chapter_uid or "").strip()
        section_uid = (data.section_uid or "").strip()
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
            if data.capability_id and section.capability_id != data.capability_id:
                raise HTTPException(409, "计划中的能力与当前小节不一致，请重新生成草案")
            recommendation = section.recommendation
            action = recommendation.action if recommendation else "start"
            existing = None
            if section.progress.run_id and (
                section.progress.status == "in_progress"
                or section.progress.verification_status == "verified"
            ):
                event = section.evidence.last_evidence_at
                existing = NavigationExistingRun(
                    id=section.progress.run_id,
                    status=section.progress.run_status or "",
                    updated_at=event,
                )
            return NavigationResponse(
                status="resolved",
                message=f"已定位 {chapter.chapter_name} {section.section_name}。",
                course_id=context.status.course_id,
                course_name=context.status.course_name,
                chapter_uid=chapter.chapter_uid, chapter_name=chapter.chapter_name,
                section=_navigation_section(section),
                chapter_sections=[_navigation_section(item) for item in chapter.sections],
                target=NavigationTarget(
                    section_uid=section.section_uid, section_name=section.section_name,
                    chapter_uid=chapter.chapter_uid, chapter_name=chapter.chapter_name,
                    capability_id=section.capability_id, action=action,
                    goal_text=_goal_text(action, section.section_name),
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

    async def draft(self, db, student: int, data: StudyPlanDraftRequest) -> StudyPlanRead:
        weekly = max(WEEKLY_MIN, min(int(data.weekly_minutes), WEEKLY_MAX))
        context = await _load_context(db, student, data.course_id)
        steps, scope_label = build_plan_steps(context.status, context.index, data.goal, weekly)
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
            "已独立验证的小节不再排入。计划只提供导航，学习任务和进展仍由对话工作台与现有学习账本决定。"
        )
        plan = LearningStudyPlan(
            stu_id=student, course_id=context.course.course_id, kg_id=context.course.kg_id,
            status="draft", goal_text=data.goal.strip(), deadline=data.deadline,
            weekly_minutes=weekly, summary=summary, rationale=rationale,
            evidence_version=context.status.evidence_version,
            evidence_captured_at=context.status.captured_at,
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
        await db.commit()
        for row in persisted:
            await db.refresh(row)
        return _plan_read(plan, persisted, context)

    async def confirm(self, db, student: int, plan_id: int) -> StudyPlanRead:
        plan = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.id == plan_id,
        ))).scalars().first()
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
            if row.capability_id and section.capability_id != row.capability_id:
                raise HTTPException(409, "计划中的能力与当前小节不一致；请重新生成草案")
        previous = (await db.execute(select(LearningStudyPlan.plan_version).where(
            LearningStudyPlan.stu_id == student,
            LearningStudyPlan.course_id == plan.course_id,
            LearningStudyPlan.status.in_(("active", "superseded")),
            LearningStudyPlan.plan_version.isnot(None),
        ).order_by(LearningStudyPlan.plan_version.desc()).limit(1))).scalar()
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
        await db.commit()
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
        await db.commit()
        await db.refresh(plan)
        rows = (await db.execute(select(LearningStudyPlanStep).where(
            LearningStudyPlanStep.plan_id == plan.id,
        ).order_by(LearningStudyPlanStep.position))).scalars().all()
        context = await _load_context(db, student, plan.course_id)
        return _plan_read(plan, list(rows), context)
