"""Trace Memory 生命周期：证据/事实/抽象节点的时效、替代和删除。

只存需要跨会话保留与纠正的节点；会话摘要仍由回合派生。模型不能借记忆写掌握度。
检查点粒度使用 section_uid + method + detail_key；node_uid 只做图谱展示关联。
"""
from __future__ import annotations
from app.core.unit_of_work import commit_or_flush

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select

from app.models.learning_run import LearningMemoryNode
from app.services.learning_checkpoint_coaching import (
    checkpoint_issue,
    checkpoint_method,
)
from app.services.learning_memory_anchors import (
    ANCHORS,
    REGISTERED_METHODS,
    REGISTRY_VERSION,
    default_detail_key,
    detail_key_for_content,
    detail_key_for_skill,
    get_anchor,
    method_label,
    normalize_method,
    resolve_memory_method,
)

_ANCHOR_LEVELS = ("course", "section", "method", "checkpoint", "micro_topic", "node")
_COORD_LEVELS = ("section", "method", "checkpoint", "micro_topic", "node")
_BOUNDARY = "只读学生记忆，不是教材证据或掌握度结论；没有记录时不代表学生不会。"


def _now() -> datetime:
    # 表列是 TIMESTAMP WITHOUT TIME ZONE；统一写 naive UTC，避免 asyncpg 拒绝 aware 值。
    return datetime.now(UTC).replace(tzinfo=None)


def _to_dict(row: LearningMemoryNode) -> dict:
    return {
        "id": row.id,
        "node_type": row.node_type,
        "claim": row.claim,
        "source_ref": row.source_ref,
        "confidence": row.confidence,
        "anchor_level": row.anchor_level,
        "section_uid": row.section_uid,
        "method": row.method,
        "detail_key": row.detail_key,
        "node_uid": row.node_uid,
        "evidence_refs": list(row.evidence_refs or []),
        "valid_from": row.valid_from,
        "valid_to": row.valid_to,
        "status": row.status,
        "supersedes_id": row.supersedes_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _normalize_refs(refs: list[str] | None) -> list[str]:
    values = []
    for item in refs or []:
        value = str(item or "").strip()
        if value and value not in values:
            values.append(value[:160])
    return values[:20]


def _normalize_coordinates(anchor_level: str | None, section_uid: str | None,
                           method: str | None, detail_key: str | None) -> tuple[str, str | None, str | None, str | None]:
    section_uid = str(section_uid or "").strip() or None
    method = normalize_method(method)
    detail_key = str(detail_key or "").strip() or None
    if detail_key:
        spec = get_anchor(detail_key, method)
        if spec is None:
            raise ValueError("未登记的检查点键")
        if method and method != spec.method:
            raise ValueError("检查点键与方法不一致")
        method = spec.method
    if anchor_level:
        level = str(anchor_level).strip()
        if level not in _ANCHOR_LEVELS:
            raise ValueError("anchor_level 不合法")
    elif detail_key:
        level = "checkpoint"
    elif method:
        level = "method"
    elif section_uid:
        level = "section"
    else:
        level = "course"
    if level in _COORD_LEVELS and not section_uid:
        raise ValueError("该层级必须提供 section_uid")
    if level in ("method", "checkpoint", "micro_topic") and not method:
        raise ValueError("该层级必须提供 method")
    if level in ("checkpoint", "micro_topic") and not detail_key:
        raise ValueError("该层级必须提供 detail_key")
    return level, section_uid, method, detail_key


def _run_section_uid(run) -> str | None:
    planning = getattr(run, "planning_input", None) or {}
    confirmed = planning.get("confirmed_goal") or {}
    value = (
        ((confirmed.get("plan") or {}).get("scope") or {}).get("section_uid")
        or (planning.get("target") or {}).get("section_uid")
        or planning.get("section_uid")
    )
    return str(value or "").strip() or None


class LearningMemoryLifecycleService:
    async def list_nodes(self, db, student: int, course_id: int, *,
                         status: str | None = None, limit: int = 50,
                         section_uid: str | None = None, method: str | None = None,
                         detail_key: str | None = None, node_uid: str | None = None,
                         anchor_level: str | None = None, node_type: str | None = None) -> list[dict]:
        query = select(LearningMemoryNode).where(
            LearningMemoryNode.stu_id == student,
            LearningMemoryNode.course_id == course_id,
        )
        if status:
            query = query.where(LearningMemoryNode.status == status)
        if section_uid:
            query = query.where(LearningMemoryNode.section_uid == str(section_uid).strip())
        if method:
            query = query.where(LearningMemoryNode.method == normalize_method(method))
        if detail_key:
            query = query.where(LearningMemoryNode.detail_key == str(detail_key).strip())
        if node_uid:
            query = query.where(LearningMemoryNode.node_uid == str(node_uid).strip())
        if anchor_level:
            query = query.where(LearningMemoryNode.anchor_level == str(anchor_level).strip())
        if node_type:
            query = query.where(LearningMemoryNode.node_type == str(node_type).strip())
        rows = (await db.execute(
            query.order_by(LearningMemoryNode.updated_at.desc(), LearningMemoryNode.id.desc())
            .limit(min(max(limit, 1), 200))
        )).scalars().all()
        return [_to_dict(row) for row in rows]

    async def lookup(self, db, student: int, course_id: int, *,
                     section_uid: str | None = None, method: str | None = None,
                     detail_key: str | None = None, node_uid: str | None = None,
                     limit: int = 8) -> dict:
        """按精确坐标、方法、小节、节点逐级回退；无记录返回 no_record。"""
        section_uid = str(section_uid or "").strip() or None
        method = normalize_method(method)
        detail_key = str(detail_key or "").strip() or None
        if detail_key:
            spec = get_anchor(detail_key, method)
            if spec is None:
                raise ValueError("未登记的检查点键")
            method = spec.method
        node_uid = str(node_uid or "").strip() or None

        levels: list[tuple[str, dict]] = []
        if section_uid and method and detail_key:
            levels.append(("checkpoint", {"section_uid": section_uid, "method": method, "detail_key": detail_key}))
        if section_uid and method:
            levels.append(("method", {"section_uid": section_uid, "method": method}))
        if section_uid:
            levels.append(("section", {"section_uid": section_uid}))
        if node_uid:
            levels.append(("node", {"node_uid": node_uid}))
        if not levels:
            levels.append(("course", {}))

        matched = "none"
        items: list[dict] = []
        for level, filters in levels:
            items = await self.list_nodes(
                db, student, course_id, status="active", limit=limit, **filters,
            )
            if items:
                matched = level
                break
        return {
            "course_id": course_id,
            "found": bool(items),
            "no_record": not items,
            "anchor": {
                "section_uid": section_uid,
                "method": method,
                "detail_key": detail_key,
                "node_uid": node_uid,
                "matched_level": matched,
            },
            "items": items,
            "boundary": _BOUNDARY,
        }

    async def coverage(self, db, student: int, course_id: int) -> dict:
        """按已登记检查点统计有效记忆覆盖率；只读，不推断未记录=不会。"""
        rows = (await db.execute(select(
            LearningMemoryNode.method,
            LearningMemoryNode.detail_key,
            func.count().label("active_count"),
            func.max(LearningMemoryNode.updated_at).label("last_updated"),
        ).where(
            LearningMemoryNode.stu_id == student,
            LearningMemoryNode.course_id == course_id,
            LearningMemoryNode.status == "active",
            LearningMemoryNode.detail_key.is_not(None),
        ).group_by(LearningMemoryNode.method, LearningMemoryNode.detail_key))).all()
        counts = {
            (normalize_method(row.method), row.detail_key): (
                int(row.active_count or 0), row.last_updated,
            )
            for row in rows
        }
        buckets = {
            method: {
                "method": method, "label": method_label(method),
                "registered": 0, "covered": 0, "active": 0,
            }
            for method in REGISTERED_METHODS
        }
        items = []
        covered = 0
        active_nodes = 0
        for spec in ANCHORS:
            active_count, last_updated = counts.get((spec.method, spec.detail_key), (0, None))
            is_covered = active_count > 0
            covered += 1 if is_covered else 0
            active_nodes += active_count
            bucket = buckets.setdefault(spec.method, {
                "method": spec.method, "label": method_label(spec.method),
                "registered": 0, "covered": 0, "active": 0,
            })
            bucket["registered"] += 1
            bucket["covered"] += 1 if is_covered else 0
            bucket["active"] += active_count
            items.append({
                "detail_key": spec.detail_key,
                "label": spec.label,
                "method": spec.method,
                "section_code": spec.section_code,
                "covered": is_covered,
                "active_count": active_count,
                "last_updated": (
                    last_updated.isoformat() if hasattr(last_updated, "isoformat")
                    else (str(last_updated) if last_updated else None)
                ),
            })
        registered = len(ANCHORS)
        return {
            "course_id": course_id,
            "registry_version": REGISTRY_VERSION,
            "registered": registered,
            "covered": covered,
            "ratio": round(covered / registered, 4) if registered else 0.0,
            "active_nodes": active_nodes,
            "by_method": [buckets[method] for method in REGISTERED_METHODS if method in buckets],
            "items": items,
            "boundary": "覆盖率只统计已登记检查点；没有记录不代表学生不会，记忆不是掌握度结论。",
        }

    async def create(self, db, student: int, course_id: int, *, node_type: str,
                     claim: str, source_ref: str = "self", confidence: str = "low",
                     anchor_level: str | None = None, section_uid: str | None = None,
                     method: str | None = None, detail_key: str | None = None,
                     node_uid: str | None = None, evidence_refs: list[str] | None = None,
                     on_conflict: str = "error", commit: bool = True) -> dict:
        if node_type not in {"evidence", "fact", "abstract"}:
            raise ValueError("节点类型只能是 evidence/fact/abstract")
        if confidence not in {"low", "medium", "high"}:
            raise ValueError("置信度只能是 low/medium/high")
        if on_conflict not in {"error", "supersede", "allow"}:
            raise ValueError("on_conflict 只能是 error/supersede/allow")
        level, section_uid, method, detail_key = _normalize_coordinates(
            anchor_level, section_uid, method, detail_key,
        )
        refs = _normalize_refs(evidence_refs)
        source_ref = str(source_ref or "self").strip()[:160] or "self"
        node_uid = str(node_uid or "").strip() or None

        active = None
        if detail_key and node_type in ("fact", "abstract"):
            active = await self._active_claim(db, student, course_id, section_uid, method, detail_key, node_type)
        if active is not None and on_conflict == "error":
            if active.source_ref == source_ref and active.claim == claim and active.confidence == confidence:
                return _to_dict(active)
            raise ValueError("同一检查点已有 active 结论，请使用替代接口")
        if active is not None and on_conflict == "supersede":
            active.status = "superseded"
            active.valid_to = _now()
            await db.flush()
        if node_type == "evidence" and source_ref and source_ref != "self":
            duplicate = await self._evidence_by_source(
                db, student, course_id, section_uid, method, detail_key, source_ref,
            )
            if duplicate is not None:
                return _to_dict(duplicate)

        row = LearningMemoryNode(
            id=f"mem-{uuid4().hex[:20]}", stu_id=student, course_id=course_id,
            node_type=node_type, claim=claim[:2000], source_ref=source_ref,
            confidence=confidence, anchor_level=level, section_uid=section_uid,
            method=method, detail_key=detail_key, node_uid=node_uid,
            evidence_refs=refs or None, valid_from=_now(), status="active",
            supersedes_id=active.id if active is not None and on_conflict == "supersede" else None,
        )
        db.add(row)
        if commit:
            await commit_or_flush(db)
        else:
            await db.flush()
        await db.refresh(row)
        return _to_dict(row)

    async def supersede(self, db, student: int, node_id: str, *,
                        claim: str, confidence: str = "low",
                        source_ref: str = "correction",
                        evidence_refs: list[str] | None = None,
                        commit: bool = True) -> dict:
        old = await self._owned(db, student, node_id)
        if old.node_type not in ("fact", "abstract"):
            raise ValueError("只有 fact/abstract 需要替代；evidence 请保留原记录")
        old.status = "superseded"
        old.valid_to = _now()
        await db.flush()
        new = LearningMemoryNode(
            id=f"mem-{uuid4().hex[:20]}", stu_id=student, course_id=old.course_id,
            node_type=old.node_type, claim=claim[:2000], source_ref=source_ref[:160],
            confidence=confidence, anchor_level=old.anchor_level,
            section_uid=old.section_uid, method=old.method, detail_key=old.detail_key,
            node_uid=old.node_uid,
            evidence_refs=_normalize_refs(evidence_refs) if evidence_refs is not None else list(old.evidence_refs or []),
            valid_from=_now(), status="active", supersedes_id=old.id,
        )
        db.add(new)
        if commit:
            await commit_or_flush(db)
        else:
            await db.flush()
        await db.refresh(new)
        return _to_dict(new)

    async def delete(self, db, student: int, node_id: str) -> dict:
        row = await self._owned(db, student, node_id)
        row.status = "deleted"
        row.valid_to = _now()
        await commit_or_flush(db)
        await db.refresh(row)
        return _to_dict(row)

    async def record_attempt_memory(self, db, student: int, *, run, activity, resource,
                                    attempt) -> dict | None:
        """只对已登记的确定性检查点懒创建记忆；失败不阻塞原判分与账本。"""
        if attempt.correct is None:
            return None
        content = resource.content or {}
        method = resolve_memory_method(
            content,
            (getattr(run, "planning_input", None) or {}).get("general_method")
            or checkpoint_method(content),
        )
        if method not in REGISTERED_METHODS:
            return None
        section_uid = _run_section_uid(run)
        if not section_uid:
            return None

        detail_key = None
        if attempt.correct is False:
            issue = None
            try:
                issue = checkpoint_issue(content, attempt.answer)
            except (AttributeError, IndexError, KeyError, TypeError, ValueError):
                issue = None
            if issue is not None:
                detail_key = detail_key_for_skill(method, issue.skill)
            detail_key = detail_key or detail_key_for_content(content, method=method)
            detail_key = detail_key or default_detail_key(method)
            if not detail_key:
                return None
            spec = get_anchor(detail_key, method)
            claim = f"在「{spec.label if spec else detail_key}」出现偏差，尚待后续独立验证"
            node_type, confidence = "evidence", "medium"
        elif activity.mode == "independent_check" and not attempt.assisted:
            detail_key = detail_key_for_content(content, method=method, independent=True)
            if not detail_key:
                return None
            spec = get_anchor(detail_key, method)
            claim = f"已在「{spec.label if spec else detail_key}」独立通过"
            node_type, confidence = "fact", "medium"
        elif attempt.assisted:
            detail_key = detail_key_for_content(content, method=method, independent=True)
            if not detail_key:
                return None
            spec = get_anchor(detail_key, method)
            claim = f"在帮助下完成「{spec.label if spec else detail_key}」，尚不能视为独立掌握"
            node_type, confidence = "evidence", "low"
        else:
            return None

        return await self.create(
            db, student, int(run.course_id), node_type=node_type, claim=claim,
            source_ref=f"attempt:{attempt.id}", confidence=confidence,
            anchor_level="checkpoint", section_uid=section_uid, method=method,
            detail_key=detail_key, node_uid=str(getattr(run, "node_uid", "") or "") or None,
            evidence_refs=[f"attempt:{attempt.id}", f"run:{getattr(run, 'id', '')}",
                           f"activity:{getattr(activity, 'id', '')}"],
            on_conflict="supersede" if node_type in ("fact", "abstract") else "allow",
            commit=False,
        )

    async def _active_claim(self, db, student: int, course_id: int, section_uid: str | None,
                            method: str | None, detail_key: str | None,
                            node_type: str) -> LearningMemoryNode | None:
        if not detail_key:
            return None
        return (await db.execute(select(LearningMemoryNode).where(
            LearningMemoryNode.stu_id == student,
            LearningMemoryNode.course_id == course_id,
            LearningMemoryNode.section_uid == section_uid,
            LearningMemoryNode.method == method,
            LearningMemoryNode.detail_key == detail_key,
            LearningMemoryNode.node_type == node_type,
            LearningMemoryNode.status == "active",
        ).limit(1))).scalars().first()

    async def _evidence_by_source(self, db, student: int, course_id: int, section_uid: str | None,
                                  method: str | None, detail_key: str | None,
                                  source_ref: str) -> LearningMemoryNode | None:
        return (await db.execute(select(LearningMemoryNode).where(
            LearningMemoryNode.stu_id == student,
            LearningMemoryNode.course_id == course_id,
            LearningMemoryNode.section_uid == section_uid,
            LearningMemoryNode.method == method,
            LearningMemoryNode.detail_key == detail_key,
            LearningMemoryNode.node_type == "evidence",
            LearningMemoryNode.source_ref == source_ref,
        ).limit(1))).scalars().first()

    async def _owned(self, db, student: int, node_id: str) -> LearningMemoryNode:
        row = await db.get(LearningMemoryNode, node_id)
        if row is None or int(row.stu_id) != int(student):
            raise LookupError("记忆节点不存在")
        return row
