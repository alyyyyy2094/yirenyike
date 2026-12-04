"""受限上传落盘：先看 Content-Length/UploadFile.size，再按块读取到临时文件。

禁止 `await file.read()` 一次性把大文件读进内存；所有新上传入口共用本模块。
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fastapi import HTTPException, UploadFile

CHUNK_SIZE = 1024 * 1024


def _too_large(max_bytes: int) -> HTTPException:
    return HTTPException(
        status_code=413,
        detail=f"文件过大（上限 {max_bytes // (1024 * 1024)}MB），可调整配置后重启服务",
    )


async def save_upload_to_temp(
    file: UploadFile,
    dest_dir: str,
    *,
    prefix: str,
    suffix: str,
    max_bytes: int,
) -> str:
    """把 UploadFile 分块写入 dest_dir 下的临时文件，返回路径。

    - `file.size` 可用时，在创建文件前直接拒绝超限；
    - 无 size 时边读边计数，超限立即停止并删除半成品；
    - 任何异常都会删除半成品，避免临时目录积累。
    """
    size = getattr(file, "size", None)
    if isinstance(size, int) and size > max_bytes:
        raise _too_large(max_bytes)

    os.makedirs(dest_dir, exist_ok=True)
    fd, file_path = tempfile.mkstemp(dir=dest_dir, prefix=prefix, suffix=suffix)
    try:
        total = 0
        with os.fdopen(fd, "wb") as out:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise _too_large(max_bytes)
                out.write(chunk)
    except Exception:
        try:
            os.unlink(file_path)
        except OSError:
            pass
        raise
    return file_path


def read_text_if_text(file_path: str, suffix: str) -> str | None:
    """文本类资料存档读取；二进制返回 None（不在上传阶段整块读入内存）。"""
    if suffix not in (".md", ".txt"):
        return None
    return Path(file_path).read_text(encoding="utf-8", errors="replace")


def safe_unlink(path: str | None, *, root: str | None = None) -> bool:
    """删除临时文件；传入 root 时只允许删除该目录下的真实路径。"""
    if not path:
        return False
    real = os.path.realpath(path)
    if root is not None:
        root_real = os.path.realpath(root)
        try:
            if os.path.commonpath([real, root_real]) != root_real:
                return False
        except ValueError:
            # 不同盘符/无法比较时按不安全处理。
            return False
    try:
        os.unlink(real)
        return True
    except OSError:
        return False
