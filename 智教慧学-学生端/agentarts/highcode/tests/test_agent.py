# -*- coding: utf-8 -*-
"""高代码 Agent 的离线单元测试；不访问 MCP、模型或云上运行时。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import httpx
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent import TOOL_NAMES, TeachingAgent  # noqa: E402
from knowledge import KnowledgeBase  # noqa: E402
from section_directory import SectionDirectory  # noqa: E402
from session_store import MemorySessionStore  # noqa: E402
from workbench_client import WorkbenchClient  # noqa: E402


class FakeMCP:
    def __init__(self, results: dict | None = None) -> None:
        self.results = results or {}
        self.calls: list[tuple[str, dict]] = []

    async def call(self, name: str, arguments: dict) -> dict:
        self.calls.append((name, arguments))
        return self.results.get(name, {"ok": True})

    async def close(self) -> None:
        return None


class FakeWorkbench:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def start_task(self, **kwargs) -> dict:
        self.calls.append(kwargs)
        return {
            "id": "run-1", "course_id": kwargs["course_id"], "goal": kwargs["goal"],
            "scope": f"node:{kwargs['section_uid']}", "minutes": 20, "version": 1,
            "status": "active", "phase": "learning", "current_activity_id": "activity-1",
            "section_uid": kwargs["section_uid"], "activities": [],
        }

    async def close(self) -> None:
        return None


def make_agent(**kwargs) -> TeachingAgent:
    return TeachingAgent(
        mcp_url="",
        mcp_token="",
        model_base_url="http://model.invalid",
        model_api_key="",
        model_name="test",
        **kwargs,
    )


class KnowledgeTests(unittest.TestCase):
    def test_loads_47_sections_and_searches(self) -> None:
        kb = KnowledgeBase(ROOT.parent / "kb")
        self.assertEqual(len(kb.sections), 47)
        hits = kb.search("图的遍历 BFS 队列", top_k=3)
        self.assertTrue(hits)
        self.assertEqual(hits[0].section_code, "6.3")
        self.assertIn("队列", hits[0].excerpt)


class SectionDirectoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_backend_directory_replaces_five_section_fallback(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"sections": [
                {"code": "4.2", "title": "二叉树", "uid": "uid-4-2"},
                {"code": "8.1", "title": "排序", "uid": "uid-8-1"},
            ]})

        directory = SectionDirectory(backend_url="http://backend.invalid")
        await directory._client.aclose()
        directory._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        await directory.refresh()
        self.assertEqual(directory.source, "backend")
        self.assertEqual(directory.resolve("4.2 二叉树").uid, "uid-4-2")
        await directory.close()


class ToolDefinitionTests(unittest.TestCase):
    def test_all_business_tools_declared(self) -> None:
        for name in (
            "read_learning_evidence", "simulate_example", "find_exercise", "find_reference",
            "list_resumable_runs", "read_learning_memory", "resolve_learning_target", "search_textbook",
            "list_sections", "start_learning_task", "read_learning_task",
        ):
            self.assertIn(name, TOOL_NAMES)


class WorkbenchClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_task_sends_service_and_student_headers(self) -> None:
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["headers"] = dict(request.headers)
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, json={
                "id": "run-1", "course_id": 1, "goal": "练习 BFS", "scope": "node:uid-1",
                "minutes": 20, "version": 1, "status": "active", "phase": "learning",
                "current_activity_id": "activity-1", "section_uid": "uid-1", "activities": [],
            })

        client = WorkbenchClient("http://backend.invalid/api/internal/agentarts/workbench", "token", 66)
        await client._client.aclose()
        client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        result = await client.start_task(course_id=1, section_uid="uid-1", goal="练习 BFS")
        self.assertEqual(result["id"], "run-1")
        self.assertEqual(captured["headers"]["x-service-token"], "token")
        self.assertEqual(captured["headers"]["x-student-id"], "66")
        self.assertEqual(captured["body"]["scope"], "node:uid-1")
        self.assertEqual(captured["body"]["scope_confirmed"], True)
        await client.close()


class AgentFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_compound_question_runs_tool_and_tutor(self) -> None:
        agent = make_agent(tutor_url="http://tutor.invalid")
        agent.mcp = FakeMCP({
            "read_learning_evidence": {
                "section_name": "6.3 图的遍历",
                "evidence": {
                    "mastery_degree": 1.17, "answered": 9, "correct": 1,
                    "wrong_count": 7, "review_due": 6, "open_stuck": 2,
                },
                "readiness": {"can_practice": True, "practice_questions": 4, "can_verify": True},
            },
        })
        bodies: list[dict] = []

        async def fake_post(url: str, body: dict, headers: dict):
            bodies.append(body)
            return {
                "id": "turn-1", "answer": "BFS 讲解", "focus": "队列",
                "check_question": "先访问谁？",
            }, 200

        agent._post_tutor = fake_post
        result = await agent.run("先看我 6.3 的学习证据，再讲讲 BFS", "compound-1")
        self.assertIn("学习证据", result.text)
        self.assertIn("BFS 讲解", result.text)
        self.assertTrue(any(item["name"] == "read_learning_evidence" for item in result.tool_calls))
        self.assertEqual(len(bodies), 1)
        await agent.close()

    async def test_reply_to_id_continues_same_section(self) -> None:
        agent = make_agent(tutor_url="http://tutor.invalid")
        bodies: list[dict] = []

        async def fake_post(url: str, body: dict, headers: dict):
            bodies.append(body)
            return {"id": f"turn-{len(bodies)}", "answer": f"第 {len(bodies)} 轮"}, 200

        agent._post_tutor = fake_post
        await agent.run("讲讲 6.3 图的遍历", "session-reply")
        await agent.run("6.3 再讲讲 BFS", "session-reply")
        self.assertNotIn("reply_to_id", bodies[0])
        self.assertEqual(bodies[1].get("reply_to_id"), "turn-1")
        await agent.close()

    async def test_start_task_creates_formal_run_action(self) -> None:
        agent = make_agent()
        fake = FakeWorkbench()
        agent.workbench = fake
        result = await agent.run("开始学习 6.3 图的遍历 BFS", "task-1")
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(fake.calls[0]["section_uid"], "9e5f790b-c596-4bab-83ea-9b390b12ebba")
        self.assertIn("已创建正式学习任务", result.text)
        self.assertEqual(result.actions, [{
            "kind": "learning_task", "run_id": "run-1",
            "goal": "开始学习 6.3 图的遍历 BFS", "status": "active",
        }])
        await agent.close()

    async def test_session_survives_new_agent_instance(self) -> None:
        store = MemorySessionStore()
        first = make_agent(store=store)
        await first.run("你好", "session-persist")
        await first.close()

        second = make_agent(store=store)
        await second.run("继续", "session-persist")
        state = await store.load("session-persist")
        self.assertGreaterEqual(len(state.history), 4)
        await second.close()

    async def test_unknown_section_falls_back_to_learning_path_prompt(self) -> None:
        agent = make_agent()
        await agent.sections.ensure()
        self.assertEqual(len(agent.sections.all()), 5)
        self.assertEqual(SectionDirectory().resolve("6.3 图的遍历").code, "6.3")
        await agent.close()


if __name__ == "__main__":
    unittest.main()
