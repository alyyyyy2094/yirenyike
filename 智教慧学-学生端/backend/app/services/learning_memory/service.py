"""只读学习记忆：按课程聚合本人独立会话和旧课程会话的 L1/L2/L3。"""
from __future__ import annotations

from sqlalchemy import select

from app.models.teaching_runtime import LearningConversation, LearningTurn
from app.services.learning_evidence_snapshot import LearningEvidenceSnapshotService
from app.services.learning_memory.trace_memory import read_learning_history


class LearningMemoryService:
    async def build(self, db, student: int, course_id: int, *, limit: int = 20) -> dict:
        conversations = (await db.execute(select(LearningConversation.id).where(
            LearningConversation.stu_id == student,
            LearningConversation.course_id == course_id,
        ))).scalars().all()
        conversation_ids = [*conversations, f"course:{student}:{course_id}"]
        rows = (await db.execute(select(LearningTurn).where(
            LearningTurn.stu_id == student,
            LearningTurn.conversation_id.in_(conversation_ids),
            LearningTurn.deleted_at.is_(None),
        ).order_by(LearningTurn.created_at.desc()).limit(limit))).scalars().all()
        turns = [{
            "turn_id": row.id,
            "revision": row.revision,
            "capability": str((row.input or {}).get("capability") or "tutor"),
            "message": str((row.input or {}).get("message") or "")[:120],
            "goal": str(((row.result or {}).get("teaching") or {}).get("goal", {}).get("text") or ""),
            "strategy": str((((row.result or {}).get("teaching") or {}).get("strategy") or {}).get("intent") or ""),
            "status": row.status,
            "artifacts": [{
                "type": str((item or {}).get("type") or ""),
                "status": str((item or {}).get("status") or ""),
                "source_refs": list((item or {}).get("source_refs") or [])[:8],
                "summary": str(((item or {}).get("data") or {}).get("summary") or "")[:160],
            } for item in ((row.result or {}).get("artifacts") or [])[:3]],
        } for row in rows]
        try:
            snapshot = await LearningEvidenceSnapshotService().build(db, student, course_id)
            payload = snapshot.model_dump(mode="json")
        except Exception:
            payload = {}
        try:
            from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
            lifecycle_nodes = await LearningMemoryLifecycleService().list_nodes(
                db, student, course_id, limit=30,
            )
            lifecycle_available = True
        except Exception:
            # 迁移 054 未执行时保持旧 L1/L2/L3 记忆可用。
            lifecycle_nodes, lifecycle_available = [], False
        return {
            "course_id": course_id,
            "conversation_count": len(conversations),
            "lifecycle_nodes": lifecycle_nodes,
            "lifecycle_available": lifecycle_available,
            **read_learning_history(payload, turns),
        }
