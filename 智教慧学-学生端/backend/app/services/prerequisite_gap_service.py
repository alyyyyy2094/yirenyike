"""先修缺口只读服务：从 AI 取闭包，加载本人掌握度并组装决策。

只读、零模型；不写掌握度、不判分、不发题。上游闭包已迁到 AI
``/kg/prerequisite-gap``（复用 ``one_hop_context``），本服务只做课程/
图谱归属读取、掌握度查询、探针可用性与空态降级。
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.services.ai_client import ai_post
from app.services.graph_snapshot import graph_version
from app.services.kg_relations import PREREQ_RELATIONS, SOFT_PREREQUISITE_RELATIONS
from app.services.learning_run_service import LearningRunService
from app.services.mastery_service import _utcnow, effective_degree
from app.services.prerequisite_gap import (
    MAX_DEPTH,
    SCHEMA_VERSION,
    build_prerequisite_gap,
)
from app.services.prerequisite_probe import available_probes


class PrerequisiteGapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_id: int = Field(ge=1)
    node_uid: str = Field(min_length=1, max_length=160)
    section_uid: str | None = Field(default=None, max_length=160)
    focus: str | None = Field(default=None, max_length=40)
    step: int | None = Field(default=None, ge=1, le=200)
    field: str | None = Field(default=None, max_length=40)
    chosen: str | None = Field(default=None, max_length=120)
    expected: str | None = Field(default=None, max_length=120)
    max_depth: int = Field(default=2, ge=1, le=MAX_DEPTH)


def _empty(status: str, message: str, request: PrerequisiteGapRequest,
           graph: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "course_id": request.course_id,
        "status": status,
        "message": message,
        "current": {
            "node_uid": request.node_uid,
            "node_name": None,
            "section_uid": request.section_uid,
            "focus": request.focus,
            "step": request.step,
            "field": request.field,
        },
        "gaps": [],
        "decision": {
            "recommended": "keep_current",
            "reason": message,
            "current_action": "keep_current",
            "fallback": "继续当前教学动作。",
        },
        "graph": graph or {},
        "writes_mastery": False,
        "limits": {
            "max_depth": request.max_depth,
            "trusted_edges_only": True,
            "unseen_is_not_weak": True,
            "hard_relations": sorted(PREREQ_RELATIONS),
            "soft_relations": sorted(SOFT_PREREQUISITE_RELATIONS),
        },
    }


async def fetch_prerequisite_closure(
    graph_name: str,
    *,
    node_uid: str | None,
    node_name: str | None = None,
    max_depth: int = 2,
    student_id: int | None = None,
) -> dict[str, Any]:
    """调用 AI 只读闭包端点；闭包语义只在 AI 侧维护。"""
    return await ai_post(
        "/kg/prerequisite-gap",
        {
            "graph_name": graph_name,
            "node_uid": node_uid or None,
            "node_name": node_name or None,
            "max_depth": max(1, min(MAX_DEPTH, int(max_depth or 2))),
        },
        timeout=8.0,
        student_id=student_id,
    )


class PrerequisiteGapService:
    async def build(self, db, student: int, request: PrerequisiteGapRequest) -> dict[str, Any]:
        course = await LearningRunService()._course(db, student, request.course_id)
        if getattr(course, "kg_id", None) is None:
            return _empty("graph_unavailable", "课程未绑定图谱，先按当前错因继续。", request)
        graph = await db.get(KgGraph, course.kg_id)
        graph_name = str(getattr(graph, "graph_name", "") or "")
        graph_meta = {
            "name": graph_name,
            "snapshot_version": graph_version(graph) if graph is not None else "",
            # MVP 不复用 load_scope 的旧快照标记；null 表示本次未区分。
            "stale": None,
        }
        if not graph_name:
            return _empty("graph_unavailable", "图谱暂不可用，先按当前错因继续。", request, graph_meta)
        try:
            closure_result = await fetch_prerequisite_closure(
                graph_name, node_uid=request.node_uid, max_depth=request.max_depth,
                student_id=student,
            )
        except Exception:  # noqa: BLE001 — AI 不可用时降级为原诊断
            return _empty("graph_unavailable", "图谱暂不可用，先按当前错因继续。", request, graph_meta)
        if not isinstance(closure_result, dict) or "status" not in closure_result:
            return _empty("graph_unavailable", "图谱暂不可用，先按当前错因继续。", request, graph_meta)
        mastery_rows = await self._mastery_rows(db, student, course)
        try:
            probes = await available_probes(db, student, course.course_id)
        except Exception:
            probes = {}
        result = build_prerequisite_gap(
            closure_result=closure_result,
            section_uid=request.section_uid,
            focus=request.focus,
            step=request.step,
            field=request.field,
            chosen=request.chosen,
            expected=request.expected,
            mastery_rows=mastery_rows,
            max_depth=request.max_depth,
            probes=probes,
        )
        result["course_id"] = request.course_id
        result["graph"] = graph_meta
        return result

    async def _mastery_rows(self, db, student: int, course) -> list[dict[str, Any]]:
        rows = (await db.execute(select(StudentKnowledgeMastery).where(
            StudentKnowledgeMastery.stu_id == student,
            StudentKnowledgeMastery.course_id == course.course_id,
            StudentKnowledgeMastery.kg_id == course.kg_id,
        ))).scalars().all()
        now = _utcnow()
        return [
            {
                "node_uid": row.kg_node_uid,
                "node_name": row.kg_node_name,
                "degree": effective_degree(
                    row.kg_degree, row.answered_count,
                    getattr(row, "last_answered_at", None), now,
                ),
                "answered": int(row.answered_count or 0),
                "last_answered_at": getattr(row, "last_answered_at", None),
            }
            for row in rows
        ]
