"""YouTube 字幕拉取（视频导入二期）：yt-dlp 下载字幕文件 → vtt/json3 解析

YouTube 字幕原生接口（timedtext）变化频繁，走 yt-dlp 的 extractor 最稳
（writesubtitles 人工 + writeautomaticsub 自动，上游维护）；中文优先，
无中文取英文。自动字幕（ASR）与 B 站 AI 字幕同语义：能拿到就能用。
"""
import asyncio
import json
import logging
import os
import re
import shutil
import tempfile
from pathlib import Path

from app.config import settings
from app.video_pipeline.bilibili import SubtitleResult, SubtitleSegment
from app.video_pipeline.downloaders import YDL_RETRY_OPTS, DownloadError

logger = logging.getLogger(__name__)

# 中文优先：人工与自动并列让 yt-dlp 按清单顺序选择
SUB_LANGS = ["zh-Hans", "zh", "zh-CN", "en", "en-US"]
_VTT_TIME_RE = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[.,](\d{3})")


async def fetch_youtube_subtitle(url: str) -> SubtitleResult:
    """yt-dlp 下载字幕并解析；无任何字幕抛 DownloadError（由任务层降级转写）。"""
    import yt_dlp

    out_dir = Path(tempfile.gettempdir()) / f"yt_sub_{os.urandom(4).hex()}"
    out_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        **YDL_RETRY_OPTS,
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": SUB_LANGS,
        "subtitlesformat": "vtt/json3/best",
        "noplaylist": True,
        "proxy": settings.YTDLP_PROXY or None,
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
    }

    def _run() -> tuple[list[SubtitleSegment], str]:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            tracks = {**(info.get("subtitles") or {}), **(info.get("automatic_captions") or {})}
            # 按语言优先级选轨
            for lang in SUB_LANGS:
                for track in tracks.get(lang) or []:
                    if (track.get("ext") or "") not in ("vtt", "json3"):
                        continue
                    sub_file = ydl.prepare_filename(info).rsplit(".", 1)[0] + f".{lang}.{track['ext']}"
                    if not Path(sub_file).exists():
                        continue
                    segs = _parse_subtitle_file(sub_file, track["ext"])
                    if segs:
                        ai = lang not in (info.get("subtitles") or {})
                        name = f"{'自动字幕' if ai else '人工字幕'}·{lang}"
                        return segs, name
        raise DownloadError("该 YouTube 视频没有可用字幕")

    try:
        segments, track_name = await asyncio.to_thread(_run)
        return SubtitleResult(segments=segments, track_name=track_name)
    finally:
        # 尽力清理字幕临时目录
        shutil.rmtree(out_dir, ignore_errors=True)


def _parse_subtitle_file(path: str, ext: str) -> list[SubtitleSegment]:
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    if ext == "json3":
        return _parse_json3(raw)
    return _parse_vtt(raw)


def _parse_json3(raw: str) -> list[SubtitleSegment]:
    """YouTube json3：events[] 内 tStartMs/dDurationMs + segs[].utf8（自动字幕有 \n 分段噪音）。"""
    data = json.loads(raw)
    segments = []
    for ev in data.get("events") or []:
        start_ms = ev.get("tStartMs")
        if start_ms is None:
            continue
        text = "".join(seg.get("utf8", "") for seg in ev.get("segs") or [])
        text = text.replace("\n", " ").strip()
        if not text:
            continue
        dur_ms = ev.get("dDurationMs") or 2000
        segments.append(SubtitleSegment(start=start_ms / 1000, end=(start_ms + dur_ms) / 1000, text=text))
    return segments


def _parse_vtt(raw: str) -> list[SubtitleSegment]:
    """WebVTT：时间行 + 文本块；自动字幕可能带重叠行与 <c> 标签，去重压平。"""
    segments: list[SubtitleSegment] = []
    cur_start: float | None = None
    cur_end: float | None = None
    buf: list[str] = []

    def _flush():
        nonlocal buf
        text = " ".join(buf).strip()
        text = re.sub(r"<[^>]+>", "", text)  # 去 <c>、<00:00:00.000> 等内联标签
        if text and cur_start is not None and cur_end is not None:
            segments.append(SubtitleSegment(start=cur_start, end=cur_end, text=text))
        buf = []

    for line in raw.splitlines():
        m = _VTT_TIME_RE.search(line)
        if m:
            _flush()
            g = [int(x) for x in m.groups()]
            cur_start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
            cur_end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
            continue
        if line.strip() and not line.strip().startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE")) \
                and not line.strip().isdigit():
            buf.append(line.strip())
    _flush()
    # 自动字幕逐词滚动会产生大量重叠小段：相邻 end<=start 的段不处理也能用，
    # 这里只压完全重复的相邻段
    deduped: list[SubtitleSegment] = []
    for seg in segments:
        if deduped and deduped[-1].text == seg.text and abs(deduped[-1].start - seg.start) < 0.5:
            deduped[-1].end = seg.end
            continue
        deduped.append(seg)
    return deduped
