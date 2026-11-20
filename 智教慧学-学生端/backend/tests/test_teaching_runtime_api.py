# -*- coding: utf-8 -*-
"""P3 HTTP：接收、快照、事件分页、等待恢复与账号隔离。"""
from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch

import httpx
from fastapi import Request
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.deps import get_current_user
from app.main import app
from app.models import Course, KgGraph, Student

LIBS = os.getenv("P2_CANDIDATE_LIBS") or os.getenv("TEACHING_RUNTIME_LIBS")
if LIBS:
    sys.path.insert(0, LIBS)
try:
    import langgraph  # noqa: F401
    LANGGRAPH_AVAILABLE = True
except Exception:
    LANGGRAPH_AVAILABLE = False


@unittest.skipUnless(LANGGRAPH_AVAILABLE, "需要 langgraph==1.2.22（P2_CANDIDATE_LIBS 或默认依赖）")
class TeachingRuntimeApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="合成甲"),
                Student(stu_id=102, stu_name="合成乙"),
                KgGraph(id=20, graph_name="fixture", original_filename="fixture.txt",
                        status="completed", is_public=True),
                Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
            ])
            await db.commit()

        async def db_override():
            async with self.sessions() as db:
                yield db

        async def current_user(request: Request):
            return {"id": int(request.headers.get("X-Test-Student", "101"))}

        self.addCleanup(app.dependency_overrides.clear)
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = current_user
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.inline = patch.object(settings, "TEACHING_RUNTIME_INLINE_RUN", True)
        self.inline.start()
        self.addCleanup(self.inline.stop)

    async def test_note_turn_snapshot_events_and_owner_scope(self):
        response = await self.client.post("/api/learning/workspace/runtime/turns", json={
            "course_id": 10, "request_id": "http-note", "message": "只读",
            "command": {"kind": "note", "arguments": {"text": "HTTP 只读完成"}},
        })
        self.assertEqual(response.status_code, 200, response.text)
        turn_id = response.json()["turn_id"]
        snapshot = await self.client.get(f"/api/learning/workspace/runtime/turns/{turn_id}")
        self.assertEqual(snapshot.status_code, 200, snapshot.text)
        self.assertEqual(snapshot.json()["status"], "finished")
        self.assertEqual(snapshot.json()["result"]["text"], "HTTP 只读完成")
        events = await self.client.get(
            f"/api/learning/workspace/runtime/turns/{turn_id}/events",
            params={"follow": "false", "after_seq": 0},
        )
        self.assertEqual(events.status_code, 200, events.text)
        body = events.json()
        self.assertTrue(body["terminal"])
        self.assertEqual(body["events"][0]["type"], "turn_accepted")
        self.assertEqual(body["events"][-1]["type"], "turn_finished")
        foreign = await self.client.get(
            f"/api/learning/workspace/runtime/turns/{turn_id}", headers={"X-Test-Student": "102"})
        self.assertEqual(foreign.status_code, 404)

    async def test_wait_resume_over_http(self):
        response = await self.client.post("/api/learning/workspace/runtime/turns", json={
            "course_id": 10, "request_id": "http-wait", "message": "找资料",
            "command": {"kind": "find_reference", "arguments": {}},
        })
        self.assertEqual(response.status_code, 200, response.text)
        turn_id = response.json()["turn_id"]
        snapshot = (await self.client.get(
            f"/api/learning/workspace/runtime/turns/{turn_id}")).json()
        self.assertEqual(snapshot["status"], "waiting")
        wait = snapshot["wait"]
        self.assertEqual(wait["status"], "open")
        resumed = await self.client.post(
            f"/api/learning/workspace/runtime/waits/{wait['wait_id']}/resume",
            json={"request_id": "http-resume", "answer": "BFS", "expected_revision": snapshot["revision"]},
        )
        self.assertEqual(resumed.status_code, 200, resumed.text)
        new_turn = resumed.json()["turn_id"]
        done = (await self.client.get(f"/api/learning/workspace/runtime/turns/{new_turn}")).json()
        self.assertEqual(done["status"], "finished")
        self.assertIn("公开资料索引", done["result"]["text"])

    async def test_stream_endpoint_returns_sse(self):
        response = await self.client.post("/api/learning/workspace/runtime/turns", json={
            "course_id": 10, "request_id": "http-sse", "message": "只读",
            "command": {"kind": "note", "arguments": {"text": "SSE"}},
        })
        turn_id = response.json()["turn_id"]
        stream = await self.client.get(f"/api/learning/workspace/runtime/turns/{turn_id}/events")
        self.assertEqual(stream.status_code, 200, stream.text)
        self.assertTrue(stream.headers["content-type"].startswith("text/event-stream"))
        text = stream.text
        self.assertIn("event: turn_finished", text)
        self.assertIn("turn_accepted", text)

    async def test_teaching_state_endpoint_is_owner_scoped(self):
        with patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True):
            response = await self.client.get("/api/learning/workspace/runtime/teaching-state",
                                             params={"course_id": 10})
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            self.assertEqual(body["version"], 0)
            self.assertEqual(body["hypotheses"], [])
            foreign = await self.client.get("/api/learning/workspace/runtime/teaching-state",
                                            params={"course_id": 10}, headers={"X-Test-Student": "102"})
            self.assertEqual(foreign.status_code, 200, foreign.text)
            self.assertEqual(foreign.json()["version"], 0)


if __name__ == "__main__":
    unittest.main()
