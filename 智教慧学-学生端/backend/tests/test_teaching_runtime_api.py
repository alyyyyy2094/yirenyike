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
from app.models.learning_run import LearningActivity, LearningRun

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

    async def test_rollout_endpoint_and_drain(self):
        rollout = await self.client.get(
            "/api/learning/workspace/runtime/rollout", params={"course_id": 10})
        self.assertEqual(rollout.status_code, 200, rollout.text)
        body = rollout.json()
        self.assertEqual(body["conversation_id"], "course:101:10")
        self.assertIn(body["assigned_version"], ("p3", "p4", "p5"))
        with patch.object(settings, "TEACHING_RUNTIME_DRAIN_ENABLED", True):
            response = await self.client.post("/api/learning/workspace/runtime/turns", json={
                "course_id": 10, "request_id": "http-drain", "message": "排空",
                "command": {"kind": "note", "arguments": {"text": "排空"}},
            })
            self.assertEqual(response.status_code, 503, response.text)
            self.assertEqual(response.json()["detail"]["code"], "RUNTIME_DRAINING")

    async def test_independent_conversation_history_and_wait(self):
        path = "/api/learning/workspace/runtime"
        first = (await self.client.post(path + "/conversations", json={"course_id": 10})).json()["id"]
        second = (await self.client.post(path + "/conversations", json={"course_id": 10})).json()["id"]
        wait_turn = await self.client.post(path + "/turns", json={
            "conversation_id": first, "expected_revision": 0, "request_id": "first",
            "message": "图遍历的资料", "command": {"kind": "find_reference", "arguments": {}},
        })
        self.assertEqual(wait_turn.status_code, 200, wait_turn.text)
        note = await self.client.post(path + "/turns", json={
            "conversation_id": second, "expected_revision": 0, "request_id": "first",
            "message": "快速排序", "command": {"kind": "note", "arguments": {"text": "快排记录"}},
        })
        self.assertEqual(note.status_code, 200, note.text)
        self.assertEqual(note.json()["revision"], 1)
        replay = await self.client.post(path + "/turns", json={
            "conversation_id": second, "expected_revision": 0, "request_id": "first",
            "message": "快速排序", "command": {"kind": "note", "arguments": {"text": "快排记录"}},
        })
        self.assertTrue(replay.json()["idempotent"], replay.text)
        stale = await self.client.post(path + "/turns", json={
            "conversation_id": second, "expected_revision": 0, "request_id": "stale", "message": "旧版本",
        })
        self.assertEqual(stale.status_code, 409, stale.text)
        history = (await self.client.get(path + "/turns", params={"course_id": 10, "conversation_id": first})).json()
        self.assertEqual(len(history), 1)
        snapshot = history[0]["snapshot"]
        self.assertEqual(snapshot["wait"]["status"], "open")
        resumed = await self.client.post(path + f"/waits/{snapshot['wait']['wait_id']}/resume", json={
            "request_id": "answer", "answer": "BFS", "expected_revision": snapshot["revision"],
        })
        self.assertEqual(resumed.status_code, 200, resumed.text)
        done = (await self.client.get(path + f"/turns/{resumed.json()['turn_id']}")).json()
        self.assertEqual((done["status"], done["course_id"], done["conversation_id"]), ("finished", 10, first))
        self.assertEqual((await self.client.get(path + "/turns", params={"course_id": 10})).json(), [])
        found = (await self.client.get(path + "/conversations", params={"course_id": 10, "query": "快速排序"})).json()
        self.assertEqual([row["id"] for row in found], [second])
        foreign = await self.client.get(path + "/turns", params={"course_id": 10, "conversation_id": first},
                                        headers={"X-Test-Student": "102"})
        self.assertEqual(foreign.status_code, 404, foreign.text)

    async def test_rename_archive_and_restore_conversation(self):
        path = "/api/learning/workspace/runtime"
        row = (await self.client.post(path + "/conversations", json={"course_id": 10})).json()
        conversation = path + "/conversations/" + row["id"]
        renamed = await self.client.patch(conversation, json={"title": "  图的遍历  ", "archived": True})
        self.assertEqual(renamed.json()["title"], "图的遍历")
        self.assertIsNotNone(renamed.json()["archived_at"])
        self.assertEqual((await self.client.get(path + "/conversations", params={"course_id": 10})).json(), [])
        detail = await self.client.get(conversation)
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertIsNotNone(detail.json()["archived_at"])
        self.assertEqual((await self.client.get(conversation, headers={"X-Test-Student": "102"})).status_code, 404)
        blocked = await self.client.post(path + "/turns", json={
            "conversation_id": row["id"], "request_id": "archived", "message": "继续",
        })
        self.assertEqual(blocked.status_code, 409)
        restored = await self.client.patch(conversation, json={"archived": False})
        self.assertIsNone(restored.json()["archived_at"])
        self.assertIsNone((await self.client.get(conversation)).json()["archived_at"])

    async def test_conversation_detail_retains_revision_after_deleted_tail(self):
        path = "/api/learning/workspace/runtime"
        chat_id = (await self.client.post(path + "/conversations", json={"course_id": 10})).json()["id"]
        turn = (await self.client.post(path + "/turns", json={
            "conversation_id": chat_id, "request_id": "initial", "expected_revision": 0,
            "command": {"kind": "note", "arguments": {"text": "保留对话版本"}},
        })).json()
        self.assertEqual((await self.client.delete(path + "/turns/" + turn["turn_id"])).status_code, 200)
        visible = (await self.client.get(path + "/turns", params={"course_id": 10, "conversation_id": chat_id})).json()
        self.assertEqual(visible, [])
        revision = (await self.client.get(path + "/conversations/" + chat_id)).json()["revision"]
        self.assertEqual(revision, 1)
        next_turn = await self.client.post(path + "/turns", json={
            "conversation_id": chat_id, "request_id": "next", "expected_revision": revision,
            "command": {"kind": "note", "arguments": {"text": "继续原对话"}},
        })
        self.assertEqual(next_turn.status_code, 200, next_turn.text)
        self.assertEqual(next_turn.json()["revision"], 2)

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

    async def seed_run(self, *, run_id="http-p5-run", version=3, planning_input=None):
        async with self.sessions() as db:
            db.add(LearningRun(
                id=run_id, stu_id=101, course_id=10, goal="复习中序遍历",
                scope="binary_tree.inorder", minutes=20, version=version,
                status="active", phase="activities", kg_id=20,
                node_name="中序遍历", node_uid="node-5.3", planning_input=planning_input,
            ))
            await db.commit()

    async def test_formal_end_over_http_and_owner_scope(self):
        await self.seed_run(version=3)
        with patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True), \
                patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", True):
            response = await self.client.post("/api/learning/workspace/runtime/turns", json={
                "course_id": 10, "request_id": "http-p5-end", "message": "结束当前任务",
                "command": {"kind": "formal", "arguments": {
                    "action": "end", "run_id": "http-p5-run", "expected_version": 3,
                }},
            })
            self.assertEqual(response.status_code, 200, response.text)
            turn_id = response.json()["turn_id"]
            snapshot = (await self.client.get(
                f"/api/learning/workspace/runtime/turns/{turn_id}")).json()
            self.assertEqual(snapshot["status"], "finished", snapshot)
            self.assertEqual(snapshot["result"]["formal_effect"]["status"], "applied")
            effect_id = snapshot["result"]["formal_effect"]["effect_id"]
            effect = await self.client.get(f"/api/learning/workspace/runtime/effects/{effect_id}")
            self.assertEqual(effect.status_code, 200, effect.text)
            self.assertEqual(effect.json()["status"], "applied")
            foreign_effect = await self.client.get(
                f"/api/learning/workspace/runtime/effects/{effect_id}",
                headers={"X-Test-Student": "102"})
            self.assertEqual(foreign_effect.status_code, 404)
            foreign = await self.client.get(
                f"/api/learning/workspace/runtime/turns/{turn_id}",
                headers={"X-Test-Student": "102"})
            self.assertEqual(foreign.status_code, 404)

    async def test_formal_version_conflict_keeps_failed_effect_and_snapshot(self):
        await self.seed_run(version=3)
        with patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True), \
                patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", True):
            response = await self.client.post("/api/learning/workspace/runtime/turns", json={
                "course_id": 10, "request_id": "http-p5-conflict", "message": "结束当前任务",
                "command": {"kind": "formal", "arguments": {
                    "action": "end", "run_id": "http-p5-run", "expected_version": 2,
                }},
            })
            self.assertEqual(response.status_code, 200, response.text)
            snapshot = (await self.client.get(
                f"/api/learning/workspace/runtime/turns/{response.json()['turn_id']}")).json()
            self.assertEqual(snapshot["status"], "failed", snapshot)
            effect = snapshot["result"]["formal_effect"]
            self.assertEqual((effect["status"], effect["error_code"]), ("failed", "BUSINESS_COMMAND_FAILED"))
            read = await self.client.get(f"/api/learning/workspace/runtime/effects/{effect['effect_id']}")
            self.assertEqual(read.status_code, 200, read.text)
            self.assertEqual(read.json()["status"], "failed")

    async def test_formal_command_is_403_when_switch_is_off(self):
        await self.seed_run(version=3)
        with patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True), \
                patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False):
            response = await self.client.post("/api/learning/workspace/runtime/turns", json={
                "course_id": 10, "request_id": "http-p5-off", "message": "结束当前任务",
                "command": {"kind": "formal", "arguments": {
                    "action": "end", "run_id": "http-p5-run", "expected_version": 3,
                }},
            })
        self.assertEqual(response.status_code, 403, response.text)
        self.assertEqual(response.json()["detail"]["code"], "WRITE_NOT_ENABLED")

    async def test_activity_constraints_endpoint_is_owner_scoped(self):
        await self.seed_run(version=3)
        response = await self.client.get("/api/learning/workspace/runtime/activity-constraints",
                                          params={"run_id": "http-p5-run"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["run_id"], "http-p5-run")
        self.assertEqual(body["scope"], "binary_tree.inorder")
        self.assertEqual(body["required_checks"], 2)
        self.assertEqual(body["policy_source"], "catalog")
        self.assertFalse(body["frozen"])
        self.assertEqual(body["expected_modes"],
                         ["learn", "practice", "independent_check", "independent_check"])
        self.assertEqual(body["started_prefix"], [])
        foreign = await self.client.get("/api/learning/workspace/runtime/activity-constraints",
                                         params={"run_id": "http-p5-run"},
                                         headers={"X-Test-Student": "102"})
        self.assertEqual(foreign.status_code, 404)

    async def test_activity_constraints_reports_frozen_policy_and_started_prefix(self):
        policy = {"prefix_modes": ["learn", "practice"], "required_distinct_new_variants": 2}
        await self.seed_run(version=3, planning_input={"context": {"completion_policy": policy}})
        async with self.sessions() as db:
            db.add_all([
                LearningActivity(id="a-learn", stu_id=101, run_id="http-p5-run", position=0,
                                 resource_id="r-learn", resource_version="1", mode="learn",
                                 status="completed"),
                LearningActivity(id="a-practice", stu_id=101, run_id="http-p5-run", position=1,
                                 resource_id="r-practice", resource_version="1", mode="practice",
                                 status="in_progress"),
                LearningActivity(id="a-check-1", stu_id=101, run_id="http-p5-run", position=2,
                                 resource_id="r-check-1", resource_version="1",
                                 mode="independent_check", status="pending"),
                LearningActivity(id="a-check-2", stu_id=101, run_id="http-p5-run", position=3,
                                 resource_id="r-check-2", resource_version="1",
                                 mode="independent_check", status="pending"),
            ])
            await db.commit()
        response = await self.client.get("/api/learning/workspace/runtime/activity-constraints",
                                         params={"run_id": "http-p5-run"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["policy_source"], "frozen")
        self.assertTrue(body["frozen"])
        self.assertEqual(body["expected_modes"],
                         ["learn", "practice", "independent_check", "independent_check"])
        self.assertEqual(body["started_prefix"], ["learn", "practice"])

    async def test_visual_focus_requires_visible_turn_artifact_and_graph(self):
        path = "/api/learning/workspace/runtime/turns"
        base = await self.client.post(path, json={
            "course_id": 10, "request_id": "vf-base", "message": "只读",
            "command": {"kind": "note", "arguments": {"text": "基线"}},
        })
        self.assertEqual(base.status_code, 200, base.text)
        turn_id = base.json()["turn_id"]
        missing = await self.client.post(path, json={
            "course_id": 10, "request_id": "vf-missing", "message": "解释",
            "command": {"kind": "note", "arguments": {"text": "解释"}},
            "visual_focus": {"base_turn_id": "turn-missing", "artifact_id": "a1"},
        })
        self.assertEqual(missing.status_code, 409, missing.text)
        no_artifact = await self.client.post(path, json={
            "course_id": 10, "request_id": "vf-no-artifact", "message": "解释",
            "command": {"kind": "note", "arguments": {"text": "解释"}},
            "visual_focus": {"base_turn_id": turn_id, "artifact_id": "missing"},
        })
        self.assertEqual(no_artifact.status_code, 409, no_artifact.text)
        bad_frame = await self.client.post(path, json={
            "course_id": 10, "request_id": "vf-bad-frame", "message": "解释",
            "command": {"kind": "note", "arguments": {"text": "解释"}},
            "visual_focus": {"base_turn_id": turn_id, "frame_id": "p0"},
        })
        self.assertEqual(bad_frame.status_code, 422, bad_frame.text)
        bad_graph = await self.client.post(path, json={
            "course_id": 10, "request_id": "vf-bad-graph", "message": "解释",
            "command": {"kind": "note", "arguments": {"text": "解释"}},
            "visual_focus": {"graph_name": "other", "node_id": "n1"},
        })
        self.assertEqual(bad_graph.status_code, 404, bad_graph.text)

    async def test_visual_focus_accepts_visible_turn_and_course_node(self):
        path = "/api/learning/workspace/runtime/turns"
        base = await self.client.post(path, json={
            "course_id": 10, "request_id": "vf-ok-base", "message": "只读",
            "command": {"kind": "note", "arguments": {"text": "基线"}},
        })
        self.assertEqual(base.status_code, 200, base.text)
        turn_id = base.json()["turn_id"]
        focused = await self.client.post(path, json={
            "course_id": 10, "request_id": "vf-ok", "message": "解释这一帧",
            "command": {"kind": "note", "arguments": {"text": "解释"}},
            "visual_focus": {"base_turn_id": turn_id},
        })
        self.assertEqual(focused.status_code, 200, focused.text)
        node = await self.client.post(path, json={
            "course_id": 10, "request_id": "vf-node", "message": "解释这个节点",
            "command": {"kind": "note", "arguments": {"text": "解释"}},
            "visual_focus": {"graph_name": "fixture", "node_id": "node-1", "node_name": "Dijkstra"},
        })
        self.assertEqual(node.status_code, 200, node.text)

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
