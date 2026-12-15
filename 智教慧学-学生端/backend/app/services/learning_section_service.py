"""小节级证据诊断：本人错题、卡点、错题共性、前置能力与受控教材讲解。

只读、零模型；不写学习账本、不改变任务、不把讲解当成已掌握。来源仅限当前
学生可见的教材切片与已审核任务资源。
"""
from __future__ import annotations

from typing import Iterable

from fastapi import HTTPException
from sqlalchemy import or_, select

from app.models.document_chunk import DocumentChunkRow
from app.models.learning import StudentKnowledgeMastery
from app.models.learning_run import LearningActivity, LearningAttempt, LearningResource
from app.models.mistake_pattern import MistakePattern
from app.models.stuck_point import StuckPoint
from app.schemas.learning_chapter import ChapterEvidence
from app.schemas.learning_section import (
    DiagnoseSectionRequest,
    SectionDiagnosis,
    SectionMistakePattern,
    SectionPrerequisite,
    SectionRecentError,
    SectionSource,
    SectionStuckPoint,
    SectionTutoring,
)
from app.services.course_scope import load_scope
from app.services.learning_capabilities import capability_for_section
from app.services.learning_chapter_service import (
    TEXTBOOK_SOURCE,
    _evidence,
    _load_runs,
    section_progress,
)
from app.services.learning_run_service import LearningRunService
from app.services.learning_target_service import (
    SECTION_RE,
    TargetMatch,
    build_index,
    build_resolution,
    direct_sections,
)
from app.services.kg_relations import PREREQ_RELATIONS, is_trusted_prerequisite_edge
from app.services.learning_target_service import LearningTargetService

PASSED_STATUSES = ("graded", "synced")
PREREQUISITE_ORDER = {"weak": 0, "unseen": 1, "ambiguous": 2, "developing": 3, "mastered": 4}


def _text(value, limit: int = 240) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def _options(value) -> list[str]:
    if isinstance(value, dict):
        return [f"{key}. {item}" for key, item in value.items()]
    if isinstance(value, list):
        return [str(item) for item in value]
    return []


def _source(content: dict, resource) -> dict:
    value = dict((content or {}).get("source") or {})
    if getattr(resource, "id", None):
        value.setdefault("resource_id", resource.id)
    if getattr(resource, "code", None):
        value.setdefault("resource_code", resource.code)
    return value


def _error_payload(attempt, activity, resource) -> SectionRecentError:
    content = resource.content or {}
    return SectionRecentError(
        attempt_id=attempt.id, activity_id=activity.id, mode=activity.mode,
        question_description=str(content.get("question_description") or ""),
        question_options=_options(content.get("question_options")),
        student_answer=str(attempt.answer or ""),
        correct_answer=str(content.get("question_answer") or ""),
        assisted=bool(attempt.assisted),
        submitted_at=attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        explanation=str(content.get("question_explanation") or ""),
        method=str(content.get("hint") or ""),
        source=_source(content, resource),
    )


async def _attempt_rows(db, student: int, run_ids: list[str], limit: int, *, wrong_only: bool):
    if not run_ids:
        return []
    query = select(LearningAttempt, LearningActivity, LearningResource).join(
        LearningActivity, LearningAttempt.activity_id == LearningActivity.id,
    ).join(
        LearningResource, LearningActivity.resource_id == LearningResource.id,
    ).where(
        LearningAttempt.stu_id == student,
        LearningAttempt.run_id.in_(run_ids),
        LearningActivity.stu_id == student,
        LearningAttempt.status.in_(PASSED_STATUSES),
        LearningResource.version == LearningAttempt.resource_version,
    )
    if wrong_only:
        query = query.where(LearningAttempt.correct.is_(False))
    rows = (await db.execute(
        query.order_by(LearningAttempt.submitted_at.desc()).limit(limit)
    )).all()
    return [(attempt, activity, resource) for attempt, activity, resource in rows]


def prerequisite_specs(graph_data: dict, index, section: dict) -> list[dict]:
    """从可信“依赖/前提”边取小节前置；只认稳定 UID/直接包含关系。"""
    section_uid = str(section.get("uid") or "")
    nodes = [node for node in graph_data.get("nodes", []) if isinstance(node, dict) and node.get("id")]
    by_id = {str(node["id"]): node for node in nodes}
    targets = set()
    for node in nodes:
        rows = direct_sections(index, node)
        if len(rows) == 1 and str(rows[0].get("uid") or "") == section_uid:
            targets.add(str(node["id"]))
    result: dict[str, dict] = {}
    for edge in graph_data.get("edges", []):
        if not isinstance(edge, dict):
            continue
        if str(edge.get("relationship_name") or "").strip() not in PREREQ_RELATIONS:
            continue
        if not is_trusted_prerequisite_edge(edge):
            continue
        if str(edge.get("target")) not in targets:
            continue
        source = by_id.get(str(edge.get("source")))
        if source is None:
            continue
        name = str(source.get("name") or "").strip()
        if not name:
            continue
        uid = str(source.get("uid") or "").strip() or None
        key = uid or name
        relation = str(edge.get("description") or "").strip()
        if key not in result:
            result[key] = dict(node_uid=uid, node_name=name, relation=relation)
        elif relation and not result[key]["relation"]:
            result[key]["relation"] = relation
    return list(result.values())


def _mastery_entry(mastery: dict, spec: dict):
    keys = []
    if spec.get("node_uid"):
        keys.append(f"uid:{spec['node_uid']}")
    keys.append(f"name:{spec['node_name']}")
    keys.extend([spec.get("node_uid"), spec["node_name"]])
    for key in keys:
        if key and key in mastery:
            return mastery[key]
    return None


def _status_for(degree: float, answered: int) -> str:
    if int(answered or 0) <= 0:
        return "unseen"
    if degree >= 3.5:
        return "mastered"
    if degree >= 2.5:
        return "developing"
    return "weak"


def prerequisites_with_mastery(specs: Iterable[dict], mastery: dict) -> list[SectionPrerequisite]:
    rows = []
    for spec in specs:
        value = _mastery_entry(mastery, spec)
        if isinstance(value, dict):
            status = str(value.get("status") or "")
            degree = float(value.get("degree") or 0.0)
            answered = int(value.get("answered") or 0)
            if status == "ambiguous":
                rows.append(SectionPrerequisite(
                    node_uid=spec.get("node_uid"), node_name=spec["node_name"],
                    mastery_degree=0, answered=0, status="ambiguous",
                    relation=_text(spec.get("relation"), 160),
                ))
                continue
            if status not in {"unseen", "weak", "developing", "mastered"}:
                status = _status_for(degree, answered)
        elif isinstance(value, (tuple, list)) and len(value) >= 2:
            degree, answered = value[0], value[1]
            status = _status_for(float(degree or 0), int(answered or 0))
        else:
            degree, answered, status = 0.0, 0, "unseen"
        degree = round(min(max(float(degree), 0.0), 5.0), 2)
        answered = max(0, int(answered or 0))
        rows.append(SectionPrerequisite(
            node_uid=spec.get("node_uid"), node_name=spec["node_name"],
            mastery_degree=degree, answered=answered, status=status,
            relation=_text(spec.get("relation"), 160),
        ))
    rows.sort(key=lambda row: (PREREQUISITE_ORDER[row.status], row.mastery_degree, row.node_name))
    return rows[:6]


async def _mastery_for(db, student: int, course, specs: Iterable[dict]) -> dict[str, dict]:
    specs = list(specs)
    uids = list(dict.fromkeys(
        str(spec.get("node_uid") or "").strip() for spec in specs if spec.get("node_uid")))
    names = list(dict.fromkeys(
        str(spec.get("node_name") or "").strip() for spec in specs if spec.get("node_name")))
    if not uids and not names:
        return {}
    conditions = []
    if uids:
        conditions.append(StudentKnowledgeMastery.kg_node_uid.in_(uids))
    if names:
        conditions.append(StudentKnowledgeMastery.kg_node_name.in_(names))
    query = select(StudentKnowledgeMastery).where(
        StudentKnowledgeMastery.stu_id == student,
        StudentKnowledgeMastery.course_id == course.course_id,
        *([StudentKnowledgeMastery.kg_id == course.kg_id]
          if getattr(course, "kg_id", None) is not None else []),
        or_(*conditions),
    )
    rows = (await db.execute(query)).scalars().all()
    from app.services.mastery_service import _utcnow, effective_degree
    now = _utcnow()
    by_uid: dict[str, list[dict]] = {}
    by_name: dict[str, list[dict]] = {}
    for row in rows:
        item = {
            "degree": effective_degree(
                row.kg_degree, row.answered_count,
                getattr(row, "last_answered_at", None), now,
            ),
            "answered": int(row.answered_count or 0),
            "last_answered_at": getattr(row, "last_answered_at", None),
        }
        uid = str(row.kg_node_uid or "").strip()
        if uid:
            by_uid.setdefault(uid, []).append(item)
        by_name.setdefault(str(row.kg_node_name or ""), []).append(item)
    result: dict[str, dict] = {}
    for spec in specs:
        uid = str(spec.get("node_uid") or "").strip()
        name = str(spec.get("node_name") or "").strip()
        uid_rows = by_uid.get(uid, []) if uid else []
        if uid and len(uid_rows) == 1:
            result[f"uid:{uid}"] = uid_rows[0]
            continue
        if uid and len(uid_rows) > 1:
            result[f"uid:{uid}"] = {"status": "ambiguous", "candidates": uid_rows}
            continue
        name_rows = by_name.get(name, [])
        if len(name_rows) == 1:
            result[f"name:{name}"] = name_rows[0]
        elif len(name_rows) > 1:
            result[f"name:{name}"] = {"status": "ambiguous", "candidates": name_rows}
    return result


async def _stuck_points(db, student: int, course, nodes: list[str]) -> list[SectionStuckPoint]:
    rows = (await db.execute(select(StuckPoint).where(
        StuckPoint.stu_id == student,
        StuckPoint.status == "open",
        StuckPoint.kg_node_name.in_(nodes),
        or_(StuckPoint.kg_id == course.kg_id, StuckPoint.kg_id.is_(None)),
    ).order_by(StuckPoint.updated_at.desc()).limit(5))).scalars().all()
    return [SectionStuckPoint(id=row.id, node_name=row.kg_node_name, description=row.description,
                              status=row.status) for row in rows]


async def _mistake_patterns(db, student: int, course, nodes: list[str]) -> list[SectionMistakePattern]:
    rows = (await db.execute(select(MistakePattern).where(
        MistakePattern.stu_id == student,
        MistakePattern.course_id == course.course_id,
        MistakePattern.status == "active",
        MistakePattern.kg_node_name.in_(nodes),
    ).order_by(MistakePattern.updated_at.desc()).limit(5))).scalars().all()
    return [SectionMistakePattern(id=row.id, node_name=row.kg_node_name, description=row.description,
                                  suggestion=row.suggestion, status=row.status) for row in rows]


async def _textbook_sources(db, course, section_name: str) -> list[SectionSource]:
    rows = (await db.execute(select(DocumentChunkRow).where(
        DocumentChunkRow.kg_graph_id == course.kg_id,
        DocumentChunkRow.chunk_metadata["source"].astext.like(TEXTBOOK_SOURCE),
        DocumentChunkRow.chunk_metadata["chapter_path"].astext.like(f"%{section_name}%"),
    ).order_by(DocumentChunkRow.id).limit(2))).scalars().all()
    result = []
    for row in rows:
        metadata = row.chunk_metadata or {}
        heading = metadata.get("heading_path") or metadata.get("chapter_path") or section_name
        if isinstance(heading, (list, tuple)):
            title = " / ".join(str(item) for item in heading if str(item).strip())
        else:
            title = str(heading)
        result.append(SectionSource(
            kind="textbook_chunk", id=str(row.id), title=title,
            excerpt=_text(row.chunk_text, 260),
        ))
    return result


async def _personal_sources(db, student: int, course, section_name: str) -> list[SectionSource]:
    """本人上传资料中与本节路径或正文直接匹配的切片；只读、最多 1 条。"""
    rows = (await db.execute(select(DocumentChunkRow).where(
        DocumentChunkRow.kg_graph_id == course.kg_id,
        DocumentChunkRow.owner_id == student,
        or_(
            DocumentChunkRow.chunk_metadata["chapter_path"].astext.like(f"%{section_name}%"),
            DocumentChunkRow.chunk_text.ilike(f"%{section_name}%"),
        ),
    ).order_by(DocumentChunkRow.id.desc()).limit(1))).scalars().all()
    result = []
    for row in rows:
        metadata = row.chunk_metadata or {}
        source_name = str(metadata.get("source") or "我的资料")
        result.append(SectionSource(
            kind="personal_material", id=str(row.id),
            title=f"我的资料 · {source_name}", excerpt=_text(row.chunk_text, 260),
        ))
    return result


def _rule_source(resource: LearningResource | None) -> SectionSource | None:
    if resource is None:
        return None
    content = resource.content or {}
    excerpt = _text(content.get("hint") or content.get("question_explanation"), 240)
    if not excerpt:
        return None
    return SectionSource(kind="rule", id=resource.id, title=resource.title, excerpt=excerpt)


def build_tutoring(*, capability, evidence: ChapterEvidence, progress,
                   recent_errors: list[SectionRecentError],
                   prerequisites: list[SectionPrerequisite],
                   textbooks: list[SectionSource],
                   latest: LearningResource | None,
                   personal: list[SectionSource] | None = None) -> SectionTutoring:
    weak = [row.node_name for row in prerequisites if row.status in ("weak", "unseen")][:3]
    ambiguous = [row.node_name for row in prerequisites if row.status == "ambiguous"][:3]
    parts = []
    if evidence.answered:
        parts.append(f"本节累计作答 {evidence.answered} 次，错题 {evidence.wrong_count} 道")
    else:
        parts.append("本节还没有本人作答记录")
    if recent_errors:
        parts.append(f"最近 {len(recent_errors)} 道错题可对照规则")
    if weak:
        parts.append("前置能力还需补：" + "、".join(weak))
    if ambiguous:
        parts.append("前置身份待核对：" + "、".join(ambiguous))
    if progress.verification_status == "verified":
        parts.append("独立验证已通过")
    elif progress.status == "in_progress":
        parts.append("当前有进行中的任务")
    if not textbooks and not personal:
        parts.append("当前账号没有可见教材片段")
    if recent_errors:
        next_action = "review_rule"
    elif progress.verification_status == "verified":
        next_action = "verified"
    elif evidence.answered or progress.status == "in_progress":
        next_action = "practice_more"
    else:
        next_action = "start_task"
    explanation = ""
    if latest is not None:
        explanation = str((latest.content or {}).get("question_explanation") or "")
    if not explanation and recent_errors:
        explanation = recent_errors[0].explanation
    return SectionTutoring(
        summary="；".join(parts) + "。",
        method=capability.method if capability else "",
        rule_explanation=explanation,
        textbook_excerpt=textbooks[0].excerpt if textbooks else "",
        next_action=next_action,
        sources=[*textbooks, *(personal or []), *([source] if (source := _rule_source(latest)) else [])],
    )


class LearningSectionService:
    """小节诊断入口；外部只读，不创建任务或资源。"""

    async def diagnose(self, db, student: int, data: DiagnoseSectionRequest) -> SectionDiagnosis:
        course = await LearningRunService()._course(db, student, data.course_id)
        try:
            _, graph_data, _ = await load_scope(db, course.course_id)
        except RuntimeError:
            raise HTTPException(503, "课程图谱暂不可用，稍后重试") from None
        index = build_index(graph_data)
        node = index.nodes_by_uid.get(data.section_uid)
        section = index.sections.get(str(node.get("name") or "")) if node is not None else None
        if section is None or not SECTION_RE.match(str(section.get("name") or "")):
            return SectionDiagnosis(
                status="rejected", message="小节 UID 不在八章 47 小节结构中，不能诊断。",
                section_uid=data.section_uid, section_name="",
            )
        section_uid = str(section.get("uid") or "")
        section_name = str(section.get("name") or "")
        capability = capability_for_section(section_name)
        if capability is None:
            return SectionDiagnosis(
                status="rejected", message="该小节还没有审核能力描述，暂不能诊断。",
                section_uid=section_uid, section_name=section_name,
            )
        counts = await LearningTargetService()._counts(
            db, course, section, section, capability, index,
        )
        resolution = build_resolution(
            TargetMatch("resolved", "", node=section, section=section, capability=capability), counts
        )
        readiness = resolution.candidates[0].readiness if resolution.candidates else None
        runs_by_section = await _load_runs(db, student, course, index)
        section_runs = runs_by_section.get(section_uid, [])
        evidence, priority = await _evidence(db, student, course, section, capability, section_runs)
        progress = section_progress(section_runs, capability)
        run_ids = [run.id for run in section_runs]
        errors = await _attempt_rows(db, student, run_ids, data.limit, wrong_only=True)
        latest_rows = await _attempt_rows(db, student, run_ids, 1, wrong_only=False)
        latest_resource = latest_rows[0][2] if latest_rows else None
        nodes = list(dict.fromkeys([*(capability.practice_node_names or ()), section_name]))
        stuck = await _stuck_points(db, student, course, nodes)
        mistakes = await _mistake_patterns(db, student, course, nodes)
        specs = prerequisite_specs(graph_data, index, section)
        mastery = await _mastery_for(db, student, course, specs)
        prerequisites = prerequisites_with_mastery(specs, mastery)
        textbooks = await _textbook_sources(db, course, section_name)
        personal = await _personal_sources(db, student, course, section_name)
        recent_errors = [_error_payload(*row) for row in errors]
        tutoring = build_tutoring(
            capability=capability, evidence=evidence, progress=progress,
            recent_errors=recent_errors, prerequisites=prerequisites,
            textbooks=textbooks, latest=latest_resource, personal=personal,
        )
        return SectionDiagnosis(
            status="resolved",
            message=f"已汇总 {section_name} 的本人证据；诊断只读，不改变掌握度或任务。",
            section_uid=section_uid, section_name=section_name,
            capability_id=capability.capability_id,
            readiness=readiness, evidence=evidence, progress=progress, priority=priority,
            recent_errors=recent_errors, stuck_points=stuck, mistake_patterns=mistakes,
            prerequisites=prerequisites, tutoring=tutoring,
        )
