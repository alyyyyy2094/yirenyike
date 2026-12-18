"""个人资料挂接建议、确认/拒绝与删除失效状态机。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.unit_of_work import commit_or_flush
from app.models.course import Course
from app.models.document_chunk import DocumentChunkRow
from app.models.kg_graph import KgGraph
from app.models.personal_attachment import PersonalKgAttachment
from app.models.source_document import SourceDocument
from app.services.course_scope import load_scope
from app.services.kg_identity import normalize_uid
from app.services.prerequisite_gap import EXCLUDED_NODE_TYPES, node_maps

MAX_QUOTE_CHARS = 160


def _attachment_dict(row: PersonalKgAttachment) -> dict:
    return {
        "id": row.id,
        "material_id": row.source_document_id,
        "material_graph_id": row.material_graph_id,
        "course_id": row.course_id,
        "base_graph_id": row.base_graph_id,
        "base_node_uid": row.base_node_uid,
        "base_node_name": row.base_node_name,
        "entity_text": row.entity_text,
        "quote": row.quote,
        "chunk_id": row.chunk_id,
        "match_type": row.match_type,
        "match_score": row.match_score,
        "status": row.status,
        "confirmed_at": row.confirmed_at.isoformat() if row.confirmed_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def _material_for_student(
    db: AsyncSession, student: int, material_id: int,
) -> SourceDocument | None:
    return (await db.execute(select(SourceDocument).where(
        SourceDocument.id == material_id,
        SourceDocument.owner_id == student,
        SourceDocument.is_public.is_(False),
    ))).scalar_one_or_none()


async def _course_and_root(
    db: AsyncSession, material: SourceDocument, course_id: int | None,
) -> tuple[Course | None, int | None]:
    course = None
    if course_id is not None:
        course = (await db.execute(select(Course).where(
            Course.course_id == course_id,
        ))).scalar_one_or_none()
    if course is None:
        material_graph = await db.get(KgGraph, material.kg_graph_id)
        if material_graph is not None and material_graph.course_id is not None:
            course = (await db.execute(select(Course).where(
                Course.course_id == material_graph.course_id,
            ))).scalar_one_or_none()
        if course is None:
            course = (await db.execute(select(Course).where(
                Course.kg_id == material.kg_graph_id,
            ))).scalar_one_or_none()
    if course is None or course.kg_id is None:
        return course, None
    return course, int(course.kg_id)

async def _standard_graph(db: AsyncSession, course_id: int):
    _, graph_data, _ = await load_scope(db, course_id)
    return graph_data or {}


async def _material_chunks(
    db: AsyncSession, student: int, material: SourceDocument,
):
    rows = (await db.execute(select(DocumentChunkRow).where(
        DocumentChunkRow.kg_graph_id == material.kg_graph_id,
    ).order_by(DocumentChunkRow.id.asc()))).scalars().all()
    out = []
    for row in rows:
        metadata = row.chunk_metadata if isinstance(row.chunk_metadata, dict) else {}
        if str(metadata.get("source") or "") != material.filename:
            continue
        if getattr(row, "owner_id", None) is not None and row.owner_id != student:
            continue
        if str(row.chunk_text or "").strip():
            out.append(row)
    return out


async def suggest_for_material(
    db: AsyncSession, student: int, material_id: int,
    course_id: int | None = None,
) -> list[dict]:
    """按现有图名字出口给建议；只写 suggested，绝不自动确认。"""
    material = await _material_for_student(db, student, material_id)
    if material is None:
        return []
    course, base_graph_id = await _course_and_root(db, material, course_id)
    if course is None or base_graph_id is None:
        return []
    graph_data = await _standard_graph(db, course.course_id)
    nodes = [n for n in graph_data.get("nodes", []) if isinstance(n, dict)]
    _, uid_groups, name_groups = node_maps(nodes)
    eligible = []
    for name, rows in name_groups.items():
        node = rows[0] if len(rows) == 1 else None
        if node is None or len(name) < 2:
            continue
        node_type = str(node.get("type") or "").strip().lower()
        role = str(node.get("node_role") or "").strip().lower()
        if node_type in EXCLUDED_NODE_TYPES or role in {
            "chapter", "section", "alias", "category", "external", "note", "unattached",
        }:
            continue
        uid = str(node.get("uid") or "").strip()
        if not uid:
            continue
        eligible.append((len(name), name, uid, node))
    eligible.sort(key=lambda item: -item[0])

    chunks = await _material_chunks(db, student, material)
    existing = (await db.execute(select(PersonalKgAttachment).where(
        PersonalKgAttachment.owner_id == student,
        PersonalKgAttachment.is_public.is_(False),
        PersonalKgAttachment.material_graph_id == material.kg_graph_id,
        PersonalKgAttachment.source_document_id == material.id,
    ))).scalars().all()
    keep_states = {
        (row.base_node_uid or row.base_node_name): row.status
        for row in existing if row.status in {"confirmed", "rejected"}
    }
    await db.execute(delete(PersonalKgAttachment).where(
        PersonalKgAttachment.owner_id == student,
        PersonalKgAttachment.is_public.is_(False),
        PersonalKgAttachment.material_graph_id == material.kg_graph_id,
        PersonalKgAttachment.source_document_id == material.id,
        PersonalKgAttachment.status == "suggested",
    ))

    created: list[PersonalKgAttachment] = []
    seen: set[str] = set()
    for chunk in chunks:
        text = str(chunk.chunk_text or "")
        for _, name, uid, node in eligible:
            if uid in seen or name not in text:
                continue
            existing_state = keep_states.get(uid)
            if uid in keep_states or existing_state in {"confirmed", "rejected"}:
                seen.add(uid)
                continue
            pos = text.find(name)
            if pos < 0:
                continue
            start = max(0, pos - 24)
            end = min(len(text), pos + len(name) + 76)
            quote = text[start:end]
            if len(quote) > MAX_QUOTE_CHARS:
                quote = quote[:MAX_QUOTE_CHARS]
            if quote not in text:
                continue
            row = PersonalKgAttachment(
                owner_id=student,
                is_public=False,
                course_id=course.course_id,
                base_graph_id=base_graph_id,
                base_node_uid=uid,
                base_node_name=str(node.get("name") or name),
                material_graph_id=material.kg_graph_id,
                source_document_id=material.id,
                chunk_id=str(chunk.id),
                entity_text=name,
                quote=quote,
                match_type="exact_name",
                match_score=1.0,
                status="suggested",
            )
            db.add(row)
            created.append(row)
            seen.add(uid)
            if len(created) >= 30:
                break
        if len(created) >= 30:
            break
    await commit_or_flush(db)
    for row in created:
        await db.refresh(row)
    return [_attachment_dict(row) for row in created]


async def list_attachments(
    db: AsyncSession, student: int, *,
    course_id: int | None = None,
    material_id: int | None = None,
) -> list[dict]:
    query = select(PersonalKgAttachment).where(
        PersonalKgAttachment.owner_id == student,
        PersonalKgAttachment.is_public.is_(False),
    )
    if material_id is not None:
        query = query.where(PersonalKgAttachment.source_document_id == material_id)
    if course_id is not None:
        query = query.where(PersonalKgAttachment.course_id == course_id)
    query = query.order_by(PersonalKgAttachment.id.asc())
    rows = (await db.execute(query)).scalars().all()
    return [_attachment_dict(row) for row in rows]


async def confirm_attachment(
    db: AsyncSession, student: int, attachment_id: int, *,
    base_node_uid: str | None = None,
    base_node_name: str | None = None,
) -> dict | None:
    row = (await db.execute(select(PersonalKgAttachment).where(
        PersonalKgAttachment.id == attachment_id,
        PersonalKgAttachment.owner_id == student,
        PersonalKgAttachment.is_public.is_(False),
    ))).scalar_one_or_none()
    if row is None:
        return None
    material = await _material_for_student(db, student, int(row.source_document_id or 0))
    if material is None or row.status == "stale":
        return None
    course, _ = await _course_and_root(db, material, row.course_id)
    if course is None:
        return None
    graph_data = await _standard_graph(db, course.course_id)
    nodes = [n for n in graph_data.get("nodes", []) if isinstance(n, dict)]
    _, uid_groups, name_groups = node_maps(nodes)
    target_uid = None
    try:
        target_uid = normalize_uid(base_node_uid)
    except ValueError:
        target_uid = None
    target_node = None
    if target_uid:
        candidate = uid_groups.get(target_uid) or []
        target_node = candidate[0] if len(candidate) == 1 else None
    elif base_node_name:
        candidate = name_groups.get(base_node_name.strip()) or []
        target_node = candidate[0] if len(candidate) == 1 else None
    if target_uid or base_node_name:
        if target_node is None:
            raise ValueError("目标标准知识点不存在或同名不唯一")
        row.base_node_uid = str(target_node.get("uid") or "").strip() or None
        row.base_node_name = str(target_node.get("name") or "").strip()
        row.match_type = "manual"
    if not row.base_node_uid:
        raise ValueError("挂接需要标准知识点 UID")
    # 同一资料同一标准点只保留一条确认记录，避免重复挂接。
    duplicates = (await db.execute(select(PersonalKgAttachment).where(
        PersonalKgAttachment.owner_id == student,
        PersonalKgAttachment.is_public.is_(False),
        PersonalKgAttachment.source_document_id == row.source_document_id,
        PersonalKgAttachment.base_node_uid == row.base_node_uid,
        PersonalKgAttachment.status == "confirmed",
        PersonalKgAttachment.id != row.id,
    ))).scalars().all()
    for other in duplicates:
        await db.delete(other)
    row.status = "confirmed"
    row.confirmed_at = datetime.utcnow()
    await commit_or_flush(db)
    await db.refresh(row)
    return _attachment_dict(row)


async def reject_attachment(
    db: AsyncSession, student: int, attachment_id: int,
) -> dict | None:
    row = (await db.execute(select(PersonalKgAttachment).where(
        PersonalKgAttachment.id == attachment_id,
        PersonalKgAttachment.owner_id == student,
        PersonalKgAttachment.is_public.is_(False),
    ))).scalar_one_or_none()
    if row is None:
        return None
    if row.status != "stale":
        row.status = "rejected"
    await commit_or_flush(db)
    await db.refresh(row)
    return _attachment_dict(row)


async def material_attachment_counts(
    db: AsyncSession, student: int,
) -> dict[int, dict[str, int]]:
    rows = (await db.execute(select(
        PersonalKgAttachment.source_document_id,
        PersonalKgAttachment.status,
        PersonalKgAttachment.id,
    ).where(
        PersonalKgAttachment.owner_id == student,
        PersonalKgAttachment.is_public.is_(False),
    ))).all()
    out: dict[int, dict[str, int]] = {}
    for source_id, status, _ in rows:
        if source_id is None:
            continue
        item = out.setdefault(int(source_id), {"attached_count": 0, "pending_attachment_count": 0})
        if status == "confirmed":
            item["attached_count"] += 1
        elif status == "suggested":
            item["pending_attachment_count"] += 1
    return out


async def mark_material_stale(
    db: AsyncSession, student: int | None, material_id: int,
) -> int:
    from sqlalchemy import update
    from app.core.account_scope import actor_id

    owner = student if student is not None else actor_id.get()
    if owner is None:
        return 0
    result = await db.execute(update(PersonalKgAttachment).where(
        PersonalKgAttachment.source_document_id == material_id,
        PersonalKgAttachment.owner_id == owner,
        PersonalKgAttachment.is_public.is_(False),
        PersonalKgAttachment.status != "stale",
    ).values(status="stale"))
    return int(result.rowcount or 0)
