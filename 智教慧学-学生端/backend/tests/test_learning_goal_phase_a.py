"""阶段 A 反例与 ASGI 闭环：只替换图服务、认证入口和模型，任务/SQL/判分走真实代码。"""
import json
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import test_mastery_batch
import test_learning_general

from app.core.account_scope import actor_id
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.document_chunk import DocumentChunkRow
from app.models.learning_run import LearningAttempt, LearningGoalSession, LearningGoalSessionTurn, LearningResource, LearningRun
from app.models.mistake_pattern import MistakePattern
from app.models.stuck_point import StuckPoint
from app.models.user import Student
from app.schemas.learning_goal import GoalSummary
from app.services.learning_goal_plan import build_goal_plan, scope_refs
from app.services.learning_target_service import build_index


ROOT = Path(__file__).resolve().parents[2]
CHAPTERS = {"ch3": "第3章 栈和队列", "ch6": "第6章 图"}
SECTIONS = {"s31": "3.1 栈的定义与实现", "s63": "6.3 图的遍历", "s65": "6.5 最短路径"}
GRAPH = {
    "nodes": [{"id": uid, "uid": uid, "name": name, "type": "Chapter"}
              for uid, name in {**CHAPTERS, **SECTIONS}.items()],
    "edges": [{"source": chapter, "target": section, "relationship_name": "包含"}
              for chapter, section in (("ch3", "s31"), ("ch6", "s63"), ("ch6", "s65"))],
}


class GoalDraftCases(unittest.TestCase):
    def test_frozen_development_cases(self):
        cases = json.loads((ROOT / "backend/tools/fixtures/learning_goal_phase_a_cases.json").read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case["id"]):
                draft = build_goal_plan(build_index(GRAPH), 10, [case["goal"], *case["answers"]],
                                        GoalSummary(status="intent", object="数据结构", action="复习"))
                self.assertEqual([ref.uid for ref in scope_refs(draft.scope)], case["included"])
                self.assertEqual([ref.uid for ref in draft.excluded], case["excluded"])
                self.assertEqual((draft.ordered, draft.minutes, draft.method, draft.blockers),
                                 (case["ordered"], case["minutes"], case["method"], []))

    def test_known_conflicts_do_not_create_a_generic_goal(self):
        for text in ("用BFS手推6.5", "只练 BFS 代码实现", "用 Floyd 和 Dijkstra 算最短路径",
                     "复习第3章，不做练习", "只练BFS手推，邻接点降序"):
            with self.subTest(text=text):
                draft = build_goal_plan(build_index(GRAPH), 10, [text],
                                        GoalSummary(status="intent", object="数据结构", action="复习"))
                self.assertTrue(draft.blockers)


class ConfirmedGoalHttpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        test_learning_general.GeneralTaskTests.setUp(self)
        for model in (LearningGoalSession, LearningGoalSessionTurn, StuckPoint, MistakePattern, DocumentChunkRow):
            model.__table__.create(self.engine)
        book = (ROOT / "corpus/数据结构教材.md").read_text(encoding="utf-8")
        # 使用库导出中的实际切片形态（教材入库会合并段落边界）。
        excerpts = {}
        with (ROOT / "local-run/db_dump.sql").open(encoding="utf-8") as dump:
            for line in dump:
                if line.startswith(("151\t", "159\t")):
                    number, body, _, _ = line.split("\t", 3)
                    excerpts[number] = body
                if len(excerpts) == 2:
                    break
        self.session.add(Student(stu_id=102, stu_name="合成乙"))
        for i, name in enumerate(SECTIONS.values(), 1):
            text = book.split("### " + name, 1)[1].split("\n### ", 1)[0].strip() if "### " + name in book else name
            text = {"6.3": excerpts["151"], "6.5": excerpts["159"]}.get(name[:3], text)
            self.session.add(DocumentChunkRow(id=i, kg_graph_id=20, is_public=True, chunk_text=text,
                chunk_metadata={"source": "数据结构教材.md", "chapter_path": name}))
        self.session.commit()
        self.uid = 101

        async def student():
            token = actor_id.set(self.uid)
            try:
                yield {"id": self.uid, "user_type": "student"}
            finally:
                actor_id.reset(token)

        async def db():
            try:
                yield self.db
            finally:
                self.session.rollback()

        app.dependency_overrides.update({get_db: db, get_current_user: student})
        self.addCleanup(app.dependency_overrides.clear)
        for target in ("app.services.course_scope.load_scope", "app.services.learning_target_service.load_scope"):
            stub = patch(target, new=AsyncMock(return_value=(None, GRAPH, {})))
            stub.start()
            self.addCleanup(stub.stop)
        model = patch("app.services.learning_goal_service.PlanningClient.understand_goal",
            new=AsyncMock(return_value={
                "success": True, "inventory": [], "inventory_ok": True,
                "summary": {"status": "intent", "object": "数据结构", "action": "复习"},
                "call_record": {"model": "测试替身", "trace_id": "fixture",
                                "model_requests": 2, "inventory_ok": True, "summary_ok": True},
            }))
        model.start()
        self.addCleanup(model.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/learning/")
        self.addAsyncCleanup(self.client.aclose)

    async def req(self, path, body=None, status=200):
        response = await (self.client.get(path) if body is None else self.client.post(path, json=body))
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    async def goal(self, text):
        return await self.req("goals/sessions", dict(course_id=10, goal=text, request_id=str(uuid4())))

    async def confirm(self, session, **options):
        return await self.req(f"goals/sessions/{session['id']}/confirmation",
                              dict(expected_turn=session["current_turn"], **options))

    async def route(self, session, status=200):
        return await self.req(f"goals/sessions/{session['id']}/route?version={session['current_turn']}", status=status)

    def create_body(self, session, step):
        return dict(course_id=10, request_id=str(uuid4()), goal=step["title"], minutes=step["minutes"],
                    scope=step["scope"], scope_confirmed=True,
                    confirmed_goal=dict(session_id=session["id"], version=session["current_turn"]))

    async def revise(self, session, message):
        return await self.req(f"goals/sessions/{session['id']}/messages", dict(message=message, request_id=str(uuid4())))

    def cmd(self, run, **changes):
        return dict(request_id=str(uuid4()), expected_version=run["version"], **changes)

    async def adopt(self, run, status=200):
        return await self.req(f"runs/{run['id']}/commands", self.cmd(
            run, action="confirm", decision_id=run["proposal"]["decision_id"]), status)

    async def enter(self, run):
        return await self.req(f"activities/{run['current_activity_id']}/enter", self.cmd(run))

    async def ack(self, run):
        return await self.req(f"activities/{run['current_activity_id']}/acknowledge", self.cmd(run))

    async def answer(self, run, wrong=False):
        attempt = next(row["attempt"]["id"] for row in run["activities"] if row["id"] == run["current_activity_id"])
        resource = self.session.get(LearningResource, self.session.get(LearningAttempt, attempt).resource_id)
        self.assertEqual(resource.content["source"]["instance"]["method"], "bfs")
        correct = resource.content["question_answer"]
        answer = next(key for key in "ABCD" if key != correct) if wrong else correct
        return (await self.req(f"attempts/{attempt}/submit", self.cmd(run, answer=answer)))["run"]

    async def test_order_beats_later_active_task_and_revision_rejects_old_proposal(self):
        self.session.add(LearningRun(id=str(uuid4()), stu_id=101, course_id=10, kg_id=20, goal="旧栈任务",
            scope="node:s31", node_uid="s31", node_name=SECTIONS["s31"], minutes=20,
            version=1, goal_version=1, status="active", phase="activities", planning_requests=0, gaps=[]))
        self.session.commit()
        session = await self.goal("先复习第6章再复习第3章，只有15分钟")
        await self.route(session, 409)
        session = await self.confirm(session)
        route = await self.route(session)
        self.assertEqual(route["next_step"]["scope"], "node:s63")
        later = next(step for step in route["steps"] if step["scope"] == "node:s31")
        await self.req("runs", self.create_body(session, later), 409)
        body = self.create_body(session, route["next_step"])
        run = await self.req("runs", body)
        self.assertEqual((await self.req("runs", body))["id"], run["id"])
        recovered = await self.req(f"goals/sessions/{session['id']}")
        self.assertEqual(recovered["confirmed"], session["confirmed"])
        revised = await self.revise(session, "改成先复习第3章再复习第6章")
        self.assertIsNone(revised["confirmed"])
        await self.route(session, 409)
        await self.adopt(run, 409)
        revised = await self.confirm(revised)
        self.assertEqual((await self.route(revised))["next_step"]["scope"], "node:s31")
        self.assertEqual(revised["confirmed"]["minutes"], 15)
        self.uid = 102
        await self.route(revised, 404)
        await self.req(f"runs/{run['id']}", status=404)

    async def test_exclusions_and_insufficient_time_block_creation(self):
        session = await self.confirm(await self.goal("只复习第3章，第6章不要，只有5分钟"))
        route = await self.route(session)
        self.assertEqual([step["scope"] for step in route["steps"]], ["node:s31"])
        self.assertIn("至少需要 10 分钟", " ".join(route["gaps"]))
        self.assertIsNone(route["next_step"])
        await self.req("runs", self.create_body(session, route["steps"][0]), 409)
        amended = await self.confirm(await self.revise(session, "时间改成10分钟"))
        step = (await self.route(amended))["next_step"]
        self.assertEqual(step["scope"], "node:s31")
        self.assertEqual(step["minutes"], 10)

    async def test_bfs_replaces_wrong_check_with_new_bfs_and_only_then_completes(self):
        session = await self.confirm(await self.goal("只练BFS手推，不做DFS"))
        step = (await self.route(session))["next_step"]
        run = await self.req("runs", self.create_body(session, step))
        self.assertEqual([row["mode"] for row in run["proposal"]["activities"]],
                         ["learn", "practice", "independent_check", "independent_check"])
        run = await self.adopt(run)
        entered = await self.enter(run)
        self.assertIn("广度优先搜索", entered["content"]["body"])
        self.assertNotIn("深度优先搜索", entered["content"]["body"])
        run = await self.ack(entered["run"])
        run = await self.answer((await self.enter(run))["run"])
        run = await self.answer((await self.enter(run))["run"], wrong=True)
        self.assertEqual(run["independent_passed"], 0)
        run = (await self.enter(run))["run"]
        attempt = next(row["attempt"]["id"] for row in run["activities"] if row["id"] == run["current_activity_id"])
        run = (await self.req(f"attempts/{attempt}/help", self.cmd(run)))["run"]
        run = await self.answer(run)
        self.assertEqual(run["independent_passed"], 0)
        run = await self.answer((await self.enter(run))["run"])
        self.assertEqual(run["independent_passed"], 1)
        run = await self.answer((await self.enter(run))["run"])
        self.assertEqual((run["status"], run["phase"], run["independent_passed"]), ("completed", "verified", 2))
        self.assertIsNone((await self.route(session))["next_step"])

    async def test_bfs_replacement_respects_time_and_direct_create_cannot_skip_review(self):
        await self.req("runs", dict(request_id=str(uuid4()), course_id=10, goal="只练BFS手推",
                        scope="node:s63", scope_confirmed=True, minutes=20), 409)
        session = await self.confirm(await self.goal("只练BFS手推，只有13分钟"))
        step = (await self.route(session))["next_step"]
        run = await self.adopt(await self.req("runs", self.create_body(session, step)))
        run = await self.ack((await self.enter(run))["run"])
        run = await self.answer((await self.enter(run))["run"])
        run = await self.answer((await self.enter(run))["run"], wrong=True)
        run = await self.answer((await self.enter(run))["run"])
        self.assertEqual((run["status"], run["independent_passed"], len(run["activities"])), ("blocked", 1, 4))
        self.assertIn("剩余时间不足", " ".join(run["gaps"]))
        self.assertIsNone((await self.route(session))["next_step"])

    async def test_floyd_partial_reading_never_counts_as_dijkstra_or_verified(self):
        draft = await self.goal("用 Floyd 算各点对最短路径")
        confirmed = await self.confirm(draft, accept_reading_only=True)
        route = await self.route(confirmed)
        self.assertIn("暂无匹配练习和独立验证", " ".join(route["gaps"]))
        run = await self.req("runs", self.create_body(confirmed, route["next_step"]))
        self.assertEqual([row["mode"] for row in run["proposal"]["activities"]], ["learn"])
        entered = await self.enter(await self.adopt(run))
        self.assertIn("Floyd", entered["content"]["body"])
        self.assertNotIn("Dijkstra", entered["content"]["body"])
        run = await self.ack(entered["run"])
        self.assertEqual((run["phase"], run["independent_passed"]), ("learned", 0))
        self.assertIsNone((await self.route(confirmed))["next_step"])
