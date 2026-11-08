"""章节级只读汇总：章节解析、47 小节就绪与本人证据聚合。

不创建任务、不写资源、不调用模型；证据只读当前学生账号可见范围。
"""
from __future__ import annotations

import re

from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery
from app.models.learning_run import LearningRun
from app.models.mistake_pattern import MistakePattern
from app.models.plan import LearningPlan, PlanItem
from app.models.stuck_point import StuckPoint
from app.models.consolidation import ReviewItem
from app.schemas.learning_chapter import (
    ChapterEvidence,
    ChapterSectionSummary,
    ChapterSummary,
    ChapterSummaryRequest,
)
from app.schemas.learning_target import SectionOption, TargetReadiness
from app.services.course_scope import load_scope
from app.services.learning_capabilities import capability_for_section
from app.services.learning_run_service import LearningRunService, now
from app.services.learning_target_service import LearningTargetService, build_index
from app.services.learning_verification_rules import has_verification_rule

CHAPTER_RE = re.compile(r"^第(\d+)章\s*(.+)$")
TEXTBOOK_SOURCE = "%数据结构教材.md"


def _chapter_rows(index) -> list[tuple[int, str, dict]]:
    rows = []
    for name, node in index.nodes_by_name.items():
        if node.get("type") != "Chapter":
            continue
        match = CHAPTER_RE.match(name)
        if match:
            rows.append((int(match.group(1)), match.group(2).strip(), node))
    return sorted(rows, key=lambda item: item[0])


def _options(rows) -> list[SectionOption]:
    return [SectionOption(section_uid=str(node.get("uid") or ""), section_name=str(node.get("name") or ""))
            for _, _, node in rows if node.get("uid") and node.get("name")]


def resolve_chapter(index, query: str) -> tuple[dict | None, list[dict], str | None]:
    """返回 (章节节点, 候选章节, 错误原因)；匹配标题/序号，不按知识节点猜。"""
    rows = _chapter_rows(index)
    raw = (query or "").strip()
    compact = re.sub(r"\s+", "", raw)
    for suffix in ("这一章", "这章", "章节"):
        if compact.endswith(suffix):
            compact = compact[:-len(suffix)]
    exact = index.nodes_by_name.get(raw)
    if exact is not None and exact.get("type") == "Chapter" and CHAPTER_RE.match(exact.get("name", "")):
        return exact, rows, None
    match = re.match(r"^第?(\d+)章", compact)
    if match:
        number = int(match.group(1))
        candidates = [row for row in rows if row[0] == number]
        if len(candidates) == 1:
            return candidates[0][2], rows, None
        return None, candidates, "chapter_ambiguous"
    candidates = [row for row in rows if compact and (compact == row[1] or compact in row[1] or row[1] in compact)]
    if len(candidates) == 1:
        return candidates[0][2], rows, None
    if len(candidates) > 1:
        return None, candidates, "chapter_ambiguous"
    return None, rows, "chapter_missing"


def sections_for_chapter(index, chapter: dict) -> list[dict]:
    uid = str(chapter.get("uid") or "")
    rows = []
    for name, node in index.sections.items():
        parents = index.parents.get(name, [])
        if any(str(parent.get("uid") or "") == uid for parent in parents):
            rows.append(node)
    return sorted(rows, key=lambda node: [int(part) for part in re.match(r"^(\d+)\.(\d+)", node.get("name", "")).groups()])


async def _evidence(db, student: int, course, section: dict, capability) -> tuple[ChapterEvidence, float]:
    section_name = str(section.get("name") or "")
    nodes = list(dict.fromkeys([*(capability.practice_node_names if capability else ()), section_name]))
    mastery_rows = (await db.execute(select(StudentKnowledgeMastery).where(
        StudentKnowledgeMastery.stu_id == student,
        StudentKnowledgeMastery.course_id == course.course_id,
        StudentKnowledgeMastery.kg_node_name.in_(nodes),
    ))).scalars().all()
    answered = sum(int(row.answered_count or 0) for row in mastery_rows)
    correct = sum(int(row.correct_count or 0) for row in mastery_rows)
    degree = sum(float(row.kg_degree or 0) for row in mastery_rows) / len(mastery_rows) if mastery_rows else 0.0
    wrong = await db.scalar(select(func.count()).select_from(ExerciseRecord).where(
        ExerciseRecord.stu_id == student, ExerciseRecord.course_id == course.course_id,
        ExerciseRecord.kg_node_name.in_(nodes), ExerciseRecord.do_isTrue.is_(False),
    ))
    stuck = await db.scalar(select(func.count()).select_from(StuckPoint).where(
        StuckPoint.stu_id == student, StuckPoint.kg_node_name.in_(nodes), StuckPoint.status == "open",
    ))
    mistakes = await db.scalar(select(func.count()).select_from(MistakePattern).where(
        MistakePattern.stu_id == student, MistakePattern.course_id == course.course_id,
        MistakePattern.kg_node_name.in_(nodes), MistakePattern.status == "active",
    ))
    review_total = await db.scalar(select(func.count()).select_from(ReviewItem).where(
        ReviewItem.stu_id == student, ReviewItem.kg_node_name.in_(nodes),
    ))
    review_due = await db.scalar(select(func.count()).select_from(ReviewItem).where(
        ReviewItem.stu_id == student, ReviewItem.kg_node_name.in_(nodes), ReviewItem.due_date <= now(),
    ))
    plan_pending = await db.scalar(select(func.count()).select_from(PlanItem).join(
        LearningPlan, LearningPlan.id == PlanItem.plan_id,
    ).where(
        LearningPlan.stu_id == student, LearningPlan.course_id == course.course_id,
        LearningPlan.status == "active", PlanItem.status == "pending", PlanItem.kg_node_name.in_(nodes),
    ))
    runs = dict((await db.execute(select(LearningRun.status, func.count()).where(
        LearningRun.stu_id == student, LearningRun.course_id == course.course_id,
        LearningRun.scope == f"node:{section.get('uid')}",
    ).group_by(LearningRun.status))).all())
    degree = round(min(max(degree, 0.0), 5.0), 2)
    priority = round((1 - min(degree / 5, 1)) * 2 + int(wrong or 0) * 2
                     + int(stuck or 0) * 3 + int(mistakes or 0) * 2 + int(review_due or 0), 2)
    return ChapterEvidence(
        mastery_degree=degree, answered=answered, correct=correct, wrong_count=int(wrong or 0),
        open_stuck=int(stuck or 0), active_mistakes=int(mistakes or 0),
        review_total=int(review_total or 0), review_due=int(review_due or 0),
        plan_pending=int(plan_pending or 0), runs_completed=int(runs.get("completed", 0)),
        runs_active=int(runs.get("active", 0)),
    ), priority


class LearningChapterService:
    async def summary(self, db, student: int, data: ChapterSummaryRequest) -> ChapterSummary:
        course = await LearningRunService()._course(db, student, data.course_id)
        try:
            _, graph_data, _ = await load_scope(db, course.course_id)
        except RuntimeError:
            raise HTTPException(503, "课程图谱暂不可用，稍后重试") from None
        index = build_index(graph_data)
        chapter, candidates, reason = resolve_chapter(index, data.chapter)
        if chapter is None:
            return ChapterSummary(
                status="needs_clarification" if candidates else "rejected",
                message="没有找到唯一下列章节，请补充章节名。" if candidates else "课程中没有找到该章节。",
                options=_options(candidates),
            )
        sections = sections_for_chapter(index, chapter)
        result = []
        for section in sections:
            section_name = str(section.get("name") or "")
            capability = capability_for_section(section_name)
            counts = await LearningTargetService()._counts(db, course, section, section, capability)
            verification = bool(capability and has_verification_rule(capability.capability_id))
            gaps = []
            if not counts.get("textbook_chunks"):
                gaps.append("textbook_not_visible" if counts.get("textbook_total") else "textbook_missing")
            if not counts.get("practice_questions"):
                gaps.append("practice_not_visible" if counts.get("practice_total") else "practice_missing")
            if not verification:
                gaps.append("verification_missing")
            evidence, priority = await _evidence(db, student, course, section, capability)
            result.append(ChapterSectionSummary(
                section_uid=str(section.get("uid") or ""), section_name=section_name,
                capability_id=capability.capability_id if capability else None,
                readiness=TargetReadiness(
                    can_study=counts.get("textbook_chunks", 0) > 0,
                    can_practice=counts.get("practice_questions", 0) > 0,
                    can_verify=verification,
                    textbook_chunks=int(counts.get("textbook_chunks", 0)),
                    textbook_total=int(counts.get("textbook_total", 0)),
                    bank_questions=int(counts.get("bank_questions", 0)),
                    bank_total=int(counts.get("bank_total", 0)),
                    practice_questions=int(counts.get("practice_questions", 0)),
                    practice_total=int(counts.get("practice_total", 0)),
                    verification_rule=capability.verification_rule if verification else None,
                    planned_verification_rule=capability.verification_rule if capability else None,
                    gaps=gaps,
                ),
                evidence=evidence, priority=priority,
            ))
        return ChapterSummary(
            status="resolved",
            message=f"已汇总 {chapter.get('name')}：{len(result)} 个小节。",
            chapter_uid=str(chapter.get("uid") or ""), chapter_name=str(chapter.get("name") or ""),
            sections=result,
        )
