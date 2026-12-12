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

from agent import TOOL_NAMES, TeachingAgent, ToolTrace  # noqa: E402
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
        self.calls: list[tuple[str, dict]] = []

    def _task(self) -> dict:
        return {
            "id": "run-1", "course_id": 1, "goal": "6.3 图的遍历 学习任务",
            "scope": "node:uid-6-3", "minutes": 20, "version": 2,
            "status": "active", "phase": "activities",
            "current_activity_id": "activity-1", "section_uid": "uid-6-3",
            "proposal": None,
            "activities": [{
                "id": "activity-1", "position": 0, "mode": "practice",
                "status": "in_progress", "title": "6.3 BFS 练习",
                "attempt": {"id": "attempt-1", "status": "open", "correct": None,
                            "assisted": False, "answer_saved": False},
            }],
        }

    async def start_task(self, **kwargs) -> dict:
        self.calls.append(("start_task", kwargs))
        return {
            "id": "run-1", "course_id": kwargs["course_id"], "goal": kwargs["goal"],
            "scope": f"node:{kwargs['section_uid']}", "minutes": 20, "version": 1,
            "status": "awaiting_confirmation", "phase": "awaiting_confirmation",
            "current_activity_id": None, "section_uid": kwargs["section_uid"],
            "proposal": {"decision_id": "decision-1", "goal_summary": kwargs["goal"], "activities": []},
            "activities": [],
        }

    async def current_task(self) -> dict:
        self.calls.append(("current_task", {}))
        return self._task()

    async def read_task(self, run_id: str) -> dict:
        self.calls.append(("read_task", {"run_id": run_id}))
        return self._task()

    async def list_tasks(self, *, limit: int = 10, resumable: bool = False) -> dict:
        self.calls.append(("list_tasks", {"limit": limit, "resumable": resumable}))
        return {"runs": [self._task()]}

    async def command(self, action: str) -> dict:
        self.calls.append(("command", {"action": action}))
        return {"run": self._task()}

    async def enter(self) -> dict:
        self.calls.append(("enter", {}))
        return {
            "run": self._task(),
            "content": {
                "title": "6.3 BFS 练习", "mode": "practice",
                "question_description": "BFS 的下一顶点是谁？",
                "question_options": ["B", "C", "D", "E"],
            },
            "receipt": None, "explanation": "", "diagnosis": None,
            "tutoring": None, "notice": "", "hint": "", "warmup": None,
            "can_retry_practice": False,
        }

    async def acknowledge(self) -> dict:
        self.calls.append(("acknowledge", {}))
        return {"run": self._task()}

    async def answer(self, answer: str) -> dict:
        self.calls.append(("answer", {"answer": answer}))
        return {
            "run": self._task(),
            "content": None,
            "receipt": {"id": "attempt-1", "status": "graded", "correct": False,
                        "assisted": False, "answer_saved": True},
            "explanation": "队列顺序不对",
            "diagnosis": {"focus": "wrong", "explanation": "应先进先出",
                          "next_action": "review_rule"},
            "tutoring": None, "notice": "", "hint": "", "warmup": None,
            "can_retry_practice": True,
        }

    async def hint(self) -> dict:
        self.calls.append(("hint", {}))
        return {"run": self._task(), "hint": "先检查队列头部"}

    async def tutor(self, question: str, *, request_kind: str = "explanation",
                    related_sources: bool = True) -> dict:
        self.calls.append(("tutor", {"question": question, "request_kind": request_kind}))
        return {
            "run": self._task(),
            "tutoring": {"answer": "BFS 使用队列", "citations": ["教材 6.3"]},
        }

    async def diagnose(self) -> dict:
        self.calls.append(("diagnose", {}))
        return {
            "run": self._task(),
            "diagnosis": {"summary": "队列顺序错误", "next_action": "review_rule"},
        }

    async def retry_practice(self) -> dict:
        self.calls.append(("retry_practice", {}))
        return {"run": self._task(), "notice": "已追加补练"}

    async def warmup(self, answer: str) -> dict:
        self.calls.append(("warmup", {"answer": answer}))
        return {"run": self._task(), "warmup": {"correct": True, "message": "热身判断正确"}}

    async def replace(self) -> dict:
        self.calls.append(("replace", {}))
        return {"run": self._task(), "notice": "已换题"}

    async def recover(self) -> dict:
        self.calls.append(("recover", {}))
        return {"run": self._task(), "receipt": {"id": "attempt-1", "correct": True}}

    async def delete_task(self, run_id: str) -> dict:
        self.calls.append(("delete_task", {"run_id": run_id}))
        return {"deleted": True, "run_id": run_id}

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
            "list_sections", "start_learning_task", "read_learning_task", "list_learning_tasks",
            "control_learning_task", "enter_learning_activity", "acknowledge_learning_activity",
            "answer_learning_activity", "hint_learning_activity", "tutor_learning_task",
            "diagnose_learning_task", "retry_learning_activity", "warmup_learning_activity",
            "replace_learning_activity", "recover_learning_task", "delete_learning_task",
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
        self.assertEqual(fake.calls[0][0], "start_task")
        self.assertEqual(fake.calls[0][1]["section_uid"], "9e5f790b-c596-4bab-83ea-9b390b12ebba")
        self.assertIn("已创建正式学习任务", result.text)
        self.assertEqual(result.actions[0]["kind"], "learning_task")
        self.assertEqual(result.actions[0]["run_id"], "run-1")
        self.assertEqual(result.actions[0]["status"], "awaiting_confirmation")
        self.assertEqual(result.actions[0]["label"], "查看待确认安排")
        await agent.close()

    async def test_confirm_enter_answer_hint_and_diagnose_flow(self) -> None:
        agent = make_agent()
        fake = FakeWorkbench()
        agent.workbench = fake

        confirmed = await agent.run("确认并开始当前任务", "task-flow")
        self.assertEqual(fake.calls[-1], ("command", {"action": "confirm"}))
        self.assertIn("任务操作完成", confirmed.text)

        entered = await agent.run("进入当前活动", "task-flow")
        self.assertEqual(fake.calls[-1], ("enter", {}))
        self.assertIn("BFS 的下一顶点是谁", entered.text)

        answered = await agent.run("提交答案 B", "task-flow")
        self.assertEqual(fake.calls[-1], ("answer", {"answer": "B"}))
        self.assertIn("判分：未通过", answered.text)
        self.assertIn("应先进先出", answered.text)

        hinted = await agent.run("给我一点提示", "task-flow")
        self.assertEqual(fake.calls[-1], ("hint", {}))
        self.assertIn("先检查队列头部", hinted.text)

        diagnosed = await agent.run("诊断一下我的答案", "task-flow")
        self.assertEqual(fake.calls[-1], ("diagnose", {}))
        self.assertIn("队列顺序错误", diagnosed.text)
        await agent.close()

    async def test_warmup_replace_recover_and_delete(self) -> None:
        agent = make_agent()
        fake = FakeWorkbench()
        agent.workbench = fake
        await agent.run("热身选 A", "task-extra")
        self.assertEqual(fake.calls[-1], ("warmup", {"answer": "A"}))
        await agent.run("换一道", "task-extra")
        self.assertEqual(fake.calls[-1], ("replace", {}))
        await agent.run("同步结果", "task-extra")
        self.assertEqual(fake.calls[-1], ("recover", {}))
        deleted = await agent.run("删除任务", "task-extra")
        self.assertEqual(fake.calls[-2][0], "list_tasks")
        self.assertEqual(fake.calls[-1][0], "delete_task")
        self.assertEqual(deleted.actions, [])
        await agent.close()

    async def test_bfs_returns_graph_visual(self) -> None:
        agent = make_agent()
        agent.mcp = FakeMCP({
            "simulate_example": {
                "algorithm": "bfs",
                "description": "起点：A；无向边：A–B",
                "graph": {"vertices": ["A", "B"], "edges": [["A", "B"]]},
                "steps": [
                    {"text": "把起点 A 入队", "queue": ["A"], "order": []},
                    {"text": "A 出队，B 入队", "queue": ["B"], "order": ["A"]},
                    {"text": "B 出队", "queue": [], "order": ["A", "B"]},
                ],
            },
        })
        result = await agent.run("用 BFS 演算 A—B", "visual-1")
        self.assertIsNotNone(result.visual)
        self.assertEqual(result.visual["kind"], "graph")
        self.assertEqual(result.visual["nodes"], ["A", "B"])
        self.assertEqual(result.visual["edges"], [{"source": "A", "target": "B"}])
        self.assertEqual(result.visual["active"], ["A", "B"])
        self.assertTrue(result.visual["label"].startswith("BFS 演算"))
        self.assertEqual(len(result.visual_frames), 3)
        self.assertEqual(result.visual_frames[-1]["kind"], "graph")
        await agent.close()

    async def test_tree_sequence_and_table_visuals(self) -> None:
        agent = make_agent()
        tree = agent._visual([ToolTrace(name="simulate_example", arguments={}, result={
            "algorithm": "tree_traversal",
            "description": "根节点 A",
            "diagram": {
                "kind": "binary_tree", "root": "root",
                "nodes": [{"id": "root", "label": "A"}, {"id": "root0", "label": "B"}],
                "edges": [{"from": "root", "to": "root0", "label": "0"}],
            },
            "steps": [{"text": "先序：A、B"}],
        })])
        self.assertEqual(tree["kind"], "tree")
        self.assertEqual(tree["tree_root"], "root")
        self.assertEqual(tree["tree_nodes"][1]["label"], "B")

        sequence = agent._visual([ToolTrace(name="simulate_example", arguments={}, result={
            "algorithm": "stack",
            "description": "栈操作",
            "steps": [{"text": "入栈 A", "stack": ["A"], "top": "A"}],
        })])
        self.assertEqual(sequence["kind"], "sequence")
        self.assertEqual(sequence["items"], ["A"])
        self.assertEqual(sequence["pointers"], [{"label": "top", "index": 0}])

        table = agent._visual([ToolTrace(name="simulate_example", arguments={}, result={
            "algorithm": "kmp_next",
            "description": "KMP",
            "text": "AB",
            "pattern": "AB",
            "next": [-1, 0],
            "steps": [{"text_index": 1, "pattern_index": 1, "offset": 0, "text": "匹配"}],
        })])
        self.assertEqual(table["kind"], "table")
        self.assertEqual(table["headers"][0], "下标")
        self.assertEqual(table["rows"][1]["label"], "模式串")
        await agent.close()

    async def test_more_structured_visuals(self) -> None:
        agent = make_agent()
        btree = agent._visual([ToolTrace(name="simulate_example", arguments={}, result={
            "algorithm": "btree_insert",
            "description": "B 树",
            "steps": [{
                "text": "插入 3",
                "diagram": {
                    "kind": "multiway", "root": "n0",
                    "nodes": [{"id": "n0", "label": "2"}, {"id": "n1", "label": "1 | 3"}],
                    "edges": [{"from": "n0", "to": "n1"}],
                },
            }],
        })])
        self.assertEqual(btree["kind"], "tree")
        self.assertTrue(btree["multiway"])

        hashed = agent._visual([ToolTrace(name="simulate_example", arguments={}, result={
            "algorithm": "hash_trace",
            "description": "链地址法",
            "steps": [{"slots": ["空", "11→6→1"], "index": 1}],
        })])
        self.assertEqual(hashed["kind"], "hash")
        self.assertEqual(hashed["buckets"], [[], ["11", "6", "1"]])

        matrix = agent._visual([ToolTrace(name="simulate_example", arguments={}, result={
            "algorithm": "sparse_triple",
            "description": "稀疏矩阵",
            "steps": [{"row": 0, "col": 0, "value": 5}, {"row": 0, "col": 2, "value": 3}],
        })])
        self.assertEqual(matrix["kind"], "matrix")
        self.assertEqual(matrix["row_count"], 1)
        self.assertEqual(matrix["col_count"], 3)

        generalized = agent._visual([ToolTrace(
            name="simulate_example", arguments={"text": "(a,(b,c),d)"},
            result={"algorithm": "generalized_list", "description": "广义表", "steps": []},
        )])
        self.assertEqual(generalized["kind"], "tree")
        self.assertTrue(generalized["multiway"])

        union = agent._visual([ToolTrace(name="simulate_example", arguments={}, result={
            "algorithm": "union_find",
            "description": "并查集",
            "steps": [{"parents": [0, 0, 1], "path": [2, 1, 0], "text": "find(2)"}],
        })])
        self.assertEqual(union["kind"], "graph")
        self.assertEqual(union["edges"], [
            {"source": "0", "target": "1"},
            {"source": "1", "target": "2"},
        ])
        await agent.close()

    async def test_read_current_task_without_run_id(self) -> None:
        agent = make_agent()
        fake = FakeWorkbench()
        agent.workbench = fake
        result = await agent.run("查看当前任务进度", "task-current")
        self.assertEqual(fake.calls[-1], ("current_task", {}))
        self.assertIn("6.3 图的遍历 学习任务", result.text)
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
