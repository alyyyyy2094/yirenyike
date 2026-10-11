"""视频导入网关回归（feat/video-note，2026-10-10）：

POST /api/video/notes   — 登录契约、B 站链接浅校验、建行转发；
GET  /api/video/notes/status — terminal 幂等回写（completed 落 markdown / failed 落
  error / processing 不动）、他人任务 404（行级隔离）；
DELETE /api/video/notes/{id} — 仅本人可删。

上游 ai 与 DB 均为替身，不访问真实 B 站、不调用 LLM。
"""
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException

import test_mastery_batch  # noqa: F401  复用测试环境占位配置
from app.api import video_gateway
from app.models.video_note import VideoNote


def _fake_db_session(db):
    @asynccontextmanager
    async def _ctx():
        yield db

    def _session():
        return _ctx()

    return _session


def _note_record(**overrides):
    base = dict(
        id=1, stu_id=7, task_id="task-1", status="processing", error=None,
        bvid=None, p=1, title=None, uploader=None, duration=None, url=None,
        subtitle_track=None, llm_calls=None, markdown=None, created_at=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _db_with_note(note):
    db = MagicMock()
    scalars_result = MagicMock()
    scalars_result.first = MagicMock(return_value=note)
    db.scalars = AsyncMock(return_value=scalars_result)
    db.commit = AsyncMock(return_value=None)
    db.refresh = AsyncMock(return_value=None)
    return db


class SubmitVideoNoteTests(unittest.IsolatedAsyncioTestCase):
    async def test_rejects_non_supported_platform(self):
        with self.assertRaises(HTTPException) as ctx:
            await video_gateway.submit_video_note(
                url="https://v.douyin.com/xxx",
                style="minimal", screenshot=True, video_understanding=False,
                db=MagicMock(),
                current_user={"id": 7},
            )
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("B 站", ctx.exception.detail)

    async def test_rejects_unknown_style(self):
        with self.assertRaises(HTTPException) as ctx:
            await video_gateway.submit_video_note(
                url="https://www.bilibili.com/video/BV1x",
                style="xiaohongshu", screenshot=True, video_understanding=False,
                db=MagicMock(),
                current_user={"id": 7},
            )
        self.assertEqual(ctx.exception.status_code, 400)

    async def test_submits_and_creates_pending_row(self):
        db = MagicMock()
        db.add = MagicMock()
        db.commit = AsyncMock(return_value=None)
        captured = {}

        async def fake_ai_post(path, payload):
            captured["path"], captured["payload"] = path, payload
            return {"task_id": "task-9", "status": "pending"}

        with patch.object(video_gateway, "_ai_post", side_effect=fake_ai_post):
            result = await video_gateway.submit_video_note(
                url="https://www.bilibili.com/video/BV1x",
                style="tutorial", screenshot=False, video_understanding=True,
                db=db,
                current_user={"id": 7},
            )
        self.assertEqual(result["task_id"], "task-9")
        self.assertEqual(captured["path"], "/video/notes/parse")
        # 二期参数全量透传
        self.assertEqual(captured["payload"]["style"], "tutorial")
        self.assertFalse(captured["payload"]["screenshot"])
        self.assertTrue(captured["payload"]["video_understanding"])
        # 建了 pending 行且归属登录学生
        row = db.add.call_args.args[0]
        self.assertIsInstance(row, VideoNote)
        self.assertEqual(row.stu_id, 7)
        self.assertEqual(row.status, "pending")

    async def test_rejects_blank_url(self):
        with self.assertRaises(HTTPException) as ctx:
            await video_gateway.submit_video_note(
                url="   ", style="minimal", screenshot=True, video_understanding=False,
                db=MagicMock(), current_user={"id": 7}
            )
        self.assertEqual(ctx.exception.status_code, 400)


class VideoNoteStatusTests(unittest.IsolatedAsyncioTestCase):
    async def _run(self, note, upstream):
        db = _db_with_note(note)
        with patch.object(video_gateway, "_ai_get", AsyncMock(return_value=upstream)):
            return await video_gateway.video_note_status(
                task_id="task-1", db=db, current_user={"id": 7}
            )

    async def test_completed_writes_markdown(self):
        note = _note_record()
        out = await self._run(note, {
            "status": "completed", "bvid": "BV1x", "p": 2, "title": "链表",
            "uploader": "UP", "duration": 600, "url": "https://www.bilibili.com/video/BV1x?p=2",
            "subtitle_track": "AI 字幕·中文", "llm_calls": 2, "markdown": "# 链表",
        })
        self.assertEqual(note.status, "completed")
        self.assertEqual(note.markdown, "# 链表")
        self.assertEqual(note.bvid, "BV1x")
        self.assertEqual(out["status"], "completed")

    async def test_failed_writes_error(self):
        note = _note_record()
        out = await self._run(note, {"status": "failed", "error": "该视频没有可用字幕"})
        self.assertEqual(note.status, "failed")
        self.assertIn("没有可用字幕", note.error)
        self.assertEqual(out["status"], "failed")

    async def test_processing_keeps_pending_row(self):
        note = _note_record(status="pending")
        await self._run(note, {"status": "processing"})
        self.assertEqual(note.status, "processing")
        self.assertIsNone(note.markdown)

    async def test_terminal_is_idempotent_without_upstream_call(self):
        """已 completed 的行直接返回，不再打上游（幂等回写只发生一次）"""
        db = _db_with_note(_note_record(status="completed", markdown="# done"))
        with patch.object(video_gateway, "_ai_get", AsyncMock()) as ai_get:
            out = await video_gateway.video_note_status(
                task_id="task-1", db=db, current_user={"id": 7}
            )
        ai_get.assert_not_awaited()
        self.assertEqual(out["markdown"], "# done")

    async def test_other_students_task_returns_404(self):
        """他人任务：真实 SQL 带 stu_id 条件查不到行（first 返回 None）→ 404"""
        db = _db_with_note(None)
        with patch.object(video_gateway, "_ai_get", AsyncMock()):
            with self.assertRaises(HTTPException) as ctx:
                await video_gateway.video_note_status(
                    task_id="task-1", db=db, current_user={"id": 7}
                )
        self.assertEqual(ctx.exception.status_code, 404)


class DeleteVideoNoteTests(unittest.IsolatedAsyncioTestCase):
    def _db_with_owned_note(self, note):
        """select（查归属）+ db.delete（ORM 实例删除）两步替身"""
        db = MagicMock()
        scalars_result = MagicMock()
        scalars_result.first = MagicMock(return_value=note)
        db.scalars = AsyncMock(return_value=scalars_result)
        db.delete = AsyncMock(return_value=None)
        db.commit = AsyncMock(return_value=None)
        return db

    async def test_delete_own_note(self):
        note = SimpleNamespace(task_id="task-1")
        db = self._db_with_owned_note(note)
        with patch.object(video_gateway.httpx, "AsyncClient", MagicMock()):
            result = await video_gateway.delete_video_note(1, db=db, current_user={"id": 7})
        self.assertEqual(result["deleted"], 1)
        db.delete.assert_awaited_once_with(note)

    async def test_delete_other_students_note_returns_404(self):
        """他人任务：真实 SQL 带 stu_id 条件查不到行（first 返回 None）→ 404"""
        db = self._db_with_owned_note(None)
        with self.assertRaises(HTTPException) as ctx:
            await video_gateway.delete_video_note(1, db=db, current_user={"id": 7})
        self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
