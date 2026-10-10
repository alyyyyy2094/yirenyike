"""视频导入网关 — B 站链接提交/状态回写/清单/删除（视频转笔记，一期不做转写兜底）

照 exam_gateway 的提交-轮询-回写骨架，全部接口严格学生认证。
backend 只做浅校验（B 站域名/BV 形态合法性）与持久化；URL 深层解析（短链还原、
分 P、cid）以 ai 侧为准——客户端伪造的解析结果不采信。
产出物是一篇 Markdown 笔记，下游（笔记合并进基准图）走既有链路，本网关不碰。
"""

import logging
import re

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.video_note import VideoNote

logger = logging.getLogger(__name__)

router = APIRouter()

# 浅校验：BV 号或 B 站域名（b23.tv 短链还原在 ai 侧做，这里只拦明显非法输入）
_BV_RE = re.compile(r"BV[0-9A-Za-z]{10}")
_BILI_HOST_RE = re.compile(r"(?:^|//)(?:www\.|m\.)?(?:bilibili\.com|b23\.tv)/", re.IGNORECASE)


def _ai_headers() -> dict[str, str]:
    return {"X-Service-Token": settings.AI_SERVICE_TOKEN}


async def _ai_post(path: str, payload: dict) -> dict:
    async with httpx.AsyncClient(trust_env=False, timeout=30.0) as client:
        response = await client.post(
            f"{settings.AI_SERVICE_URL}{path}", headers=_ai_headers(), json=payload
        )
        if response.status_code >= 400:
            detail = response.text
            try:
                detail = response.json().get("detail", detail)
            except Exception:
                pass
            raise HTTPException(status_code=response.status_code, detail=detail)
        return response.json()


async def _ai_get(path: str) -> dict:
    async with httpx.AsyncClient(trust_env=False, timeout=30.0) as client:
        response = await client.get(f"{settings.AI_SERVICE_URL}{path}", headers=_ai_headers())
        if response.status_code >= 400:
            detail = response.text
            try:
                detail = response.json().get("detail", detail)
            except Exception:
                pass
            raise HTTPException(status_code=response.status_code, detail=detail)
        return response.json()


def _note_out(note: VideoNote) -> dict:
    return {
        "id": note.id,
        "task_id": note.task_id,
        "status": note.status,
        "error": note.error,
        "bvid": note.bvid,
        "p": note.p,
        "title": note.title,
        "uploader": note.uploader,
        "duration": note.duration,
        "url": note.url,
        "subtitle_track": note.subtitle_track,
        "llm_calls": note.llm_calls,
        "markdown": note.markdown,
        "created_at": note.created_at.isoformat() if note.created_at else None,
    }


@router.post("/notes")
async def submit_video_note(
    url: str = Body(..., embed=True),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """提交视频转笔记任务（解析 → 拉字幕 → LLM 生成，异步轮询取结果）"""
    text = (url or "").strip()
    if not text or len(text) > 1000:
        raise HTTPException(status_code=400, detail="链接为空或超长")
    if not (_BV_RE.search(text) or _BILI_HOST_RE.search(text)):
        raise HTTPException(status_code=400, detail="仅支持 B 站视频链接（BV 号 / b23.tv 短链 / bilibili.com 链接）")

    submitted = await _ai_post("/video/notes/parse", {"url": text})
    task_id = submitted["task_id"]

    note = VideoNote(stu_id=current_user["id"], task_id=task_id, status="pending")
    db.add(note)
    await db.commit()
    return {"task_id": task_id, "status": "pending", "note_id": note.id}


@router.get("/notes/status/{task_id}")
async def video_note_status(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """轮询任务状态；terminal（completed/failed）时把结果幂等回写本笔记行"""
    result = await db.scalars(
        select(VideoNote).where(VideoNote.task_id == task_id, VideoNote.stu_id == current_user["id"])
    )
    note = result.first()
    if note is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    if note.status in ("completed", "failed"):
        return _note_out(note)

    upstream = await _ai_get(f"/video/notes/status/{task_id}")
    status = str(upstream.get("status") or "processing")

    if status == "completed" and note.status != "completed":
        note.status = "completed"
        note.bvid = upstream.get("bvid")
        note.p = upstream.get("p") or 1
        note.title = (upstream.get("title") or "")[:512]
        note.uploader = (upstream.get("uploader") or "")[:255]
        note.duration = upstream.get("duration")
        note.url = upstream.get("url")
        note.subtitle_track = upstream.get("subtitle_track")
        note.llm_calls = upstream.get("llm_calls")
        note.markdown = upstream.get("markdown")
        note.error = None
    elif status == "failed":
        note.status = "failed"
        note.error = (upstream.get("error") or "未知错误")[:2000]
    else:
        note.status = "processing"
    await db.commit()
    await db.refresh(note)
    return _note_out(note)


@router.get("/notes")
async def list_video_notes(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """当前学生的视频笔记清单（新→旧；不含 markdown 正文防响应膨胀）"""
    rows = await db.scalars(
        select(VideoNote)
        .where(VideoNote.stu_id == current_user["id"])
        .order_by(VideoNote.id.desc())
        .limit(100)
    )
    notes = rows.all()
    out = []
    for n in notes:
        item = _note_out(n)
        item.pop("markdown")
        out.append(item)
    return {"notes": out}


@router.delete("/notes/{note_id}")
async def delete_video_note(
    note_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """删除视频笔记（仅本人；已入库题目/合并图谱不受影响——本表不与它们关联）"""
    result = await db.execute(
        delete(VideoNote).where(VideoNote.id == note_id, VideoNote.stu_id == current_user["id"])
    )
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="笔记不存在")
    await db.commit()
    return {"deleted": note_id}
