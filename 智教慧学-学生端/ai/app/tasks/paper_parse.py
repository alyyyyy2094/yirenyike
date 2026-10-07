"""试卷解析异步任务 — 由 Redis 队列触发（kg_build 同款模式）"""

import json
import logging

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
    """
    task_id = task_data.get("task_id", "unknown")
    file_path = task_data["file_path"]
    output_key = task_data.get("output_key", f"exam:result:{task_id}")
    graph_name = task_data.get("graph_name")

    logger.info(f"[ExamParse] Task {task_id}: parsing paper {file_path} (graph={graph_name})")

    pipeline = ExamPipeline(graph_name=graph_name)
    try:
        result = await pipeline.run_from_file(file_path)
    except Exception as e:
        logger.error(f"[ExamParse] Task {task_id} crashed: {e}", exc_info=True)
        result = PaperParseResult(status="failed", error=str(e))

    r = aioredis.from_url(settings.REDIS_URL)
    await r.set(output_key, result.model_dump_json(), ex=86400)
    logger.info(f"[ExamParse] Task {task_id}: {result.status} ({result.question_count} questions)")
