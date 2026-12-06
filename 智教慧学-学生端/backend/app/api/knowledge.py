"""知识图谱路由"""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.database import async_session
from app.schemas.learning_gateway_out import GraphStats
from app.core.deps import get_current_user
from app.schemas.kg_graph import KgGraphResponse, KgGraphScopeUpdate
from app.services.kg_graph_service import KgGraphService
from app.core.account_scope import require_graph, service_headers
from app.core.unit_of_work import commit_or_flush

router = APIRouter()


@router.get("/graphs", response_model=list[KgGraphResponse])
async def list_graphs(scope: str | None = Query(default=None),
                      current_user: dict = Depends(get_current_user)):
    """获取知识图谱列表（含 pending 状态自动对账）；scope 可选过滤 base 基准图 / material 资料图"""
    kg_service = KgGraphService()
    async with async_session() as db:
        graphs = await kg_service.list_graphs(db, scope=scope)
        # 对账：将 Redis 中已完成但 PostgreSQL 还卡在 pending 的图谱状态同步过来
        graphs = await kg_service.reconcile_pending_graphs(graphs, db)
    return graphs


@router.put("/graphs/{graph_id}/scope", response_model=KgGraphResponse)
async def set_graph_scope(graph_id: int, data: KgGraphScopeUpdate,
                          current_user: dict = Depends(get_current_user)):
    """修改图谱分级标记（改善项 3）：base 基准图 / material 资料图"""
    if data.scope not in ("base", "material"):
        raise HTTPException(status_code=400, detail="scope 只能为 base 或 material")
    kg_service = KgGraphService()
    async with async_session() as db:
        await require_graph(db, graph_id=graph_id, write=True)
        graph = await kg_service.set_scope(graph_id, data.scope, db)
        if graph is None:
            raise HTTPException(status_code=404, detail="图谱不存在")
        return KgGraphResponse.model_validate(graph)


@router.get("/graphs/{graph_id}/stats", response_model=GraphStats)
async def get_graph_stats(graph_id: int):
    """获取图谱资源统计（供删除确认用）"""
    from sqlalchemy import select, func
    from app.models.document_chunk import DocumentChunkRow

    kg_service = KgGraphService()
    async with async_session() as db:
        kg_record = await require_graph(db, graph_id=graph_id)
        if kg_record is None:
            raise HTTPException(status_code=404, detail="图谱不存在")

        result = await db.execute(
            select(func.count()).select_from(DocumentChunkRow).where(DocumentChunkRow.kg_graph_id == graph_id),
        )
        chunk_count = result.scalar() or 0

    return {
        "graph_id": graph_id,
        "graph_name": kg_record.graph_name,
        "original_filename": kg_record.original_filename,
        "node_count": kg_record.node_count,
        "edge_count": kg_record.edge_count,
        "chunk_count": chunk_count,
        "status": kg_record.status,
    }


@router.delete("/graphs/{graph_id}")
async def delete_graph(
    graph_id: int,
    current_user: dict = Depends(get_current_user),
):
    """删除知识图谱（同时清理 AGE 图、document_chunks 和本地文件）

    失败=未删除：AGE 清理失败时保留 kg_graphs 记录并 502 明牌可重试，
    不静默留孤儿图（STATUS 已知问题 5 治本——原实现不校验 ai 响应状态，
    ai 报错也照常删行，图数据成为无记录的孤儿）。
    """
    import logging

    logger = logging.getLogger(__name__)
    kg_service = KgGraphService()

    # Step 1: Verify graph exists and get graph_name (without deleting yet)
    async with async_session() as db:
        kg_record = await require_graph(db, graph_id=graph_id, write=True)
        if kg_record is None:
            raise HTTPException(status_code=404, detail="图谱不存在")
        if kg_record.status == "pending":
            raise HTTPException(status_code=400, detail="图谱正在构建中，无法删除")
        # 基准图误删保护（改善项 3）：合并目标与掌握度挂接的根基，先降级为资料图才能删
        if kg_record.scope == "base":
            raise HTTPException(
                status_code=400,
                detail="基准图谱受保护：先把「基准图」改标记为「资料图」，再删除",
            )
        graph_name = kg_record.graph_name

    # Step 2: Call AI engine to clear AGE graph (before deleting DB record)
    import httpx
    from app.core.config import settings

    last_error: Exception | None = None
    for attempt in range(2):
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=30.0) as client:
                resp = await client.post(
                    f"{settings.AI_SERVICE_URL}/kg/graph/delete",
                    headers=service_headers(),
                    params={"graph_name": graph_name},
                )
                resp.raise_for_status()
            last_error = None
            break
        except Exception as e:
            last_error = e
            logger.warning(f"AGE 清理失败（第 {attempt + 1} 次）graph={graph_name}: {e}")
    if last_error is not None:
        raise HTTPException(
            status_code=502,
            detail=f"图谱数据清理失败（{last_error}），图谱记录已保留，请稍后重试删除",
        )

    # Step 3: AGE 清理成功后才删检索切片与 PostgreSQL 记录（失败时零副作用，可重试）
    from sqlalchemy import delete
    from app.models.document_chunk import DocumentChunkRow

    async with async_session() as db:
        await db.execute(
            delete(DocumentChunkRow).where(DocumentChunkRow.kg_graph_id == graph_id),
        )
        await commit_or_flush(db)

    async with async_session() as db:
        await kg_service.delete_graph(graph_id, db)

    return {"status": "ok", "graph_id": graph_id}
