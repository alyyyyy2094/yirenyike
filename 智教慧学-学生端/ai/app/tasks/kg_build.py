"""知识图谱构建异步任务 — 由 Redis 队列触发"""

import json
import logging

import networkx as nx
import redis.asyncio as aioredis

from app.config import settings
from app.kg_pipeline.pipeline import KGPipeline
from app.kg_pipeline.models import PipelineResult
from app.tasks.registry import task_handler


logger = logging.getLogger(__name__)


@task_handler("kg_build")
async def run_kg_build(task_data: dict):
    """执行知识图谱构建任务

    task_data:
    {
        "task_id": "uuid",
        "file_path": "/path/to/document.pdf",
        "output_key": "kg:result:{task_id}",
        "graph_name": "kg_xxx",   # 可选；追加模式为必填（目标基准图）
        "kg_graph_id": 123,       # 可选，入库时关联 graph 记录
        "append": true            # 可选，追加合并模式：产出合并预览后挂起等确认
    }
    """
    task_id = task_data.get("task_id", "unknown")
    try:
        file_path = task_data["file_path"]
    except KeyError:
        raise ValueError("kg_build 任务缺少 file_path") from None
    output_key = task_data.get("output_key", f"kg:result:{task_id}")
    graph_name = task_data.get("graph_name")  # 可选，为空则从数据库 kg_graphs 解析默认图谱
    kg_graph_id = task_data.get("kg_graph_id")  # 可选，入库时关联 graph 记录
    append = bool(task_data.get("append"))

    logger.info(
        f"[KGBuild] Task {task_id}: building KG from {file_path} "
        f"(kg_graph_id={kg_graph_id}, append={append})"
    )

    # 构建进度回调（改善项 5）：chunk 级进度写 Redis kg:progress:{task_id}，
    # 状态接口在 result 未就绪时透出，前端进度条替代"完成前永远 processing"的黑箱等待
    async def _push_progress(stage: str, done: int, total: int) -> None:
        # 进度只是观测信息，Redis 抖动不能中断建图主流程。
        try:
            import time as _time
            r = aioredis.from_url(settings.REDIS_URL)
            try:
                payload = json.dumps({
                    "stage": stage, "done": done, "total": total,
                    "updated_at": int(_time.time()),
                })
                await r.set(f"kg:progress:{task_id}", payload, ex=7200)
            finally:
                await r.aclose()
        except Exception as e:
            logger.warning(f"[KGBuild] Task {task_id}: progress push failed: {e}")

    pipeline = None
    try:
        pipeline = KGPipeline(graph_name=graph_name, progress_callback=_push_progress)
        result = await pipeline.run_from_file(file_path, kg_graph_id=kg_graph_id, append_target=append)
    except Exception as e:
        logger.error(f"[KGBuild] Task {task_id} crashed: {e}", exc_info=True)
        result = PipelineResult(status="failed", error=str(e))

    r = aioredis.from_url(settings.REDIS_URL)
    try:
        result = await _finish_kg_build(
            r, task_id=task_id, output_key=output_key, graph_name=graph_name,
            kg_graph_id=kg_graph_id, pipeline=pipeline, result=result,
            source_name=task_data.get("source_name") or "",
        )
    finally:
        await r.aclose()

    logger.info(f"[KGBuild] Task {task_id}: {result.status}")


async def _finish_kg_build(*, r, task_id: str, output_key: str, graph_name: str | None,
                           kg_graph_id: int | None, pipeline, result: PipelineResult,
                           source_name: str) -> PipelineResult:
    """落待确认缓存与最终结果；Redis 写失败向上抛出，由 worker 记录并继续消费。"""
    # 追加合并：把待确认的内存图缓存进 Redis（TTL 1 小时），确认后由 confirm 接口落库。
    # 切片一并缓存：确认落库后补灌 pgvector，让笔记内容进入 RAG 检索域——
    # 切片序列化失败只降级"无检索切片"，不阻断合并主流程。
    if result.status == "pending_confirm":
        try:
            chunks_payload = [
                {
                    "text": c.text,
                    "chunk_index": c.chunk_index,
                    "heading_path": c.heading_path,
                }
                for c in (pipeline._pending_chunks or [])
            ]
        except Exception as e:
            logger.warning(f"[KGBuild] Task {task_id}: chunk serialization failed, merge will skip ingestion: {e}")
            chunks_payload = []
        try:
            pending = {
                "graph": nx.node_link_data(pipeline._pending_graph),
                "graph_name": graph_name,
                "kg_graph_id": kg_graph_id,
                "chunks": chunks_payload,
                "source_name": source_name,
            }
            await r.set(f"kg:pending:{task_id}", json.dumps(pending), ex=3600)
            logger.info(
                f"[KGBuild] Task {task_id}: pending merge graph cached "
                f"(TTL 1h, chunks={len(chunks_payload)})"
            )
        except Exception as e:
            logger.error(f"[KGBuild] Task {task_id}: failed to cache pending graph: {e}", exc_info=True)
            result = PipelineResult(status="failed", error=f"合并预览缓存失败: {e}")

    try:
        await r.set(output_key, result.model_dump_json(), ex=86400)
    except Exception as e:
        logger.error(
            f"[KGBuild] Task {task_id}: failed to write result to {output_key}: {e}",
            exc_info=True,
        )
        raise
    return result
