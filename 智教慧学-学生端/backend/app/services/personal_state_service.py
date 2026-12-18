"""个人资料挂接与本人错题/卡点状态的只读基础服务。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_chunk import DocumentChunkRow
from app.models.exercise_record import ExerciseRecord
from app.models.mistake_pattern import MistakePattern
from app.models.personal_attachment import PersonalKgAttachment
from app.models.source_document import SourceDocument
from app.models.stuck_point import StuckPoint
from app.services.course_scope import load_scope
from app.services.kg_identity import normalize_uid
from app.services.prerequisite_gap import node_maps

PACK_MAX_ATTACHMENTS = 3
PACK_MAX_WRONG_NODES = 5


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _empty_stats() -> dict[str, Any]:
    return {
        "wrong_count": 0,
        "mistake_active": 0,
        "stuck_open": 0,
        "last_wrong_at": None,
    }


def _resolve_node(row, uid_groups, name_groups) -> dict[str, Any] | None:
    try:
        uid = normalize_uid(getattr(row, "kg_node_uid", None))
    except ValueError:
        uid = None
    if uid:
        rows = uid_groups.get(uid) or []
        return rows[0] if len(rows) == 1 else None
    name = str(getattr(row, "kg_node_name", "") or "").strip()
    if not name:
        return None
    rows = name_groups.get(name) or []
    return rows[0] if len(rows) == 1 else None


def graph_node_groups(graph_data: dict[str, Any] | None):
    nodes = [n for n in (graph_data or {}).get("nodes", []) if isinstance(n, dict)]
    _, uid_groups, name_groups = node_maps(nodes)
    return nodes, uid_groups, name_groups


class PersonalStateService:
    """按当前学生聚合错题/卡点/共性，全部 UID 优先、同名歧义不猜。"""

    async def wrong_node_stats(
        self,
        db: AsyncSession,
        student: int,
        course_id: int,
        *,
        graph_data: dict[str, Any] | None = None,
        kg_id: int | None = None,
    ) -> dict[str, dict[str, Any]]:
        if graph_data is None:
            try:
                _, graph_data, _ = await load_scope(db, course_id)
            except Exception:  # noqa: BLE001 — 图暂不可用时返回空而不是猜
                return {}
        nodes, uid_groups, name_groups = graph_node_groups(graph_data)
        if not nodes:
            return {}
        stats: dict[str, dict[str, Any]] = {}

        def bucket(node: dict[str, Any]) -> dict[str, Any]:
            uid = str(node.get("uid") or "").strip()
            if not uid:
                return {}
            if uid not in stats:
                stats[uid] = {
                    "node_uid": uid,
                    "node_name": str(node.get("name") or ""),
                    **_empty_stats(),
                }
            return stats[uid]

        wrong_query = select(ExerciseRecord).where(
            ExerciseRecord.stu_id == student,
            ExerciseRecord.course_id == course_id,
            ExerciseRecord.do_isTrue.is_(False),
        )
        if kg_id is not None:
            wrong_query = wrong_query.where(
                or_(ExerciseRecord.kg_id.is_(None), ExerciseRecord.kg_id == kg_id)
            )
        wrong_rows = (await db.execute(wrong_query)).scalars().all()
        for row in wrong_rows:
            node = _resolve_node(row, uid_groups, name_groups)
            if node is None:
                continue
            target = bucket(node)
            if not target:
                continue
            target["wrong_count"] += 1
            stamp = _iso(row.created_at)
            if stamp and (target["last_wrong_at"] is None or stamp > target["last_wrong_at"]):
                target["last_wrong_at"] = stamp

        scope_filter = (
            [] if kg_id is None else
            [or_(MistakePattern.kg_id.is_(None), MistakePattern.kg_id == kg_id)]
        )
        mistake_rows = (await db.execute(
            select(MistakePattern).where(
                MistakePattern.stu_id == student,
                MistakePattern.status == "active",
                *scope_filter,
            )
        )).scalars().all()
        for row in mistake_rows:
            node = _resolve_node(row, uid_groups, name_groups)
            target = bucket(node) if node is not None else None
            if target:
                target["mistake_active"] += 1

        scope_filter = (
            [] if kg_id is None else
            [or_(StuckPoint.kg_id.is_(None), StuckPoint.kg_id == kg_id)]
        )
        stuck_rows = (await db.execute(
            select(StuckPoint).where(
                StuckPoint.stu_id == student,
                StuckPoint.status == "open",
                *scope_filter,
            )
        )).scalars().all()
        for row in stuck_rows:
            node = _resolve_node(row, uid_groups, name_groups)
            target = bucket(node) if node is not None else None
            if target:
                target["stuck_open"] += 1

        return {uid: item for uid, item in stats.items() if any(
            item[key] for key in ("wrong_count", "mistake_active", "stuck_open")
        )}

    async def attachment_counts(
        self, db: AsyncSession, student: int, course_id: int,
        *, base_node_uids: set[str] | None = None,
    ) -> dict[str, int]:
        query = select(
            PersonalKgAttachment.base_node_uid, func.count(),
        ).where(
            PersonalKgAttachment.owner_id == student,
            PersonalKgAttachment.course_id == course_id,
            PersonalKgAttachment.is_public.is_(False),
            PersonalKgAttachment.status == "confirmed",
            PersonalKgAttachment.base_node_uid.isnot(None),
        )
        if base_node_uids is not None:
            if not base_node_uids:
                return {}
            query = query.where(PersonalKgAttachment.base_node_uid.in_(sorted(base_node_uids)))
        rows = (await db.execute(query.group_by(PersonalKgAttachment.base_node_uid))).all()
        return {str(uid): int(count) for uid, count in rows if uid}

    async def personal_for_pack(
        self,
        db: AsyncSession,
        student: int,
        course_id: int,
        pack: dict[str, Any],
        graph_data: dict[str, Any],
        *,
        kg_id: int | None = None,
    ) -> dict[str, Any]:
        """生成 knowledge-pack.personal；失败由调用方降级为 unavailable。"""
        attachments_payload: list[dict[str, Any]] = []
        wrong_nodes: list[dict[str, Any]] = []
        try:
            relevance: list[str] = []
            for item in (
                [pack.get("current")] + list(pack.get("prerequisites") or [])
                + list(pack.get("neighbors") or []) + list(pack.get("counterparts") or [])
            ):
                if not isinstance(item, dict):
                    continue
                uid = str(item.get("node_uid") or "").strip()
                if uid and uid not in relevance:
                    relevance.append(uid)
            names = {
                str(item.get("node_name") or "").strip()
                for item in (
                    [pack.get("current")] + list(pack.get("prerequisites") or [])
                    + list(pack.get("neighbors") or []) + list(pack.get("counterparts") or [])
                ) if isinstance(item, dict) and str(item.get("node_name") or "").strip()
            }

            rows = (await db.execute(
                select(PersonalKgAttachment, SourceDocument).join(
                    SourceDocument,
                    SourceDocument.id == PersonalKgAttachment.source_document_id,
                ).where(
                    PersonalKgAttachment.owner_id == student,
                    PersonalKgAttachment.is_public.is_(False),
                    PersonalKgAttachment.course_id == course_id,
                    PersonalKgAttachment.status == "confirmed",
                    SourceDocument.owner_id == student,
                    SourceDocument.is_public.is_(False),
                )
            )).all()
            by_uid = {uid: index for index, uid in enumerate(relevance)}
            candidates = []
            for attachment, document in rows:
                if (
                    attachment.base_node_uid not in relevance
                    and attachment.base_node_name not in names
                ):
                    continue
                quote = str(attachment.quote or "")
                chunk_id = str(attachment.chunk_id or "").strip()
                if not quote or not chunk_id:
                    continue
                await self._verify_owned_chunk(
                    db, student, document, chunk_id, quote,
                )
                rank = by_uid.get(attachment.base_node_uid, len(relevance))
                candidates.append((rank, attachment.id, attachment, document, quote, chunk_id))
            candidates.sort(key=lambda item: (item[0], item[1]))
            for _, _, attachment, document, quote, chunk_id in candidates[:PACK_MAX_ATTACHMENTS]:
                attachments_payload.append({
                    "node_uid": attachment.base_node_uid,
                    "node_name": attachment.base_node_name,
                    "material_id": document.id,
                    "filename": document.filename,
                    "quote": quote,
                    "chunk_id": chunk_id,
                    "confirmed": True,
                })

            stats = await self.wrong_node_stats(
                db, student, course_id, graph_data=graph_data, kg_id=kg_id,
            )
            wrong_candidates = []
            for uid, item in stats.items():
                if uid not in relevance:
                    continue
                wrong_candidates.append((by_uid.get(uid, len(relevance)), uid, item))
            wrong_candidates.sort(
                key=lambda entry: (
                    entry[0], -int(entry[2].get("wrong_count") or 0), entry[1],
                )
            )
            for _, uid, item in wrong_candidates[:PACK_MAX_WRONG_NODES]:
                wrong_nodes.append({
                    "node_uid": item["node_uid"],
                    "node_name": item["node_name"],
                    "wrong_count": int(item["wrong_count"]),
                    "mistake_active": int(item["mistake_active"]),
                    "stuck_open": int(item["stuck_open"]),
                    "last_wrong_at": item.get("last_wrong_at"),
                })
        except Exception:  # noqa: BLE001 — 个人数据失败不影响图谱小包
            return {
                "status": "unavailable",
                "attachments": [],
                "wrong_nodes": [],
                "limits": {
                    "max_attachments": PACK_MAX_ATTACHMENTS,
                    "max_wrong_nodes": PACK_MAX_WRONG_NODES,
                },
            }
        status = "ok" if (attachments_payload or wrong_nodes) else "none"
        return {
            "status": status,
            "attachments": attachments_payload,
            "wrong_nodes": wrong_nodes,
            "limits": {
                "max_attachments": PACK_MAX_ATTACHMENTS,
                "max_wrong_nodes": PACK_MAX_WRONG_NODES,
            },
        }

    async def _verify_owned_chunk(
        self, db: AsyncSession, student: int, document: SourceDocument,
        chunk_id: str, quote: str,
    ) -> None:
        if not chunk_id.isdigit():
            raise ValueError("chunk_id 非法")
        row = (await db.execute(select(DocumentChunkRow).where(
            DocumentChunkRow.id == int(chunk_id),
        ))).scalar_one_or_none()
        if row is None:
            raise ValueError("个人资料切片不存在")
        if row.kg_graph_id != document.kg_graph_id:
            raise ValueError("个人资料切片不属于当前资料")
        if getattr(row, "owner_id", None) is not None and row.owner_id != student:
            raise ValueError("个人资料切片不属于当前账号")
        metadata = row.chunk_metadata if isinstance(row.chunk_metadata, dict) else {}
        if str(metadata.get("source") or "") != document.filename:
            raise ValueError("个人资料切片来源不匹配")
        if quote not in str(row.chunk_text or ""):
            raise ValueError("个人资料引文与切片原文不一致")

    async def node_personal_states(
        self, db: AsyncSession, student: int, course_id: int,
        *, node_uid: str | None, node_name: str | None,
        graph_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        attachments_rows = (await db.execute(
            select(PersonalKgAttachment, SourceDocument).join(
                SourceDocument,
                SourceDocument.id == PersonalKgAttachment.source_document_id,
            ).where(
                PersonalKgAttachment.owner_id == student,
                PersonalKgAttachment.is_public.is_(False),
                PersonalKgAttachment.course_id == course_id,
                PersonalKgAttachment.status == "confirmed",
                SourceDocument.owner_id == student,
                SourceDocument.is_public.is_(False),
            )
        )).all()
        attachments = []
        for attachment, document in attachments_rows:
            if node_uid and attachment.base_node_uid != node_uid:
                if not (not attachment.base_node_uid and node_name and attachment.base_node_name == node_name):
                    continue
            elif not node_uid:
                if not node_name or attachment.base_node_name != node_name:
                    continue
            if not attachment.quote or not attachment.chunk_id:
                continue
            try:
                await self._verify_owned_chunk(
                    db, student, document, str(attachment.chunk_id), str(attachment.quote),
                )
            except ValueError:
                continue
            attachments.append({
                "material_id": document.id,
                "filename": document.filename,
                "quote": attachment.quote,
                "chunk_id": str(attachment.chunk_id),
                "base_node_uid": attachment.base_node_uid,
                "base_node_name": attachment.base_node_name,
                "confirmed_at": _iso(attachment.confirmed_at),
            })
        stats = {}
        if node_uid or graph_data is not None:
            all_stats = await self.wrong_node_stats(
                db, student, course_id, graph_data=graph_data,
            )
            uid = str(node_uid or "").strip()
            if not uid and node_name:
                nodes, _, name_groups = graph_node_groups(graph_data)
                rows = name_groups.get(node_name) or []
                if len(rows) == 1:
                    uid = str(rows[0].get("uid") or "").strip()
            stats = all_stats.get(uid, _empty_stats())
        return {
            "status": "ok",
            "node_uid": node_uid,
            "node_name": node_name,
            "attachments": attachments,
            "wrong_count": int(stats.get("wrong_count") or 0),
            "mistake_active": int(stats.get("mistake_active") or 0),
            "stuck_open": int(stats.get("stuck_open") or 0),
            "last_wrong_at": stats.get("last_wrong_at"),
        }
