"""视频转笔记异步任务 — 由 Redis 队列触发（视频导入功能）

流程：resolve URL → 拉视频元信息 → 拉字幕（无字幕明牌失败，一期无转写兜底）
→ LLM 生成笔记（超长分组 map-reduce）→ 时间戳标记替换为原片跳转链接
→ 结果写 video:result:{task_id}（TTL 24h），进度写 video:progress:{task_id}（TTL 2h）。
"""

import json
import logging
import time

import redis.asyncio as aioredis

from app.config import settings
from app.tasks.registry import task_handler
from app.video_pipeline import bilibili
from app.video_pipeline.note_generator import generate_note

logger = logging.getLogger(__name__)


@task_handler("video_note")
async def run_video_note(task_data: dict):
    """执行视频转笔记任务

    task_data:
    {
        "task_id": "uuid",
        "url": "原始链接",
        "bvid": "BVxxx",      # 提交时已解析（ai 入队端点做过）
        "p": 1,
        "output_key": "video:result:{task_id}"
    }
    """
    task_id = task_data.get("task_id", "unknown")
    url = task_data["url"]
    output_key = task_data.get("output_key", f"video:result:{task_id}")

    r = aioredis.from_url(settings.REDIS_URL)

    async def _push_progress(stage: str) -> None:
        try:
            payload = json.dumps({"stage": stage, "updated_at": int(time.time())})
            await r.set(f"video:progress:{task_id}", payload, ex=7200)
        except Exception as e:
            logger.warning(f"[VideoNote] Task {task_id}: progress push failed: {e}")

    result: dict = {"task_id": task_id, "status": "failed", "error": ""}
    try:
        await _push_progress("resolve")
        ref = await bilibili.resolve_video_url(url)
        await _push_progress("meta")
        meta = await bilibili.fetch_video_meta(ref)
        logger.info(f"[VideoNote] Task {task_id}: {meta.bvid} p{meta.p} 《{meta.title}》")

        await _push_progress("subtitle")
        subtitle = await bilibili.fetch_subtitle(ref, meta)
        logger.info(
            f"[VideoNote] Task {task_id}: subtitle {len(subtitle.segments)} segments "
            f"({subtitle.track_name})"
        )

        await _push_progress("generate")
        note = await generate_note(meta, subtitle.segments)
        logger.info(f"[VideoNote] Task {task_id}: note generated ({note.llm_calls} LLM calls)")

        result.update({
            "status": "completed",
            "title": meta.title,
            "uploader": meta.uploader,
            "duration": meta.duration,
            "url": meta.url,
            "bvid": meta.bvid,
            "p": meta.p,
            "subtitle_track": subtitle.track_name,
            "subtitle_segments": len(subtitle.segments),
            "llm_calls": note.llm_calls,
            "markdown": note.markdown,
        })
    except Exception as e:
        logger.error(f"[VideoNote] Task {task_id} failed: {e}", exc_info=True)
        result["error"] = str(e)

    try:
        await r.set(output_key, json.dumps(result, ensure_ascii=False), ex=86400)
    finally:
        await r.aclose()
    logger.info(f"[VideoNote] Task {task_id}: {result['status']}")
