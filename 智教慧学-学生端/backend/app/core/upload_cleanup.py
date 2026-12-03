"""上传临时文件保留期清理（只读预览 + 显式 apply）。

视频/KG/试卷上传都先落到系统临时目录；本模块按修改时间清理过期文件。
显式配置的 EXAM_UPLOAD_DIR 视为长期原卷目录，不自动清理。
"""
from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from app.core.config import settings


def upload_dirs(*, include_exam: bool = False) -> list[Path]:
    """默认只清视频/KG 临时目录。

    试卷默认目录可能仍被原卷预览读取，需操作者显式 `--include-exam`；
    显式配置的 EXAM_UPLOAD_DIR 是长期原卷目录，任何情况下都不自动清理。
    """
    dirs = [
        Path(tempfile.gettempdir()) / "video_note_uploads",
        Path(tempfile.gettempdir()) / "kg_uploads",
    ]
    if include_exam and not settings.EXAM_UPLOAD_DIR:
        dirs.append(Path(tempfile.gettempdir()) / "exam_uploads")
    # 去重并保持顺序
    seen: set[str] = set()
    unique = []
    for path in dirs:
        key = str(path.resolve())
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def cleanup_directory(path: Path, cutoff: float, *, apply: bool = False) -> dict:
    """删除 path 下 mtime < cutoff 的普通文件（不递归、不跟随目录）。"""
    result = {"path": str(path), "files": 0, "bytes": 0, "removed": 0}
    if not path.is_dir():
        return result
    for entry in path.iterdir():
        try:
            if not entry.is_file() or entry.is_symlink():
                continue
            stat = entry.stat()
            if stat.st_mtime >= cutoff:
                continue
            result["files"] += 1
            result["bytes"] += stat.st_size
            if apply:
                entry.unlink(missing_ok=True)
                result["removed"] += 1
        except OSError:
            continue
    return result


def cleanup_uploads(
    *, older_than_hours: float = 24.0, apply: bool = False, include_exam: bool = False,
) -> list[dict]:
    if older_than_hours <= 0:
        raise ValueError("older_than_hours 必须大于 0")
    cutoff = time.time() - older_than_hours * 3600
    return [
        cleanup_directory(path, cutoff, apply=apply)
        for path in upload_dirs(include_exam=include_exam)
    ]
