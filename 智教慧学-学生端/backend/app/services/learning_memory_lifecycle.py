"""Trace Memory 生命周期：证据/事实/抽象节点的时效、替代和删除。

只存需要跨会话保留与纠正的节点；会话摘要仍由回合派生。模型不能借记忆写掌握度。
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select

from app.models.learning_run import LearningMemoryNode


def _now() -> datetime:
    # 表列是 TIMESTAMP WITHOUT TIME ZONE；统一写 naive UTC，避免 asyncpg 拒绝 aware 值。
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _to_dict(row: LearningMemoryNode) -> dict:
    return {
        "id": row.id,
        "node_type": row.node_type,
        "claim": row.claim,
        "source_ref": row.source_ref,
        "confidence": row.confidence,
        "valid_from": row.valid_from,
        "valid_to": row.valid_to,
        "status": row.status,
        "supersedes_id": row.supersedes_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


class LearningMemoryLifecycleService:
    async def list_nodes(self, db, student: int, course_id: int, *,
                         status: str | None = None, limit: int = 50) -> list[dict]:
        query = select(LearningMemoryNode).where(
            LearningMemoryNode.stu_id == student,
            LearningMemoryNode.course_id == course_id,
        )
        if status:
            query = query.where(LearningMemoryNode.status == status)
        rows = (await db.execute(
            query.order_by(LearningMemoryNode.updated_at.desc(), LearningMemoryNode.id.desc())
            .limit(min(max(limit, 1), 200))
        )).scalars().all()
        return [_to_dict(row) for row in rows]

    async def create(self, db, student: int, course_id: int, *, node_type: str,
                     claim: str, source_ref: str = "self", confidence: str = "low") -> dict:
        if node_type not in {"evidence", "fact", "abstract"}:
            raise ValueError("节点类型只能是 evidence/fact/abstract")
        if confidence not in {"low", "medium", "high"}:
            raise ValueError("置信度只能是 low/medium/high")
        row = LearningMemoryNode(
            id=f"mem-{uuid4().hex[:20]}", stu_id=student, course_id=course_id,
            node_type=node_type, claim=claim[:2000], source_ref=source_ref[:160],
            confidence=confidence, valid_from=_now(), status="active",
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return _to_dict(row)

    async def supersede(self, db, student: int, node_id: str, *,
                        claim: str, confidence: str = "low",
                        source_ref: str = "correction") -> dict:
        old = await self._owned(db, student, node_id)
        old.status = "superseded"
        old.valid_to = _now()
        new = LearningMemoryNode(
            id=f"mem-{uuid4().hex[:20]}", stu_id=student, course_id=old.course_id,
            node_type=old.node_type, claim=claim[:2000], source_ref=source_ref[:160],
            confidence=confidence, valid_from=_now(), status="active",
            supersedes_id=old.id,
        )
        db.add(new)
        await db.commit()
        await db.refresh(new)
        return _to_dict(new)

    async def delete(self, db, student: int, node_id: str) -> dict:
        row = await self._owned(db, student, node_id)
        row.status = "deleted"
        row.valid_to = _now()
        await db.commit()
        await db.refresh(row)
        return _to_dict(row)

    async def _owned(self, db, student: int, node_id: str) -> LearningMemoryNode:
        row = await db.get(LearningMemoryNode, node_id)
        if row is None or int(row.stu_id) != int(student):
            raise LookupError("记忆节点不存在")
        return row
