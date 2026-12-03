"""视频导入网关 — B 站链接提交/状态回写/清单/删除（视频转笔记，一期不做转写兜底）

照 exam_gateway 的提交-轮询-回写骨架，全部接口严格学生认证。
backend 只做浅校验（B 站域名/BV 形态合法性）与持久化；URL 深层解析（短链还原、
分 P、cid）以 ai 侧为准——客户端伪造的解析结果不采信。
产出物是一篇 Markdown 笔记，下游（笔记合并进基准图）走既有链路，本网关不碰。
"""

from app.core.account_scope import service_headers

import logging
import os
import re
import tempfile

import httpx
import redis.asyncio as aioredis
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.upload import safe_unlink, save_upload_to_temp
from app.models.kg_graph import KgGraph
from app.models.source_document import SourceDocument
from app.models.video_note import VideoNote

logger = logging.getLogger(__name__)

router = APIRouter()

# 浅校验：B 站 / YouTube 域名或 BV 形态（b23.tv 短链还原在 ai 侧做，这里只拦明显非法输入）
_BV_RE = re.compile(r"BV[0-9A-Za-z]{10}")
_BILI_HOST_RE = re.compile(r"(?:^|//)(?:www\.|m\.)?(?:bilibili\.com|b23\.tv)/", re.IGNORECASE)
_YT_HOST_RE = re.compile(r"(?:^|//)(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/", re.IGNORECASE)


def _ai_headers() -> dict[str, str]:
    return service_headers()


async def _ai_post(path: str, payload: dict, timeout: float = 30.0) -> dict:
    async with httpx.AsyncClient(trust_env=False, timeout=timeout) as client:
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
    style: str = Body("minimal", embed=True),
    screenshot: bool = Body(True, embed=True),
    video_understanding: bool = Body(False, embed=True),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """提交视频转笔记任务（解析 → 字幕/转写 → LLM 生成 → 截图后处理，异步轮询取结果）"""
    text = (url or "").strip()
    if not text or len(text) > 1000:
        raise HTTPException(status_code=400, detail="链接为空或超长")
    if not (_BV_RE.search(text) or _BILI_HOST_RE.search(text) or _YT_HOST_RE.search(text)):
        raise HTTPException(
            status_code=400,
            detail="仅支持 B 站 / YouTube 视频链接，或使用「上传本地视频」（抖音/快手暂不支持）",
        )
    if style not in ("minimal", "detailed", "tutorial"):
        raise HTTPException(status_code=400, detail=f"不支持的笔记风格：{style}")

    submitted = await _ai_post("/video/notes/parse", {
        "url": text, "style": style,
        "screenshot": screenshot, "video_understanding": video_understanding,
    })
    task_id = submitted["task_id"]

    note = VideoNote(stu_id=current_user["id"], task_id=task_id, status="pending")
    db.add(note)
    await db.commit()
    return {"task_id": task_id, "status": "pending", "note_id": note.id}


_ALLOWED_VIDEO_SUFFIXES = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".ts", ".m4v"}
_VIDEO_UPLOAD_DIR = os.path.join(tempfile.gettempdir(), "video_note_uploads")
os.makedirs(_VIDEO_UPLOAD_DIR, exist_ok=True)
_VIDEO_MAX_BYTES = 500 * 1024 * 1024


def _local_file_key(task_id: str) -> str:
    return f"video:local_file:{task_id}"


async def _remember_local_file(task_id: str, file_path: str) -> None:
    """记录本地视频临时路径，状态终态/删除时清理；失败只影响清理时机。"""
    r = aioredis.from_url(settings.REDIS_URL)
    try:
        await r.set(_local_file_key(task_id), file_path, ex=86400)
    except Exception as e:
        logger.warning(f"[VideoNote] 记录本地临时文件失败 task={task_id}: {e}")
    finally:
        await r.aclose()


async def _cleanup_local_file(task_id: str) -> None:
    r = aioredis.from_url(settings.REDIS_URL)
    try:
        raw = await r.get(_local_file_key(task_id))
        if raw:
            path = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
            safe_unlink(path, root=_VIDEO_UPLOAD_DIR)
            await r.delete(_local_file_key(task_id))
    except Exception as e:
        logger.warning(f"[VideoNote] 清理本地临时文件失败 task={task_id}: {e}")
    finally:
        await r.aclose()


@router.post("/notes/upload")
async def upload_local_video(
    file: UploadFile = File(...),
    style: str = Form("minimal"),
    screenshot: bool = Form(True),
    video_understanding: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """上传本地视频生成笔记（零第三方接口依赖的可靠路径：ffmpeg 提音频 → whisper 转写）"""
    original = file.filename or "video.mp4"
    suffix = os.path.splitext(original)[1].lower()
    if suffix not in _ALLOWED_VIDEO_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"不支持的视频格式 {suffix or '(无扩展名)'}，仅支持 mp4/mkv/mov/avi/webm/flv/ts/m4v")
    if style not in ("minimal", "detailed", "tutorial"):
        raise HTTPException(status_code=400, detail=f"不支持的笔记风格：{style}")

    file_path = await save_upload_to_temp(
        file, _VIDEO_UPLOAD_DIR, prefix="vnote_", suffix=suffix, max_bytes=_VIDEO_MAX_BYTES,
    )
    try:
        submitted = await _ai_post("/video/notes/parse", {
            "url": file_path, "platform": "local", "style": style,
            "screenshot": screenshot, "video_understanding": video_understanding,
            "title": os.path.splitext(original)[0],  # 原始文件名（ai 侧拿到的是 mkstemp 临时路径）
        })
        task_id = submitted["task_id"]
        note = VideoNote(
            stu_id=current_user["id"], task_id=task_id, status="pending",
            title=os.path.splitext(original)[0][:512], url=None,
        )
        db.add(note)
        await db.commit()
    except Exception:
        # 未成功入队/落库时立即清理，避免 500MB 临时文件滞留。
        safe_unlink(file_path, root=_VIDEO_UPLOAD_DIR)
        raise

    await _remember_local_file(task_id, file_path)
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
        await _cleanup_local_file(task_id)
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
    if note.status in ("completed", "failed"):
        await _cleanup_local_file(task_id)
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
    """删除视频笔记（仅本人；已合并进图谱的内容不受影响；顺带尽力清理 ai 侧截图目录）"""
    found = await db.scalars(
        select(VideoNote).where(VideoNote.id == note_id, VideoNote.stu_id == current_user["id"])
    )
    note = found.first()
    if note is None:
        raise HTTPException(status_code=404, detail="笔记不存在")
    task_id = note.task_id
    await db.delete(note)  # ORM 实例删除（delete() 表达式触发 Mimosa 误报，见 STATUS 2026-10-09）
    await db.commit()
    if task_id:
        await _cleanup_local_file(task_id)
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=10.0) as client:
                await client.request(
                    "DELETE", f"{settings.AI_SERVICE_URL}/video/shots/{task_id}",
                    headers=_ai_headers(),
                )
        except httpx.HTTPError:
            pass  # 截图清理尽力而为
    return {"deleted": note_id}


_SHOT_NAME_RE = re.compile(r"^shot_\d{3}_[0-9a-f]{8}\.jpg$")
_TASK_ID_RE = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")


@router.get("/notes/shot/{task_id}/{filename}")
async def video_note_shot(task_id: str, filename: str,
                          current_user: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """截图文件转发（markdown 内相对路径 /api/video/notes/shot/... 同域可达；白名单防穿越）"""
    if not (_TASK_ID_RE.match(task_id) and _SHOT_NAME_RE.match(filename)):
        raise HTTPException(status_code=404, detail="截图不存在")
    note = (await db.scalars(select(VideoNote).where(VideoNote.task_id == task_id,
        VideoNote.stu_id == current_user['id']))).first()
    if note is None:
        raise HTTPException(404, '截图不存在')
    async with httpx.AsyncClient(trust_env=False, timeout=30.0) as client:
        upstream = await client.get(
            f"{settings.AI_SERVICE_URL}/video/shots/{task_id}/{filename}",
            headers=_ai_headers(),
        )
    if upstream.status_code >= 400:
        raise HTTPException(status_code=404, detail="截图不存在")
    return StreamingResponse(
        iter([upstream.content]), media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/capabilities")
async def video_capabilities():
    """能力探测（前端开关明牌）：多模态配置 / whisper 模型缓存 / ffmpeg 可用性"""
    return await _ai_get("/video/capabilities")


# ---------------- 笔记消费深化：一键合并进图谱 + 从笔记出题（2026-10-11 立项） ----------------

class MergeNoteRequest(BaseModel):
    """合并目标图：缺省取第一张 completed 图（与笔记合并页既有纪律一致）"""
    target_graph_id: int | None = None


class GenerateFromNoteRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=8)


async def _get_owned_completed_note(note_id: int, stu_id: int, db: AsyncSession) -> VideoNote:
    """归属校验 + 完成态/非空正文校验（合并与出题共用）"""
    note = (await db.execute(
        select(VideoNote).where(VideoNote.id == note_id, VideoNote.stu_id == stu_id)
    )).scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=404, detail="笔记不存在")
    if note.status != "completed" or not (note.markdown or "").strip():
        raise HTTPException(status_code=400, detail="笔记尚未生成完成或内容为空")
    return note


async def _resolve_merge_target(db: AsyncSession, target_graph_id: int | None, *, write=False):
    from app.core.account_scope import require_graph
    return await require_graph(db, graph_id=target_graph_id, write=write)


@router.post("/notes/{note_id}/merge")
async def merge_note_to_graph(note_id: int, data: MergeNoteRequest,
                              current_user: dict = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db)):
    """一键合并视频笔记进图谱：markdown 落盘临时 .md 后转交既有 kg merge/upload 管线。

    等价于用户下载笔记再走"笔记合并"上传，免去下载/切页/重传；LLM 抽取差集
    仍走既有 pending_confirm 确认制（本端点只发起，不绕过确认）；存档/别名建议/
    收编拦截/切片补灌全部既有防线继承，本网关零新合并逻辑。
    """
    note = await _get_owned_completed_note(note_id, current_user["id"], db)
    graph = await _resolve_merge_target(db, data.target_graph_id, write=True)
    safe_title = re.sub(r'[\\/:*?"<>|]', "_", note.title or f"note-{note.id}")[:80]
    source_name = f"视频笔记-{safe_title}.md"
    fd, file_path = tempfile.mkstemp(dir=_VIDEO_UPLOAD_DIR, prefix="vnote_merge_", suffix=".md")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(note.markdown)
    try:
        result = await _ai_post("/kg/merge/upload", {
            "file_path": file_path,
            "graph_name": graph.graph_name,
            "kg_graph_id": graph.id,
            "source_name": source_name,
        })
    except Exception:
        safe_unlink(file_path, root=_VIDEO_UPLOAD_DIR)
        raise
    from app.services.account_access import remember_task
    await remember_task('kg_merge', result.get('task_id'), graph.id)
    return {
        "task_id": result.get("task_id"),
        "status": result.get("status"),
        "target_graph_name": graph.graph_name,
        "kg_graph_id": graph.id,
        "source_name": source_name,
    }


@router.post("/notes/{note_id}/questions/generate")
async def generate_questions_from_note(note_id: int, data: GenerateFromNoteRequest,
                                       current_user: dict = Depends(get_current_user),
                                       db: AsyncSession = Depends(get_db)):
    """从视频笔记出练习题草稿：转发共用 ai 出题端点（LLM 生成 + 确定性净化）。

    草稿不入库（确认制由前端勾选 + /api/practice/questions/ingest 落库承载）；
    LLM 失败安静降级空列表（ai 侧纪律），前端明牌"生成失败可重试"。
    """
    note = await _get_owned_completed_note(note_id, current_user["id"], db)
    result = await _ai_post(
        "/questions/generate",
        {"content": note.markdown[:15000], "count": data.count},
        timeout=180.0,  # LLM 单次生成可达分钟级，默认 30s 会误杀
    )
    return {"questions": result.get("questions", [])}


class ArchiveNoteRequest(BaseModel):
    """存档目标图：缺省取第一张 completed 图（与合并目标缺省同纪律）"""
    target_graph_id: int | None = None


@router.post("/notes/{note_id}/archive")
async def archive_note_to_materials(note_id: int, data: ArchiveNoteRequest,
                                    current_user: dict = Depends(get_current_user),
                                    db: AsyncSession = Depends(get_db)):
    """笔记原文存入「我的资料」——不并图的独立动作，与「合并图谱」互补。

    合并 = 进图谱（差集 pending_confirm 确认制）；存档 = 只进资料域
    （我的资料可预览/下载/删除，切片经 ai /video/notes/ingest-chunks 进默认
    检索域 → deep 指定该资料可问答）。文件名与合并链路的存档命名一致
    （视频笔记-{标题}.md），同图同名两路收敛为同一存档行（唯一约束刷新 +
    has_source 切片幂等跳过），不会产生重复资料。删笔记不级联已存档资料
    （与"删除不级联已合并内容"同语义）。
    """
    note = await _get_owned_completed_note(note_id, current_user["id"], db)
    graph = await _resolve_merge_target(db, data.target_graph_id)
    safe_title = re.sub(r'[\\/:*?"<>|]', "_", note.title or f"note-{note.id}")[:80]
    filename = f"视频笔记-{safe_title}.md"

    existing = (await db.execute(
        select(SourceDocument).where(
            SourceDocument.kg_graph_id == graph.id,
            SourceDocument.filename == filename,
        )
    )).scalar_one_or_none()
    if existing is not None:
        existing.content = note.markdown  # 重传刷新语义：同图同名刷新存档而非新增
        material_id = existing.id
    else:
        row = SourceDocument(kg_graph_id=graph.id, filename=filename, content=note.markdown)
        db.add(row)
        await db.flush()
        material_id = row.id
    await db.commit()

    chunks_ingested, chunk_note = 0, ""
    try:
        result = await _ai_post("/video/notes/ingest-chunks", {
            "kg_graph_id": graph.id, "source": filename, "text": note.markdown,
        }, timeout=120.0)
        chunks_ingested = int(result.get("chunks_ingested") or 0)
    except Exception as exc:
        # 存档是主体、切片是增益：ai 侧失败不回滚存档，明牌可重试
        logger.warning(f"视频笔记切片入库失败（存档已完成）: {exc}")
        chunk_note = "检索切片入库失败（存档已完成，可重试存档补齐）"
    return {
        "material_id": material_id,
        "kg_graph_id": graph.id,
        "filename": filename,
        "chunks_ingested": chunks_ingested,
        "chunk_note": chunk_note,
    }
