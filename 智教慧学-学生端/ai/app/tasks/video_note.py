"""视频转笔记异步任务（二期最终形态）— 由 Redis 队列触发

获取链：平台字幕（bilibili player API / yt-dlp）→ 无字幕降级音频转写
（yt-dlp/ffmpeg 提音频 → faster-whisper）→ 仍失败才明牌。
生成链：LLM 笔记（风格三档；超长分组 map-reduce）→ Screenshot 标记截帧
dHash 去重内嵌（需视频文件，按需下载 480p）→ Content 标记换跳转链接 → 目录插入。
视频理解（video_understanding，需 VIDEO_VL_* 配置）：帧拼图进多模态消息。
结果写 video:result:{task_id}（TTL 24h），进度写 video:progress:{task_id}（TTL 2h）。
"""
import json
import logging
import time

import redis.asyncio as aioredis

from app.config import settings
from app.tasks.registry import task_handler
from app.video_pipeline import bilibili, downloaders, frames, screenshots, transcriber
from app.video_pipeline.note_generator import generate_note
from app.video_pipeline.bilibili import VideoMeta

logger = logging.getLogger(__name__)


@task_handler("video_note")
async def run_video_note(task_data: dict):
    """执行视频转笔记任务

    task_data:
    {
        "task_id": "uuid",
        "url": "原始链接（local 平台为空）",
        "platform": "bilibili|youtube|local",   # 二期起必填（backend 已判定）
        "local_path": "本地视频文件路径（platform=local 时）",
        "style": "minimal|detailed|tutorial",
        "screenshot": true,
        "video_understanding": false,
        "output_key": "video:result:{task_id}"
    }
    """
    task_id = task_data.get("task_id", "unknown")
    platform = task_data.get("platform") or "bilibili"
    url = task_data.get("url") or ""
    style = task_data.get("style") or "minimal"
    want_shots = bool(task_data.get("screenshot", True))
    want_vl = bool(task_data.get("video_understanding"))
    output_key = task_data.get("output_key", f"video:result:{task_id}")

    r = aioredis.from_url(settings.REDIS_URL)

    async def _push(stage: str, extra: dict | None = None) -> None:
        try:
            payload = {"stage": stage, "updated_at": int(time.time()), **(extra or {})}
            await r.set(f"video:progress:{task_id}", json.dumps(payload, ensure_ascii=False), ex=7200)
        except Exception as e:
            logger.warning(f"[VideoNote] Task {task_id}: progress push failed: {e}")

    media_path: str | None = None   # 下载的音频/视频（结束清理）
    video_path: str | None = None   # 视频文件（截图/帧拼图用）
    result: dict = {"task_id": task_id, "status": "failed", "error": ""}

    try:
        # 1. 元信息
        await _push("meta")
        if platform == "bilibili":
            ref = await bilibili.resolve_video_url(url)
            meta = await bilibili.fetch_video_meta(ref)
        elif platform == "youtube":
            meta = await _yt_meta(url)
        else:  # local
            from pathlib import Path as _Path

            fallback_title = _Path(task_data.get("url") or "").stem or "本地视频"
            meta = VideoMeta(
                bvid="", p=1, title=task_data.get("title") or fallback_title,
                uploader="", duration=0, url="", cid=0,
            )
        logger.info(f"[VideoNote] Task {task_id}: [{platform}] 《{meta.title}》")

        # 2. 字幕（平台字幕 → 转写兜底）
        await _push("subtitle")
        subtitle = await _get_subtitle(task_id, platform, url, meta, _push)
        logger.info(f"[VideoNote] Task {task_id}: {len(subtitle.segments)} 段（{subtitle.track_name}）")

        # 3. 视频文件（截图/视频理解需要；YouTube 也复用 downloaders）
        need_video_file = want_shots or want_vl
        grids = []
        if want_vl:
            if not (settings.VIDEO_VL_BASE_URL and settings.VIDEO_VL_API_KEY and settings.VIDEO_VL_MODEL_NAME):
                logger.warning(f"[VideoNote] Task {task_id}: VL 未配置，视频理解降级关闭")
                want_vl = False
                need_video_file = want_shots
        if need_video_file:
            await _push("download")
            video_path = await _get_video_file(task_id, platform, url, meta)
            media_path = media_path or video_path
            if want_vl:
                await _push("frames")
                grids = await _grids_async(video_path)
                logger.info(f"[VideoNote] Task {task_id}: {len(grids)} 张帧拼图")

        # 4. LLM 生成笔记
        await _push("generate", {"grids": len(grids)})
        note = await generate_note(meta, subtitle.segments, style=style, screenshot=want_shots, grids=grids)
        logger.info(f"[VideoNote] Task {task_id}: note generated ({note.llm_calls} calls, style={note.style})")

        # 5. 截图后处理（标记 → ffmpeg 截帧 → dHash 去重 → 内嵌）
        shot_count = 0
        if want_shots and video_path:
            markers = screenshots.extract_markers(note.markdown)
            if markers:
                await _push("shots")
                shots = await _shots_async(video_path, task_id, markers)
                note_markdown = screenshots.replace_markers(note.markdown, task_id, shots)
                note.markdown = note_markdown
                shot_count = len([v for v in shots.values()])
                logger.info(f"[VideoNote] Task {task_id}: {shot_count} 张截图内嵌")

        result.update({
            "status": "completed",
            "platform": platform,
            "title": meta.title,
            "uploader": meta.uploader,
            "duration": meta.duration or _estimate_duration(subtitle),
            "url": meta.url,
            "bvid": meta.bvid,
            "p": meta.p,
            "subtitle_track": subtitle.track_name,
            "subtitle_segments": len(subtitle.segments),
            "llm_calls": note.llm_calls,
            "style": style,
            "screenshot_count": shot_count,
            "vl_enabled": bool(grids),
            "markdown": note.markdown,
        })
    except Exception as e:
        logger.error(f"[VideoNote] Task {task_id} failed: {e}", exc_info=True)
        result["error"] = str(e)
    finally:
        # 临时音视频清理（尽力而为；local 上传文件由 backend 负责清理）
        if platform != "local":
            try:
                downloaders.cleanup_media(media_path)
            except Exception as e:
                logger.warning(f"[VideoNote] Task {task_id}: 临时文件清理失败: {e}")

    try:
        await r.set(output_key, json.dumps(result, ensure_ascii=False), ex=86400)
    except Exception as e:
        logger.error(f"[VideoNote] Task {task_id}: failed to write result {output_key}: {e}", exc_info=True)
        raise
    finally:
        await r.aclose()
    logger.info(f"[VideoNote] Task {task_id}: {result['status']}")


async def _get_subtitle(task_id: str, platform: str, url: str, meta: VideoMeta, _push) -> object:
    """平台字幕 → 转写兜底（降级链；两层都失败抛最后一个异常）。"""
    last_err: Exception | None = None
    try:
        if platform == "bilibili":
            ref = await bilibili.resolve_video_url(url)
            return await bilibili.fetch_subtitle(ref, meta)
        if platform == "youtube":
            return await _import_yt_subtitle(url)
    except Exception as e:
        last_err = e
        logger.warning(f"[VideoNote] Task {task_id}: 平台字幕失败降级转写：{e}")

    await _push("transcribe")
    try:
        if platform == "local":
            local_video = task_data_local_path(task_id, url)
            audio_path = await _to_thread(downloaders.extract_audio_from_local, local_video)
        else:
            media = await downloaders.download_media(url, platform, need_video=False)
            audio_path = media.file_path
        return await transcriber.transcribe_audio(audio_path)
    except Exception as e:
        logger.error(f"[VideoNote] Task {task_id}: 转写也失败：{e}")
        if last_err is not None and "字幕" in str(last_err):
            raise
        raise RuntimeError(f"字幕与转写均失败：{e}") from e


# ---- 以下为小工具（放模块尾部便于阅读） ----

def task_data_local_path(task_id: str, url: str) -> str:
    """local 平台：url 字段承载本地文件路径（backend 上传后写入）。"""
    return url


async def _to_thread(fn, *args):
    import asyncio

    return await asyncio.to_thread(fn, *args)


async def _grids_async(video_path: str):
    import asyncio

    return await asyncio.to_thread(frames.build_frame_grids, video_path)


async def _shots_async(video_path: str, task_id: str, markers):
    import asyncio

    return await asyncio.to_thread(screenshots.capture_shots, video_path, task_id, markers)


async def _import_yt_subtitle(url: str):
    from app.video_pipeline import youtube

    return await youtube.fetch_youtube_subtitle(url)


async def _yt_meta(url: str) -> VideoMeta:
    """YouTube 元信息：yt-dlp extract（不下载）。"""
    import asyncio

    import yt_dlp

    def _run():
        opts = {
            **downloaders.YDL_RETRY_OPTS,
            "quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True,
            "proxy": settings.YTDLP_PROXY or None,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(url, download=False)

    info = await asyncio.to_thread(_run)
    return VideoMeta(
        bvid=str(info.get("id") or ""),
        p=1,
        title=str(info.get("title") or "未知标题"),
        uploader=str(info.get("uploader") or info.get("channel") or ""),
        duration=int(info.get("duration") or 0),
        url=str(info.get("webpage_url") or url),
        cid=0,
    )


async def _get_video_file(task_id: str, platform: str, url: str, meta: VideoMeta) -> str:
    """获取视频文件（截图/帧拼图用）：平台下载；local 直接用上传文件。"""
    if platform == "local":
        return task_data_local_path(task_id, url)
    media = await downloaders.download_media(url, platform, need_video=True)
    return media.file_path


def _estimate_duration(subtitle) -> int:
    return int(subtitle.segments[-1].end) if subtitle.segments else 0
