"""KgGraphService -- 知识图谱元数据管理"""

import json
import logging
import os
import re
from typing import Optional
from uuid import uuid4

import redis.asyncio as aioredis
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.unit_of_work import commit_or_flush
from app.models.kg_graph import KgGraph
from app.schemas.kg_graph import KgGraphResponse

logger = logging.getLogger(__name__)


def sanitize_filename(filename: str) -> str:
    """清理文件名：保留中英文、数字，其余替换为 _，合并连续 _"""
    # 去除扩展名
    stem = os.path.splitext(filename)[0]
    # 保留中文、英文字母、数字
    cleaned = re.sub(r"[^一-龥a-zA-Z0-9]", "_", stem)
    # 合并连续下划线
    cleaned = re.sub(r"_+", "_", cleaned)
    # 去除首尾下划线
    cleaned = cleaned.strip("_")
    # 截断到 100 字符（为 UUID 和 kg_ 前缀留空间）
    return cleaned[:100]


class KgGraphService:
    """知识图谱元数据服务"""

    def _generate_graph_name(self, original_filename: str) -> str:
        """生成 graph_name: kg_{sanitized}_{uuid4[:8]}"""
        sanitized = sanitize_filename(original_filename)
        uid = uuid4().hex[:8]
        return f"kg_{sanitized}_{uid}"

    async def create_graph(
        self,
        original_filename: str,
        file_path: str,
        db: AsyncSession,
        course_id: int | None = None,
        scope: str = "material",
    ) -> KgGraphResponse:
        """创建图谱元数据记录（scope：base 基准图 / material 资料图，随手建图默认资料图）"""
        graph_name = self._generate_graph_name(original_filename)
        kg_graph = KgGraph(
            original_filename=original_filename,
            file_path=file_path,
            graph_name=graph_name,
            course_id=course_id,
            scope=scope if scope in ("base", "material") else "material",
            status="pending",
        )
        db.add(kg_graph)
        await commit_or_flush(db)
        await db.refresh(kg_graph)
        return KgGraphResponse.model_validate(kg_graph)

    async def list_graphs(
        self,
        db: AsyncSession,
        scope: str | None = None,
        *,
        owner_id: int | None = None,
        private_only: bool = False,
    ) -> list[KgGraphResponse]:
        """查询图谱列表，按创建时间降序；scope/归属可选过滤（base 基准 / material 资料）"""
        query = select(KgGraph).order_by(KgGraph.created_at.desc())
        if scope in ("base", "material"):
            query = query.where(KgGraph.scope == scope)
        if owner_id is not None:
            query = query.where(KgGraph.owner_id == owner_id)
        if private_only:
            query = query.where(KgGraph.is_public.is_(False))
        result = await db.scalars(query)
        graphs = result.all()
        return [KgGraphResponse.model_validate(g) for g in graphs]

    async def set_scope(
        self,
        graph_id: int,
        scope: str,
        db: AsyncSession,
    ) -> Optional[KgGraph]:
        """修改图谱分级标记（改善项 3）；图谱不存在返回 None"""
        if scope not in ("base", "material"):
            return None
        result = await db.scalars(select(KgGraph).where(KgGraph.id == graph_id))
        kg_graph = result.first()
        if kg_graph is None:
            return None
        kg_graph.scope = scope
        await commit_or_flush(db)
        return kg_graph

    async def save_quality_report(
        self,
        graph_id: int,
        quality_report: dict,
        db: AsyncSession,
    ) -> None:
        """保存构建质量报告（改善项 5，构建完成轮询回写时调用；失败安静降级不影响主流程）"""
        result = await db.scalars(select(KgGraph).where(KgGraph.id == graph_id))
        kg_graph = result.first()
        if kg_graph:
            kg_graph.quality_report = quality_report
            await commit_or_flush(db)

    async def get_graph_by_id(
        self,
        graph_id: int,
        db: AsyncSession,
    ) -> Optional[KgGraph]:
        """按 ID 查询图谱"""
        result = await db.execute(
            select(KgGraph).where(KgGraph.id == graph_id)
        )
        return result.scalar_one_or_none()

    async def touch_graph(self, graph_id: int, db: AsyncSession) -> None:
        """图内容被 AI 侧改写但统计未变时，bump 版本以失效图快照缓存。"""
        await db.execute(
            update(KgGraph).where(KgGraph.id == graph_id).values(updated_at=func.now())
        )
        await commit_or_flush(db)

    async def update_graph_stats(
        self,
        graph_id: int,
        node_count: int,
        edge_count: int,
        chunk_count: int,
        status: str,
        db: AsyncSession,
    ) -> None:
        """更新图谱统计信息（构建完成后调用）"""
        result = await db.execute(
            select(KgGraph).where(KgGraph.id == graph_id)
        )
        kg_graph = result.scalar_one_or_none()
        if kg_graph:
            kg_graph.node_count = node_count
            kg_graph.edge_count = edge_count
            kg_graph.chunk_count = chunk_count
            kg_graph.status = status
            await commit_or_flush(db)

    async def reconcile_pending_graphs(
        self,
        graphs: list[KgGraphResponse],
        db: AsyncSession,
    ) -> list[KgGraphResponse]:
        """对账：检查 pending 状态的图谱在 Redis 中的真实状态并更新 PostgreSQL

        当用户在构建完成前关闭了 KgPipeline 页面，前端轮询中断，
        PostgreSQL 中的状态会一直卡在 pending。此方法在 list_graphs
        时自动检查 Redis 中的构建结果，完成状态同步。
        """
        pending = [g for g in graphs if g.status == "pending"]
        if not pending:
            return graphs

        r = aioredis.from_url(settings.REDIS_URL)
        try:
            for g in pending:
                task_id_raw = await r.get(f"kg:graph_task:{g.id}")
                if not task_id_raw:
                    continue
                task_id = task_id_raw.decode() if isinstance(task_id_raw, bytes) else task_id_raw

                result_raw = await r.get(f"kg:result:{task_id}")
                if not result_raw:
                    continue

                result = json.loads(result_raw) if isinstance(result_raw, bytes) else json.loads(result_raw)
                status = result.get("status")
                if status in ("completed", "failed"):
                    if status == "completed":
                        await self.update_graph_stats(
                            graph_id=g.id,
                            node_count=result.get("nodes", 0),
                            edge_count=result.get("edges", 0),
                            chunk_count=result.get("chunks", 0),
                            status="completed",
                            db=db,
                        )
                        g.node_count = result.get("nodes", 0)
                        g.edge_count = result.get("edges", 0)
                        g.chunk_count = result.get("chunks", 0)
                        g.status = "completed"
                        logger.info(f"Reconciled kg_graph {g.id}: pending → completed")
                    else:
                        await self.update_graph_stats(
                            graph_id=g.id,
                            node_count=0,
                            edge_count=0,
                            chunk_count=0,
                            status="failed",
                            db=db,
                        )
                        g.status = "failed"
                        logger.info(f"Reconciled kg_graph {g.id}: pending → failed")
        finally:
            await r.aclose()

        return graphs

    async def delete_graph(
        self,
        graph_id: int,
        db: AsyncSession,
    ) -> Optional[str]:
        """删除图谱元数据记录，返回 graph_name（用于通知 AI 引擎清图）"""
        kg_graph = await self.get_graph_by_id(graph_id, db)
        if kg_graph is None:
            return None
        graph_name = kg_graph.graph_name
        file_path = kg_graph.file_path
        await db.execute(delete(KgGraph).where(KgGraph.id == graph_id))
        await commit_or_flush(db)
        # 清理本地文件
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass
        return graph_name
