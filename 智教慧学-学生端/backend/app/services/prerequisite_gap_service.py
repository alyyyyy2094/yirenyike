"""先修缺口只读服务：加载课程图与本人掌握度，调用纯函数。

只读、零模型；不写掌握度、不判分、不发题。图不可用或身份不唯一时返回
明确空态，交给调用方继续当前教学动作。
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.services.course_scope import load_scope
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


class PrerequisiteGapService:
    async def build(self, db, student: int, request: PrerequisiteGapRequest) -> dict[str, Any]:
        course = await LearningRunService()._course(db, student, request.course_id)
        if getattr(course, "kg_id", None) is None:
            return _empty("graph_unavailable", "课程未绑定图谱，先按当前错因继续。", request)
        try:
            _, graph_data, _ = await load_scope(db, course.course_id)
        except (RuntimeError, ValueError):
            return _empty("graph_unavailable", "图谱暂不可用，先按当前错因继续。", request)
        graph = await db.get(KgGraph, course.kg_id)
        graph_meta = {
            "name": str(getattr(graph, "graph_name", "") or ""),
            "snapshot_version": graph_version(graph) if graph is not None else "",
            # MVP 不复用 load_scope 的旧快照标记；null 表示本次未区分。
            "stale": None,
        }
        nodes = [node for node in graph_data.get("nodes", []) if isinstance(node, dict)]
        edges = [edge for edge in graph_data.get("edges", []) if isinstance(edge, dict)]
        mastery_rows = await self._mastery_rows(db, student, course)
        try:
            probes = await available_probes(db, student, course.course_id)
        except Exception:
            probes = {}
        result = build_prerequisite_gap(
            current_uid=request.node_uid,
            section_uid=request.section_uid,
            focus=request.focus,
            step=request.step,
            field=request.field,
            chosen=request.chosen,
            expected=request.expected,
            nodes=nodes,
            edges=edges,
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
