"""视频理解帧拼图（视频导入二期）：视频 → 定间隔截帧 → MD5 去重 → 2×2 网格 → base64

借鉴 BiliNote video_understanding，修其"全局共享帧目录、并发任务互踩"的缺陷
（本实现全部 per-task 临时目录）。网格每格左上角画 mm:ss 黄色水印——LLM 引用
时间点生成 Screenshot/Content 标记的依据。产物喂给 VIDEO_VL_* 多模态模型。
"""
import base64
import hashlib
import logging
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)

FRAME_INTERVAL = 15  # 秒/帧（网课 PPT 节奏；BiliNote 默认 6s 对长视频帧数爆炸）
GRID_COLS, GRID_ROWS = 2, 2
UNIT_W, UNIT_H = 640, 360  # 每格分辨率
MAX_FRAMES = 120  # 截帧上限（1 小时 @15s = 240 帧 → 去重后通常 30~60，超限跳过尾部）


@dataclass
class FrameGrid:
    """一张拼图：base64 JPEG + 覆盖的时间戳列表（格顺序左上→右下）"""
    image_b64: str
    timestamps: list[str] = field(default_factory=list)


def build_frame_grids(video_path: str, interval: int = FRAME_INTERVAL) -> list[FrameGrid]:
    """截帧 → 去重 → 每 4 帧拼一张网格图。视频打不开/无帧返回空列表（调用方安静降级）。"""
    work_dir = Path(tempfile.gettempdir()) / f"vframes_{os.urandom(4).hex()}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        duration = _probe_duration(video_path)
        if duration <= 0:
            return []
        frames = _capture_frames(video_path, duration, interval, work_dir)
        if not frames:
            return []
        grids: list[FrameGrid] = []
        for i in range(0, len(frames), GRID_COLS * GRID_ROWS):
            batch = frames[i : i + GRID_COLS * GRID_ROWS]
            grids.append(_compose_grid(batch))
        logger.info(f"[Frames] {len(frames)} unique frames -> {len(grids)} grids")
        return grids
    finally:
        import shutil

        shutil.rmtree(work_dir, ignore_errors=True)


def _probe_duration(video_path: str) -> float:
    import json as _json

    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", video_path],
        capture_output=True, text=True, timeout=30,
    )
    try:
        return float(_json.loads(result.stdout)["format"]["duration"])
    except (ValueError, KeyError):
        return 0.0


def _capture_frames(video_path: str, duration: float, interval: int, work_dir: Path) -> list[dict]:
    """定间隔截帧，相邻帧 MD5 去重（静态画面不重复进 prompt）。"""
    frames: list[dict] = []
    last_md5: str | None = None
    t = 0.0
    while t < duration and len(frames) < MAX_FRAMES:
        path = work_dir / f"f_{len(frames):04d}.jpg"
        r = subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{t:.1f}", "-i", video_path, "-frames:v", "1", "-q:v", "5", str(path)],
            capture_output=True, text=True, timeout=60,
        )
        t += interval
        if r.returncode != 0 or not path.exists():
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest == last_md5:
            path.unlink(missing_ok=True)
            continue
        last_md5 = digest
        frames.append({"path": path, "ts": _fmt_ts(t - interval)})
    return frames


def _compose_grid(batch: list[dict]) -> FrameGrid:
    """batch（≤4 帧）拼网格，每格缩放至 UNIT_W×UNIT_H 并画时间戳水印。"""
    grid = Image.new("RGB", (UNIT_W * GRID_COLS, UNIT_H * GRID_ROWS), (20, 20, 20))
    timestamps: list[str] = []
    for idx, frame in enumerate(batch):
        with Image.open(frame["path"]) as im:
            im = im.convert("RGB").resize((UNIT_W, UNIT_H), Image.LANCZOS)
            draw = ImageDraw.Draw(im)
            draw.rectangle([8, 8, 78, 28], fill=(0, 0, 0))
            draw.text((14, 12), frame["ts"], fill=(255, 255, 0))
            grid.paste(im, ((idx % GRID_COLS) * UNIT_W, (idx // GRID_COLS) * UNIT_H))
        timestamps.append(frame["ts"])
    import io

    buf = io.BytesIO()
    grid.save(buf, format="JPEG", quality=80)
    return FrameGrid(image_b64=base64.b64encode(buf.getvalue()).decode("ascii"), timestamps=timestamps)


def _fmt_ts(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"
