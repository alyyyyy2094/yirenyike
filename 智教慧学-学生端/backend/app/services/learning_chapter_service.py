"""章节级只读汇总与单节任务序列：章节解析、47 小节就绪、本人证据与进展聚合。

不创建任务、不写资源、不调用模型；证据与任务进展只读当前学生账号可见范围。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from math import ceil

from fastapi import HTTPException
from sqlalchemy import func, select, text

from app.models.document_chunk import DocumentChunkRow
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery
from app.models.learning_run import LearningRun
from app.models.mistake_pattern import MistakePattern
from app.models.plan import LearningPlan, PlanItem
from app.models.question import Question
from app.models.stuck_point import StuckPoint
from app.models.consolidation import ReviewItem
from app.schemas.learning_chapter import (
    ChapterEvidence,
    ChapterProgress,
    ChapterRoute,
    ChapterRoutePhase,
    ChapterRouteStep,
    ChapterSectionProgress,
    ChapterSectionSummary,
    ChapterSequenceStep,
    ChapterSummary,
    ChapterSummaryRequest,
    CourseRoute,
    CourseRouteChapter,
    CourseRouteLearner,
    CourseRouteNextStep,
    CourseRouteRequest,
)
from app.schemas.learning_target import SectionOption, TargetLearner, TargetReadiness
from app.services.course_scope import load_scope
from app.services.learning_capabilities import (
    capability_for_node, capability_for_section, practice_match,
)
from app.services.learning_run_service import LearningRunService, now
from app.services.learning_target_service import LearningTargetService, build_index, direct_sections
from app.services.learning_topics import policy_for
from app.services.learning_verification_rules import has_verification_rule

CHAPTER_RE = re.compile(r"^第(\d+)章\s*(.+)$")
TEXTBOOK_SOURCE = "%数据结构教材.md"
ACTIVE_RUN_STATUSES = frozenset({"planning", "awaiting_confirmation", "active", "paused"})
LEGACY_TOPIC_SECTIONS = {
    "binary_tree.inorder": "5.3 二叉树的遍历",
    "stack.lifo": "3.1 栈的定义与实现",
}
ROUTE_STAGES = (
    ("continue", "继续进行中", "先完成已开始的小节任务，避免多线切换。", "清空进行中的小节任务"),
    ("weak", "薄弱与到期优先", "先补有错题、卡点或到期复习的小节。", "薄弱小节的规则和练习可复核"),
    ("new", "新小节", "按章节顺序完成尚未开始的小节。", "完成剩余小节的阅读与练习"),
    ("verify", "巩固验证", "对已学但未独立验证的小节完成 2 道未受助变式。", "完成未验证小节的独立验证"),
)


@dataclass(frozen=True)
class RunSnapshot:
    """章节序列只读所需的本人任务快照；不展开活动或作答正文。"""

    id: str
    scope: str
    status: str
    node_uid: str
    node_name: str
    planning_input: dict | None
    updated_at: datetime | None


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


def _chapter_aliases(title: str) -> list[str]:
    """章节标题可被学生直接说出的部分；不另造图谱节点归一化。"""
    title = (title or "").strip()
    parts = [title]
    parts.extend(part.strip() for part in re.split(r"[、,，和与及/／\s]+", title))
    return list(dict.fromkeys(part for part in parts if part))


def _strip_chapter_query(raw: str) -> str:
    """去掉“带我复习……这一章”这类口语壳，只留章节标题或编号。"""
    compact = re.sub(r"\s+", "", raw or "")
    for marker in ("这一整章", "这一章", "这章", "整章", "全章", "章节"):
        compact = compact.replace(marker, "")
    for prefix in (
        "带我复习", "带我学习", "带我过一遍", "帮我复习", "帮我学习",
        "我想复习", "我要复习", "我想学", "我要学", "请复习", "请学习",
        "复习", "学习", "过一遍",
    ):
        if compact.startswith(prefix):
            compact = compact[len(prefix):]
            break
    for suffix in ("怎么复习", "如何复习", "怎么学", "如何学", "要怎么学", "怎么安排", "怎么办"):
        if compact.endswith(suffix):
            compact = compact[:-len(suffix)]
            break
    return compact.strip("，,。；;：: ")


def resolve_chapter(index, query: str) -> tuple[dict | None, list[dict], str | None]:
    """返回 (章节节点, 候选章节, 错误原因)；匹配标题/序号，不按知识节点猜。"""
    rows = _chapter_rows(index)
    raw = (query or "").strip()
    compact = _strip_chapter_query(raw)
    exact = index.nodes_by_name.get(raw) or index.nodes_by_name.get(compact)
    if exact is not None and exact.get("type") == "Chapter" and CHAPTER_RE.match(exact.get("name", "")):
        return exact, rows, None
    match = re.match(r"^第?(\d+)章", compact)
    if match:
        number = int(match.group(1))
        candidates = [row for row in rows if row[0] == number]
        if len(candidates) == 1:
            return candidates[0][2], rows, None
        return None, candidates, "chapter_ambiguous"
    matches: list[tuple[int, tuple[int, str, dict]]] = []
    for row in rows:
        for alias in _chapter_aliases(row[1]):
            if compact == alias:
                matches.append((len(alias), row))
                break
            # 单字章节名容易误伤“图书”“带过”等口语，只认整句或结尾命中。
            if len(alias) == 1:
                if compact.endswith(alias):
                    matches.append((len(alias), row))
                    break
            elif alias in compact:
                matches.append((len(alias), row))
                break
    if matches:
        best_length = max(length for length, _ in matches)
        candidates = []
        seen = set()
        for length, row in matches:
            if length == best_length and row[0] not in seen:
                candidates.append(row)
                seen.add(row[0])
        if len(candidates) == 1:
            return candidates[0][2], rows, None
        return None, [row[2] for row in candidates], "chapter_ambiguous"
    return None, rows, "chapter_missing"


def sections_for_chapter(index, chapter: dict) -> list[dict]:
    uid = str(chapter.get("uid") or "")
    rows = []
    for name, node in index.sections.items():
        parents = index.parents.get(name, [])
        if any(str(parent.get("uid") or "") == uid for parent in parents):
            rows.append(node)
    return sorted(rows, key=lambda node: [int(part) for part in re.match(r"^(\d+)\.(\d+)", node.get("name", "")).groups()])


def run_section_uid(index, run: RunSnapshot) -> str | None:
    """把本人任务归到 47 小节之一；只按 UID/直接包含关系，不猜跨节节点。"""
    scope = (run.scope or "").strip()
    if scope.startswith("node:"):
        uid = scope.split(":", 1)[1].strip() or (run.node_uid or "").strip()
        node = index.nodes_by_uid.get(uid) if uid else None
        if node is None and run.node_name:
            node = index.nodes_by_name.get(run.node_name)
        if node is not None:
            rows = direct_sections(index, node)
            if len(rows) == 1:
                return str(rows[0].get("uid") or "") or None
        if run.node_name in index.sections:
            return str(index.sections[run.node_name].get("uid") or "") or None
    legacy_name = LEGACY_TOPIC_SECTIONS.get(scope)
    if legacy_name:
        node = index.sections.get(legacy_name)
        return (str(node.get("uid") or "") or None) if node else None
    capability = capability_for_node(run.node_name)
    if capability:
        rows = [index.sections[name] for name in capability.section_names if name in index.sections]
        if len(rows) == 1:
            return str(rows[0].get("uid") or "") or None
    return None


def _completion(run: RunSnapshot) -> tuple[str, int]:
    """从冻结策略读取完成方式；旧专题没有 completion_mode 时按验证题数推断。"""
    try:
        policy = policy_for(run)
    except HTTPException:
        policy = {}
    required = int(policy.get("required_distinct_new_variants") or policy.get("required_distinct_new_trees") or 0)
    mode = str(policy.get("completion_mode") or ("verified" if required else "learned"))
    return mode, required


def _latest(runs: list[RunSnapshot]) -> RunSnapshot:
    return max(runs, key=lambda run: run.updated_at or datetime.min)


def section_progress(runs: list[RunSnapshot], capability, *, method_specific: bool = False,
                     include_method_runs: bool = False) -> ChapterSectionProgress:
    """单节进展只看本人任务状态；独立验证状态单独计算。

    5.6 的 WPL 与哈夫曼编码必须分开统计；其他小节的“整节”基础项可选择把
    已完成的具体方法任务计入本节进展。
    """
    if not method_specific and not include_method_runs:
        runs = [run for run in runs if not (run.planning_input or {}).get("general_method")]
    available = bool(capability and has_verification_rule(capability.capability_id))
    active = [run for run in runs if run.status in ACTIVE_RUN_STATUSES]
    completed = [run for run in runs if run.status == "completed"]
    verified = [run for run in completed if _completion(run)[0] == "verified" and _completion(run)[1] > 0]
    learned = [run for run in completed if _completion(run)[0] == "learned"]
    if not available:
        verification_status = "not_available"
    elif verified:
        verification_status = "verified"
    elif learned:
        verification_status = "learned"
    else:
        verification_status = "not_started"
    if active:
        chosen, status = _latest(active), "in_progress"
    elif completed:
        chosen, status = _latest(verified or completed), "completed"
    else:
        chosen, status = (_latest(runs) if runs else None), "not_started"
    mode, required = _completion(chosen) if chosen else ("", 0)
    return ChapterSectionProgress(
        status=status,
        verification_status=verification_status,
        run_id=chosen.id if chosen is not None and status in ("in_progress", "completed") else None,
        run_status=chosen.status if chosen is not None and status in ("in_progress", "completed") else None,
        completion_mode=mode if status == "completed" else None,
        independent_passed=required if status == "completed" and verification_status == "verified" else 0,
        required_checks=required,
    )


def _sequence_reason(progress: ChapterSectionProgress, evidence: ChapterEvidence) -> str:
    if progress.status == "in_progress":
        return "continue_active"
    if progress.status == "completed":
        return "verified" if progress.verification_status == "verified" else "learned"
    if evidence.review_due:
        return "review_due"
    if evidence.wrong_count or evidence.open_stuck or evidence.active_mistakes:
        return "weak_evidence"
    if evidence.answered or evidence.mastery_degree:
        return "history_without_verification"
    return "not_started"


def build_sequence(sections: list[ChapterSectionSummary]) -> list[ChapterSequenceStep]:
    """进行中优先，其次薄弱且可验证的未完成小节，已完成小节最后。"""
    ranked = []
    for natural, section in enumerate(sections):
        progress = section.progress
        action = ("continue" if progress.status == "in_progress"
                  else "review" if progress.status == "completed" else "start")
        reason = _sequence_reason(progress, section.evidence)
        rank = {"in_progress": 0, "not_started": 1, "completed": 2}[progress.status]
        completion_rank = 0
        if progress.status == "completed":
            completion_rank = 1 if progress.verification_status == "verified" else 0
        verify_rank = 0 if section.readiness.can_verify else 1
        ranked.append((rank, completion_rank, verify_rank, -section.priority, natural, dict(
            section_uid=section.section_uid, section_name=section.section_name,
            capability_id=section.capability_id, action=action, reason=reason,
            priority=section.priority, progress=progress,
        )))
    ranked.sort(key=lambda item: item[:5])
    return [ChapterSequenceStep(order=index, **item[5]) for index, item in enumerate(ranked, 1)]


def build_route(sections: list[ChapterSectionSummary], sequence: list[ChapterSequenceStep],
                minutes_per_session: int = 20) -> ChapterRoute:
    """把单节序列整理为有阶段、时间估算和里程碑的章节路线。

    路线只包含仍需推进的小节；每一步仍是一个单节任务，不生成跨节巨型 run。
    已完成独立验证的小节不重复排入，避免把“复习”伪装成新的完成要求。
    """
    sections_by_uid = {section.section_uid: section for section in sections}
    buckets = {stage: [] for stage, _, _, _ in ROUTE_STAGES}
    order = 0
    for step in sequence:
        section = sections_by_uid.get(step.section_uid)
        if section is None:
            continue
        progress = section.progress
        if progress.status == "completed" and progress.verification_status == "verified":
            continue
        if progress.status == "in_progress":
            stage = "continue"
        elif progress.status == "completed":
            stage = "verify"
        elif step.reason in ("weak_evidence", "review_due", "history_without_verification"):
            stage = "weak"
        else:
            stage = "new"
        order += 1
        buckets[stage].append(ChapterRouteStep(
            order=order, section_uid=step.section_uid, section_name=step.section_name,
            capability_id=step.capability_id, action=step.action, reason=step.reason,
            stage=stage, priority=step.priority, estimated_minutes=20,
            can_verify=section.readiness.can_verify, gaps=list(section.readiness.gaps),
            progress=progress,
        ))
    phases = []
    for stage, title, reason, milestone in ROUTE_STAGES:
        steps = buckets[stage]
        if not steps:
            continue
        phases.append(ChapterRoutePhase(
            phase_id=stage, title=title, reason=reason, milestone=milestone,
            total_minutes=sum(step.estimated_minutes for step in steps), steps=steps,
        ))
    total_minutes = sum(phase.total_minutes for phase in phases)
    total_steps = sum(len(phase.steps) for phase in phases)
    return ChapterRoute(
        phases=phases, total_minutes=total_minutes,
        estimated_sessions=((total_minutes + minutes_per_session - 1) // minutes_per_session
                            if total_minutes else 0),
        minutes_per_session=minutes_per_session,
        next_step=phases[0].steps[0] if phases else None,
        message=("本章已完成独立验证，暂无新的路线步骤。" if not phases else
                 f"按 {len(phases)} 个阶段推进 {total_steps} 个小节；每步仍是单节任务，独立验证另计。"),
    )


def build_progress(sections: list[ChapterSectionSummary]) -> ChapterProgress:
    return ChapterProgress(
        total=len(sections),
        completed=sum(section.progress.status == "completed" for section in sections),
        in_progress=sum(section.progress.status == "in_progress" for section in sections),
        not_started=sum(section.progress.status == "not_started" for section in sections),
        verified=sum(section.progress.verification_status == "verified" for section in sections),
    )


def _node_names(section: dict, capability) -> list[str]:
    names = list(capability.practice_node_names) if capability and capability.practice_node_names else []
    return list(dict.fromkeys([*names, str(section.get("name") or "")]))


def _section_summary(section: dict, capability, counts: dict,
                     evidence: ChapterEvidence, priority: float,
                     progress: ChapterSectionProgress) -> ChapterSectionSummary:
    """把单节资源计数与本人证据组装为章节/课程路线共用的只读摘要。"""
    section_uid = str(section.get("uid") or "")
    section_name = str(section.get("name") or "")
    verification = bool(capability and has_verification_rule(capability.capability_id))
    gaps = []
    if not counts.get("textbook_chunks"):
        gaps.append("textbook_not_visible" if counts.get("textbook_total") else "textbook_missing")
    if not counts.get("practice_questions"):
        gaps.append("practice_not_visible" if counts.get("practice_total") else "practice_missing")
    if not verification:
        gaps.append("verification_missing")
    readiness = TargetReadiness(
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
    )
    return ChapterSectionSummary(
        section_uid=section_uid, section_name=section_name,
        capability_id=capability.capability_id if capability else None,
        readiness=readiness, evidence=evidence, priority=priority, progress=progress,
    )


@dataclass
class CourseDataIndex:
    """整门课路线的一次性批量索引；避免按 47 小节逐节查库。"""

    mastery: dict[str, list[tuple[int, int, float]]]
    wrong: dict[str, int]
    stuck: dict[str, int]
    mistakes: dict[str, int]
    review_total: dict[str, int]
    review_due: dict[str, int]
    plan_pending: dict[str, int]
    visible_paths: list[str]
    total_paths: list[str]
    visible_questions: list[tuple[str, str, str]]
    total_questions: list[tuple[str, str, str]]

    def counts_for(self, section: dict, capability) -> dict:
        section_name = str(section.get("name") or "")
        node_names = set(_node_names(section, capability))

        def visible(question):
            return question[0] in node_names

        def runnable(question):
            return question[2] == "single_choice" and practice_match(question[1], capability)

        textbook_chunks = sum(1 for path in self.visible_paths if section_name in path)
        textbook_total = sum(1 for path in self.total_paths if section_name in path)
        bank_questions = sum(1 for question in self.visible_questions if visible(question))
        bank_total = sum(1 for question in self.total_questions if visible(question))
        practice_questions = sum(
            1 for question in self.visible_questions if visible(question) and runnable(question)
        )
        practice_total = sum(
            1 for question in self.total_questions if visible(question) and runnable(question)
        )
        return {
            "textbook_chunks": textbook_chunks,
            "textbook_total": textbook_total,
            "bank_questions": bank_questions,
            "bank_total": bank_total,
            "practice_questions": practice_questions,
            "practice_total": practice_total,
        }

    def evidence_for(self, section: dict, capability, section_runs: list[RunSnapshot]):
        nodes = _node_names(section, capability)
        mastery_rows = [row for name in nodes for row in self.mastery.get(name, [])]
        answered = sum(row[0] for row in mastery_rows)
        correct = sum(row[1] for row in mastery_rows)
        degree = sum(row[2] for row in mastery_rows) / len(mastery_rows) if mastery_rows else 0.0
        wrong = sum(self.wrong.get(name, 0) for name in nodes)
        stuck = sum(self.stuck.get(name, 0) for name in nodes)
        mistakes = sum(self.mistakes.get(name, 0) for name in nodes)
        review_total = sum(self.review_total.get(name, 0) for name in nodes)
        review_due = sum(self.review_due.get(name, 0) for name in nodes)
        plan_pending = sum(self.plan_pending.get(name, 0) for name in nodes)
        runs = {
            "completed": sum(run.status == "completed" for run in section_runs),
            "active": sum(run.status in ACTIVE_RUN_STATUSES for run in section_runs),
        }
        degree = round(min(max(degree, 0.0), 5.0), 2)
        priority = round((1 - min(degree / 5, 1)) * 2 + int(wrong) * 2
                         + int(stuck) * 3 + int(mistakes) * 2 + int(review_due), 2)
        return ChapterEvidence(
            mastery_degree=degree, answered=answered, correct=correct, wrong_count=int(wrong),
            open_stuck=int(stuck), active_mistakes=int(mistakes),
            review_total=int(review_total), review_due=int(review_due),
            plan_pending=int(plan_pending), runs_completed=int(runs.get("completed", 0)),
            runs_active=int(runs.get("active", 0)),
        ), priority


async def build_course_data_index(db, student: int, course,
                                  include_evidence: bool = True) -> CourseDataIndex:
    """一次读取整门课证据与资源可见性；只读、不写账本。

    `include_evidence=False` 只取教材/题库可见性，供已单独读取证据明细的
    课程学情复用，避免掌握度/错题/卡点/复习重复查询。
    """
    mastery: dict[str, list[tuple[int, int, float]]] = {}
    wrong: dict[str, int] = {}
    stuck: dict[str, int] = {}
    mistakes: dict[str, int] = {}
    review_total: dict[str, int] = {}
    review_due: dict[str, int] = {}
    plan_pending: dict[str, int] = {}
    if include_evidence:
        mastery_rows = (await db.execute(select(
            StudentKnowledgeMastery.kg_node_name,
            StudentKnowledgeMastery.answered_count,
            StudentKnowledgeMastery.correct_count,
            StudentKnowledgeMastery.kg_degree,
        ).where(
            StudentKnowledgeMastery.stu_id == student,
            StudentKnowledgeMastery.course_id == course.course_id,
        ))).all()
        for name, answered, correct, degree in mastery_rows:
            if name:
                mastery.setdefault(str(name), []).append(
                    (int(answered or 0), int(correct or 0), float(degree or 0))
                )

        wrong_rows = (await db.execute(select(
            ExerciseRecord.kg_node_name, func.count(),
        ).where(
            ExerciseRecord.stu_id == student,
            ExerciseRecord.course_id == course.course_id,
            ExerciseRecord.do_isTrue.is_(False),
        ).group_by(ExerciseRecord.kg_node_name))).all()
        wrong = {str(name): int(count) for name, count in wrong_rows if name}

        stuck_rows = (await db.execute(select(
            StuckPoint.kg_node_name, func.count(),
        ).where(
            StuckPoint.stu_id == student, StuckPoint.status == "open",
        ).group_by(StuckPoint.kg_node_name))).all()
        stuck = {str(name): int(count) for name, count in stuck_rows if name}

        mistake_rows = (await db.execute(select(
            MistakePattern.kg_node_name, func.count(),
        ).where(
            MistakePattern.stu_id == student,
            MistakePattern.course_id == course.course_id,
            MistakePattern.status == "active",
        ).group_by(MistakePattern.kg_node_name))).all()
        mistakes = {str(name): int(count) for name, count in mistake_rows if name}

        review_rows = (await db.execute(select(
            ReviewItem.kg_node_name, ReviewItem.due_date,
        ).where(ReviewItem.stu_id == student))).all()
        current = now()
        for name, due_date in review_rows:
            if not name:
                continue
            key = str(name)
            review_total[key] = review_total.get(key, 0) + 1
            if due_date is not None and due_date <= current:
                review_due[key] = review_due.get(key, 0) + 1

        plan_rows = (await db.execute(select(
            PlanItem.kg_node_name, func.count(),
        ).join(LearningPlan, LearningPlan.id == PlanItem.plan_id).where(
            LearningPlan.stu_id == student,
            LearningPlan.course_id == course.course_id,
            LearningPlan.status == "active",
            PlanItem.status == "pending",
        ).group_by(PlanItem.kg_node_name))).all()
        plan_pending = {str(name): int(count) for name, count in plan_rows if name}

    visible_paths = [str(path or "") for path in (await db.execute(select(
        DocumentChunkRow.chunk_metadata["chapter_path"].astext,
    ).where(
        DocumentChunkRow.kg_graph_id == course.kg_id,
        DocumentChunkRow.chunk_metadata["source"].astext.like(TEXTBOOK_SOURCE),
    ))).scalars().all()]
    total_paths = [str(path or "") for path in (await db.execute(text(
        "SELECT metadata->>'chapter_path' FROM document_chunks "
        "WHERE kg_graph_id = :kg_id AND metadata->>'source' LIKE :source"
    ), {"kg_id": course.kg_id, "source": TEXTBOOK_SOURCE})).scalars().all()]

    visible_questions = [
        (str(name or ""), str(description or ""), str(question_type or ""))
        for name, description, question_type in (await db.execute(select(
            Question.kg_node_name, Question.question_description, Question.question_type,
        ).where(
            Question.course_id == course.course_id,
            Question.kg_id == course.kg_id,
        ))).all()
    ]
    total_questions = [
        (str(name or ""), str(description or ""), str(question_type or ""))
        for name, description, question_type in (await db.execute(text(
            "SELECT kg_node_name, question_description, question_type FROM questions "
            "WHERE course_id = :course_id AND kg_id = :kg_id"
        ), {"course_id": course.course_id, "kg_id": course.kg_id})).all()
    ]
    return CourseDataIndex(
        mastery=mastery, wrong=wrong, stuck=stuck, mistakes=mistakes,
        review_total=review_total, review_due=review_due, plan_pending=plan_pending,
        visible_paths=visible_paths, total_paths=total_paths,
        visible_questions=visible_questions, total_questions=total_questions,
    )


def build_course_route(chapters: list[CourseRouteChapter], sections: list[ChapterSectionSummary],
                       minutes_per_session: int, course_id: int, course_name: str) -> CourseRoute:
    """把各章路线聚合为课程路线；全局下一步按阶段优先级排序。"""
    progress = build_progress(sections)
    flat = []
    stage_rank = {"continue": 0, "weak": 1, "new": 2, "verify": 3}
    for chapter_index, chapter in enumerate(chapters):
        for phase in chapter.route.phases:
            for step in phase.steps:
                flat.append((stage_rank.get(phase.phase_id, 9), chapter_index, step.order, chapter, step))
    flat.sort(key=lambda item: item[:3])
    next_step = None
    if flat:
        _, _, _, chapter, step = flat[0]
        next_step = CourseRouteNextStep(
            chapter_uid=chapter.chapter_uid, chapter_name=chapter.chapter_name,
            **step.model_dump(),
        )
    weak_sections = sum(1 for item in flat if item[4].stage == "weak")
    review_due_sections = sum(
        1 for item in flat if item[4].stage == "weak" and item[4].reason == "review_due"
    )
    learner = CourseRouteLearner(
        total_sections=progress.total, in_progress_sections=progress.in_progress,
        weak_sections=weak_sections, review_due_sections=review_due_sections,
        verified_sections=progress.verified,
    )
    total_minutes = sum(chapter.route.total_minutes for chapter in chapters)
    message = (
        f"已汇总 {len(chapters)} 章 {progress.total} 个小节；当前进行中 {progress.in_progress}、"
        f"未开始 {progress.not_started}（其中薄弱 {weak_sections}）、已验证 {progress.verified}。"
    )
    message += (
        f"路线下一步：{next_step.chapter_name} {next_step.section_name}。"
        if next_step else "整门课程没有待推进的小节。"
    )
    return CourseRoute(
        status="resolved", message=message, course_id=course_id, course_name=course_name,
        chapters=chapters, progress=progress, learner=learner,
        total_minutes=total_minutes,
        estimated_sessions=ceil(total_minutes / minutes_per_session) if total_minutes else 0,
        minutes_per_session=minutes_per_session, next_step=next_step,
    )


async def section_learner(db, student: int, course, index, section: dict,
                          capability) -> TargetLearner:
    """目标卡上的单节本人证据；只读，不改变任务或账本。"""
    section_uid = str(section.get("uid") or "")
    runs_by_section = await _load_runs(db, student, course, index)
    section_runs = runs_by_section.get(section_uid, [])
    evidence, priority = await _evidence(db, student, course, section, capability, section_runs)
    progress = section_progress(section_runs, capability)
    return TargetLearner(
        mastery_degree=evidence.mastery_degree, answered=evidence.answered,
        correct=evidence.correct, wrong_count=evidence.wrong_count,
        open_stuck=evidence.open_stuck, active_mistakes=evidence.active_mistakes,
        review_total=evidence.review_total, review_due=evidence.review_due,
        plan_pending=evidence.plan_pending, runs_completed=evidence.runs_completed,
        runs_active=evidence.runs_active, progress_status=progress.status,
        verification_status=progress.verification_status,
        reason=_sequence_reason(progress, evidence), priority=priority,
    )


async def _load_runs(db, student: int, course, index) -> dict[str, list[RunSnapshot]]:
    rows = (await db.execute(select(
        LearningRun.id, LearningRun.scope, LearningRun.status, LearningRun.node_uid,
        LearningRun.node_name, LearningRun.planning_input, LearningRun.updated_at,
    ).where(
        LearningRun.stu_id == student, LearningRun.course_id == course.course_id,
    ))).all()
    result: dict[str, list[RunSnapshot]] = {}
    for row in rows:
        snapshot = RunSnapshot(
            id=str(row.id), scope=str(row.scope or ""), status=str(row.status or ""),
            node_uid=str(row.node_uid or ""), node_name=str(row.node_name or ""),
            planning_input=row.planning_input, updated_at=row.updated_at,
        )
        section_uid = run_section_uid(index, snapshot)
        if section_uid:
            result.setdefault(section_uid, []).append(snapshot)
    return result


async def _evidence(db, student: int, course, section: dict, capability,
                    section_runs: list[RunSnapshot]) -> tuple[ChapterEvidence, float]:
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
    runs = {
        "completed": sum(run.status == "completed" for run in section_runs),
        "active": sum(run.status in ACTIVE_RUN_STATUSES for run in section_runs),
    }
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
        runs_by_section = await _load_runs(db, student, course, index)
        result = []
        for section in sections:
            section_uid = str(section.get("uid") or "")
            section_name = str(section.get("name") or "")
            capability = capability_for_section(section_name)
            counts = await LearningTargetService()._counts(db, course, section, section, capability)
            section_runs = runs_by_section.get(section_uid, [])
            evidence, priority = await _evidence(db, student, course, section, capability, section_runs)
            result.append(_section_summary(
                section, capability, counts, evidence, priority,
                section_progress(section_runs, capability),
            ))
        sequence = build_sequence(result)
        progress = build_progress(result)
        route = build_route(result, sequence, data.minutes_per_session)
        return ChapterSummary(
            status="resolved",
            message=f"已汇总 {chapter.get('name')}：{len(result)} 个小节。",
            chapter_uid=str(chapter.get("uid") or ""), chapter_name=str(chapter.get("name") or ""),
            sections=result, progress=progress, sequence=sequence, route=route,
            next_section_uid=sequence[0].section_uid if sequence else None,
        )

    async def course_route(self, db, student: int, data: CourseRouteRequest) -> CourseRoute:
        """整门课只读路线：一次加载图与批量证据，聚合各章路线。"""
        course = await LearningRunService()._course(db, student, data.course_id)
        try:
            _, graph_data, _ = await load_scope(db, course.course_id)
        except RuntimeError:
            raise HTTPException(503, "课程图谱暂不可用，稍后重试") from None
        index = build_index(graph_data)
        chapters = _chapter_rows(index)
        if not chapters:
            return CourseRoute(
                status="rejected", message="课程图谱中没有可安排的章节。",
                course_id=course.course_id, course_name=course.course_name,
                minutes_per_session=data.minutes_per_session,
            )
        if data.chapter_uids:
            ordered = []
            seen = set()
            by_uid = {str(row[2].get("uid") or ""): row for row in chapters}
            for raw in data.chapter_uids:
                uid = raw.strip()
                if not uid:
                    continue
                if len(uid) > 160:
                    raise HTTPException(422, "章节 UID 超出字段长度")
                if uid in seen:
                    continue
                seen.add(uid)
                row = by_uid.get(uid)
                if row is None:
                    raise HTTPException(409, "部分章节不在当前课程或身份已变化")
                ordered.append(row)
            if not ordered:
                raise HTTPException(422, "章节 UID 不能为空")
            chapters = ordered

        runs_by_section = await _load_runs(db, student, course, index)
        data_index = await build_course_data_index(db, student, course)
        chapter_routes: list[CourseRouteChapter] = []
        all_sections: list[ChapterSectionSummary] = []
        for _, _, chapter in chapters:
            sections = sections_for_chapter(index, chapter)
            result = []
            for section in sections:
                section_uid = str(section.get("uid") or "")
                capability = capability_for_section(str(section.get("name") or ""))
                counts = data_index.counts_for(section, capability)
                section_runs = runs_by_section.get(section_uid, [])
                evidence, priority = data_index.evidence_for(section, capability, section_runs)
                result.append(_section_summary(
                    section, capability, counts, evidence, priority,
                    section_progress(section_runs, capability),
                ))
            sequence = build_sequence(result)
            progress = build_progress(result)
            route = build_route(result, sequence, data.minutes_per_session)
            pending = sum(len(phase.steps) for phase in route.phases)
            message = (
                f"本章还有 {pending} 个小节待推进。" if pending
                else "本章已完成独立验证，暂无可安排的小节。"
            )
            chapter_routes.append(CourseRouteChapter(
                chapter_uid=str(chapter.get("uid") or ""),
                chapter_name=str(chapter.get("name") or ""),
                progress=progress, route=route, message=message,
            ))
            all_sections.extend(result)
        return build_course_route(
            chapter_routes, all_sections, data.minutes_per_session,
            course.course_id, course.course_name,
        )
