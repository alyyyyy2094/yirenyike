"""视频导入路由 — B 站视频转笔记任务提交/状态（服务间，X-Service-Token）

照 exam.py 骨架：backend 网关转发入队（chuma:tasks），worker 执行 video_note，
结果写 video:result:{task_id}（TTL 24h），backend 轮询状态回写 video_notes 表。
"""

import json
import logging
import uuid

import redis.asyncio as aioredis
from fastapi import APIRouter, Body, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.video_pipeline.bilibili import BiliUrlError, resolve_video_url

logger = logging.getLogger(__name__)

router = APIRouter()


class VideoParseSubmitResponse(BaseModel):
    task_id: str
    status: str
    status_url: str
    result_url: str


@router.post("/notes/parse", response_model=VideoParseSubmitResponse)
async def start_video_note(
    url: str = Body(..., embed=True, description="B 站视频链接（BV/短链/分P/分享文本）"),
):
    """提交视频转笔记任务（异步）：解析 URL → 拉字幕 → LLM 生成笔记"""
    try:
        ref = await resolve_video_url(url)
    except BiliUrlError as e:
        raise HTTPException(status_code=400, detail=str(e))

    task_id = str(uuid.uuid4())
    r = aioredis.from_url(settings.REDIS_URL)
    await r.lpush("chuma:tasks", json.dumps({
        "type": "video_note",
        "task_id": task_id,
        "url": url,
        "bvid": ref.bvid,
        "p": ref.p,
        "output_key": f"video:result:{task_id}",
    }))
    await r.aclose()
    return VideoParseSubmitResponse(
        task_id=task_id,
        status="pending",
        status_url=f"/video/notes/status/{task_id}",
        result_url=f"/video/notes/status/{task_id}",
    )


@router.get("/notes/status/{task_id}")
async def get_video_note_status(task_id: str):
    """查询视频笔记任务状态；完成后返回元信息与笔记 Markdown"""
    r = aioredis.from_url(settings.REDIS_URL)
    try:
        result = await r.get(f"video:result:{task_id}")
        if result is None:
            return {"task_id": task_id, "status": "processing"}
        return json.loads(result)
    finally:
        await r.aclose()
