"""上传流式落盘、上限预检与临时文件保留期清理回归。"""
from __future__ import annotations

import io
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from starlette.datastructures import UploadFile

from app.api.exam_gateway import upload_paper
from app.api.kg_gateway import start_kg_build
from app.api.video_gateway import upload_local_video
from app.core.config import settings
from app.core.upload import CHUNK_SIZE, save_upload_to_temp
from app.core.upload_cleanup import cleanup_directory, upload_dirs


class FakeUpload:
    size = None

    def __init__(self, data: bytes):
        self._data = data
        self._offset = 0
        self.read_sizes: list[int] = []

    async def read(self, size: int) -> bytes:
        self.read_sizes.append(size)
        chunk = self._data[self._offset:self._offset + size]
        self._offset += len(chunk)
        return chunk


class UploadLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_oversize_size_rejected_before_temp_file(self):
        file = UploadFile(io.BytesIO(b"x"), filename="a.bin", size=101)
        with self.assertRaises(HTTPException) as caught:
            await save_upload_to_temp(file, str(self.tmp), prefix="t_", suffix=".bin", max_bytes=100)
        self.assertEqual(caught.exception.status_code, 413)
        self.assertEqual(list(Path(self.tmp).iterdir()), [])
        await file.close()

    async def asyncSetUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="upload_test_")

    async def asyncTearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    async def test_chunked_write_never_reads_whole_file(self):
        data = b"x" * (3 * CHUNK_SIZE + 17)
        file = FakeUpload(data)
        path = await save_upload_to_temp(
            file, self.tmp, prefix="t_", suffix=".bin", max_bytes=len(data) + 1,
        )
        self.assertEqual(Path(path).read_bytes(), data)
        self.assertTrue(file.read_sizes)
        self.assertTrue(all(size == CHUNK_SIZE for size in file.read_sizes))

    async def test_over_limit_without_size_removes_partial_file(self):
        file = FakeUpload(b"x" * (2 * CHUNK_SIZE + 1))
        with self.assertRaises(HTTPException) as caught:
            await save_upload_to_temp(file, self.tmp, prefix="t_", suffix=".bin", max_bytes=CHUNK_SIZE + 10)
        self.assertEqual(caught.exception.status_code, 413)
        self.assertEqual(list(Path(self.tmp).iterdir()), [])

    async def test_exact_limit_is_allowed(self):
        file = FakeUpload(b"x" * 123)
        path = await save_upload_to_temp(file, self.tmp, prefix="t_", suffix=".bin", max_bytes=123)
        self.assertEqual(Path(path).stat().st_size, 123)


class UploadRouteLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_video_route_rejects_oversize_before_ai(self):
        file = UploadFile(io.BytesIO(b""), filename="a.mp4", size=501 * 1024 * 1024)
        with patch("app.api.video_gateway._ai_post") as ai:
            with self.assertRaises(HTTPException) as caught:
                await upload_local_video(
                    file=file, style="minimal", screenshot=True, video_understanding=False,
                    db=None, current_user={"id": 1},
                )
        self.assertEqual(caught.exception.status_code, 413)
        ai.assert_not_called()
        await file.close()

    async def test_kg_build_route_rejects_oversize_before_db(self):
        file = UploadFile(io.BytesIO(b""), filename="a.pdf", size=settings.DOCUMENT_UPLOAD_MAX_MB * 1024 * 1024 + 1)
        with patch("app.api.kg_gateway.async_session") as session:
            with self.assertRaises(HTTPException) as caught:
                await start_kg_build(file=file, course_id=None, scope="material", current_user={"id": 1})
        self.assertEqual(caught.exception.status_code, 413)
        session.assert_not_called()
        await file.close()

    async def test_exam_route_rejects_oversize_before_db(self):
        file = UploadFile(io.BytesIO(b""), filename="a.pdf", size=settings.DOCUMENT_UPLOAD_MAX_MB * 1024 * 1024 + 1)
        with patch("app.api.exam_gateway.async_session") as session:
            with self.assertRaises(HTTPException) as caught:
                await upload_paper(file=file, kg_graph_id=None, current_user={"id": 1})
        self.assertEqual(caught.exception.status_code, 413)
        session.assert_not_called()
        await file.close()


class LocalVideoCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def test_cleanup_only_deletes_paths_inside_upload_dir(self):
        from app.api import video_gateway as vg

        root = Path(tempfile.mkdtemp(prefix="video_cleanup_"))
        outside = Path(tempfile.mkdtemp(prefix="video_outside_")) / "a.mp4"
        inside = root / "a.mp4"
        try:
            inside.write_bytes(b"inside")
            outside.write_bytes(b"outside")
            queue = SimpleNamespace(
                get=AsyncMock(return_value=str(inside).encode("utf-8")),
                delete=AsyncMock(),
                aclose=AsyncMock(),
            )
            with patch.object(vg, "_VIDEO_UPLOAD_DIR", str(root)), \
                 patch.object(vg.aioredis, "from_url", return_value=queue):
                await vg._cleanup_local_file("task-1")
            self.assertFalse(inside.exists())
            queue.delete.assert_awaited_once()

            queue.get = AsyncMock(return_value=str(outside).encode("utf-8"))
            with patch.object(vg, "_VIDEO_UPLOAD_DIR", str(root)), \
                 patch.object(vg.aioredis, "from_url", return_value=queue):
                await vg._cleanup_local_file("task-2")
            self.assertTrue(outside.exists())
        finally:
            import shutil
            shutil.rmtree(root, ignore_errors=True)
            shutil.rmtree(outside.parent, ignore_errors=True)


class UploadCleanupTests(unittest.TestCase):
    def test_cleanup_dry_run_then_apply_only_old_files(self):
        import tempfile
        root = Path(tempfile.mkdtemp(prefix="cleanup_test_"))
        try:
            old = root / "old.bin"
            new = root / "new.bin"
            old.write_bytes(b"old")
            new.write_bytes(b"new")
            old_time = time.time() - 48 * 3600
            os.utime(old, (old_time, old_time))
            cutoff = time.time() - 24 * 3600

            preview = cleanup_directory(root, cutoff, apply=False)
            self.assertEqual((preview["files"], preview["removed"]), (1, 0))
            self.assertTrue(old.exists())

            applied = cleanup_directory(root, cutoff, apply=True)
            self.assertEqual((applied["files"], applied["removed"]), (1, 1))
            self.assertFalse(old.exists())
            self.assertTrue(new.exists())
        finally:
            import shutil
            shutil.rmtree(root, ignore_errors=True)

    def test_exam_dir_needs_explicit_flag_and_persistent_dir_is_never_cleaned(self):
        exam = Path(tempfile.gettempdir()) / "exam_uploads"
        with patch.object(settings, "EXAM_UPLOAD_DIR", ""):
            self.assertNotIn(exam, upload_dirs())
            self.assertIn(exam, upload_dirs(include_exam=True))
        with patch.object(settings, "EXAM_UPLOAD_DIR", r"D:\persist\exam"):
            self.assertNotIn(Path(r"D:\persist\exam"), upload_dirs(include_exam=True))
            self.assertNotIn(exam, upload_dirs(include_exam=True))
