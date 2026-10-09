"""知识图谱路由"""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.database import async_session
from app.core.deps import get_current_user_optional
from app.schemas.kg_graph import KgGraphResponse, KgGraphScopeUpdate
from app.services.kg_graph_service import KgGraphService

router = APIRouter()


@router.get("/graphs", response_model=list[KgGraphResponse])
async def list_graphs(scope: str | None = Query(default=None),
                      current_user: dict = Depends(get_current_user_optional)):
    """获取知识图谱列表（含 pending 状态自动对账）；scope 可选过滤 base 基准图 / material 资料图"""
    kg_service = KgGraphService()
    async with async_session() as db:
        graphs = await kg_service.list_graphs(db, scope=scope)
        # 对账：将 Redis 中已完成但 PostgreSQL 还卡在 pending 的图谱状态同步过来
        graphs = await kg_service.reconcile_pending_graphs(graphs, db)
    return graphs


@router.put("/graphs/{graph_id}/scope", response_model=KgGraphResponse)
async def set_graph_scope(graph_id: int, data: KgGraphScopeUpdate,
                          current_user: dict = Depends(get_current_user_optional)):
    """修改图谱分级标记（改善项 3）：base 基准图 / material 资料图"""
    if data.scope not in ("base", "material"):
        raise HTTPException(status_code=400, detail="scope 只能为 base 或 material")
    kg_service = KgGraphService()
    async with async_session() as db:
        graph = await kg_service.set_scope(graph_id, data.scope, db)
        if graph is None:
            raise HTTPException(status_code=404, detail="图谱不存在")
        return KgGraphResponse.model_validate(graph)


@router.get("/graphs/{graph_id}/stats")
async def get_graph_stats(graph_id: int):
    """获取图谱资源统计（供删除确认用）"""
    from sqlalchemy import text

    kg_service = KgGraphService()
    async with async_session() as db:
        kg_record = await kg_service.get_graph_by_id(graph_id, db)
        if kg_record is None:
            raise HTTPException(status_code=404, detail="图谱不存在")

        result = await db.execute(
            text("SELECT COUNT(*) FROM document_chunks WHERE kg_graph_id = :gid"),
            {"gid": graph_id},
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
    current_user: dict = Depends(get_current_user_optional),
):
    """删除知识图谱（同时清理 AGE 图、document_chunks 和本地文件）"""
    import logging

    logger = logging.getLogger(__name__)
    kg_service = KgGraphService()

    # Step 1: Verify graph exists and get graph_name (without deleting yet)
    async with async_session() as db:
        kg_record = await kg_service.get_graph_by_id(graph_id, db)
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

    # Step 1.5: Delete document_chunks for this graph
    from sqlalchemy import text

    async with async_session() as db:
        await db.execute(
            text("DELETE FROM document_chunks WHERE kg_graph_id = :gid"),
            {"gid": graph_id},
        )
        await db.commit()

    # Step 2: Call AI engine to clear AGE graph (before deleting DB record)
    try:
        import httpx
        from app.core.config import settings

        async with httpx.AsyncClient(trust_env=False, timeout=30.0) as client:
            await client.post(
                f"{settings.AI_SERVICE_URL}/kg/graph/delete",
                headers={"X-Service-Token": settings.AI_SERVICE_TOKEN},
                params={"graph_name": graph_name},
            )
    except Exception as e:
        logger.warning(f"Failed to clear AGE graph {graph_name}: {e}")

    # Step 3: Delete PostgreSQL record and local file
    async with async_session() as db:
        await kg_service.delete_graph(graph_id, db)

    return {"status": "ok", "graph_id": graph_id}
