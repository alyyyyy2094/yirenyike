"""视频导入路由 — 视频转笔记任务提交/状态/能力探测/截图文件（服务间，X-Service-Token）

照 exam.py 骨架：backend 网关转发入队（chuma:tasks），worker 执行 video_note，
结果写 video:result:{task_id}（TTL 24h），backend 轮询状态回写 video_notes 表。
二期（2026-10-11）：多平台（bilibili/youtube/local）+ 风格/截图/视频理解参数 +
capabilities 明牌（VL 未配置前端开关禁用）+ 截图文件服务（路径参数白名单防穿越）。
"""

import json
import logging
import re
import uuid
from pathlib import Path

import redis.asyncio as aioredis
from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.config import settings
from app.account_scope import current_student
from app.video_pipeline import downloaders, screenshots, transcriber
from app.video_pipeline.bilibili import BiliUrlError, resolve_video_url

logger = logging.getLogger(__name__)

router = APIRouter()

# 截图文件名白名单：shot_ 前缀 + 数字 + uuid 段 + .jpg（防路径穿越）
_SHOT_NAME_RE = re.compile(r"^shot_\d{3}_[0-9a-f]{8}\.jpg$")
_TASK_ID_RE = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
# 本地文件路径形态（backend 上传后传路径；platform 显式传 local 时跳过 URL 判定）
_PATH_RE = re.compile(r"^([A-Za-z]:[\\/]|/|\~/)")


def _looks_like_path(url: str) -> bool:
    return bool(_PATH_RE.match(url or ""))


class VideoParseSubmitResponse(BaseModel):
    task_id: str
    status: str
    status_url: str
    result_url: str


@router.post("/notes/parse", response_model=VideoParseSubmitResponse)
async def start_video_note(
    url: str = Body(..., embed=True, description="视频链接；platform=local 时为本地文件路径"),
    platform: str | None = Body(default=None, embed=True, description="bilibili/youtube/local；缺省按 URL 判定"),
    style: str = Body(default="minimal", embed=True, description="minimal 精简（默认）/detailed 详细/tutorial 教程"),
    screenshot: bool = Body(default=True, embed=True, description="是否在演示画面处插入原片截图"),
    video_understanding: bool = Body(default=False, embed=True, description="视频理解（需 VIDEO_VL_* 多模态配置）"),
    title: str | None = Body(default=None, embed=True, description="local 平台的原始文件名（覆盖临时路径名）"),
):
    """提交视频转笔记任务（异步）：字幕/转写 → LLM 生成 → 截图后处理"""
    plat = platform or ("local" if _looks_like_path(url) else downloaders.detect_platform(url))
    if plat == "bilibili":
        try:
            await resolve_video_url(url)
        except BiliUrlError as e:
            raise HTTPException(status_code=400, detail=str(e))
    elif plat not in ("youtube", "local"):
        raise HTTPException(status_code=400, detail=f"不支持的平台：{plat}")
    if style not in ("minimal", "detailed", "tutorial"):
        raise HTTPException(status_code=400, detail=f"不支持的笔记风格：{style}")

    task_id = str(uuid.uuid4())
    r = aioredis.from_url(settings.REDIS_URL)
    await r.lpush("chuma:tasks", json.dumps({
        "type": "video_note",
        "student_id": current_student.get(),
        "task_id": task_id,
        "url": url,
        "platform": plat,
        "style": style,
        "screenshot": screenshot,
        "video_understanding": video_understanding,
        "title": (title or "").strip() or None,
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


@router.get("/capabilities")
async def video_capabilities():
    """能力探测（前端开关明牌）：多模态配置 / whisper 模型缓存 / ffmpeg 可用"""
    import shutil

    return {
        "vl_ready": bool(settings.VIDEO_VL_BASE_URL and settings.VIDEO_VL_API_KEY and settings.VIDEO_VL_MODEL_NAME),
        "vl_model": settings.VIDEO_VL_MODEL_NAME or None,
        "whisper_cached": transcriber.is_model_cached(),
        "whisper_model": settings.WHISPER_MODEL_SIZE,
        "ffmpeg_ready": shutil.which("ffmpeg") is not None,
    }


@router.get("/shots/{task_id}/{filename}")
async def get_video_shot(task_id: str, filename: str):
    """截图文件服务（无认证：文件名含 uuid 段不可枚举；路径参数白名单防穿越）。"""
    if not (_TASK_ID_RE.match(task_id) and _SHOT_NAME_RE.match(filename)):
        raise HTTPException(status_code=404, detail="截图不存在")
    file_path = screenshots.SHOT_ROOT / task_id / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="截图不存在")
    return FileResponse(str(file_path), media_type="image/jpeg")


@router.delete("/shots/{task_id}")
async def delete_video_shots(task_id: str):
    """删除笔记时清理该任务的截图目录（backend 删除链路尽力而为调用）。"""
    if not _TASK_ID_RE.match(task_id):
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"deleted": screenshots.delete_shots(task_id)}


class NoteChunkIngestRequest(BaseModel):
    """视频笔记切片进检索域（backend「存入我的资料」调用，服务间）"""
    kg_graph_id: int
    source: str  # 资料文件名（我的资料清单 / deep 指定问答的过滤键）
    text: str  # 笔记 markdown 全文


@router.post("/notes/ingest-chunks")
async def ingest_video_note_chunks(req: NoteChunkIngestRequest):
    """视频笔记原文切片写入 pgvector（source_type='video_note'）

    与合并笔记同入默认检索域（deep 问答可引用出处），非 exam 的排除域；
    复用试卷切片的共用实现（MarkdownChunker + DocIngestion，has_source 幂等）。
    """
    from app.api.exam import ingest_text_chunks

    return await ingest_text_chunks(req.kg_graph_id, req.source, req.text, "video_note")
