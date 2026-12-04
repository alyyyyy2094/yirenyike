"""试卷解析异步任务 — 由 Redis 队列触发（kg_build 同款模式）"""

import json
import logging
import os

import redis.asyncio as aioredis

from app.config import settings
from app.exam_pipeline.models import PaperParseResult
from app.exam_pipeline.pipeline import ExamPipeline
from app.tasks.registry import task_handler

logger = logging.getLogger(__name__)


@task_handler("paper_parse")
async def run_paper_parse(task_data: dict):
    """执行试卷解析任务

    task_data:
    {
        "task_id": "uuid",
        "file_path": "/path/to/paper.pdf",
        "output_key": "exam:result:{task_id}",
        "graph_name": "kg_xxx"   # 挂接目标基准图名
    }

    解析产出的试卷 markdown 全文另存 exam:text:{task_id}（TTL 24h）——
    不进结果 JSON（状态轮询响应会膨胀），backend 回写时取走存 exam_papers.paper_text，
    供确认落定后切片进检索域（deep 指定该卷作答）。
    """
    task_id = task_data.get("task_id", "unknown")
    file_path = task_data["file_path"]
    output_key = task_data.get("output_key", f"exam:result:{task_id}")
    graph_name = task_data.get("graph_name")

    logger.info(f"[ExamParse] Task {task_id}: parsing paper {file_path} (graph={graph_name})")

    pipeline = ExamPipeline(graph_name=graph_name)
    md_text = ""
    try:
        result = await pipeline.run_from_file(file_path)
    except Exception as e:
        logger.error(f"[ExamParse] Task {task_id} crashed: {e}", exc_info=True)
        result = PaperParseResult(status="failed", error=str(e))

    # 解析成功时尽量带回试卷全文（MD/TXT 直读文件；PDF 从 OCR 中间产物已不可得，
    # 由 pipeline.run_from_file 内部消费——这里按 pipeline 暴露的 last_markdown 兜底）
    md_text = getattr(pipeline, "last_markdown", "") or ""
    if not md_text:
        suffix = os.path.splitext(file_path)[1].lower()
        if suffix in (".md", ".txt"):
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    md_text = f.read()
            except OSError:
                md_text = ""

    r = aioredis.from_url(settings.REDIS_URL)
    try:
        if result.status == "pending_confirm" and md_text:
            await r.set(f"exam:text:{task_id}", md_text, ex=86400)
        await r.set(output_key, result.model_dump_json(), ex=86400)
    except Exception as e:
        logger.error(f"[ExamParse] Task {task_id}: failed to write result {output_key}: {e}", exc_info=True)
        raise
    finally:
        await r.aclose()
    logger.info(f"[ExamParse] Task {task_id}: {result.status} ({result.question_count} questions)")
