"""原片截图（视频导入二期）：`*Screenshot-[mm:ss]` 标记 → ffmpeg 截帧 → dHash 去重 → 内嵌

借鉴 BiliNote：LLM 生成时只打占位标记，后处理替换为真实图片——生成与资源获取解耦。
dHash 感知去重：网课 PPT 逐条展示会在相邻时间点抓到近重复帧，汉明距离 ≤ 阈值
视为同一页，原位置与本次标记都引用保留的最新一帧（展示最完整）。截图存
data/video_shots/{task_id}/，经 ai GET /video/shots + backend 转发对外可访问。
"""
import logging
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

logger = logging.getLogger(__name__)

SCREENSHOT_MARKER_RE = re.compile(r"\*Screenshot-\[(\d{1,2}:\d{2}(?::\d{2})?)\]")
DEDUP_THRESHOLD = 12  # dHash 汉明距离阈值，越小越严格

SHOT_ROOT = Path(os.getenv("VIDEO_SHOT_DIR", "data/video_shots"))


@dataclass
class Shot:
    marker: str
    timestamp: str  # mm:ss 原文
    file_path: str


def extract_markers(markdown: str) -> list[tuple[str, str]]:
    """提取 (原始标记, mm:ss) 列表，保持出现顺序。"""
    return [(m.group(0), m.group(1)) for m in SCREENSHOT_MARKER_RE.finditer(markdown)]


def capture_shots(video_path: str, task_id: str, markers: list[tuple[str, str]]) -> dict[str, str]:
    """逐标记截帧并去重，返回 {原始标记: 图片文件名}。单个失败跳过不阻断。"""
    out_dir = SHOT_ROOT / task_id
    out_dir.mkdir(parents=True, exist_ok=True)
    alias: dict[str, str] = {}
    keep: list[dict] = []  # [{"marker", "path", "bits"}]
    for marker, ts in markers:
        try:
            seconds = _ts_to_seconds(ts)
            file_path = out_dir / f"shot_{len(alias):03d}_{os.urandom(4).hex()}.jpg"
            _ffmpeg_frame(video_path, seconds, str(file_path))
            with Image.open(file_path) as im:
                bits = _dhash_bits(im)
            dup = next((k for k in keep if _hamming(bits, k["bits"]) <= DEDUP_THRESHOLD), None)
            if dup is not None:
                # 近重复：原位置与本次标记都引用保留的最新帧（旧文件由扫尾统一清理，
                # 不边走边删——同一文件可能被多个标记引用，只回写簇内首个会让他处悬空）
                alias[dup["marker"]] = file_path.name
                dup["path"] = str(file_path)
                dup["bits"] = bits
            else:
                keep.append({"marker": marker, "path": str(file_path), "bits": bits})
            alias[marker] = file_path.name
        except Exception as e:
            logger.warning(f"[Shots] capture failed for {ts}: {e}")
    referenced = set(alias.values())
    for stray in out_dir.glob("shot_*.jpg"):
        if stray.name not in referenced:
            try:
                os.remove(stray)
            except OSError:
                pass
    return alias


def replace_markers(markdown: str, task_id: str, shots: dict[str, str]) -> str:
    """`*Screenshot-[mm:ss]` → 内嵌图片（相对路径，经 backend 转发同域可达）；无图标记移除。"""

    def _sub(m: re.Match) -> str:
        filename = shots.get(m.group(0))
        if not filename:
            return ""
        return f"![原片截图 {m.group(1)}](/api/video/notes/shot/{task_id}/{filename})"

    return SCREENSHOT_MARKER_RE.sub(_sub, markdown)


def delete_shots(task_id: str) -> int:
    """删除笔记时清理截图目录（尽力而为）。"""
    import shutil

    out_dir = SHOT_ROOT / task_id
    if out_dir.exists():
        shutil.rmtree(out_dir, ignore_errors=True)
        return 1
    return 0


def _ts_to_seconds(ts: str) -> int:
    parts = [int(x) for x in ts.split(":")]
    return parts[-1] + parts[-2] * 60 + (parts[-3] * 3600 if len(parts) == 3 else 0)


def _ffmpeg_frame(video_path: str, seconds: int, out_path: str) -> None:
    result = subprocess.run(
        ["ffmpeg", "-y", "-ss", str(seconds), "-i", video_path, "-frames:v", "1", "-q:v", "2", out_path],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0 or not os.path.exists(out_path):
        raise RuntimeError(f"ffmpeg 截帧失败：{result.stderr[-200:]}")


def _dhash_bits(img: Image.Image, size: int = 8) -> list[int]:
    """dHash：缩放 (size+1)×size 灰度图，按行比较相邻像素亮度得 hash 位串（借鉴 BiliNote）。"""
    gray = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    pixels = list(gray.tobytes())  # L 模式每像素 1 字节，按行展开与 getdata 同序（getdata 已弃用）
    bits: list[int] = []
    for row in range(size):
        offset = row * (size + 1)
        for col in range(size):
            bits.append(1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    return bits


def _hamming(a: list[int], b: list[int]) -> int:
    return sum(x != y for x, y in zip(a, b))
