"""Material 服务 — 个人资料存档的数据访问与删除语义

路由层不直接构造查询（service 层模式，与 practice/mastery 一致）。
删除语义：删存档 + 删该资料的检索切片；已并入图谱的知识贡献不回抽。
"""
from app.core.unit_of_work import commit_or_flush
from sqlalchemy import select as sqa_select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_chunk import delete_chunks_for_source
from app.models.source_document import SourceDocument


async def list_materials(db: AsyncSession, kg_graph_id: int | None = None) -> list[SourceDocument]:
    """资料清单（可按基准图过滤；按并入时间倒序）"""
    query = sqa_select(SourceDocument)
    if kg_graph_id is not None:
        query = query.where(SourceDocument.kg_graph_id == kg_graph_id)
    query = query.order_by(SourceDocument.created_at.desc(), SourceDocument.id.desc())
    return list((await db.execute(query)).scalars().all())


async def get_material(db: AsyncSession, material_id: int) -> SourceDocument | None:
    """按主键取资料行；不存在返回 None"""
    return (await db.execute(sqa_select(SourceDocument).where(SourceDocument.id == material_id))).scalar_one_or_none()


async def delete_material(db: AsyncSession, material_id: int) -> dict | None:
    """删除资料：删原文存档 + 删检索切片；个人挂接标记 stale。资料不存在返回 None。"""
    row = await get_material(db, material_id)
    if row is None:
        return None
    from app.core.account_scope import actor_id
    from app.services.personal_attach_service import mark_material_stale
    stale_count = await mark_material_stale(db, actor_id.get(), material_id)
    deleted_chunks = await delete_chunks_for_source(db, row.kg_graph_id, row.filename)
    await db.delete(row)
    await commit_or_flush(db)
    return {"id": material_id, "deleted_chunks": deleted_chunks, "stale_attachments": stale_count}
