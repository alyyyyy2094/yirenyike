"""通用任务的可见教材、题库/规则资源快照与确定性安排。"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import select

from app.core.account_scope import visible
from app.models.consolidation import ReviewItem
from app.services.consolidation_service import LEARNING_RECALL, METHOD_RECALL
from app.models.document_chunk import DocumentChunkRow
from app.models.learning_run import (LearningActivity, LearningAttempt, LearningCatalog, LearningDiagnosis, LearningDiscussionTurn,
                                     LearningExposure, LearningResource, LearningRun)
from app.models.question import Question
from app.schemas.learning_goal import GoalCapabilityStep, GoalMaterialAnchor
from app.schemas.learning_target import TargetCandidate
from app.services.learning_capabilities import CAPABILITIES, capability_for_id, practice_match
from app.services.learning_catalog import resource_version
from app.services.learning_checkpoint_coaching import (
    CAPABILITY_METHODS, adapt_quick_partition_practice, checkpoint_method, checkpoint_shape, focused_check,
)
from app.services.learning_external_exercises import (
    adapt_bfs_exercise, adapt_hash_exercise, adapt_queue_exercise, adapt_tree_exercise, exercise_reference,
)
from app.services.learning_exercise_features import preferred_verification_case
from app.services.learning_focus_guides import STUDY_ATTEMPT_RULES, study_points, study_review_topic, study_track
from app.services.learning_goal_focus import METHOD_NAMES
from app.services.learning_quick_partition_checks import FORMS as QUICK_CHECK_FORMS, boundary_instance, verification_content
from app.services.learning_two_evidence import evidence_family, evidence_of, form_key, plan_forms
from app.services.learning_topics import policy_for
from app.services.learning_verification_rules import (
    VerificationInstance,
    checkpoint_structure,
    exposed_checkpoint_structure,
    generate_variants,
    has_verification_rule,
    instance_content,
    method_rule_id,
    rule_meta,
)

ALLOWED_CAPABILITY_IDS = frozenset(
    item.capability_id
    for item in CAPABILITIES
    if item.reviewed and item.verification_rule and has_verification_rule(item.capability_id)
)
TEXTBOOK_SOURCE = "%数据结构教材.md"
METHOD_PARAGRAPHS = {
    "bfs": re.compile(r"\*\*广度优先搜索\*\*"),
    "dfs": re.compile(r"\*\*深度优先搜索\*\*"),
    "floyd": re.compile(r"\*\*多源最短路径[—\s-]*Floyd", re.I),
    "dijkstra": re.compile(r"\*\*单源最短路径[—\s-]*Dijkstra", re.I),
}
METHOD_BOUNDARY = re.compile(
    r"\n\s*\n|非连通图的遍历[:：]|无权图的单源最短路径|### "
    r"|\*\*(?:广度优先搜索|深度优先搜索)\*\*"
    r"|\*\*(?:多源|单源)最短路径[—\s-]*(?:Dijkstra|Floyd)", re.I
)


@dataclass
class GeneralPlan:
    resources: list[LearningResource]
    policy: dict
    proposal: dict
    planning_input: dict


@dataclass(frozen=True)
class ConfirmedInputs:
    reading: list[tuple[DocumentChunkRow, str]]
    variants: list[VerificationInstance]
    materials: tuple[tuple[GoalMaterialAnchor, list[tuple[DocumentChunkRow, str]]], ...] = ()
    focus_capability_id: str | None = None


def general_policy(capability, has_practice: bool, has_verification: bool = False,
                   reading_count: int = 1, practice_count: int = 1, *, reading_only: bool = False) -> dict:
    prefix = ["learn"] * max(1, reading_count)
    if has_practice:
        prefix += ["practice"] * max(1, practice_count)
    required = 2 if has_verification else 0
    if has_verification:
        completion = (
            "完成本次阅读" + ("和练习" if has_practice else "") +
            "，并独立答对两道结构不同、未使用帮助的验证题；本次按独立验证完成。"
        )
    elif reading_only:
        completion = "按确认范围完成阅读，本次不计独立通过。"
    else:
        completion = (
            "完成本次阅读" + ("和练习" if has_practice else "") +
            "即可；独立验证规则尚未接入，本次不判定独立验证通过。"
        )
    return {
        "revision": f"general:{capability.capability_id}:{capability.version}"
                    + (":verify-v1" if has_verification else ""),
        "prefix_modes": prefix,
        "required_distinct_new_variants": required,
        "variant_label": "规则变式",
        "require_unassisted": True,
        "completion_mode": "verified" if has_verification else "learned",
        "verification_available": has_verification,
        "completion_description": completion,
        "capability_id": capability.capability_id,
    }


def build_general_proposal(resources: list[LearningResource], goal: str, scope: str, policy: dict) -> dict:
    activities = [
        {
            "suggestion_id": f"general:{policy['capability_id']}:{index}",
            "candidate_id": resource.id,
            "resource_version": resource.version,
            "mode": resource.modes[0],
        }
        for index, resource in enumerate(resources)
    ]
    return {
        "decision_id": str(uuid4()),
        "goal_summary": goal,
        "status": "proposed",
        "engine": "deterministic",
        "scope": scope,
        "schema_version": "learning-general.v0.1",
        "completion_policy": policy,
        "activities": activities,
    }


def _planning_input(candidate: TargetCandidate, goal: str, minutes: int | None, policy: dict) -> dict:
    return {
        "model_input": {"schema_version": "learning-general.v0.1"},
        "context": {
            "trace_id": str(uuid4()),
            "completion_policy": policy,
            "budget": {"model_requests": 0, "tool_calls": 0},
        },
        "goal": {"text": goal, "scope": f"node:{candidate.node_uid}",
                 "scope_confirmed": True, "time_budget_minutes": minutes},
        "target": {
            "capability_id": candidate.capability_id,
            "node_uid": candidate.node_uid,
            "node_name": candidate.node_name,
            "section_uid": candidate.section_uid,
            "section_name": candidate.section_name,
            "action": candidate.action,
            "method": candidate.method,
        },
    }


async def _upsert_resource(db, *, course, scope: str, code: str, title: str, kind: str,
                           content: dict, modes: list[str], difficulty: int | None,
                           minutes: int, review_source: str) -> LearningResource:
    if len(code) > 80 or len(title) > 255 or len(scope) > 80:
        raise HTTPException(500, "通用资源标识超出字段长度")
    row = (await db.execute(
        select(LearningResource).where(
            LearningResource.course_id == course.course_id,
            LearningResource.code == code,
        )
    )).scalars().first()
    if row is not None and row.scope != scope:
        code = f"{code[:68]}:{sha256(scope.encode()).hexdigest()[:11]}"
        row = (await db.execute(select(LearningResource).where(
            LearningResource.course_id == course.course_id, LearningResource.code == code,
        ))).scalars().first()
    if row is None:
        row = LearningResource(
            id=str(uuid5(NAMESPACE_URL, f"general:{course.course_id}:{scope}:{code}")),
            course_id=course.course_id, code=code, scope=scope,
        )
        db.add(row)
    else:
        # 标题只用于展示；保留既有标题，避免仅因去内部哈希让旧任务绑定版本失效。
        title = row.title
    row.title, row.kind, row.content, row.modes = title, kind, content, modes
    row.tree_shape_id, row.difficulty, row.estimated_minutes = None, difficulty, minutes
    row.reviewed, row.review_source = True, review_source
    row.version = resource_version(row)
    await db.flush()
    return row


async def textbook_rows(db, course, student: int, section_name: str, method: str = "", *, excerpt: str | None = None) -> list:
    """按可见性、小节和教材中的具体方法段落筛选。"""
    chunks = (await db.execute(
        select(DocumentChunkRow).where(
            DocumentChunkRow.kg_graph_id == course.kg_id,
            visible(DocumentChunkRow, student),
            DocumentChunkRow.chunk_metadata["source"].astext.like(TEXTBOOK_SOURCE),
            DocumentChunkRow.chunk_metadata["chapter_path"].astext.like(f"%{section_name}%"),
        ).order_by(DocumentChunkRow.id).execution_options(populate_existing=True)
    )).scalars().all()
    from app.services.learning_goal_capabilities import select_excerpt
    rows = [(chunk, body) for chunk in chunks if (body := select_excerpt(chunk.chunk_text or "", excerpt)
            if excerpt is not None else reading_excerpt(chunk.chunk_text or "", method))]
    # 重叠切片优先用更完整的同方法段落，保留原切片身份用于重核。
    return sorted(rows, key=lambda row: -len(row[1])) if method else rows


def reading_excerpt(text: str, method: str = "") -> str:
    if not method:
        return text if text.strip() else ""
    if method.startswith("doubly_"):
        has_insert, has_delete = "插入" in text, "删除" in text
        matches = ((method == "doubly_insert" or has_delete)
                   and (method == "doubly_delete" or has_insert))
        return text if matches else ""
    pattern = METHOD_PARAGRAPHS.get(method)
    if pattern is None:
        # 新方法规则尚未配置专门段落标记时，先用本节完整可见教材，避免误判为缺教材。
        return text if text.strip() else ""
    marker = pattern.search(text)
    if marker is None:
        return ""
    end = METHOD_BOUNDARY.search(text, marker.end())
    excerpt = text[marker.start():end.start() if end else len(text)].strip()
    # 切片末尾如果截在句中，只保留完整句；纯标题不视为匹配教材。
    last_sentence = max(excerpt.rfind("。"), excerpt.rfind("！"), excerpt.rfind("？"))
    return excerpt[:last_sentence + 1] if last_sentence >= 0 else ""


def _format_reading_text(text: str) -> str:
    """整理教材里的紧贴列表和多余空行，让 Markdown 正常分段。"""
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"：(\d+\.\s)", r"：\n\n\1", text)
    text = re.sub(r"：(- )", r"：\n\n\1", text)
    text = re.sub(r"([^\n])\n(- )", r"\1\n\n\2", text)
    return text.strip()


def _clean_textbook_body(text: str, section_name: str) -> str:
    """去掉切片开头重复的小节标题；教材切片常把标题和正文连在同一行。"""
    text = (text or "").strip()
    if not text:
        return ""
    heading = re.match(r"^#{1,6}\s*", text)
    if heading:
        text = text[heading.end():].lstrip()
        if text.startswith(section_name):
            text = text[len(section_name):].lstrip()
    elif text.startswith(section_name):
        text = text[len(section_name):].lstrip()
    return _format_reading_text(text)


def _overlap_size(left: str, right: str, minimum: int = 12) -> int:
    """教材切片是重叠窗口；返回相邻正文的最长后缀/前缀重叠。"""
    for size in range(min(len(left), len(right)), minimum - 1, -1):
        if left[-size:] == right[:size]:
            return size
    return 0


def _merge_textbook_bodies(rows, section_name: str) -> str:
    """合并同一小节的重叠切片，避免阅读活动出现重复段落。"""
    bodies = [_clean_textbook_body(body, section_name) for _, body in rows]
    merged = ""
    for body in bodies:
        if not body:
            continue
        if not merged:
            merged = body
            continue
        overlap = _overlap_size(merged, body)
        merged += body[overlap:] if overlap else f"\n\n{body}"
    merged = _format_reading_text(merged)
    return f"## {section_name}\n\n{merged}" if merged else ""


async def _reading_resources(db, course, student: int, candidate: TargetCandidate, limit: int,
                             method: str = "", *, prepared: ConfirmedInputs | None = None) -> list[LearningResource]:
    section_name = (candidate.section_name or "").strip()
    if not section_name:
        raise HTTPException(409, "目标小节不明确，不能准备通用阅读材料")
    usable = (prepared.reading if prepared else
              await textbook_rows(db, course, student, section_name, method))[:max(1, limit)]
    if not usable:
        raise HTTPException(409, "本小节教材当前不可见或缺失，暂不能开始通用任务")
    if method:
        chunk, body = usable[0]
        content = {
            "body": _clean_textbook_body(body, section_name),
            "source": {
                "kind": "textbook_chunk",
                "chunk_id": chunk.id,
                "chapter_path": (chunk.chunk_metadata or {}).get("chapter_path"),
            },
            "method": method,
        }
        return [await _upsert_resource(
            db, course=course, scope=f"node:{candidate.node_uid}",
            # v2 使用清洗后的正文；保留 v1 资源给已绑定旧任务，避免仅因排版更新使旧任务失效。
            code=f"general:{candidate.capability_id}:textbook:v2:{chunk.id}",
            title=f"{section_name} · 教材", kind="material", content=content,
            modes=["learn"], difficulty=None, minutes=4, review_source="general-textbook-v1",
        )]
    chunk_ids = [chunk.id for chunk, _ in usable]
    digest = sha256(",".join(str(value) for value in chunk_ids).encode("utf-8")).hexdigest()[:12]
    content = {
        "body": _merge_textbook_bodies(usable, section_name),
        "source": {
            "kind": "textbook_chunk",
            "chunk_id": chunk_ids[0],
            "chunk_ids": chunk_ids,
            "chapter_path": (usable[0][0].chunk_metadata or {}).get("chapter_path"),
        },
    }
    return [await _upsert_resource(
        db, course=course, scope=f"node:{candidate.node_uid}",
        code=f"general:{candidate.capability_id}:textbook:merged:{digest}",
        title=f"{section_name} · 教材", kind="material", content=content,
        modes=["learn"], difficulty=None, minutes=8, review_source="general-textbook-v1",
    )]


async def _practice_resources(db, course, candidate: TargetCandidate, capability,
                              limit: int) -> list[LearningResource]:
    if limit <= 0:
        return []
    node_names = list(capability.practice_node_names) or [candidate.node_name]
    rows = (await db.execute(
        select(Question).where(
            Question.course_id == course.course_id,
            Question.kg_id == course.kg_id,
            Question.kg_node_name.in_(node_names),
            Question.question_type == "single_choice",
        ).order_by(Question.question_id).execution_options(populate_existing=True)
    )).scalars().all()
    questions = [row for row in rows if practice_match(row.question_description, capability)][:limit]
    result = []
    for question in questions:
        content = {
            "question_description": question.question_description,
            "question_options": question.question_options,
            "question_answer": question.question_answer,
            "question_type": question.question_type,
            "question_explanation": question.question_explanation or "",
            "hint": question.question_explanation or "先回忆规则，再作答。",
        }
        result.append(await _upsert_resource(
            db, course=course, scope=f"node:{candidate.node_uid}",
            code=f"general:{candidate.capability_id}:bank:{question.question_id}",
            title=question.question_description[:80], kind="question", content=content,
            modes=["practice"], difficulty=question.question_difficulty, minutes=3,
            review_source="general-bank-v2026-11-08",
        ))
    return result


async def _rule_resource(db, course, candidate: TargetCandidate, instance,
                         method: str = "", mode: str = "independent_check", *, focus_label: str = "",
                         exercise_form: str = "", quick_check: str = "",
                         evidence_form: str = "", evidence_label: str = "",
                         evidence_slot: int = -1, replacement_key: str = "") -> LearningResource:
    content = verification_content(instance, quick_check) if quick_check else instance_content(instance)
    if mode == "independent_check" and evidence_form:
        content["verification_evidence"] = {
            "form": evidence_form, "label": evidence_label, "slot": evidence_slot,
        }
    suffix = "练习" if mode == "practice" else "验证"
    code = f"general:{candidate.capability_id}:v:{instance.signature}"
    if method:
        content["method"] = method
        if method == "bfs":
            content["hint"] = "从起点入队并标记，每次取队首，将未标记的邻接点按编号升序入队。"
        code += f":{method}:{mode}"
    elif mode == "practice":
        code += ":practice"
    if focus_label:
        code = f"focus:{instance.signature}:{mode}"
    if mode == "independent_check" and evidence_form:
        # 同一变式可能因回退轮换挂到不同证据；把形式纳入资源身份，避免覆盖旧任务。
        prefix = "focus" if focus_label else "general"
        digest = sha256(f"{instance.signature}:{evidence_form}".encode()).hexdigest()[:24]
        code = f"{prefix}:{candidate.capability_id}:e:{digest}"
    if exercise_form:
        adapt_bfs_exercise(instance, content, exercise_form, targeted=mode == "independent_check")
    if instance.capability_id == "queue.circular_counter":
        if mode == "practice":
            adapt_queue_exercise(content)
        elif evidence_form == "ask:count" and exercise_reference("circular_queue"):
            adapt_queue_exercise(content, targeted=True)
    if instance.capability_id == "section.7.4" and mode == "practice":
        adapt_hash_exercise(content)
    if method == "quick_partition" and mode == "practice":
        adapt_quick_partition_practice(content)
    if study_track(instance.capability_id, method) == "tree":
        adapt_tree_exercise(content)
    if content.get("answer_fields") or exercise_form or instance.rule_id in ("queue.circular_counter.v1", "section.4.1.v1"):
        # 结构用于曝光去重；展示与难度也进入资源身份，避免覆盖原任务冻结的题目。
        presentation = sha256(json.dumps([content, instance.difficulty], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]
        code = f"general:{candidate.capability_id}:form:{presentation}:{mode}"
    if replacement_key:
        code = "replacement:" + sha256(f"{replacement_key}:{code}".encode()).hexdigest()[:48]
    return await _upsert_resource(
        db, course=course, scope=f"node:{candidate.node_uid}",
        code=code,
        title=(f"快排划分 · {QUICK_CHECK_FORMS[quick_check]}" if quick_check else
               f"{focus_label or (METHOD_NAMES[method] if method else candidate.action or candidate.capability_id)} · {suffix}"),
        kind="question", content=content, modes=[mode],
        difficulty=instance.difficulty, minutes=3, review_source="general-rule-v1",
    )


async def replacement_rule_resource(db, course, run, failed, form, excluded):
    """用冻结规则补一题，保持原有证据槽位；老静态题没有规则时继续显示缺口。"""
    planning = run.planning_input or {}
    target = planning.get("target") or {}
    source = failed.content.get("source") or {}
    rule_id = source.get("rule_id")
    capability = policy_for(run).get("capability_id") or target.get("capability_id")
    if not target.get("node_uid") or not rule_id or not has_verification_rule(capability):
        return None
    method = planning.get("general_method") or ""
    if method and not method_rule_id(capability, method):
        return None
    skill = planning.get("checkpoint_check_skill")
    family = evidence_family(capability, method)
    source_form = form_key(SimpleNamespace(source=source), family)
    evidence = evidence_of(failed.content) or next(
        (item for item in (planning.get("verification_checks") or {}).get("forms", []) if item["form"] == form),
        {"form": form or "", "label": QUICK_CHECK_FORMS.get(form, ""), "slot": int(form == "bounds")},
    )
    def suitable(instance):
        if instance.rule_id != rule_id:
            return False
        item = boundary_instance(instance) if method == "quick_partition" and form == "bounds" else instance
        facts = item.source["instance"]
        shape = checkpoint_structure(item.source)
        if f"rule:{item.signature}" in excluded or shape and shape in excluded:
            return False
        if skill:
            return focused_check(CAPABILITY_METHODS[capability], facts, skill) is not None
        return (method in ("quick_partition", "bfs") or not source_form
                or form_key(item, family) == source_form)

    if skill and capability not in CAPABILITY_METHODS:
        return None
    replacement_key = f"{run.id}:{failed.id}:{run.version}"
    count = 8 if preferred_verification_case(source, form) else 1
    instances = generate_variants(capability, count, f"replacement:{replacement_key}", method=method or None,
                                  excluded=excluded, suitable=suitable, minimum=0)
    if not instances:
        return None
    instance = max(instances, key=lambda row: preferred_verification_case(row.source, form))
    if skill:
        return await _focused_rule_resource(db, course, run, capability, skill, instance, evidence, replacement_key)
    if method == "quick_partition" and form == "bounds":
        instance = boundary_instance(instance)
    from app.services.learning_goal_capabilities import FOCUS_BY_ID

    focus = FOCUS_BY_ID.get(capability)
    return await _rule_resource(
        db, course, TargetCandidate.model_construct(**target), instance, method, focus_label=focus.label if focus else "",
        quick_check=form if method == "quick_partition" and form in QUICK_CHECK_FORMS else "",
        exercise_form=form if method == "bfs" and form in ("queue_state", "visit_order") else "",
        evidence_form=evidence["form"], evidence_label=evidence["label"], evidence_slot=evidence.get("slot", 0),
        replacement_key=replacement_key,
    )


async def _preferred_study_point(db, course, student: int, candidate: TargetCandidate, track: str) -> str | None:
    same_target = (
        LearningRun.stu_id == student, LearningRun.course_id == course.course_id,
        LearningRun.kg_id == course.kg_id, LearningRun.node_uid == candidate.node_uid,
    )
    if track == "huffman" or track in STUDY_ATTEMPT_RULES:
        source = LearningResource.content["source"]
        same_rule = (source["instance"]["method"].as_string() == "huffman_code" if track == "huffman" else
                     source["rule_id"].as_string() == STUDY_ATTEMPT_RULES[track])
        latest = (await db.execute(
            select(LearningAttempt.answer, LearningAttempt.correct, LearningResource.content)
            .select_from(LearningAttempt)
            .join(LearningRun, LearningRun.id == LearningAttempt.run_id)
            .join(LearningResource, LearningResource.id == LearningAttempt.resource_id)
            .where(*same_target, LearningAttempt.stu_id == student, LearningAttempt.status == "synced",
                   LearningAttempt.resource_version == LearningResource.version, same_rule)
            .order_by(LearningAttempt.submitted_at.desc(), LearningAttempt.id.desc()).limit(1)
        )).one_or_none()
        if latest is not None and latest.correct is False and latest.answer:
            return study_review_topic(latest.content, latest.answer)
        return None

    assessment = LearningDiagnosis.result["assessment"]
    latest = (await db.execute(
        select(assessment).join(LearningRun, LearningRun.id == LearningDiagnosis.run_id)
        .where(*same_target, LearningDiagnosis.stu_id == student,
               LearningDiagnosis.result["teaching"]["schema_version"].as_string() == f"{track}-traversal-teaching.v1",
               assessment["summary"].as_string().is_not(None))
        .order_by(LearningDiagnosis.started_at.desc(), LearningDiagnosis.id.desc()).limit(1)
    )).scalar_one_or_none()
    # 已保存小测和后续诊断都保留逐项结果，使用这个共同字段确定复习顺序。
    missed = {skill["skill_id"] for skill in (latest or {}).get("skills", []) if skill.get("correct") is False}
    if track == "bfs":
        return next((topic for topic in ("queue", "discovery") if f"bfs_{topic}" in missed), None)
    return next((topic for topic in ("tree_order", "tree_trace") if topic in missed), None)


async def confirmed_inputs(db, course, student: int, candidate: TargetCandidate, seed: str, *,
                           method: str, reading_only: bool, capability_step: GoalCapabilityStep | None = None) -> ConfirmedInputs:
    """路线和建任务共用只读预检，复用同批可见教材与未见规则变式。"""
    if candidate.capability_id not in ALLOWED_CAPABILITY_IDS:
        raise HTTPException(409, "该小节缺少已审核的验证规则")
    if await db.get(LearningCatalog, course.course_id) is None:
        raise HTTPException(409, "课程缺少学习目录，不能开始任务")
    if method and not reading_only and not method_rule_id(candidate.capability_id, method):
        raise HTTPException(409, "所选方法没有匹配的验证规则")
    materials = []
    focus_id = None
    if capability_step:
        from app.services.learning_goal_capabilities import FOCUS_BY_ID
        focus = FOCUS_BY_ID.get(capability_step.capability_id)
        if focus:
            if method or focus.sources[0][0] != candidate.section_name.split(" ", 1)[0]:
                raise HTTPException(409, "细目标与任务教材范围不一致")
            if not reading_only:
                focus_id = focus.capability_id
        current_rule = (method_rule_id(candidate.capability_id, method) if method else
                        rule_meta(focus_id or candidate.capability_id)[0])
        if not reading_only and (not capability_step.rule_id or current_rule != capability_step.rule_id):
            raise HTTPException(409, "独立验证规则与确认版本不一致，请重新核对目标")
        for anchor in capability_step.materials:
            rows = await textbook_rows(db, course, student, anchor.section_name, method, excerpt=anchor.excerpt)
            if anchor.role == "primary" and not rows:
                raise HTTPException(409, "缺少本人可见且匹配的主教材")
            if rows:
                materials.append((anchor, rows))
        reading = materials[0][1] if materials else []
    else:
        reading = await textbook_rows(db, course, student, candidate.section_name, method)
    if not reading:
        raise HTTPException(409, "缺少本人可见且匹配的教材")
    if reading_only:
        return ConfirmedInputs(reading, [], tuple(materials))
    seen = await exposed_rule_variants(db, student, course.course_id)
    try:
        needs_rule_practice = method or focus_id or _section_rule_practice(candidate.capability_id, method)
        quick_check = method == "quick_partition"
        variants = generate_variants(focus_id or candidate.capability_id, 8 if quick_check else 12, seed,
                                     method=method or None, excluded=seen,
                                     minimum=5 if quick_check else 3 if needs_rule_practice else 2)
    except ValueError:
        raise HTTPException(409, "缺少足够的未见独立验证变式") from None
    return ConfirmedInputs(reading, variants, tuple(materials), focus_id)


async def _capability_readings(db, course, candidate, prepared: ConfirmedInputs, method: str, limit: int):
    result = []
    for anchor, rows in prepared.materials:
        selected = rows[:limit]
        chunk_ids = [chunk.id for chunk, _ in selected]
        content = {
            "body": _merge_textbook_bodies(selected, anchor.section_name),
            "source": {"kind": "textbook_chunk", "chunk_id": chunk_ids[0], "chunk_ids": chunk_ids,
                       "chapter_path": (selected[0][0].chunk_metadata or {}).get("chapter_path"),
                       "anchor": anchor.model_dump()},
        }
        if method:
            content["method"] = method
        digest = sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:28]
        result.append(await _upsert_resource(
            db, course=course, scope=f"node:{candidate.node_uid}", code=f"goal-reading:{digest}",
            title=f"{anchor.section_name} · {'主教材' if anchor.role == 'primary' else '相关教材'}",
            kind="material", content=content, modes=["learn"], difficulty=None, minutes=4,
            review_source="general-textbook-v1",
        ))
    return result


def _section_rule_practice(capability_id, method):
    return bool(study_track(capability_id, method) or capability_id == "section.7.4")


async def prepare_general(db, course, student: int, candidate: TargetCandidate,
                          goal: str, minutes: int, request_seed: str = "", *,
                          method: str = "", reading_only: bool = False, untimed: bool = False,
                          prepared: ConfirmedInputs | None = None) -> GeneralPlan:
    """为已确认的通用目标准备阅读/练习/验证快照与确定性安排；不调用模型。"""
    if candidate.capability_id not in ALLOWED_CAPABILITY_IDS:
        raise HTTPException(409, "该能力尚未接入通用任务，请先完成审核")
    capability = capability_for_id(candidate.capability_id)
    if capability is None:
        raise HTTPException(409, "能力描述不存在或版本已变化")
    catalog = await db.get(LearningCatalog, course.course_id)
    if catalog is None:
        raise HTTPException(409, "课程缺少学习目录，不能准备通用资源")
    if untimed:
        # 以单节活动上限组织候选；实际安排取决于匹配资料与验收规则。
        reading_limit, practice_limit = 3, 5
    elif minutes < 20:
        reading_limit, practice_limit = 1, 0
    elif minutes < 30:
        reading_limit, practice_limit = 2, 2
    elif minutes < 40:
        reading_limit, practice_limit = 3, 3
    else:
        reading_limit, practice_limit = 3, 5
    if method and not reading_only and not method_rule_id(candidate.capability_id, method):
        raise HTTPException(409, "所选方法没有匹配的验证规则")
    limit = 1 if method else reading_limit
    reading = (await _capability_readings(db, course, candidate, prepared, method, limit)
               if prepared and prepared.materials else
               await _reading_resources(db, course, student, candidate, limit, method, prepared=prepared))
    focus_id = prepared.focus_capability_id if prepared else None
    focus_label = ""
    if focus_id:
        from app.services.learning_goal_capabilities import FOCUS_BY_ID
        focus_label = FOCUS_BY_ID[focus_id].label
    track = study_track(candidate.capability_id, method)
    needs_rule_practice = method or focus_id or _section_rule_practice(candidate.capability_id, method)
    practice = ([] if needs_rule_practice or reading_only else
                await _practice_resources(db, course, candidate, capability, practice_limit))
    verification = not reading_only and has_verification_rule(candidate.capability_id)
    external_bfs = track == "bfs"
    study_focus = await _preferred_study_point(db, course, student, candidate, track) if track else None

    rule_resources: list[LearningResource] = []
    practice_reserve: LearningResource | None = None
    selected_checks: list[LearningResource] = []
    verification_forms: list[dict] = []
    fallback_reason = ""
    if verification:
        seed = request_seed or "dry-run"
        practice_form = ("queue_state" if study_focus == "queue" else "next_vertex") if external_bfs else ""
        seen_variants = await exposed_rule_variants(db, student, course.course_id)
        variants = list(prepared.variants) if prepared else generate_variants(
            candidate.capability_id, 8 if method == "quick_partition" else 12,
            f"{course.course_id}:{candidate.node_uid}:{seed}",
            method=method or None, excluded=seen_variants,
        )
        # 仅在留足两道结构不同的验证题时补上首练。已确认只阅读的任务不进入此分支。
        if untimed and not practice and len(variants) >= 3:
            needs_rule_practice = True
        if practice or needs_rule_practice:
            excluded = seen_variants.copy()
            excluded.update(item.signature for item in variants)
            excluded.update(shape for item in variants
                            if (shape := checkpoint_structure(item.source, include_quick=False)))
            try:
                reserve = generate_variants(focus_id or candidate.capability_id, 1, f"{course.course_id}:{candidate.node_uid}:{seed}:practice",
                                            method=method or None, excluded=excluded)[0]
            except ValueError:
                reserve = None
            if reserve:
                practice_reserve = await _rule_resource(
                    db, course, candidate, reserve, method, "practice", focus_label=focus_label,
                    exercise_form=practice_form,
                )
        if needs_rule_practice:
            practice = [await _rule_resource(
                db, course, candidate, variants.pop(0), method, "practice", focus_label=focus_label,
                exercise_form=practice_form,
            )]
        forms, assignments, fallback_reason = plan_forms(variants, candidate.capability_id, method)
        if not forms:
            raise HTTPException(409, "没有足够的未见验证变式，无法组成两项证据")
        for index, item in enumerate(variants):
            form, label = assignments[index]
            if method == "quick_partition":
                rule_resources.append(await _rule_resource(
                    db, course, candidate, boundary_instance(item) if form == "bounds" else item,
                    method, quick_check=form, evidence_form=form, evidence_label=label,
                    evidence_slot=index % len(forms),
                ))
            else:
                rule_resources.append(await _rule_resource(
                    db, course, candidate, item, method, focus_label=focus_label,
                    exercise_form=(form if method == "bfs" else ""),
                    evidence_form=form, evidence_label=label, evidence_slot=index % len(forms),
                ))
        exposed = set((await db.execute(
            select(LearningExposure.resource_id).where(
                LearningExposure.stu_id == student,
                LearningExposure.resource_id.in_([row.id for row in rule_resources]),
            )
        )).scalars().all())
        unseen = [row for row in rule_resources if row.id not in exposed
                  and row.content.get("variant_id") not in seen_variants
                  and not exposed_checkpoint_structure(row.content.get("source"), seen_variants)]
        if len(unseen) < len(forms):
            raise HTTPException(409, "没有足够的未见验证变式，请更换目标或稍后再试")
        from app.services.learning_skill_diagnostics import open_diagnostics, resource_skill

        diagnostic_targets = {entry["skill_id"] for entry in await open_diagnostics(db, student, course.course_id)
                              if entry["status"] == "observed"}
        for item in forms:
            form = item["form"]
            candidates = [row for row in unseen if (evidence_of(row.content) or {}).get("form") == form]
            def rank(row):
                skill = resource_skill(row.content, focus_id or candidate.capability_id, method)
                return (bool(skill and skill.id in diagnostic_targets),
                        preferred_verification_case(row.content["source"], form))

            resource = max(candidates, key=rank, default=None)
            if resource is None:
                raise HTTPException(409, f"缺少「{item['label']}」的未见验证题")
            selected_checks.append(resource)
        if len({row.id for row in selected_checks}) < len(forms):
            raise HTTPException(409, "两项证据需要不同的未见验证题")
        verification_forms = forms

    resources = [*reading, *practice, *rule_resources] + ([practice_reserve] if practice_reserve else [])
    proposal_resources = [*reading, *practice, *selected_checks]
    policy = general_policy(
        capability, bool(practice), verification,
        reading_count=len(reading), practice_count=len(practice), reading_only=reading_only,
    )
    if focus_id:
        policy["capability_id"] = focus_id
        policy["revision"] = f"general:{focus_id}:{rule_meta(focus_id)[0]}"
    scope = f"node:{candidate.node_uid}"
    proposal = build_general_proposal(proposal_resources, goal, scope, policy)
    planning_input = _planning_input(candidate, goal, None if untimed else minutes, policy)
    if method:
        planning_input["general_method"] = method
    if verification_forms:
        planning_input["verification_checks"] = {"forms": verification_forms}
        if fallback_reason:
            planning_input["verification_checks"]["fallback_reason"] = fallback_reason
    if method == "quick_partition" and selected_checks:
        planning_input["quick_partition_checks"] = True
    if practice_reserve:
        planning_input["practice_reserve_id"] = practice_reserve.id
    if track:
        planning_input["study_points"] = study_points(track, study_focus)
    return GeneralPlan(
        resources=resources,
        policy=policy,
        proposal=proposal,
        planning_input=planning_input,
    )


async def reserved_verification_variants(db, student: int, course_id: int, *, include_pilot_shapes: bool = False) -> set[str]:
    """开放带练避开已编入本人未结束任务的独立题。"""
    from app.services.learning_chapter_service import ACTIVE_RUN_STATUSES

    rows = (await db.scalars(select(LearningResource.content)
        .join(LearningActivity, LearningActivity.resource_id == LearningResource.id)
        .join(LearningRun, LearningRun.id == LearningActivity.run_id)
        .where(LearningRun.stu_id == student, LearningRun.course_id == course_id,
               LearningRun.status.in_(ACTIVE_RUN_STATUSES),
               LearningActivity.mode == "independent_check"))).all()
    variants = {value for content in rows if (value := (content or {}).get("variant_id"))}
    variants.update(_pilot_shapes(rows, include_quick=include_pilot_shapes))
    return variants


def _pilot_shapes(contents, *, include_quick: bool) -> set[str]:
    return {shape for content in contents
            if (shape := checkpoint_structure((content or {}).get("source"), include_quick=include_quick))}


async def exposed_rule_variants(db, student: int, course_id: int, *, except_activity: str = "",
                                include_pilot_shapes: bool = False) -> set[str]:
    from app.services.learning_preview_exposure import preview_variant_signatures

    rows = (await db.execute(select(LearningResource.content)
        .join(LearningExposure, LearningExposure.resource_id == LearningResource.id)
        .where(LearningExposure.stu_id == student, LearningExposure.activity_id != except_activity,
               LearningResource.course_id == course_id))).scalars()
    contents = list(rows)
    seen = {value for content in contents if (value := (content or {}).get("variant_id"))}
    seen.update(_pilot_shapes(contents, include_quick=include_pilot_shapes))
    recalls = (await db.execute(select(ReviewItem.card_meta["seen"]).where(
        ReviewItem.stu_id == student, ReviewItem.target_type == "card",
        ReviewItem.card_meta["kind"].as_string().in_((LEARNING_RECALL, METHOD_RECALL)),
        ReviewItem.card_meta["course_id"].as_integer() == course_id,
    ))).scalars()
    for values in recalls:
        seen.update(values or [])
    preview_variant = LearningDiscussionTurn.result["_practice"]["variant_id"].as_string()
    previews = await db.scalars(select(preview_variant).where(
        LearningDiscussionTurn.stu_id == student,
        LearningDiscussionTurn.course_id == course_id,
        preview_variant.is_not(None),
    ))
    seen.update(previews)
    seen.update(await preview_variant_signatures(db, student, course_id))
    return seen


async def focused_verification_resources(db, course, run, capability_id, skill, count, reserve,
                                           forms: list[tuple[str, str]] | None = None):
    """在学生确认补练时冻结同一检查点的新实例，保留额外的独立换题资源。"""
    student, course_id = run.stu_id, run.course_id
    method = CAPABILITY_METHODS[capability_id]
    exposed = (await db.execute(select(LearningResource.content)
        .join(LearningExposure, LearningExposure.resource_id == LearningResource.id)
        .where(LearningExposure.stu_id == student, LearningResource.course_id == course_id))).scalars().all()
    shapes = {checkpoint_shape(method, content["source"]["instance"]) for content in exposed
              if checkpoint_method(content) == method}
    if checkpoint_method(reserve.content) == method:
        shapes.add(checkpoint_shape(method, reserve.content["source"]["instance"]))
    seen = await exposed_rule_variants(db, student, course_id)

    def suitable(instance):
        data = instance.source["instance"]
        shape = checkpoint_shape(method, data)
        if shape in shapes or focused_check(method, data, skill) is None:
            return False
        shapes.add(shape)
        return True

    try:
        instances = generate_variants(capability_id, count + 2, f"checkpoint:{run.id}:{skill}",
                                      excluded=seen, minimum=count, suitable=suitable)
    except ValueError:
        return []
    resources = []
    for index, instance in enumerate(instances):
        evidence = None
        if forms:
            form, form_label = forms[index % len(forms)]
            evidence = {"form": form, "label": form_label, "slot": index % len(forms)}
        resources.append(await _focused_rule_resource(db, course, run, capability_id, skill, instance, evidence))
    return resources


async def _focused_rule_resource(db, course, run, capability, skill, instance, evidence, replacement_key=""):
    question, label, answer, hint = focused_check(CAPABILITY_METHODS[capability], instance.source["instance"], skill)
    content = instance_content(instance)
    content.update(question_description=question, question_type="Fill_blanks", question_options={},
                   question_answer=str(answer), question_explanation=f"复算后，{label}是 {answer}。",
                   hint=hint, answer_fields=[label], field_input="integer", checkpoint_skill=skill)
    form_code = ""
    if evidence and evidence["form"]:
        content["verification_evidence"] = evidence
        form_code = ":" + sha256(evidence["form"].encode()).hexdigest()[:4]
    code = f"checkpoint:{capability}:{instance.signature}:{skill}{form_code}"
    if replacement_key:
        code = "replacement:" + sha256(f"{replacement_key}:{code}".encode()).hexdigest()[:48]
    return await _upsert_resource(
        db, course=course, scope=run.scope, code=code,
        title=label + " · 独立验证", kind="question", content=content, modes=["independent_check"],
        difficulty=instance.difficulty, minutes=3, review_source="general-rule-v1",
    )
