"""多平台媒体下载（视频导入二期）：YouTube / B 站音频与视频下载 + 本地文件处理

借鉴 BiliNote downloaders 的实战要点，按本项目风格重写：
- YDL_RETRY_OPTS：yt-dlp Python API 不套用 CLI 默认 retries=10，不显式设置时网络抖动一次都不重试；
- B 站必须 Referer 头（否则 CDN 拒绝）；提取阶段空 formats 是风控，外层退避重试且每次新建
  YoutubeDL 实例（dm_img 指纹重掷）——yt-dlp 自身 retries 不覆盖提取错误；
- 代理：YTDLP_PROXY 配置显式注入（YouTube 需代理环境；留空走 yt-dlp 默认即系统代理语义）；
- 音频 64kbps mp3（转写足够）；视频 480p 优先（截图足够，省流量）。
"""
import asyncio
import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)

YDL_RETRY_OPTS = {"retries": 3, "fragment_retries": 3, "socket_timeout": 30}

DOWNLOAD_DIR = Path(os.getenv("VIDEO_DL_DIR", Path(tempfile.gettempdir()) / "video_note_dl"))
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)


class DownloadError(RuntimeError):
    """媒体下载失败（网络/风控/格式不可用）"""


@dataclass
class MediaResult:
    file_path: str
    title: str = ""
    uploader: str = ""
    duration: int = 0  # 秒


def detect_platform(url: str) -> str:
    """URL → 平台名（bilibili / youtube）。其余一律拒绝（抖音/快手明确不支持）。"""
    text = (url or "").lower()
    if "bilibili.com" in text or "b23.tv" in text or text.lstrip("/").startswith("bv"):
        return "bilibili"
    if "youtube.com" in text or "youtu.be" in text:
        return "youtube"
    raise DownloadError(
        "仅支持 B 站与 YouTube 视频链接，或直接上传本地视频文件（抖音/快手暂不支持）"
    )


def _base_opts(need_video: bool) -> dict:
    opts = {
        **YDL_RETRY_OPTS,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        # Windows bind mount 上 .part→最终名改名 ENOENT、残文件续传 416（BiliNote 实战补丁）
        "nopart": True,
        "continuedl": False,
        "proxy": settings.YTDLP_PROXY or None,
    }
    if need_video:
        # 480p 优先：截图/帧拼图足够，显著省流量与磁盘
        opts["format"] = "bv*[height<=480][ext=mp4]+ba[ext=m4a]/bv*[height<=480]+ba/b[height<=480]/b"
        opts["merge_output_format"] = "mp4"
    else:
        opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"
        opts["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "64"}
        ]
    return opts


def _run_ydl(url: str, opts: dict, out_dir: Path) -> tuple[str, dict]:
    """同步执行 yt-dlp 下载，返回 (文件路径, info)。提取期风控外层退避重试。

    B 站 playurl 对无 cookie 高频请求会返回空 formats（频率风控，冷却几十秒恢复）——
    退避 3s/10s/20s 给足冷却窗口；登录 cookie（BILIBILI_COOKIE）可大幅降低风控概率。
    """
    import yt_dlp

    last_err: Exception | None = None
    for attempt in range(3):
        try:
            with yt_dlp.YoutubeDL({**opts, "outtmpl": str(out_dir / "%(id)s.%(ext)s")}) as ydl:
                info = ydl.extract_info(url, download=True)
                file_path = ydl.prepare_filename(info)
                # 提取音频后扩展名变为 mp3（FFmpegExtractAudio postprocessor）
                if not need_video_ext(opts) and not os.path.exists(file_path):
                    file_path = str(Path(file_path).with_suffix(".mp3"))
                return file_path, info
        except Exception as e:  # yt-dlp 异常类型层次不稳定，统一捕获重试
            last_err = e
            logger.warning(f"[VideoDL] attempt {attempt + 1}/3 failed: {e}")
            if attempt < 2:
                import time as _time

                _time.sleep((3, 10, 20)[attempt])
    raise DownloadError(f"视频下载失败：{last_err}")


def need_video_ext(opts: dict) -> bool:
    return "merge_output_format" in opts


async def download_media(
    url: str,
    platform: str,
    need_video: bool = False,
    cookie: str | None = None,
) -> MediaResult:
    """下载音频（转写用）或视频（截图/帧拼图用），返回元信息。"""
    task_dir = DOWNLOAD_DIR / f"dl_{os.urandom(4).hex()}"
    task_dir.mkdir(parents=True, exist_ok=True)
    opts = _base_opts(need_video)
    if platform == "bilibili":
        opts["http_headers"] = {"Referer": "https://www.bilibili.com"}
        cookie = cookie or settings.BILIBILI_COOKIE
        if cookie:
            # yt-dlp 只认 cookiefile：原始 Cookie 头转 Netscape 格式临时文件（借鉴 BiliNote）
            cookie_file = task_dir / "cookies.txt"
            cookie_file.write_text(_netscape_cookie(cookie), encoding="utf-8")
            opts["cookiefile"] = str(cookie_file)
    elif platform == "youtube":
        # YouTube 无需 Referer；代理走 YTDLP_PROXY（已注入 base opts）
        pass

    file_path, info = await asyncio.to_thread(_run_ydl, url, opts, task_dir)
    return MediaResult(
        file_path=file_path,
        title=str(info.get("title") or "未知标题"),
        uploader=str(info.get("uploader") or info.get("channel") or ""),
        duration=int(info.get("duration") or 0),
    )


def _netscape_cookie(raw: str) -> str:
    """原始 Cookie 头（k1=v1; k2=v2）→ Netscape 格式（yt-dlp cookiefile 要求）。"""
    lines = ["# Netscape HTTP Cookie File"]
    for pair in raw.split(";"):
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        name, _, value = pair.partition("=")
        lines.append(f".bilibili.com\tTRUE\t/\tFALSE\t0\t{name.strip()}\t{value.strip()}")
    return "\n".join(lines)


def extract_audio_from_local(video_path: str) -> str:
    """本地视频 → mp3 音频（转写用；系统 ffmpeg）。"""
    import subprocess

    out_path = str(Path(video_path).with_suffix(".mp3"))
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", video_path, "-vn", "-acodec", "libmp3lame", "-q:a", "5", out_path],
        capture_output=True, text=True, timeout=1800,
    )
    if result.returncode != 0 or not os.path.exists(out_path):
        raise DownloadError(f"本地视频提取音频失败：{result.stderr[-300:]}")
    return out_path


def cleanup_media(path: str | None) -> None:
    """任务结束清理临时媒体文件及其所在任务目录（尽力而为）。"""
    if not path:
        return
    try:
        p = Path(path)
        p.unlink(missing_ok=True)
        if p.parent.name.startswith("dl_") and not any(p.parent.iterdir()):
            p.parent.rmdir()
    except OSError as e:
        logger.warning(f"[VideoDL] cleanup failed for {path}: {e}")
