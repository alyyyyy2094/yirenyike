"""全章节通用任务的资源快照与确定性安排（Phase 2）。

只对三个已审核能力开放；阅读来自当前学生可见的教材切片，练习来自可见单选
题库，按能力过滤近邻方法。资源写入 learning_resources 供现有活动/尝试控制器
复用；不调用模型、不生成独立验证题。
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import select

from app.models.document_chunk import DocumentChunkRow
from app.models.learning_run import LearningCatalog, LearningExposure, LearningResource
from app.models.question import Question
from app.schemas.learning_target import TargetCandidate
from app.services.learning_capabilities import CAPABILITIES, capability_for_id, practice_match
from app.services.learning_catalog import resource_version
from app.services.learning_verification_rules import (
    generate_variants,
    has_verification_rule,
    instance_content,
)

ALLOWED_CAPABILITY_IDS = frozenset(
    item.capability_id
    for item in CAPABILITIES
    if item.reviewed and item.verification_rule and has_verification_rule(item.capability_id)
)
TEXTBOOK_SOURCE = "%数据结构教材.md"


@dataclass
class GeneralPlan:
    resources: list[LearningResource]
    policy: dict
    proposal: dict
    planning_input: dict


def general_policy(capability, has_practice: bool, has_verification: bool = False) -> dict:
    prefix = ["learn"] + (["practice"] if has_practice else [])
    required = 2 if has_verification else 0
    if has_verification:
        completion = (
            "完成本次阅读" + ("和练习" if has_practice else "") +
            "，并独立答对两道结构不同、未使用帮助的验证题；本次按独立验证完成。"
        )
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


def _planning_input(candidate: TargetCandidate, goal: str, minutes: int, policy: dict) -> dict:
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
    if row is None:
        row = LearningResource(
            id=str(uuid5(NAMESPACE_URL, f"general:{course.course_id}:{scope}:{code}")),
            course_id=course.course_id, code=code, scope=scope,
        )
        db.add(row)
    row.title, row.kind, row.content, row.modes = title, kind, content, modes
    row.tree_shape_id, row.difficulty, row.estimated_minutes = None, difficulty, minutes
    row.reviewed, row.review_source = True, review_source
    row.version = resource_version(row)
    await db.flush()
    return row


async def _reading_resource(db, course, candidate: TargetCandidate) -> LearningResource:
    section_name = (candidate.section_name or "").strip()
    if not section_name:
        raise HTTPException(409, "目标小节不明确，不能准备通用阅读材料")
    chunk = (await db.execute(
        select(DocumentChunkRow).where(
            DocumentChunkRow.kg_graph_id == course.kg_id,
            DocumentChunkRow.chunk_metadata["source"].astext.like(TEXTBOOK_SOURCE),
            DocumentChunkRow.chunk_metadata["chapter_path"].astext.like(f"%{section_name}%"),
        ).order_by(DocumentChunkRow.id).limit(1).execution_options(populate_existing=True)
    )).scalars().first()
    if chunk is None or not (chunk.chunk_text or "").strip():
        raise HTTPException(409, "本小节教材当前不可见或缺失，暂不能开始通用任务")
    content = {
        "body": chunk.chunk_text,
        "source": {
            "kind": "textbook_chunk",
            "chunk_id": chunk.id,
            "chapter_path": (chunk.chunk_metadata or {}).get("chapter_path"),
        },
    }
    return await _upsert_resource(
        db, course=course, scope=f"node:{candidate.node_uid}",
        code=f"general:{candidate.capability_id}:textbook:{chunk.id}",
        title=f"{section_name} · 教材", kind="material", content=content,
        modes=["learn"], difficulty=None, minutes=4, review_source="general-textbook-v1",
    )


async def _practice_resource(db, course, candidate: TargetCandidate, capability) -> LearningResource | None:
    node_names = list(capability.practice_node_names) or [candidate.node_name]
    rows = (await db.execute(
        select(Question).where(
            Question.course_id == course.course_id,
            Question.kg_id == course.kg_id,
            Question.kg_node_name.in_(node_names),
            Question.question_type == "single_choice",
        ).order_by(Question.question_id).execution_options(populate_existing=True)
    )).scalars().all()
    question = next((row for row in rows if practice_match(row.question_description, capability)), None)
    if question is None:
        return None
    content = {
        "question_description": question.question_description,
        "question_options": question.question_options,
        "question_answer": question.question_answer,
        "question_type": question.question_type,
        "question_explanation": question.question_explanation or "",
        "hint": question.question_explanation or "先回忆规则，再作答。",
    }
    return await _upsert_resource(
        db, course=course, scope=f"node:{candidate.node_uid}",
        code=f"general:{candidate.capability_id}:bank:{question.question_id}",
        title=question.question_description[:80], kind="question", content=content,
        modes=["practice"], difficulty=question.question_difficulty, minutes=3,
        review_source="general-bank-v2026-11-08",
    )


async def _rule_resource(db, course, candidate: TargetCandidate, instance) -> LearningResource:
    content = instance_content(instance)
    return await _upsert_resource(
        db, course=course, scope=f"node:{candidate.node_uid}",
        code=f"general:{candidate.capability_id}:v:{instance.signature}",
        title=f"{candidate.action or candidate.capability_id} · 验证 {instance.signature[:6]}",
        kind="question", content=content, modes=["independent_check"],
        difficulty=instance.difficulty, minutes=3, review_source="general-rule-v1",
    )


async def prepare_general(db, course, student: int, candidate: TargetCandidate,
                          goal: str, minutes: int, request_seed: str = "") -> GeneralPlan:
    """为已确认的通用目标准备阅读/练习/验证快照与确定性安排；不调用模型。"""
    if candidate.capability_id not in ALLOWED_CAPABILITY_IDS:
        raise HTTPException(409, "该能力尚未接入通用任务，请先完成审核")
    capability = capability_for_id(candidate.capability_id)
    if capability is None:
        raise HTTPException(409, "能力描述不存在或版本已变化")
    catalog = await db.get(LearningCatalog, course.course_id)
    if catalog is None:
        raise HTTPException(409, "课程缺少学习目录，不能准备通用资源")
    reading = await _reading_resource(db, course, candidate)
    practice = await _practice_resource(db, course, candidate, capability)
    verification = has_verification_rule(candidate.capability_id)
    min_with_practice = 4 + 3 + (2 * 3 if verification else 0)
    has_practice = practice is not None and minutes >= min_with_practice
    if not has_practice:
        practice = None

    rule_resources: list[LearningResource] = []
    selected_checks: list[LearningResource] = []
    if verification:
        seed = request_seed or "dry-run"
        variants = generate_variants(
            candidate.capability_id, 6,
            f"{course.course_id}:{candidate.node_uid}:{seed}",
        )
        rule_resources = [await _rule_resource(db, course, candidate, item) for item in variants]
        exposed = set((await db.execute(
            select(LearningExposure.resource_id).where(
                LearningExposure.stu_id == student,
                LearningExposure.resource_id.in_([row.id for row in rule_resources]),
            )
        )).scalars().all())
        unseen = [row for row in rule_resources if row.id not in exposed]
        if len(unseen) < 2:
            raise HTTPException(409, "没有足够的未见验证变式，请更换目标或稍后再试")
        selected_checks = unseen[:2]

    resources = [reading] + ([practice] if practice is not None else []) + rule_resources
    proposal_resources = [reading] + ([practice] if practice is not None else []) + selected_checks
    policy = general_policy(capability, practice is not None, verification)
    scope = f"node:{candidate.node_uid}"
    proposal = build_general_proposal(proposal_resources, goal, scope, policy)
    return GeneralPlan(
        resources=resources,
        policy=policy,
        proposal=proposal,
        planning_input=_planning_input(candidate, goal, minutes, policy),
    )
