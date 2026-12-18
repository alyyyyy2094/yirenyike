"""知识图谱小包只读服务：图快照、掌握度、先修闭包与微知识点关联的 IO 编排。

只读；不写掌握度、不写图、不调用模型。图不可用或课程无绑定时返回
``status="graph_unavailable"`` 的降级小包，不阻断教学回合。
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.models.document_chunk import DocumentChunkRow
from app.models.kg_graph import KgGraph
from app.services.course_scope import load_scope
from app.services.graph_snapshot import graph_version
from app.services.kg_knowledge_pack_pure import (
    MAX_DEPTH,
    empty_knowledge_pack,
    build_knowledge_pack_and_gap,
)
from app.services.learning_micro_topic_graph_links import resolve_links
from app.services.learning_tool_topics import public_topic, topic_from_message
from app.services.learning_run_service import LearningRunService
from app.services.prerequisite_gap import resolve_node_by_text
from app.services.prerequisite_gap_service import (
    PrerequisiteGapService,
    _empty as _empty_gap,
    fetch_prerequisite_closure,
)
from app.services.prerequisite_probe import available_probes

EXCLUDED_NODE_TYPES = frozenset({
    "chapter", "section", "alias", "category", "external", "note", "unattached",
})


def _text(value: Any) -> str:
    return str(value or "").strip()


def _common_prefix(left: str, right: str) -> int:
    count = 0
    for a, b in zip(left, right):
        if a != b:
            break
        count += 1
    return count


def _resolve_message_node(graph_data: dict[str, Any], message: str) -> dict[str, Any] | None:
    """从原话解析当前节点：精确名优先，再看主题出口和课程注册表兜底。"""
    nodes = [n for n in graph_data.get("nodes") or [] if isinstance(n, dict)]
    excluded_roles = {"section", "note", "alias", "category", "external", "unattached"}

    def eligible(node: dict[str, Any]) -> bool:
        name = _text(node.get("name"))
        uid = _text(node.get("uid"))
        node_type = _text(node.get("type")).lower()
        role = _text(node.get("node_role")).lower()
        return bool(name and uid and node_type not in EXCLUDED_NODE_TYPES and role not in excluded_roles)

    topic = topic_from_message(message)
    label = public_topic(message)
    if label:
        exact = [node for node in nodes if eligible(node) and _text(node.get("name")) == label]
        if len(exact) == 1:
            return exact[0]
        candidates: list[dict[str, Any]] = []
        for node in nodes:
            if not eligible(node):
                continue
            name = _text(node.get("name"))
            if (
                name.startswith(label)
                or label.startswith(name)
                or _common_prefix(name, label) >= min(3, len(label))
            ):
                candidates.append(node)
        if len(candidates) == 1:
            return candidates[0]
    # 方法/小节已在既有课程注册表中，不另造名字归一化；例如“KMP 字符串匹配”
    # 正则词边界受限时仍可借 course_checkpoints 的别名出口落到 KMP算法。
    try:
        from app.services.teaching_runtime.p4 import course_checkpoints
        from app.services.learning_capabilities import capability_for_id

        key = course_checkpoints.exercise_topic(
            {"method": topic.get("method", ""), "section_code": topic.get("section_code", "")},
            message,
        )
        if key:
            topic_spec = course_checkpoints.course_registry()[0].get(key)
            capability = capability_for_id(topic_spec.capability) if topic_spec is not None else None
            if capability is not None:
                for candidate_name in (*capability.practice_node_names, *capability.node_names):
                    matches = [
                        node for node in nodes
                        if eligible(node) and _text(node.get("name")) == candidate_name
                    ]
                    if len(matches) == 1:
                        return matches[0]
    except Exception:  # noqa: BLE001 — 主题兜底失败不阻断已有最长名匹配
        pass
    return resolve_node_by_text(nodes, message)


def _chunk_ids_from_pack(pack: dict[str, Any]) -> set[int]:
    ids: set[int] = set()
    for ref in pack.get("evidence_refs") or []:
        if not isinstance(ref, dict):
            continue
        raw = _text(ref.get("chunk_id"))
        if raw.isdigit():
            ids.add(int(raw))
    for item in pack.get("prerequisites") or []:
        if not isinstance(item, dict):
            continue
        evidence = item.get("evidence") if isinstance(item.get("evidence"), dict) else {}
        raw = _text(evidence.get("chunk_id"))
        if raw.isdigit():
            ids.add(int(raw))
    return ids


def _incident_edge_chunk_ids(graph_data: dict[str, Any], node_id: str) -> set[int]:
    ids: set[int] = set()
    if not node_id:
        return ids
    for edge in graph_data.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        if str(edge.get("source") or "") != node_id and str(edge.get("target") or "") != node_id:
            continue
        raw = _text(edge.get("source_chunk_id"))
        if raw.isdigit():
            ids.add(int(raw))
    return ids


class KnowledgePackService:
    async def build_for_turn(
        self,
        db,
        student: int,
        *,
        course_id: int,
        node_uid: str | None = None,
        section_uid: str | None = None,
        focus: str | None = None,
        message: str = "",
        step: int | None = None,
        field: str | None = None,
        chosen: str | None = None,
        expected: str | None = None,
        capability: str | None = None,
        allowed_action_names: list[str] | None = None,
        max_depth: int = MAX_DEPTH,
        include_personal: bool = False,
    ) -> dict[str, Any]:
        """构建本轮 ``knowledge-pack.v1``；任何图谱异常都显式降级。"""
        pack, _ = await self._build(
            db, student, course_id=course_id, node_uid=node_uid, section_uid=section_uid,
            focus=focus, message=message, step=step, field=field, chosen=chosen,
            expected=expected, capability=capability,
            allowed_action_names=allowed_action_names, max_depth=max_depth,
            include_personal=include_personal,
        )
        return pack

    async def build_with_gap(
        self,
        db,
        student: int,
        *,
        course_id: int,
        node_uid: str | None = None,
        section_uid: str | None = None,
        focus: str | None = None,
        message: str = "",
        step: int | None = None,
        field: str | None = None,
        chosen: str | None = None,
        expected: str | None = None,
        capability: str | None = None,
        allowed_action_names: list[str] | None = None,
        max_depth: int = MAX_DEPTH,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """一次图读取同时返回小包和 prerequisite-gap.v1，供诊断复用不双算。"""
        return await self._build(
            db, student, course_id=course_id, node_uid=node_uid, section_uid=section_uid,
            focus=focus, message=message, step=step, field=field, chosen=chosen,
            expected=expected, capability=capability,
            allowed_action_names=allowed_action_names, max_depth=max_depth,
        )

    async def build_for_probe(
        self,
        db,
        student: int,
        *,
        course_id: int,
        node_uid: str | None = None,
        section_uid: str | None = None,
        message: str = "",
        focus: str | None = None,
    ) -> dict[str, Any]:
        """内部用：不做 6144 字节裁剪，供不计分误区检查取完整卡片/微知识点来源。"""
        pack, _ = await self._build(
            db, student, course_id=course_id, node_uid=node_uid, section_uid=section_uid,
            focus=focus, message=message, capability="practice", apply_budget=False,
        )
        return pack

    async def _build(
        self,
        db,
        student: int,
        *,
        course_id: int,
        node_uid: str | None = None,
        section_uid: str | None = None,
        focus: str | None = None,
        message: str = "",
        step: int | None = None,
        field: str | None = None,
        chosen: str | None = None,
        expected: str | None = None,
        capability: str | None = None,
        allowed_action_names: list[str] | None = None,
        max_depth: int = MAX_DEPTH,
        include_personal: bool = False,
        apply_budget: bool = True,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        try:
            course = await LearningRunService()._course(db, student, course_id)
        except Exception:  # noqa: BLE001 — 课程/学生不可用时不阻断回合
            return _unavailable_pack(course_id, node_uid, section_uid, focus, step, field, max_depth,
                                     "课程或学生身份暂不可用。")
        if getattr(course, "kg_id", None) is None:
            return _unavailable_pack(course_id, node_uid, section_uid, focus, step, field, max_depth,
                                     "课程未绑定图谱，先按当前错因继续。")
        try:
            _, graph_data, scope_nodes = await load_scope(db, course.course_id)
        except (RuntimeError, ValueError):
            return _unavailable_pack(course_id, node_uid, section_uid, focus, step, field, max_depth,
                                     "图谱暂不可用，先按当前错因继续。")
        graph = await db.get(KgGraph, course.kg_id)
        snapshot_version = graph_version(graph) if graph is not None else ""
        graph_meta = {
            "name": str(getattr(graph, "graph_name", "") or ""),
            "snapshot_version": f"sha256:{snapshot_version}" if snapshot_version else "",
            "stale": True if getattr(scope_nodes, "snapshot_stale", False) else None,
        }
        nodes = [node for node in graph_data.get("nodes", []) if isinstance(node, dict)]
        edges = [edge for edge in graph_data.get("edges", []) if isinstance(edge, dict)]
        try:
            mastery_rows = await PrerequisiteGapService()._mastery_rows(db, student, course)
        except Exception:  # noqa: BLE001
            mastery_rows = []
        try:
            probes = await available_probes(db, student, course.course_id)
        except Exception:  # noqa: BLE001
            probes = {}

        resolved_node = None
        explicit_node = None
        if node_uid:
            explicit_node = next(
                (node for node in nodes if str(node.get("uid") or "") == str(node_uid)),
                None,
            )
        message_node = _resolve_message_node(graph_data, message) if message else None
        resolved_node = message_node or explicit_node
        resolved_uid = str((resolved_node or {}).get("uid") or "").strip() or None
        current_uid_arg = (
            str(message_node.get("uid") or "").strip() or None
        ) if message_node is not None else (node_uid or resolved_uid)
        prerequisite_closure = None
        if graph_meta["name"] and (current_uid_arg or resolved_node is not None):
            try:
                prerequisite_closure = await fetch_prerequisite_closure(
                    graph_meta["name"],
                    node_uid=current_uid_arg or str((resolved_node or {}).get("uid") or "").strip() or None,
                    node_name=str((resolved_node or {}).get("name") or "").strip() or None,
                    max_depth=max_depth,
                    student_id=student,
                )
            except Exception:  # noqa: BLE001 — 闭包只读失败不阻断小包其余字段
                prerequisite_closure = None
        if prerequisite_closure is None:
            node = resolved_node
            prerequisite_closure = {
                "schema_version": "prerequisite-closure.v1",
                "status": "ok" if node is not None else "identity_unresolved",
                "message": "",
                "current": {
                    "node_id": str((node or {}).get("id") or "") or None,
                    "node_uid": str((node or {}).get("uid") or "").strip() or None,
                    "node_name": str((node or {}).get("name") or "").strip(),
                },
                "closure": [],
            }

        kwargs = {
            "course_id": course_id,
            "graph": graph_meta,
            "nodes": nodes,
            "edges": edges,
            "current_uid": current_uid_arg,
            "section_uid": section_uid,
            "focus": focus,
            "step": step,
            "field": field,
            "chosen": chosen,
            "expected": expected,
            "message": message,
            "mastery_rows": mastery_rows,
            "probes": probes,
            "prerequisite_closure": prerequisite_closure,
            "resolved_links": resolve_links(graph_data),
            "capability": capability,
            "allowed_action_names": allowed_action_names,
            "max_depth": max_depth,
            "apply_budget": apply_budget,
        }
        pack, gap = build_knowledge_pack_and_gap(**kwargs)
        # 两段式：先用草稿收集必要切片 ID，再按 document_chunks 原文逐字校验引用。
        chunk_ids = _chunk_ids_from_pack(draft := pack)
        if resolved_node is not None:
            chunk_ids.update(_incident_edge_chunk_ids(graph_data, str(resolved_node.get("id") or "")))
        chunk_texts: dict[str, str] | None = None
        if chunk_ids and hasattr(db, "execute"):
            try:
                rows = (await db.execute(select(
                    DocumentChunkRow.id, DocumentChunkRow.chunk_text,
                ).where(DocumentChunkRow.id.in_(sorted(chunk_ids))))).all()
                chunk_texts = {str(row[0]): str(row[1] or "") for row in rows}
            except Exception:  # noqa: BLE001 — 切片不可读时引用降级为 relation_only
                chunk_texts = {}
            # 明确传入了校验集合（即使为空）时，不把未核验文本算 quoted。
            pack, gap = build_knowledge_pack_and_gap(**{**kwargs, "chunk_texts": chunk_texts})
        personal = await self._personal_block(db, student, course_id, pack, graph_data, kg_id=course.kg_id)
        final_kwargs = {**kwargs, "personal": personal}
        if chunk_texts is not None:
            final_kwargs["chunk_texts"] = chunk_texts
        pack, gap = build_knowledge_pack_and_gap(**final_kwargs)
        return pack, gap

    async def _personal_block(
        self, db, student: int, course_id: int, pack: dict[str, Any],
        graph_data: dict[str, Any], *, kg_id: int | None = None,
    ) -> dict[str, Any]:
        try:
            from app.services.personal_state_service import PersonalStateService
            return await PersonalStateService().personal_for_pack(
                db, student, course_id, pack, graph_data, kg_id=kg_id,
            )
        except Exception:  # noqa: BLE001 — 个人资料失败不阻断图谱小包
            return {
                "status": "unavailable",
                "attachments": [],
                "wrong_nodes": [],
                "limits": {"max_attachments": 3, "max_wrong_nodes": 5},
            }


def _unavailable_pack(
    course_id: int, node_uid: str | None, section_uid: str | None,
    focus: str | None, step: int | None, field: str | None, max_depth: int,
    message: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    from types import SimpleNamespace

    pack = empty_knowledge_pack(course_id, "graph_unavailable")
    fake_request = SimpleNamespace(
        course_id=course_id, node_uid=node_uid, section_uid=section_uid,
        focus=focus, step=step, field=field, max_depth=max_depth,
    )
    gap = _empty_gap("graph_unavailable", message, fake_request)
    return pack, gap
