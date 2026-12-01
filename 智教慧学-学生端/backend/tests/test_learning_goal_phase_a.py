"""阶段 A 反例与 ASGI 闭环：只替换图服务、认证入口和模型，任务/SQL/判分走真实代码。"""
import json
from datetime import datetime, timedelta
from pathlib import Path
import re
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
import test_mastery_batch
import test_learning_general
from test_learning_tutoring import TutorStub

from app.core.account_scope import actor_id
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.document_chunk import DocumentChunkRow
from app.models.consolidation import ReviewGradeLog, ReviewItem
from app.models.learning_run import (LearningActivity, LearningAttempt, LearningCoachingTurn, LearningDiagnosis, LearningDiscussionTurn, LearningExposure,
                                     LearningGoalContract, LearningGoalSession, LearningGoalSessionTurn, LearningResource, LearningRun,
                                     LearningWorkspaceContext)
from app.models.study_plan import LearningStudyPlan, LearningStudyPlanStep
from app.models.mistake_pattern import MistakePattern
from app.models.stuck_point import StuckPoint
from app.models.user import Student
from app.models import ExerciseRecord
from app.schemas.learning_goal import ConfirmGoal, GoalSummary
from app.services.learning_confirmed_goal import confirmed_from_plan
from app.services.learning_checkpoint_coaching import checkpoint_issue, checkpoint_preview
from app.services.learning_stack_diagnosis import teaching_summary
from app.services.learning_goal_plan import build_goal_plan, scope_refs
from app.services.learning_example_algorithms import bfs_trace
from app.services.learning_target_service import build_index
from app.services.learning_verification_rules import generate_variants


ROOT = Path(__file__).resolve().parents[2]
CHAPTERS = {"ch3": "第3章 栈和队列", "ch6": "第6章 图"}
SECTIONS = {"s31": "3.1 栈的定义与实现", "s63": "6.3 图的遍历", "s65": "6.5 最短路径"}
GRAPH = {
    "nodes": [{"id": uid, "uid": uid, "name": name, "type": "Chapter"}
              for uid, name in {**CHAPTERS, **SECTIONS}.items()],
    "edges": [{"source": chapter, "target": section, "relationship_name": "包含"}
              for chapter, section in (("ch3", "s31"), ("ch6", "s63"), ("ch6", "s65"))],
}


def textbook_snapshot():
    """从仓库导出的基准图读取节点、边和教材切片，不连接业务库。"""
    def unescape(value):
        controls = {"n": "\n", "t": "\t", "r": "\r"}
        return re.sub(r"\\(.)", lambda match: controls.get(match[1], match[1]), value)

    table_names = {
        'kg_ds_textbook_f1504950."Entity"': "nodes",
        'kg_ds_textbook_f1504950."RELATION"': "edges",
        "public.document_chunks": "chunks",
    }
    nodes, edges, chunks = [], [], []
    table = ""
    with (ROOT / "local-run/db_dump.sql").open(encoding="utf-8") as dump:
        for line in dump:
            if line.startswith("COPY "):
                table = table_names.get(line.split(" ", 2)[1], "")
            elif line.startswith(r"\."):
                table = ""
            elif table == "nodes":
                pk, data = line.split("\t", 1)
                nodes.append(dict(json.loads(unescape(data)), id=pk))
            elif table == "edges":
                _, source, target, data = line.split("\t", 3)
                edges.append(dict(json.loads(unescape(data)), source=source, target=target))
            elif table == "chunks":
                pk, body, metadata, graph, _ = line.split("\t", 4)
                if graph == "6":
                    chunks.append(DocumentChunkRow(id=10000 + int(pk), kg_graph_id=20, is_public=True,
                        chunk_text=unescape(body), chunk_metadata=json.loads(unescape(metadata))))
    return {"nodes": nodes, "edges": edges}, chunks


class GoalDraftCases(unittest.TestCase):
    def test_chapter_level_concept_can_recall_a_section_but_invalid_codes_cannot(self):
        graph, _ = textbook_snapshot()
        index = build_index(graph)
        summary = GoalSummary(status="intent", object="树的遍历", action="复习",
                              search_terms=["二叉树的遍历", "图的存储结构"])
        with patch("app.services.learning_target_service.SECTION_GOAL_ALIASES", {}):
            recovered = build_goal_plan(index, 10, ["带我复习树的遍历"], summary)
            self.assertEqual(recovered.scope.section_name, "5.3 二叉树的遍历")
            self.assertEqual(recovered.recall.used_terms, ["二叉树的遍历"])
            self.assertEqual(recovered.recall.rejected_terms, ["图的存储结构"])
            not_located = build_goal_plan(index, 10, ["带我复习树的遍历"], summary.model_copy(
                update={"search_terms": []},
            ))
            self.assertEqual(not_located.scope.reason, "section_unlocated")
        for text in ("手推 BFS 9.1", "复习5.3和9.1", "先复习5.3，再手推 BFS 9.1"):
            with self.subTest(text=text):
                invalid = build_goal_plan(index, 10, [text], summary)
                self.assertEqual(invalid.scope.reason, "section_not_in_outline")
                self.assertIn("9.1", invalid.scope.message)
                self.assertFalse(invalid.method_options or invalid.action_options)

    def test_frozen_development_cases(self):
        cases = json.loads((ROOT / "backend/tools/fixtures/learning_goal_phase_a_cases.json").read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case["id"]):
                draft = build_goal_plan(build_index(GRAPH), 10, [case["goal"], *case["answers"]],
                                        GoalSummary(status="intent", object="数据结构", action="复习"))
                self.assertEqual([ref.uid for ref in scope_refs(draft.scope)], case["included"])
                self.assertEqual([ref.uid for ref in draft.excluded], case["excluded"])
                self.assertEqual((draft.ordered, draft.minutes, draft.method, draft.blockers),
                                 (case["ordered"], None, case["method"], []))

    def test_known_conflicts_do_not_create_a_generic_goal(self):
        for text in ("用BFS手推6.5", "只练 BFS 代码实现",
                     "复习第3章，不做练习", "只练BFS手推，邻接点降序"):
            with self.subTest(text=text):
                draft = build_goal_plan(build_index(GRAPH), 10, [text],
                                        GoalSummary(status="intent", object="数据结构", action="复习"))
                self.assertTrue(draft.blockers)

    def test_code_request_uses_method_name_without_handpush_suffix(self):
        draft = build_goal_plan(build_index(GRAPH), 10, ["帮我写 BFS 代码。"],
                                GoalSummary(status="intent", object="BFS", action="写代码"))
        self.assertTrue(any("BFS 的代码实现" in item for item in draft.blockers))
        self.assertFalse(any("BFS 手推 的代码实现" in item for item in draft.blockers))

    def test_colloquial_bfs_traversal_binds_to_section_6_3(self):
        """自然说法“广度优先遍历（BFS）手推”不能落到 6.5 的 BFS 最短路节点。"""
        text = "我想学会图的广度优先遍历（BFS）手推过程，但总是搞不清队列变化和节点标记的时机。"
        draft = build_goal_plan(build_index(GRAPH), 10, [text],
                                GoalSummary(status="intent", object="数据结构", action="复习"))
        self.assertEqual(draft.method, "bfs")
        self.assertEqual(draft.scope.section_name, "6.3 图的遍历")
        self.assertEqual(draft.blockers, [])

    def test_two_methods_in_same_section_keep_section_context(self):
        text = "我想同时手推 BFS 和 DFS，重点看访问顺序。"
        draft = build_goal_plan(build_index(GRAPH), 10, [text],
                                GoalSummary(status="intent", object="BFS 和 DFS", action="手推"))
        self.assertEqual(draft.scope.section_name, "6.3 图的遍历")
        self.assertEqual([item.method for item in draft.method_options], ["bfs", "dfs"])
        self.assertEqual(draft.blockers, [])

    def test_multiple_methods_require_explicit_choice(self):
        text = "我想同时手推 BFS 和 DFS，重点看访问顺序。"
        draft = build_goal_plan(build_index(GRAPH), 10, [text],
                                GoalSummary(status="intent", object="BFS 和 DFS", action="手推"))
        with self.assertRaises(HTTPException) as missing:
            confirmed_from_plan(draft, ConfirmGoal(expected_turn=1))
        self.assertIn("请选择本次使用的算法", missing.exception.detail)
        confirmed = confirmed_from_plan(draft, ConfirmGoal(expected_turn=1, method="bfs"))
        self.assertEqual(confirmed.plan.method, "bfs")
        self.assertEqual(confirmed.plan.scope.section_name, "6.3 图的遍历")
        self.assertEqual(confirmed.plan.method_options, [])

    def test_cross_section_methods_require_choice_and_bind_scope(self):
        text = "我想同时练 BFS 手推和 Floyd 距离矩阵。"
        draft = build_goal_plan(build_index(GRAPH), 10, [text],
                                GoalSummary(status="intent", object="BFS 和 Floyd", action="练习"))
        self.assertEqual(draft.scope.status, "needs_clarification")
        self.assertEqual(draft.scope.options, [])
        self.assertEqual([item.method for item in draft.method_options], ["bfs", "floyd"])
        self.assertEqual(draft.blockers, [])
        for method, section in (("bfs", "6.3 图的遍历"), ("floyd", "6.5 最短路径")):
            with self.subTest(method=method):
                confirmed = confirmed_from_plan(draft, ConfirmGoal(expected_turn=1, method=method))
                self.assertEqual(confirmed.plan.method, method)
                self.assertEqual(confirmed.plan.scope.section_name, section)

    def test_chapter_with_multiple_methods_does_not_silently_narrow_scope(self):
        text = "复习第6章，同时练 BFS 手推和 Floyd 距离矩阵。"
        draft = build_goal_plan(build_index(GRAPH), 10, [text],
                                GoalSummary(status="intent", object="第6章、BFS、Floyd", action="复习与练习"))
        self.assertEqual(draft.scope.kind, "chapter")
        self.assertEqual(draft.method_options, [])
        self.assertTrue(any("多个方法" in item for item in draft.blockers))
        with self.assertRaises(HTTPException) as blocked:
            confirmed_from_plan(draft, ConfirmGoal(expected_turn=1, method="bfs"))
        self.assertIn("多个方法", blocked.exception.detail)


class ConfirmedGoalHttpTests(unittest.IsolatedAsyncioTestCase):
    async def test_workspace_walkthroughs_expose_examples_without_grading_or_reusing_them(self):
        index = self.load_textbook_snapshot()
        path = "workspace/conversation"
        before = self.session.query(ExerciseRecord).count()
        seen = []
        for code in ("1.4", "2.3", "3.3", "4.1", "5.6", "7.4", "8.6"):
            turn = (await self.req(path, dict(course_id=10, request_id=str(uuid4()), message=f"讲讲 {code} 的具体解法")))["turn"]
            self.assertIn("解题方法", turn["reply"])
            self.assertIn("推导与答案", turn["reply"])
            self.assertIn("教材摘读", turn["reply"])
            self.assertTrue(turn["section"]["name"].startswith(code + " "))
            saved = self.session.get(LearningDiscussionTurn, (101, 10, turn["id"]))
            seen.append(saved.result["_practice"]["variant_id"])
            self.assertIsNone(turn["active_preview"])
        from app.services.learning_general_resources import exposed_rule_variants
        self.assertTrue(set(seen).issubset(await exposed_rule_variants(self.db, 101, 10)))
        self.assertEqual(self.session.query(ExerciseRecord).count(), before)
        self.assertEqual(await self.req("runs?summary=true"), [])

    async def test_workspace_conversation_routes_checkpoints_through_new_service(self):
        self.load_textbook_snapshot()
        before = await self.req("runs?summary=true")
        args = {"algorithm": "bfs", "edges": [["A", "B"]], "start": "A",
                "checkpoints": [{"step": 3, "queue": ["B"]}], "quote": "第3步队列[B]"}
        with patch("app.services.planning_client.PlanningClient.workspace_step",
                   new=AsyncMock(return_value={"decision": {"action": "trace", "args": args}})):
            result = await self.req("workspace/conversation", dict(
                course_id=10, request_id=str(uuid4()), message="无向边 A-B，从 A 开始，第3步队列[B]。"))
        artifact = result["artifact"]
        self.assertEqual(artifact["type"], "checkpoint")
        self.assertEqual(artifact["result"]["evidence"]["status"], "observed_match")
        self.assertIn("都一致", artifact["result"]["reply"])
        self.assertEqual(await self.req("runs?summary=true"), before)

    async def test_workspace_shortest_path_teaches_method_and_restores_same_graph_without_model(self):
        self.load_textbook_snapshot()
        path = "workspace/conversation"
        guide = (await self.req(path, dict(course_id=10, request_id=str(uuid4()), message="讲讲 Dijkstra 的具体解法")))["turn"]
        self.assertIn("Dijkstra 怎么做", guide["reply"])
        self.assertIn("长度 4", guide["reply"])
        self.assertNotIn("入队标记", guide["reply"].split("教材摘读")[0])
        continued = (await self.req(path, dict(course_id=10, request_id=str(uuid4()), message="具体例子呢？")))["turn"]
        self.assertEqual(continued["section"]["method"], "dijkstra")
        self.assertIn("Dijkstra 怎么做", continued["reply"])
        message = dict(course_id=10, request_id=str(uuid4()), message=(
            "画图并核对最短路径 Dijkstra\n有向图\n边：A-B:4,A-C:1,C-B:2,B-D:1,C-D:5\n起点：A\n终点：D\n核对第2轮：dist[B]=4"))
        with patch("app.services.planning_client.PlanningClient.workspace_step", new=AsyncMock()) as model:
            result = await self.req(path, message)
            self.assertEqual(result, await self.req(path, message))
            history = await self.req(path + "?course_id=10")
            self.assertEqual(history["artifacts"][-1], result["artifact"])
            model.assert_not_awaited()
        from app.services.learning_workspace_discussion import DiscussionMessage, WorkspaceDiscussion
        bound = await WorkspaceDiscussion().reply(self.db, 101, DiscussionMessage(
            course_id=10, request_id=str(uuid4()), message="本节怎么做？"), context_section="6.3 图的遍历 BFS")
        self.assertEqual(bound["turn"]["section"]["method"], "bfs")
        self.assertNotIn("Dijkstra 怎么做", bound["turn"]["reply"])
        artifact = result["artifact"]
        self.assertEqual(artifact["result"]["trace"][-1]["distances"]["D"], 4)
        self.assertIn("不一致，本轮应为 3", artifact["result"]["reply"])
        self.uid = 102
        self.assertEqual((await self.req(path + "?course_id=10"))["artifacts"], [])

    async def asyncSetUp(self):
        from contextlib import asynccontextmanager
        from app.models.learning_run import LearningPreviewExposure
        from app.models.teaching_runtime import LearningTurn

        test_learning_general.GeneralTaskTests.setUp(self)
        for model in (LearningGoalSession, LearningGoalSessionTurn, StuckPoint, MistakePattern, DocumentChunkRow,
                      ReviewGradeLog, LearningCoachingTurn, LearningWorkspaceContext,
                      LearningStudyPlan, LearningStudyPlanStep, LearningPreviewExposure, LearningTurn):
            model.__table__.create(self.engine)

        @asynccontextmanager
        async def begin_nested():
            with self.session.begin_nested():
                yield

        self.db.begin_nested = begin_nested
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

    async def checkpoint(self, body, status=200):
        """直接走统一会话使用的检查点服务，保留原 HTTP 用例的权限与隔离断言。"""
        from app.services.learning_workspace_checkpoint import CheckpointTurn, WorkspaceCheckpoint
        try:
            result = await WorkspaceCheckpoint().run(self.db, self.uid, CheckpointTurn(**body))
        except HTTPException as error:
            self.assertEqual(error.status_code, status, error.detail)
            return None
        self.assertEqual(status, 200)
        return result

    async def formal_proposal(self, algorithm, status=200):
        """直接走讨论转正式学习的提议服务，不再调用旧副驾接口。"""
        from app.services.learning_workspace_formal import WorkspaceFormal
        try:
            result = await WorkspaceFormal().proposal(self.db, self.uid, 10, algorithm)
        except HTTPException as error:
            self.assertEqual(error.status_code, status, error.detail)
            return None
        self.assertEqual(status, 200)
        return result

    async def test_clarifying_one_step_preserves_the_other_method_and_order(self):
        self.load_textbook_snapshot()
        response = {
            "success": True, "inventory": [], "inventory_ok": True,
            "summary": {"status": "clarify", "object": "队列", "question": "想复习队列的哪个部分？"},
            "call_record": {"model": "测试替身", "trace_id": "fixture",
                            "model_requests": 2, "inventory_ok": True, "summary_ok": True},
        }
        with patch("app.services.learning_goal_service.PlanningClient.understand_goal", return_value=response):
            session = await self.goal("先复习队列，再手推图的 BFS")
            self.assertEqual(session["plan"]["scope"]["reason"], "sequence_ambiguous")
            steps = session["plan"]["clauses"]
            self.assertEqual([step["quote"] for step in steps], ["复习队列", "手推图的 BFS"])
            self.assertEqual((steps[1]["method"], steps[1]["scope"]["section_name"]), ("bfs", "6.3 图的遍历"))
            confirmed = await self.req(f"goals/sessions/{session['id']}/confirmation",
                                       {"expected_turn": session["current_turn"], "option_uid": steps[1]["scope"]["section_uid"]},
                                       status=409)
            self.assertIn("第 1 步", confirmed["detail"])
            updated = await self.revise(session, "第1步补充3.3")
            self.assertEqual(updated["plan"]["scope"]["reason"], "sequence")
            self.assertEqual(updated["plan"]["clauses"][0]["scope"]["section_name"], "3.3 队列的定义与实现")
            self.assertEqual(updated["plan"]["clauses"][1], steps[1])

    async def test_traversal_space_focused_goal_uses_dedicated_method(self):
        self.load_textbook_snapshot()
        draft = await self.goal("复习 DFS 的递归栈空间复杂度")
        plan = draft["plan"]
        self.assertEqual(plan["scope"]["section_name"], "1.5 空间复杂度")
        self.assertEqual((plan["method"], plan["verification_gap"]), ("traversal_space", ""))
        session = await self.confirm(draft)
        step = (await self.route(session))["next_step"]
        self.assertEqual((step["method"], step["capability"]["rule_id"]),
                         ("traversal_space", "section.1.5.traversal_space.v1"))

    async def test_course_focused_rules_use_guides_and_distinct_independent_questions(self):
        self.load_textbook_snapshot()
        weighted = await self.goal("用 BFS 求边权不同的图的最短路径")
        self.assertTrue(weighted["plan"]["blockers"])
        await self.req(f"goals/sessions/{weighted['id']}/confirmation",
                       {"expected_turn": weighted["current_turn"]}, 409)
        for target, capability, url_piece, section in (
            ("给我讲森林的遍历", "tree.forest.traversal", "GenTreeImplement", "5.5"),
            ("我想用 BFS 算无权图的最短路径", "graph.bfs.unweighted_shortest_path", "ocw.mit.edu", "6.5"),
        ):
            with self.subTest(target=target):
                with patch.object(settings, "GOAL_CAPABILITY_MODE", "pilot"):
                    old = await self.confirm(await self.goal(target), accept_reading_only=True)
                old_step = (await self.route(old))["next_step"]
                saved = await self.adopt(await self.req("runs", self.create_body(old, old_step)))
                for _ in range(2):
                    saved = await self.ack((await self.enter(saved))["run"])
                self.assertEqual(saved["phase"], "learned")

                session = await self.confirm(await self.goal(target))
                step = (await self.route(session))["next_step"]
                self.assertEqual((step["capability_id"], step["capability"]["version"]), (capability, "v2"))
                self.assertEqual(step["capability"]["rule_id"], f"{capability}.v1")
                run = await self.adopt(await self.req("runs", self.create_body(session, step)))
                reading = await self.enter(run)
                self.assertIn(url_piece, reading["content"]["public_guide"]["url"])
                run = await self.ack(reading["run"])
                related = await self.enter(run)
                self.assertNotIn("public_guide", related["content"])
                run = await self.ack(related["run"])
                seen = set()
                for wrong in (False, True, False, False):
                    run = (await self.enter(run))["run"]
                    item = next(a for a in run["activities"] if a["id"] == run["current_activity_id"])
                    attempt = self.session.get(LearningAttempt, item["attempt"]["id"])
                    resource = self.session.get(LearningResource, attempt.resource_id)
                    self.assertEqual(resource.content["source"]["rule_id"], f"{capability}.v1")
                    self.assertNotIn(resource.content["variant_id"], seen)
                    seen.add(resource.content["variant_id"])
                    run = await self.answer(run, wrong=wrong, method="")
                self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))
                self.assertIsNone((await self.route(session))["next_step"])
                section_goal = await self.confirm(await self.goal(f"复习 {section}"))
                self.assertEqual((await self.route(section_goal))["next_step"]["state"], "start")

    async def test_pilot_reads_two_textbook_anchors_without_borrowing_verification(self):
        self.load_textbook_snapshot()
        with patch.object(settings, "GOAL_CAPABILITY_MODE", "pilot"):
            bfs = await self.confirm(await self.goal("只练BFS手推，不做DFS"))
            run = await self.adopt(await self.req("runs", self.create_body(bfs, (await self.route(bfs))["next_step"])))
            run = await self.ack((await self.enter(run))["run"])
            for _ in range(3):
                run = await self.answer((await self.enter(run))["run"])
            self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))
            again = await self.confirm(await self.goal("只练BFS手推，不做DFS"))
            self.assertEqual((await self.route(again))["steps"][0]["state"], "done")

            for goal, identity, sections, phrases in (
                ("给我讲森林的遍历", "tree.forest.traversal", ("5.5", "5.3"), ("遍历对应关系", "先序遍历")),
                ("我想用 BFS 算无权图的最短路径", "graph.bfs.unweighted_shortest_path",
                 ("6.5", "6.3"), ("无权图的单源最短路径", "广度优先搜索")),
            ):
                with self.subTest(goal=goal):
                    draft = await self.goal(goal)
                    self.assertTrue(draft["plan"]["reading_offer"])
                    session = await self.confirm(draft, accept_reading_only=True)
                    step = (await self.route(session))["next_step"]
                    capability = step["capability"]
                    self.assertEqual((capability["capability_id"], capability["rule_id"]), (identity, None))
                    self.assertEqual([(row["section_name"].split()[0], row["role"]) for row in capability["materials"]],
                                     list(zip(sections, ("primary", "related"))))
                    run = await self.req("runs", self.create_body(session, step))
                    self.assertEqual([row["mode"] for row in run["proposal"]["activities"]], ["learn", "learn"])
                    run = await self.adopt(run)
                    for phrase in phrases:
                        reading = await self.enter(run)
                        self.assertIn(phrase, reading["content"]["body"])
                        run = await self.ack(reading["run"])
                    self.assertEqual((run["status"], run["phase"], run["independent_passed"]), ("completed", "learned", 0))
                    route = await self.route(session)
                    self.assertIsNone(route["next_step"])
                    self.assertIn("未计独立通过", route["steps"][0]["reason"])
                    generic = await self.confirm(await self.goal(f"复习 {sections[0]}"))
                    self.assertEqual((await self.route(generic))["steps"][0]["state"], "start")

    async def test_traversal_quiz_automatically_diagnoses_only_saved_answers(self):
        from test_learning_diagnosis import DiagnosisStub
        self.load_textbook_snapshot()
        for goal, method, keys, available in (
            ("手推 BFS 遍历", "bfs", ("bfs_queue", "bfs_discovery"), True),
            ("练二叉树的中序遍历", "inorder", ("tree_order", "tree_trace"), True),
            ("练二叉树的后序遍历", "postorder", ("tree_order", "tree_trace"), False),
        ):
            with self.subTest(method=method):
                planned = await self.confirm(await self.goal(goal))
                step = (await self.route(planned))["next_step"]
                run = await self.adopt(await self.req("runs", self.create_body(planned, step)))
                run = await self.ack((await self.enter(run))["run"])
                run = (await self.enter(run))["run"]
                attempt = next(a["attempt"]["id"] for a in run["activities"] if a["attempt"])
                await self.req(f"attempts/{attempt}/diagnose", self.cmd(run), 409)
                run = await self.answer(run, wrong=True, method=method)
                self.assertTrue(next(a["diagnostic_check"] for a in run["activities"] if a["attempt"]))
                before = (run["current_activity_id"], run["independent_passed"],
                          self.session.query(ExerciseRecord).count())
                stub = DiagnosisStub()

                async def reply(payload):
                    result = await stub.diagnose(payload)
                    if not available:
                        return None
                    teaching = payload["model_input"]["teaching_context"]
                    result["proposal"].update(summary=teaching_summary(teaching), skill_gaps=[dict(
                        skill_id=keys[1], statement="可能需要核对这一步的操作。",
                        supporting_evidence_ids=[attempt], uncertainty="单次作答仍需再核对。", confidence="low",
                    )])
                    return result

                with patch("app.services.learning_diagnosis_service.PlanningClient.diagnose", side_effect=reply):
                    run = (await self.req(f"attempts/{attempt}/diagnose", self.cmd(run)))["run"]
                    item = run["diagnoses"][0]
                    checks = item["result"]["skill_checks"]
                    self.assertEqual([row["id"] for row in checks], list(keys))
                    self.assertTrue(all(set(row) == {"id", "skill_id", "question", "options"}
                                        and len({opt["text"] for opt in row["options"]}) == 4 for row in checks))
                    self.assertEqual(stub.payloads, [])
                    from app.models.learning_run import LearningDiagnosis
                    private = self.session.get(LearningDiagnosis, item["id"]).model_input["skill_checks"]
                    body = self.cmd(run, answers={keys[0]: private[0]["expected"], keys[1]:
                        next(value for value in "ABCD" if value != private[1]["expected"])})
                    endpoint = f"diagnoses/{item['id']}/checks"
                    self.uid = 102
                    await self.req(endpoint, body, 404)
                    self.uid = 101
                    await self.req(endpoint, dict(body, answers={keys[0]: "A", "unknown": "B"}), 409)
                    returned = (await self.req(endpoint, body))["run"]
                    self.assertEqual((await self.req(endpoint, body))["run"]["diagnoses"], returned["diagnoses"])
                    self.assertEqual(len(stub.payloads), 1)
                context = stub.payloads[0]["model_input"]["teaching_context"]
                self.assertEqual([row["correct"] for row in context["assessment"]["skills"]], [True, False])
                self.assertNotIn("skill_checks", stub.payloads[0])
                self.assertEqual([row["evidence_id"] for row in stub.payloads[0]["model_input"]["evidence"]], [attempt])
                self.assertEqual([row["correct"] for row in returned["diagnoses"][0]["result"]["assessment"]["skills"]],
                                 [True, False])
                if available:
                    self.assertTrue(returned["diagnoses"][-1]["result"]["analysis_after_checks"])
                else:
                    self.assertEqual(returned["diagnoses"][-1]["status"], "failed")
                self.assertEqual((returned["current_activity_id"], returned["independent_passed"],
                                  self.session.query(ExerciseRecord).count()), before)
                if method in ("bfs", "inorder"):
                    await self.req(f"runs/{returned['id']}/commands", self.cmd(returned, action="end"))
                    next_goal = await self.confirm(await self.goal(goal))
                    next_step = (await self.route(next_goal))["next_step"]
                    next_run = await self.adopt(await self.req("runs", self.create_body(next_goal, next_step)))
                    points = (await self.enter(next_run))["content"]["study_points"]
                    expected = ([("discovery", True), ("queue", False)] if method == "bfs" else
                                [("tree_trace", True), ("tree_order", False)])
                    self.assertEqual([(point["id"], point["recommended"]) for point in points], expected)

    async def test_pilot_skips_related_material_not_visible_to_this_student(self):
        self.load_textbook_snapshot()
        for row in self.session.query(DocumentChunkRow):
            if "5.3 二叉树的遍历" in str(row.chunk_metadata.get("chapter_path")):
                row.is_public = False
                row.owner_id = 102
        self.session.commit()
        with patch.object(settings, "GOAL_CAPABILITY_MODE", "pilot"):
            session = await self.confirm(await self.goal("给我讲森林的遍历"), accept_reading_only=True)
            step = (await self.route(session))["next_step"]
            run = await self.req("runs", self.create_body(session, step))
            self.assertEqual([row["mode"] for row in run["proposal"]["activities"]], ["learn"])
            run = await self.adopt(run)
            self.assertIn("遍历对应关系", (await self.enter(run))["content"]["body"])

    async def test_course_freezes_all_47_sections_and_existing_rules(self):
        index = self.load_textbook_snapshot()
        session = await self.confirm(await self.goal("带我复习整门数据结构课程"))
        frozen = session["confirmed"]["capability_steps"]
        self.assertEqual(len(frozen), 47)
        self.assertEqual({row["section_uid"] for row in frozen}, {row["uid"] for row in index.sections.values()})
        self.assertEqual(len({row["capability_id"] for row in frozen}), 47)
        for row in frozen:
            with self.subTest(section=row["section_uid"]):
                self.assertEqual(len(row["materials"]), 1)
                self.assertEqual((row["materials"][0]["section_uid"], row["materials"][0]["role"]),
                                 (row["section_uid"], "primary"))
                variants = generate_variants(row["capability_id"], 2, "course-capability-coverage")
                self.assertEqual({variant.rule_id for variant in variants}, {row["rule_id"]})
                self.assertEqual(len({variant.signature for variant in variants}), 2)
        route = await self.route(session)
        self.assertEqual(len(route["steps"]), 47)
        self.assertFalse(route["gaps"])
        frozen_by_uid = {row["section_uid"]: row for row in frozen}
        self.assertTrue(all(row["capability"] == frozen_by_uid[row["section_uid"]] for row in route["steps"]))

    async def test_course_sequences_keep_method_and_order_without_evidence_bleed(self):
        self.load_textbook_snapshot()
        cross = await self.confirm(await self.goal("先复习3.3，再手推图的 BFS"))
        self.assertEqual([(row["title"].split()[0], row["method"]) for row in (await self.route(cross))["steps"]],
                         [("3.3", ""), ("6.3", "bfs")])

        same = await self.confirm(await self.goal("先练二叉树的中序遍历，再练二叉树的先序遍历"))
        route = await self.route(same)
        self.assertEqual([(row["title"].split()[0], row["method"], row["state"]) for row in route["steps"]],
                         [("5.3", "inorder", "start"), ("5.3", "preorder", "later")])
        await self.req("runs", self.create_body(same, route["steps"][1]), status=409)
        run = await self.adopt(await self.req("runs", self.create_body(same, route["next_step"])))
        run = await self.ack((await self.enter(run))["run"])
        for _ in range(3):
            run = await self.answer((await self.enter(run))["run"], method="inorder")
        self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))
        route = await self.route(same)
        self.assertEqual([row["state"] for row in route["steps"]], ["done", "start"])
        self.assertNotEqual(route["steps"][0]["capability"]["capability_id"], route["steps"][1]["capability"]["capability_id"])

    async def confirm(self, session, **options):
        return await self.req(f"goals/sessions/{session['id']}/confirmation",
                              dict(expected_turn=session["current_turn"], **options))

    async def route(self, session, status=200):
        return await self.req(f"goals/sessions/{session['id']}/route?version={session['current_turn']}", status=status)

    def create_body(self, session, step, **options):
        confirmed_goal = dict(session_id=session["id"], version=session["current_turn"])
        if step.get("action_option_id"):
            confirmed_goal["action_option_id"] = step["action_option_id"]
        if step.get("method"):
            confirmed_goal["method"] = step["method"]
        return dict(course_id=10, request_id=str(uuid4()), goal=step["title"],
                    scope=step["scope"], scope_confirmed=True,
                    confirmed_goal=confirmed_goal, **options)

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

    async def answer(self, run, wrong=False, method="bfs"):
        attempt = next(row["attempt"]["id"] for row in run["activities"] if row["id"] == run["current_activity_id"])
        resource = self.session.get(LearningResource, self.session.get(LearningAttempt, attempt).resource_id)
        if method:
            self.assertEqual(resource.content["source"]["instance"]["method"], method)
        correct = resource.content["question_answer"]
        if wrong and resource.content.get("answer_fields"):
            values = correct.split(",")
            if (resource.content.get("external_exercise") or {}).get("form") == "tree_order":
                answer = ",".join(values[1:] + values[:1])
            else:
                answer = ",".join("0" if value != "0" else "1" for value in values)
        else:
            answer = next(key for key in "ABCD" if key != correct) if wrong else correct
        return (await self.req(f"attempts/{attempt}/submit", self.cmd(run, answer=answer)))["run"]

    async def test_fuzzy_goal_uses_search_terms_for_recall_audit(self):
        self.load_textbook_snapshot()
        response = {
            "success": True, "inventory": [], "inventory_ok": True,
            "summary": {
                "status": "intent", "object": "哈夫曼树", "action": "计算",
                "constraints": [], "uncovered": [], "question": "",
                "search_terms": ["哈夫曼树", "带权路径长度"],
            },
            "call_record": {"model": "测试替身", "trace_id": "fixture",
                            "model_requests": 2, "inventory_ok": True, "summary_ok": True},
        }
        with patch("app.services.learning_goal_service.PlanningClient.understand_goal",
                   new=AsyncMock(return_value=response)):
            session = await self.goal("树那章怎么算带权路径")
        self.assertEqual(session["search_terms"], ["哈夫曼树", "带权路径长度"])
        self.assertEqual(session["scope"]["status"], "needs_clarification")
        self.assertEqual(session["scope"]["reason"], "expanded_recall")
        self.assertIn("5.6 哈夫曼树与哈夫曼编码", [item["name"] for item in session["scope"]["options"]])
        self.assertEqual(session["audit"]["recall"]["source"], "expanded")
        self.assertIn("哈夫曼树", session["audit"]["recall"]["used_terms"])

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
        self.assertIsNone(revised["confirmed"]["plan"]["minutes"])
        self.uid = 102
        await self.route(revised, 404)
        await self.req(f"runs/{run['id']}", status=404)

    async def test_old_version_active_task_is_not_offered_as_continue(self):
        self.load_textbook_snapshot()
        old = await self.confirm(await self.goal("复习3.1 栈的定义与实现"))
        step = (await self.route(old))["next_step"]
        self.assertTrue(step["title"].startswith("3.1 "))
        old_run = await self.adopt(await self.req("runs", self.create_body(old, step)))
        self.assertEqual(old_run["status"], "active")
        new = await self.confirm(await self.goal("复习第3章"))
        route = await self.route(new)
        self.assertEqual(route["next_step"]["scope"], step["scope"])
        self.assertIsNone(route["next_step"]["run_id"])
        self.assertIn("旧目标版本", route["next_step"]["reason"])

    async def test_exclusions_still_apply_when_minutes_are_ignored(self):
        session = await self.confirm(await self.goal("只复习第3章，第6章不要，最多五分钟"), minutes=1)
        route = await self.route(session)
        self.assertEqual([step["scope"] for step in route["steps"]], ["node:s31"])
        self.assertFalse(route["gaps"])
        run = await self.req("runs", self.create_body(session, route["next_step"], minutes=2))
        self.assertEqual((await self.adopt(run))["status"], "active")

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

    async def test_bfs_replacement_ignores_minutes_and_direct_create_cannot_skip_review(self):
        await self.req("runs", dict(request_id=str(uuid4()), course_id=10, goal="只练BFS手推",
                        scope="node:s63", scope_confirmed=True, minutes=20), 409)
        session = await self.confirm(await self.goal("只练BFS手推，不超过13分钟"), minutes=1)
        step = (await self.route(session))["next_step"]
        run = await self.adopt(await self.req("runs", self.create_body(session, step)))
        run = await self.ack((await self.enter(run))["run"])
        run = await self.answer((await self.enter(run))["run"])
        for _ in range(3):
            run = await self.answer((await self.enter(run))["run"], wrong=True)
        run = await self.answer((await self.enter(run))["run"])
        self.assertEqual((run["status"], run["independent_passed"], len(run["activities"])), ("active", 1, 7))
        run = await self.answer((await self.enter(run))["run"])
        self.assertEqual((run["status"], run["phase"], run["independent_passed"]), ("completed", "verified", 2))
        self.assertIsNone((await self.route(session))["next_step"])

    async def test_generic_method_uses_two_evidence_checks(self):
        self.load_textbook_snapshot()
        session = await self.confirm(await self.goal("带我练希尔排序"))
        step = (await self.route(session))["next_step"]
        created = await self.req("runs", self.create_body(session, step))
        self.assertEqual([row["mode"] for row in created["proposal"]["activities"]],
                         ["learn", "practice", "independent_check", "independent_check"])
        run = await self.adopt(created)
        run = await self.ack((await self.enter(run))["run"])
        run = await self.answer((await self.enter(run))["run"], method="shell_sort")
        checks = run["verification_checks"]["checks"]
        self.assertEqual([item["label"] for item in checks], ["完整推演", "关键结果迁移"])
        self.assertEqual(len({item["form"] for item in checks}), 2)
        self.assertFalse(any(item["passed"] for item in checks))
        run = await self.answer((await self.enter(run))["run"], method="shell_sort")
        self.assertEqual([item["passed"] for item in run["verification_checks"]["checks"]], [True, False])
        before = len(run["activities"])
        run = await self.answer((await self.enter(run))["run"], wrong=True, method="shell_sort")
        self.assertEqual([item["passed"] for item in run["verification_checks"]["checks"]], [True, False])
        self.assertGreater(len(run["activities"]), before)
        run = await self.answer((await self.enter(run))["run"], method="shell_sort")
        self.assertEqual((run["status"], run["phase"]), ("completed", "verified"))
        self.assertEqual([item["passed"] for item in run["verification_checks"]["checks"]], [True, True])
        self.assertIsNotNone(run["verification_checks"]["retest"])

    async def test_external_pilot_circular_queue_keeps_two_formal_evidence_forms(self):
        from app.services.learning_example_algorithms import circular_queue_trace
        from app.services.learning_verification_rules import checkpoint_structure

        self.load_textbook_snapshot()
        offer = await self.formal_proposal("circular_queue")
        session = await self.confirm(await self.goal(offer["goal"]))
        body = self.create_body(session, (await self.route(session))["next_step"])
        body["request_id"] = "external-circular-formal"
        run = await self.adopt(await self.req("runs", body))
        run = await self.ack((await self.enter(run))["run"])
        first = await self.enter(run)
        run = await self.answer(first["run"], method="")
        visited_shapes = set()
        forms = set()
        for _ in range(2):
            entered = await self.enter(run)
            content = entered["content"]
            form = content["verification_evidence"]["form"]
            run = entered["run"]
            active = next(row for row in run["activities"] if row["id"] == run["current_activity_id"])
            attempt = self.session.get(LearningAttempt, active["attempt"]["id"])
            resource = self.session.get(LearningResource, attempt.resource_id)
            shape = checkpoint_structure(resource.content["source"])
            self.assertTrue(shape.startswith("circular-ops:"))
            self.assertNotIn(shape, visited_shapes)
            visited_shapes.add(shape)
            forms.add(form)
            if form == "ask:count":
                exercise = content["external_exercise"]
                self.assertEqual(exercise["source"]["url"], "")
                self.assertNotIn("question_answer", content)
                trace = circular_queue_trace(exercise["capacity"], exercise["operations"])
                self.assertEqual(len(exercise["checkpoints"]), 2)
                answer = ",".join(str(trace[step - 1][field]) for step in exercise["checkpoints"]
                                  for field in ("front", "rear", "count"))
                self.assertEqual(resource.content["question_answer"], answer)
            run = await self.answer(run, method="")
        self.assertEqual(len(forms), 2)
        self.assertIn("ask:count", forms)
        self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))

    async def test_colloquial_bfs_traversal_phrase_uses_bfs_reading_and_verification(self):
        """复现盲测原句：确认 6.3，阅读/练习/验证均为 BFS，而不是 6.5 Dijkstra。"""

        prompt = {"course_id": 10, "message": "图的 BFS 我想做正式复习，再独立验证。"}
        before = await self.req("runs?summary=true")
        offer = await self.formal_proposal("bfs")
        self.assertEqual(offer["kind"], "confirm_goal")
        self.assertEqual(await self.req("runs?summary=true"), before)
        session = await self.confirm(await self.goal(offer["goal"]))
        plan = session["confirmed"]["plan"]
        self.assertEqual(plan["method"], "bfs")
        self.assertTrue(plan["scope"]["section_name"].startswith("6.3 "))
        step = (await self.route(session))["next_step"]
        self.assertEqual(step["scope"], "node:s63")
        body = self.create_body(session, step)
        body["request_id"] = "external-bfs-formal"
        run = await self.req("runs", body)
        self.assertEqual([row["mode"] for row in run["proposal"]["activities"]],
                         ["learn", "practice", "independent_check", "independent_check"])
        run = await self.adopt(run)
        offer = await self.formal_proposal("bfs")
        self.assertEqual((offer["kind"], offer["run_id"]), ("resume", run["id"]))
        entered = await self.enter(run)
        self.assertIn("广度优先搜索", entered["content"]["body"])
        self.assertNotIn("深度优先搜索", entered["content"]["body"])
        points = entered["content"]["study_points"]
        self.assertEqual([point["id"] for point in points], ["queue", "discovery"])
        self.assertTrue(all(point["key_point"] and point["common_error"] and point["example"]
                            and point["check"] and point["url"].startswith("https://")
                            and not point["recommended"] for point in points))
        run = await self.ack(entered["run"])
        first_practice = await self.enter(run)
        run = first_practice["run"]
        practice = next(a for a in run["activities"] if a["id"] == run["current_activity_id"])
        self.assertEqual(practice["mode"], "practice")
        pilot = first_practice["content"]["external_exercise"]
        self.assertEqual(pilot["form"], "next_vertex")
        self.assertEqual(pilot["source"]["publisher"], "OpenDSA")
        graphs = [pilot["graph"]["edges"]]
        attempt_id = practice["attempt"]["id"]
        _, steps = bfs_trace(pilot["graph"]["edges"], "1")
        wrong = next(key for key, value in first_practice["content"]["question_options"].items()
                     if value != steps[2]["queue"][0] and value not in pilot["visited"])
        run = (await self.req(f"attempts/{attempt_id}/submit", self.cmd(run, answer=wrong)))["run"]
        result = await self.req(f"attempts/{attempt_id}/result")
        self.assertTrue(result["can_retry_practice"])
        self.assertEqual(result["diagnosis"]["study_point"], points[0])
        self.assertEqual(run["independent_passed"], 0)

        with patch("app.services.planning_client.PlanningClient.workspace_step", new=AsyncMock(side_effect=[
            {"decision": {"action": "attempt", "args": {}}},
            {"decision": {"action": "sources", "args": {"query": "6.3 BFS 图遍历"}}},
            {"decision": {"action": "finish", "reply": "先对照教材的图遍历规则复查这道题。"}},
        ])) as model:
            support = await self.checkpoint(dict(
                course_id=10, run_id=run["id"], attempt_id=attempt_id, message="结合教材，看看刚才答错的是哪一类。"))
        self.assertEqual(support["actions"], ["attempt", "sources"])
        self.assertTrue(any(
            source["url"] == "https://opendsa-server.cs.vt.edu/ODSA/Books/Catalog/html/GraphTraversal.html"
            for source in support["sources"]
        ))
        receipt = model.await_args_list[1].args[1]["observations"][0]["result"]
        self.assertEqual((receipt["status"], receipt["answer"], receipt["correct"]), ("submitted", wrong, False))
        self.assertNotIn("question_answer", receipt)

        run = await self.req(f"attempts/{attempt_id}/retry-practice", self.cmd(run))
        retry = next(a for a in run["activities"] if a["id"] == run["current_activity_id"])
        self.assertEqual(retry["mode"], "practice")
        self.assertNotEqual(retry["resource_version"], practice["resource_version"])
        run = await self.answer((await self.enter(run))["run"], method="bfs")
        self.assertEqual(run["independent_passed"], 0)
        for form in ("queue_state", "visit_order"):
            check = await self.enter(run)
            await self.checkpoint(dict(course_id=10, message="核对步骤 BFS"), 409)
            content = check["content"]
            pilot = content["external_exercise"]
            self.assertEqual(pilot["form"], form)
            self.assertNotIn(pilot["graph"]["edges"], graphs)
            self.assertEqual(set(content), {"question_description", "question_options", "external_exercise",
                                            "verification_evidence"})
            graphs.append(pilot["graph"]["edges"])
            order, steps = bfs_trace(pilot["graph"]["edges"], "1")
            self.assertEqual(pilot["source"]["url"], "")
            expected = " → ".join(steps[pilot["checkpoint"]]["queue"]) if form == "queue_state" else " ".join(order)
            key = next(letter for letter, option in content["question_options"].items() if option == expected)
            active = next(a for a in check["run"]["activities"] if a["id"] == check["run"]["current_activity_id"])
            submitted = await self.req(f"attempts/{active['attempt']['id']}/submit", self.cmd(check["run"], answer=key))
            run = submitted["run"]
        self.assertEqual((run["status"], run["phase"], run["independent_passed"]),
                         ("completed", "verified", 2))
        with patch("app.services.learning_course_status_service.load_scope", new=AsyncMock(return_value=(None, GRAPH, {}))):
            status = await self.req("courses/status", {"course_id": 10})
        section = next(section for chapter in status["chapters"] for section in chapter["sections"]
                       if section["section_uid"] == "s63")
        bfs = next(method["progress"] for method in section["methods"] if method["method"] == "bfs")
        self.assertEqual((bfs["verification_status"], bfs["independent_passed"]), ("verified", 2))
        self.assertNotEqual(section["progress"]["verification_status"], "verified")
        chapter = next(chapter for chapter in status["chapters"] if section in chapter["sections"])
        self.assertEqual(chapter["progress"]["verified"], 0)
        self.assertIn("另有 1 个方法独立通过", chapter["conclusion"])
        self.assertIn("尚无整节独立通过", chapter["conclusion"])
        self.uid = 102
        await self.checkpoint({**prompt, "run_id": run["id"]}, 404)

    async def test_workspace_final_only_then_observed_trace_and_corrected_order(self):

        graph = {"algorithm": "bfs", "edges": [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]], "start": "A"}
        first = "图的无向边为 A-B、A-C、B-D、C-D。从 A 开始。我的最终访问顺序是 ACBD，能看出我在哪算错吗？"
        observed = "我记的是第3步队列[C]，第6步队列[B,D,D]"
        correction = "更正题面，A 的邻点先 C 后 B，帮我按这个条件重新核对。"
        checkpoints = [{"step": 3, "queue": ["C"]}, {"step": 6, "queue": ["B", "D", "D"]}]
        calls = [
            (first, [], graph, "needs_steps", None),
            (observed, [first], {**graph, "quote": observed, "checkpoints": checkpoints}, "difference", 3),
            (correction, [first, observed],
             {**graph, "quote": observed, "checkpoints": checkpoints, "neighbor_order": {"A": ["C", "B"]}}, "difference", 6),
        ]
        for message, history, args, state, step in calls:
            with self.subTest(message=message), patch("app.services.planning_client.PlanningClient.workspace_step",
                new=AsyncMock(return_value={"decision": {"action": "trace", "args": args,
                                                        "reply": "模型文字不能覆盖核对证据"}})) as model:
                result = await self.checkpoint(dict(course_id=10, message=message, history=history))
            self.assertEqual((result["evidence"]["status"], result["evidence"].get("step")), (state, step))
            self.assertEqual((result["model_steps"], result["tool_calls"], model.await_count), (1, 1, 1))
            self.assertNotIn("expected", result["evidence"])
            self.assertNotIn("模型文字", result["reply"])
            self.assertIn("每次入队或出队各算一步", result["reply"])

    async def test_workspace_inorder_trace_is_read_only_and_formal_verifies_only_inorder(self):

        self.load_textbook_snapshot()
        tree = {"algorithm": "tree_inorder", "root": "A",
                "children": {"A": {"left": "B", "right": "C"}, "B": {"left": None, "right": "D"}}}
        quote = "第3步节点=B；栈=[A,B]；已访问=[B]。第8步已访问=[B,A,D]"
        points = [{"step": 3, "node": "B", "stack": ["A", "B"], "visited": ["B"]},
                  {"step": 8, "visited": ["B", "A", "D"]}]
        problem = "中序遍历，根 A 左 B 右 C，B 只有右孩子 D。只知道最终序列 B A D C。"
        corrected = {**tree, "children": {**tree["children"], "B": {"left": "D", "right": None}}}
        calls = [
            (problem, [], tree, "needs_steps", None, None),
            (quote, [problem], {**tree, "quote": quote, "checkpoints": points}, "difference", 8, "visited"),
            ("更正：D 是 B 的左孩子，其他不变，记录也不变。", [problem, quote],
             {**corrected, "quote": quote, "checkpoints": points}, "difference", 3, "node"),
        ]
        before = await self.req("runs?summary=true")
        for message, history, args, state, step, field in calls:
            with self.subTest(message=message), patch("app.services.planning_client.PlanningClient.workspace_step",
                       new=AsyncMock(return_value={"decision": {"action": "trace", "args": args}})):
                result = await self.checkpoint(dict(course_id=10, message=message, history=history))
            evidence = result["evidence"]
            self.assertEqual((evidence["status"], evidence.get("step"), evidence.get("field")), (state, step, field))
            self.assertNotIn("expected", evidence)
            self.assertIn("空子树不计步", result["reply"])

        manual = await self.checkpoint(dict(course_id=10, message=(
            "核对步骤 中序遍历\n根：A\n孩子 A：B,C\n孩子 B：空,D\n第3步：节点=B；栈=[A,B]；已访问=[B]\n第8步：已访问=[B,A,D]")))
        self.assertEqual((manual["model_steps"], manual["evidence"]["step"]), (0, 8))
        self.assertEqual(await self.req("runs?summary=true"), before)

        offer = await self.formal_proposal("tree_inorder")
        self.assertEqual(offer["kind"], "confirm_goal")
        self.assertEqual(await self.req("runs?summary=true"), before)
        goal = await self.confirm(await self.goal(offer["goal"]))
        route = await self.route(goal)
        self.assertEqual([(row["title"].split()[0], row["method"]) for row in route["steps"]], [("5.3", "inorder")])
        run = await self.adopt(await self.req("runs", self.create_body(goal, route["next_step"])))
        resume = await self.formal_proposal("tree_inorder")
        self.assertEqual((resume["kind"], resume["run_id"]), ("resume", run["id"]))
        entered = await self.enter(run)
        self.assertIn("中序遍历", entered["content"]["body"])
        run = await self.ack(entered["run"])
        resources = set()
        for mode in ("practice", "independent_check", "independent_check"):
            response = await self.enter(run)
            run = response["run"]
            self.assertNotIn("question_answer", response["content"])
            self.assertEqual(response["content"]["external_exercise"]["form"], "tree_order")
            row = next(a for a in run["activities"] if a["id"] == run["current_activity_id"])
            self.assertEqual(row["mode"], mode)
            if mode == "independent_check":
                resources.add(row["resource_version"])
                await self.formal_proposal("tree_inorder", 409)
            run = await self.answer(run, method="inorder")
        self.assertEqual(len(resources), 2)
        self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))
        graph, _ = textbook_snapshot()
        with patch("app.services.learning_course_status_service.load_scope", new=AsyncMock(return_value=(None, graph, {}))):
            status = await self.req("courses/status", {"course_id": 10})
        uid = route["next_step"]["capability"]["section_uid"]
        section = next(s for chapter in status["chapters"] for s in chapter["sections"] if s["section_uid"] == uid)
        self.assertEqual([m["method"] for m in section["methods"] if m["progress"]["verification_status"] == "verified"], ["inorder"])
        self.assertNotEqual(section["progress"]["verification_status"], "verified")

    async def test_receipt_coaching_bfs_and_recursive_inorder(self):
        self.load_textbook_snapshot()

        for method, goal_text, family in (
            ("bfs", "复习 6.3 图的广度优先遍历（BFS），完成独立验证", "bfs"),
            ("inorder", "复习 5.3 二叉树的中序遍历，完成独立验证", "tree"),
        ):
            with self.subTest(method=method):
                goal = await self.confirm(await self.goal(goal_text))
                step = (await self.route(goal))["next_step"]
                self.assertEqual(step["method"], method)
                run = await self.adopt(await self.req("runs", self.create_body(goal, step)))
                while next(row for row in run["activities"] if row["id"] == run["current_activity_id"])["mode"] == "learn":
                    run = await self.ack((await self.enter(run))["run"])
                run = (await self.enter(run))["run"]
                attempt = next(row["attempt"]["id"] for row in run["activities"] if row["id"] == run["current_activity_id"])
                endpoint = f"attempts/{attempt}/workspace-coaching"
                history = f"runs/{run['id']}/workspace-coaching"
                first = {"message": "这题为什么错？别给完整答案。", "request_id": str(uuid4())}
                await self.req(endpoint, first, 409)
                run = await self.answer(run, wrong=True, method=method)
                before = await self.req(f"runs/{run['id']}")
                grades = self.session.query(ExerciseRecord).count()
                diagnosis = await self.req(endpoint, first)
                self.assertEqual(await self.req(endpoint, first), diagnosis)
                await self.req(endpoint, {**first, "message": "另一条消息"}, 409)
                self.assertEqual((diagnosis["evidence"]["method"], diagnosis["evidence"]["position"]), (method, 1))
                self.assertTrue(diagnosis["evidence"]["question"])
                self.assertIn("无法确认当时是怎样推导", diagnosis["reply"])
                self.assertEqual(diagnosis.get("proposal"), "retry_practice")
                self.assertNotIn("correct_answer", json.dumps(diagnosis))

                preview = await self.req(endpoint, {"message": "先讲一下，再给我一道变式。", "request_id": str(uuid4())})
                self.assertIn("无法确认当时是怎样推导", preview["reply"])
                self.assertEqual((preview["focus"], len(preview["preview"]["options"])), ("preview", 4))
                self.assertNotIn("expected", json.dumps(preview))
                # 新客户端不携带历史，只发送续问。上下文与变式仍可通过服务端记录恢复。
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                             base_url=self.client.base_url) as fresh:
                    restored = await fresh.get(history)
                    self.assertEqual(restored.status_code, 200)
                    self.assertEqual(restored.json()["turns"], [diagnosis, preview])
                    followup = await fresh.post(endpoint, json={"message": "怎么推？", "request_id": str(uuid4())})
                    self.assertEqual(followup.status_code, 200)
                    self.assertEqual(followup.json()["focus"], "preview")
                    self.assertIn("队首" if method == "bfs" else "左子树", followup.json()["reply"])
                replies = {}
                for option in "ABCD":
                    practice = await self.req(endpoint, {"message": f"变式选 {option}", "request_id": str(uuid4())})
                    replies[option] = practice["reply"]
                correct = [option for option, reply in replies.items() if "答对了" in reply]
                self.assertEqual(len(correct), 1, replies)
                for option, reply in replies.items():
                    if option != correct[0]:
                        self.assertIn("还不对", reply)
                original = await self.req(endpoint, {"message": "回到原题，为什么错？", "request_id": str(uuid4())})
                self.assertEqual(original["evidence"], diagnosis["evidence"])
                self.assertEqual(original["focus"], "receipt")
                self.assertEqual(await self.req(f"runs/{run['id']}"), before)
                self.assertEqual(self.session.query(ExerciseRecord).count(), grades)

                self.uid = 102
                try:
                    await self.req(history, status=404)
                    await self.req(endpoint, first, 404)
                finally:
                    self.uid = 101

                run = await self.req(f"attempts/{attempt}/retry-practice", self.cmd(run))
                supplement = await self.enter(run)
                self.assertNotEqual(supplement["content"]["question_description"], diagnosis["evidence"]["question"])
                run = await self.answer(supplement["run"], method=method)
                check_versions = set()
                for _ in range(2):
                    run = (await self.enter(run))["run"]
                    row = next(a for a in run["activities"] if a["id"] == run["current_activity_id"])
                    self.assertEqual(row["mode"], "independent_check")
                    self.assertFalse(row["attempt"]["assisted"])
                    check_versions.add(row["resource_version"])
                    await self.req(history, status=409)
                    await self.req(endpoint, first, 409)
                    run = await self.answer(run, method=method)
                self.assertEqual((len(check_versions), run["phase"], run["independent_passed"]), (2, "verified", 2))
                self.assertEqual(len((await self.req(history))["turns"]), 4 + len(replies))

    async def test_open_workspace_explains_then_gives_a_persistent_ungraded_variant(self):
        endpoint = "workspace/discussion"
        history = endpoint + "?course_id=10"

        def message(text, **fields):
            return dict(course_id=10, request_id=str(uuid4()), message=text, **fields)

        before = await self.req("runs?summary=true")
        grades = self.session.query(ExerciseRecord).count()
        self.assertEqual((await self.req(endpoint, message("带我复习 BFS"))), {"handled": False})
        self.assertEqual((await self.req(endpoint, message("讲讲排序"))), {"handled": False})
        self.assertIn("想练", (await self.req(endpoint, message("给我一道题")))["reply"])
        prior = None
        for topic, text, explanation, hint in (
            ("bfs_marking", "先讲讲入队标记，再给我一道题", "顶点首次入队就标记", "避免经不同路径反复入队"),
            ("inorder", "先讲讲中序遍历，别给完整答案，再给我一道题", "左子树 → 当前节点 → 右子树", "再访问子树的根"),
        ):
            with self.subTest(topic=topic):
                submission = message(text)
                result = await self.req(endpoint, submission)
                self.assertEqual(result, await self.req(endpoint, submission))
                turn = result["turn"]
                self.assertEqual(turn["topic"], topic)
                self.assertIn(explanation, turn["reply"])
                self.assertTrue(turn["source"]["url"].startswith("https://"))
                self.assertEqual(turn["active_preview"], turn["id"])
                self.assertEqual(len(turn["preview"]["options"]), 4)
                self.assertNotIn("_practice", json.dumps(result))
                await self.req(endpoint, {**submission, "message": "讲讲其他内容"}, 409)
                if prior:
                    await self.req(endpoint, message("变式选 A", preview_id=prior["id"]), 409)
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                             base_url=self.client.base_url) as fresh:
                    restored = await fresh.get(history)
                    self.assertEqual(restored.json()["turns"][-1], turn)
                    response = await fresh.post(endpoint, json=message("怎么推？"))
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertIn(hint, response.json()["turn"]["reply"])
                    self.assertEqual(response.json()["turn"]["active_preview"], turn["id"])
                await self.req(endpoint, message("变式选 A", preview_id=turn["id"]))
                self.assertEqual(await self.req(endpoint, message("能讲一下红黑树的性质吗？")), {"handled": False})
                prior = turn
        self.assertEqual(await self.req("runs?summary=true"), before)
        self.assertEqual(self.session.query(ExerciseRecord).count(), grades)
        self.uid = 102
        try:
            self.assertEqual(await self.req(history), {"turns": []})
            await self.req(endpoint, message("变式选 A", preview_id=prior["id"]), 409)
        finally:
            self.uid = 101
        self.assertEqual(len((await self.req(history))["turns"]), 6)

        self.load_textbook_snapshot()
        confirmed = await self.confirm(await self.goal("复习 6.3 图的广度优先遍历（BFS），完成独立验证"))
        step = (await self.route(confirmed))["next_step"]
        run = await self.adopt(await self.req("runs", self.create_body(confirmed, step)))
        while next(row for row in run["activities"] if row["id"] == run["current_activity_id"])["mode"] == "learn":
            run = await self.ack((await self.enter(run))["run"])
        run = await self.answer((await self.enter(run))["run"])
        await self.enter(run)
        await self.req(history, status=409)
        await self.req(endpoint, message("先讲讲 BFS 入队标记，再给我一道题"), 409)

    async def test_course_plan_advances_from_bfs_verification_to_dfs_reading(self):
        self.load_textbook_snapshot()
        graph, _ = textbook_snapshot()
        with patch("app.services.learning_course_status_service.load_scope", new=AsyncMock(return_value=(None, graph, {}))):
            plan = await self.req("study-plans/draft", {"course_id": 10, "goal": "6.3 图的遍历"})
            self.assertEqual([item["method"] for item in plan["steps"]], ["bfs", "dfs"])
            bfs, dfs = plan["steps"]
            self.assertTrue(dfs["reading_only"])
            await self.req(f"study-plans/{plan['plan_id']}/confirm", {})

            async def begin(step, reading=False):
                navigation = await self.req("navigation/resolve", {
                    "course_id": 10, "section_uid": step["section_uid"], "method": step["method"],
                    "capability_id": step["capability_id"],
                })
                self.assertIsNone(navigation["existing_run"])
                self.assertEqual(navigation["target"]["method"], step["method"])
                goal = await self.goal(navigation["target"]["goal_text"])
                self.assertEqual(goal["plan"]["method"], step["method"])
                confirmed = await self.confirm(goal, accept_reading_only=True) if reading else await self.confirm(goal)
                row = (await self.route(confirmed))["next_step"]
                return await self.adopt(await self.req("runs", self.create_body(confirmed, row)))

            run = await begin(bfs)
            for _ in range(5):
                if run["status"] == "completed":
                    break
                activity = await self.enter(run)
                run = activity["run"]
                row = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
                run = await self.ack(run) if row["mode"] == "learn" else await self.answer(run)
            self.assertEqual(run["independent_passed"], 2)
            updated = await self.req(f"study-plans/{plan['plan_id']}")
            self.assertEqual((updated["progress"]["completed"], updated["next_step"]["method"]), (1, "dfs"))
            await self.req("navigation/resolve", {"course_id": 10, "section_uid": dfs["section_uid"],
                           "capability_id": bfs["capability_id"], "method": "dfs"}, 409)
            exact = await self.req("navigation/resolve", {"course_id": 10, "section_uid": bfs["section_uid"],
                                   "capability_id": bfs["capability_id"], "method": "bfs"})
            self.assertEqual(exact["existing_run"]["id"], run["id"])
            dfs_run = await begin(dfs, reading=True)
            while dfs_run["status"] == "active":
                dfs_run = await self.ack((await self.enter(dfs_run))["run"])
            self.assertEqual((dfs_run["phase"], dfs_run["independent_passed"]), ("learned", 0))
            read = await self.req(f"study-plans/{plan['plan_id']}")
            self.assertEqual(read["progress"]["completed"], 2)
            self.assertEqual(read["steps"][1]["progress"]["verification_status"], "not_available")
            status = await self.req("courses/status", {"course_id": 10})
            section = next(row for chapter in status["chapters"] for row in chapter["sections"]
                           if row["section_uid"] == bfs["section_uid"])
            self.assertNotEqual(section["progress"]["verification_status"], "verified")

    async def test_confirmed_goal_auto_writes_contract_route_as_plan_draft(self):
        self.load_textbook_snapshot()
        graph, _ = textbook_snapshot()
        with patch("app.services.learning_course_status_service.load_scope",
                   new=AsyncMock(return_value=(None, graph, {}))):
            current = await self.req("study-plans/current?course_id=10")
            self.assertEqual(current["status"], "none")
            confirmed = await self.confirm(await self.goal(
                "复习 6.3 图的广度优先遍历（BFS），完成独立验证"))
            step = (await self.route(confirmed))["next_step"]
            self.assertIsNotNone(step)
            await self.adopt(await self.req("runs", self.create_body(confirmed, step)))
            current = await self.req("study-plans/current?course_id=10")
            contract = await self.req("goals/contracts/current?course_id=10")
        self.assertEqual(contract["goal_id"].startswith("goal:"), True)
        self.assertTrue(contract["anchors"])
        anchor_by_id = {item["anchor_id"]: item for item in contract["anchors"]}
        self.assertEqual(anchor_by_id[contract["route"]["steps"][0]["anchor_id"]]["section_uid"],
                         step["section_uid"])
        self.assertEqual(current["status"], "resolved")
        draft = current["draft"]
        self.assertIsNotNone(draft)
        self.assertEqual(draft["status"], "draft")
        self.assertTrue(draft["steps"])
        self.assertEqual(draft["steps"][0]["section_uid"], step["section_uid"])

    async def test_contract_route_does_not_overwrite_existing_plan(self):
        self.load_textbook_snapshot()
        graph, _ = textbook_snapshot()
        with patch("app.services.learning_course_status_service.load_scope",
                   new=AsyncMock(return_value=(None, graph, {}))):
            manual = await self.req("study-plans/draft", {"course_id": 10, "goal": "6.3 图的遍历"})
            confirmed = await self.confirm(await self.goal(
                "复习 6.3 图的广度优先遍历（BFS），完成独立验证"))
            step = (await self.route(confirmed))["next_step"]
            await self.adopt(await self.req("runs", self.create_body(confirmed, step)))
            current = await self.req("study-plans/current?course_id=10")
        self.assertEqual(current["draft"]["plan_id"], manual["plan_id"])

    async def test_new_goal_version_supersedes_old_contract_and_contract_plan(self):
        self.load_textbook_snapshot()
        graph, _ = textbook_snapshot()
        with patch("app.services.learning_course_status_service.load_scope",
                   new=AsyncMock(return_value=(None, graph, {}))):
            first = await self.confirm(await self.goal(
                "复习 6.3 图的广度优先遍历（BFS），完成独立验证"))
            step = (await self.route(first))["next_step"]
            run = await self.req("runs", self.create_body(first, step))
            await self.adopt(run)
            run = await self.req(f"runs/{run['id']}")
            await self.req(f"runs/{run['id']}/commands", self.cmd(run, action="end"))
            first_contract = await self.req("goals/contracts/current?course_id=10")
            first_plan = (await self.req("study-plans/current?course_id=10"))["draft"]

            revised = await self.revise(first, "改成先解释 BFS 入队标记，再做独立验证")
            second = await self.confirm(revised)
            step2 = (await self.route(second))["next_step"]
            run2 = await self.req("runs", self.create_body(second, step2))
            await self.adopt(run2)
            current_contract = await self.req("goals/contracts/current?course_id=10")
            current_plan = (await self.req("study-plans/current?course_id=10"))["draft"]
            contracts = self.session.query(LearningGoalContract).filter(
                LearningGoalContract.stu_id == 101,
                LearningGoalContract.course_id == 10,
            ).order_by(LearningGoalContract.version).all()
            old_plan = self.session.get(LearningStudyPlan, first_plan["plan_id"])
        self.assertNotEqual(current_contract["goal_id"], first_contract["goal_id"])
        self.assertEqual([item.status for item in contracts], ["superseded", "confirmed"])
        self.assertEqual(old_plan.status, "superseded")
        self.assertIsNotNone(current_plan)
        self.assertNotEqual(current_plan["plan_id"], first_plan["plan_id"])

    async def test_workspace_combines_discussion_artifacts_formal_goal_and_receipt(self):
        self.load_textbook_snapshot()
        endpoint = "workspace/conversation"
        history = endpoint + "?course_id=10"

        def message(text, **fields):
            return {"course_id": 10, "request_id": str(uuid4()), "message": text, **fields}

        discussion = (await self.req(endpoint, message("先讲讲入队标记，再给我一道题")))["turn"]
        trace = message("核对步骤 BFS\n边：A-B,A-C\n起点：A\n第2步：空")
        artifact = await self.req(endpoint, trace)
        self.assertEqual(artifact["kind"], "artifact")
        self.assertEqual(artifact, await self.req(endpoint, trace))
        with patch("app.services.learning_drawing_service.PlanningClient.extract_drawing_intent",
                   new=AsyncMock(return_value={"success": True, "draft": {
                       "status": "intent", "edges": [["A", "B"], ["A", "C"]], "start": "A", "target": None,
                   }})):
            drawing = await self.req(endpoint, message("从 A 开始画 A-B、A-C 的 BFS 图"))
        self.assertEqual(drawing["artifact"]["result"]["graph"]["vertices"], ["A", "B", "C"])
        self.assertEqual((await self.req(history))["artifacts"], [artifact["artifact"], drawing["artifact"]])
        direct = await self.req(endpoint, message("复习中序遍历"))
        self.assertEqual((direct["kind"], direct["goal_session"]["plan"]["method"]), ("goal", "inorder"))
        self.assertEqual((await self.req(history))["focus"]["goal_session_id"], direct["goal_session"]["id"])
        transition = {"course_id": 10, "turn_id": discussion["id"]}
        self.assertEqual(await self.req("runs?summary=true"), [])
        handoff = await self.req(endpoint + "/transition", transition)
        self.assertEqual(handoff["kind"], "goal")
        session = handoff["goal_session"]
        self.assertEqual((await self.req(endpoint + "/transition", transition))["goal_session"]["id"], session["id"])
        self.assertEqual(await self.req("runs?summary=true"), [])
        self.assertEqual((await self.req(history))["focus"]["goal_session_id"], session["id"])

        goal = await self.confirm(session)
        step = (await self.route(goal))["next_step"]
        run = await self.adopt(await self.req("runs", self.create_body(goal, step)))
        self.assertEqual((await self.req(history))["focus"]["run_id"], run["id"])
        self.assertEqual((await self.req(endpoint + "/transition", transition))["run_id"], run["id"])
        while next(row for row in run["activities"] if row["id"] == run["current_activity_id"])["mode"] == "learn":
            run = await self.ack((await self.enter(run))["run"])
        run = (await self.enter(run))["run"]
        receipt_id = next(row["attempt"]["id"] for row in run["activities"] if row["id"] == run["current_activity_id"])
        run = await self.answer(run, wrong=True)
        coaching = await self.req(endpoint, message("这题为什么错？", run_id=run["id"], attempt_id=receipt_id))
        self.assertEqual(coaching["kind"], "coaching")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=self.client.base_url) as fresh:
            restored = (await fresh.get(history)).json()
            self.assertEqual(restored["focus"]["attempt_id"], receipt_id)
            self.assertEqual(restored["discussion"], [discussion])
            self.assertEqual(restored["coaching"], [coaching["turn"]])
            self.assertEqual(restored["artifacts"], [artifact["artifact"], drawing["artifact"]])
            followup = await fresh.post(endpoint, json=message("给我一道变式", run_id=run["id"], attempt_id=receipt_id))
            self.assertIn("preview", followup.json()["turn"])
        self.uid = 102
        try:
            self.assertEqual((await self.req(history))["discussion"], [])
            await self.req(history + "&run_id=" + run["id"], status=404)
            await self.req(endpoint + "/transition", transition, 404)
        finally:
            self.uid = 101
        await self.enter(run)
        restricted = await self.req(history)
        self.assertTrue(restricted["restricted"])
        self.assertFalse(restricted["discussion"] or restricted["coaching"] or restricted["artifacts"])
        await self.req(endpoint, trace, 409)

    async def test_workspace_answers_own_problem_and_restores_a_missing_condition(self):
        self.load_textbook_snapshot()
        path = "workspace/conversation"
        history = path + "?course_id=10"
        counts = (self.session.query(ExerciseRecord).count(), self.session.query(ReviewItem).count())

        def message(text):
            return dict(course_id=10, request_id=str(uuid4()), message=text)

        first = message("线性探测，依次插入26、12、62，问62的下标？")
        request = await self.req(path, first)
        draft = request["artifact"]
        self.assertEqual(draft["type"], "problem_answer")
        self.assertEqual(draft["result"]["missing"], "hash_size")
        self.assertNotIn("_question", draft["result"])
        self.assertEqual(await self.req(path, first), request)
        self.assertEqual((await self.req(history))["artifacts"], [draft])
        self.uid = 102
        try:
            self.assertEqual((await self.req(history))["artifacts"], [])
            self.assertEqual((await self.req(path, message("表长是 7")))["kind"], "unhandled")
        finally:
            self.uid = 101
        answered = (await self.req(path, message("表长是 7")))["artifact"]
        self.assertEqual(answered["result"]["status"], "answered")
        self.assertIn("62 写入下标 **0**", answered["result"]["reply"])
        queue = await self.req(path, message("循环队列容量3，依次入队1、入队2、出队、入队4。第4步后 rear 是多少？"))
        self.assertIn("**rear = 0**", queue["artifact"]["result"]["reply"])
        hint = await self.req(path, message("KMP 模式串是 ABABA，求 next[5]，只给提示。"))
        self.assertEqual(hint["artifact"]["result"]["status"], "hint")
        self.assertNotIn("= 3", hint["artifact"]["result"]["reply"])
        self.assertEqual(await self.req("runs?summary=true"), [])
        self.assertEqual((self.session.query(ExerciseRecord).count(), self.session.query(ReviewItem).count()), counts)

        goal = await self.confirm(await self.goal("复习 1.4 时间复杂度"))
        run = await self.adopt(await self.req("runs", self.create_body(goal, (await self.route(goal))["next_step"])))
        while True:
            run = (await self.enter(run))["run"]
            current = next(row for row in run["activities"] if row["id"] == run["current_activity_id"])
            if current["mode"] == "independent_check":
                break
            run = await self.ack(run) if current["mode"] == "learn" else await self.answer(run, method="")
        await self.req(path, message("表长7，线性探测，依次插入26、12、62。62 落在哪？"), 409)
        protected = await self.req(history)
        self.assertTrue(protected["restricted"])
        self.assertEqual(protected["artifacts"], [])

    async def test_workspace_specific_problem_answers_all_parts_and_binds_same_topic_followup(self):
        self.load_textbook_snapshot()
        path = "workspace/conversation"
        history = path + "?course_id=10"

        def message(text):
            return dict(course_id=10, request_id=str(uuid4()), message=text)

        hash_turn = await self.req(path, message(
            "哈希表有 11 个槽，线性探测，先插 32、再插 43、接着插 54 和 65。"
            "54 存哪？插入到54为止共发生几次冲突？"))
        computed = hash_turn["artifact"]["result"]
        self.assertEqual(computed["parts"], ["关键字 54 的落点", "插入至 54 的累计冲突"])
        self.assertIn("54 写入下标 **1**", computed["reply"])
        self.assertIn("累计冲突共 **3 次**", computed["reply"])
        self.assertNotIn("插入 65", computed["reply"])

        queue = await self.req(path, message(
            "循环队列容量3，依次入队1、入队2、出队。第2步和第3步后的 count 分别是多少？"))
        self.assertEqual(queue["artifact"]["result"]["parts"], ["第 2 步 count", "第 3 步 count"])

        start = await self.req(path, message("KMP 的模式串 P=ABABACA，为什么 next[6] 是 2？"))
        initial = start["artifact"]["result"]
        self.assertEqual(initial["parts"], ["next[6]"])
        self.assertNotIn("_facts", initial)
        self.assertIn("**next[6] = 4**", initial["reply"])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=self.client.base_url) as fresh:
            restored = (await fresh.get(history)).json()
            self.assertEqual(restored["artifacts"][-1], start["artifact"])
            follow_up = message("那 next[5] 呢？")
            repeated = await fresh.post(path, json=follow_up)
            self.assertEqual(repeated.status_code, 200, repeated.text)
        result = repeated.json()["artifact"]["result"]
        self.assertEqual(result["parts"], ["next[5]"])
        self.assertIn("**next[5] = 3**", result["reply"])
        self.assertEqual(await self.req(path, follow_up), repeated.json())

        self.uid = 102
        try:
            self.assertEqual((await self.req(history))["artifacts"], [])
            their_result = (await self.req(path, message("那 next[5] 呢？")))["artifact"]["result"]
            self.assertEqual(their_result["missing"], "pattern")
        finally:
            self.uid = 101
        await self.req(path, message("先讲讲入队标记"))
        await self.req(path, message("那 next[3] 呢？"), 409)
        self.assertEqual(await self.req("runs?summary=true"), [])

    async def test_course_workspace_all_sections_have_visible_sources_and_ungraded_previews(self):
        index = self.load_textbook_snapshot()
        path = "workspace/conversation"
        sections = (await self.req("workspace/discussion/sections?course_id=10"))["sections"]
        self.assertEqual({row["name"]: row["uid"] for row in sections},
                         {name: node["uid"] for name, node in index.sections.items()})
        self.assertEqual(len({row["name"].split(".")[0] for row in sections}), 8)
        grade_count = self.session.query(ExerciseRecord).count()
        review_count = self.session.query(ReviewItem).count()
        for row in sections:
            with self.subTest(section=row["name"]):
                message = dict(course_id=10, request_id=str(uuid4()), message=f"讲讲 {row['name']}，再给我一道题")
                result = await self.req(path, message)
                self.assertIn("turn", result, result)
                turn = result["turn"]
                self.assertEqual(turn["section"]["uid"], row["uid"])
                self.assertEqual(turn["section"]["method"], "")
                chunk = self.session.get(DocumentChunkRow, turn["source"]["chunk_id"])
                self.assertTrue(chunk.is_public)
                self.assertEqual(chunk.chunk_metadata["chapter_path"].split(" > ")[-1], row["name"])
                self.assertIn("本节自测范围", turn["reply"])
                self.assertEqual(len(turn["preview"]["options"]), 4)
                self.assertEqual(result, await self.req(path, message))
                original = self.session.get(LearningDiscussionTurn, (101, 10, turn["id"]))
                answer = original.result["_practice"]["answer"]
                self.assertNotIn("variant_id", json.dumps(result))
                graded = await self.req(path, dict(course_id=10, request_id=str(uuid4()),
                                                  message=f"变式选 {answer}", preview_id=turn["id"]))
                self.assertEqual(graded["turn"]["reply"], "变式答对了。")
        self.assertEqual(await self.req("runs?summary=true"), [])
        self.assertEqual(self.session.query(ExerciseRecord).count(), grade_count)
        self.assertEqual(self.session.query(ReviewItem).count(), review_count)

    async def test_course_workspace_transitions_across_eight_chapters_without_reusing_previews(self):
        self.load_textbook_snapshot()
        path = "workspace/conversation"
        for code in ("1.4", "2.3", "3.1", "4.3", "5.7", "6.1", "7.4", "8.6"):
            with self.subTest(section=code):
                result = await self.req(path, dict(course_id=10, request_id=str(uuid4()),
                                                   message=f"讲讲 {code}，再给我一道题"))
                turn = result["turn"]
                original = self.session.get(LearningDiscussionTurn, (101, 10, turn["id"]))
                seen = original.result["_practice"]["variant_id"]
                transition = dict(course_id=10, turn_id=turn["id"])
                handoff = await self.req(path + "/transition", transition)
                self.assertEqual(handoff["kind"], "goal")
                goal = await self.confirm(handoff["goal_session"])
                step = (await self.route(goal))["next_step"]
                self.assertEqual(step["capability"]["section_uid"], turn["section"]["uid"])
                run = await self.adopt(await self.req("runs", self.create_body(goal, step)))
                resumed = await self.req(path + "/transition", transition)
                self.assertEqual(resumed, {"kind": "resume", "run_id": run["id"]})
                checked = set()
                while run["current_activity_id"]:
                    entry = await self.enter(run)
                    run = entry["run"]
                    activity = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
                    if activity["mode"] == "learn":
                        run = await self.ack(run)
                        continue
                    if activity["mode"] == "independent_check":
                        attempt = self.session.get(LearningAttempt, activity["attempt"]["id"])
                        resource = self.session.get(LearningResource, attempt.resource_id)
                        checked.add(resource.content["variant_id"])
                        locked = await self.req(path + "?course_id=10")
                        self.assertTrue(locked["restricted"])
                        await self.req(path, dict(course_id=10, request_id=str(uuid4()),
                                                  message="怎么推？"), 409)
                    run = await self.answer(run, method="")
                self.assertEqual(run["independent_passed"], 2)
                self.assertEqual(len(checked), 2)
                self.assertNotIn(seen, checked)

    async def test_formal_reading_and_practice_cover_every_section(self):
        index = self.load_textbook_snapshot()
        path = "workspace/conversation"
        self.assertEqual(len(index.sections), 47)
        for name, node in index.sections.items():
            with self.subTest(section=name):
                result = await self.req(path, dict(course_id=10, request_id=str(uuid4()),
                                                  message=f"讲讲 {name}，再给我一道题"))
                transition = await self.req(path + "/transition", dict(course_id=10, turn_id=result["turn"]["id"]))
                goal = await self.confirm(transition["goal_session"])
                step = (await self.route(goal))["next_step"]
                self.assertEqual(step["capability"]["section_uid"], node["uid"])
                run = await self.adopt(await self.req("runs", self.create_body(goal, step)))
                opened = await self.enter(run)
                guide = opened["content"]["reading_guide"]
                self.assertTrue(guide["title"])
                if visual := guide.get("method_visual"):
                    self.assertGreaterEqual(len(visual["steps"]), 2)
                    self.assertEqual(len(guide["method_focus_ids"]), len(visual["steps"]))
                else:
                    self.assertGreaterEqual(len(guide["steps"]), 2)
                self.assertTrue(guide["paragraphs"])
                self.assertEqual(len({item["id"] for item in guide["steps"] + guide["paragraphs"]}),
                                 len(guide["steps"] + guide["paragraphs"]))
                run = await self.ack(opened["run"])
                while next(item for item in run["activities"] if item["id"] == run["current_activity_id"])["mode"] == "learn":
                    run = await self.ack((await self.enter(run))["run"])
                opened = await self.enter(run)
                run = opened["run"]
                current = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
                self.assertEqual(current["mode"], "practice")
                content = opened["content"]
                warmup = content["practice_warmup"]
                self.assertIn(warmup["correct"], warmup["options"])
                self.assertNotEqual(warmup["question"], content["question_description"])
                self.assertNotIn("question_answer", content)
                self.assertEqual([item["mode"] for item in run["activities"]].count("independent_check"), 2)
                await self.req(f"runs/{run['id']}/commands", self.cmd(run, action="end"))

    async def test_warmup_wrong_adds_one_practice_and_is_idempotent(self):
        self.load_textbook_snapshot()
        goal = await self.confirm(await self.goal("复习 3.3 队列的定义与实现"))
        step = (await self.route(goal))["next_step"]
        run = await self.adopt(await self.req("runs", self.create_body(goal, step)))
        while next(row for row in run["activities"] if row["id"] == run["current_activity_id"])["mode"] == "learn":
            run = await self.ack((await self.enter(run))["run"])
        opened = await self.enter(run)
        run = opened["run"]
        warmup = opened["content"]["practice_warmup"]
        wrong = next(option for option in warmup["options"] if option != warmup["correct"])
        before = len([row for row in run["activities"] if row["mode"] == "practice"])
        body = self.cmd(run, answer=wrong)
        checked = await self.req(f"activities/{run['current_activity_id']}/warmup-check", body)
        self.assertFalse(checked["warmup"]["correct"])
        self.assertTrue(checked["warmup"]["retry_created"])
        self.assertEqual(len([row for row in checked["run"]["activities"] if row["mode"] == "practice"]),
                         before + 1)
        replayed = await self.req(f"activities/{run['current_activity_id']}/warmup-check", body)
        self.assertEqual(replayed["warmup"], checked["warmup"])
        again = await self.req(f"activities/{run['current_activity_id']}/warmup-check",
                               self.cmd(checked["run"], answer=wrong))
        self.assertFalse(again["warmup"]["retry_created"])
        self.assertEqual(len([row for row in again["run"]["activities"] if row["mode"] == "practice"]),
                         before + 1)
        row = self.session.get(LearningRun, run["id"])
        row.planning_input = {**row.planning_input, "checkpoint_feedback": {
            "activity_id": run["current_activity_id"], "attempt_id": "fixture-attempt",
            "label": "第 2 趟写回位置", "hint": "下一趟范围是前 4 个元素。",
        }}
        self.session.commit()
        run = await self.answer(again["run"], method="")
        entered = await self.enter(run)
        self.assertEqual(entered["content"]["checkpoint_review"]["label"], "第 2 趟写回位置")

    async def test_checkpoint_coaching_repairs_three_topics_and_projects_independent_evidence(self):
        index = self.load_textbook_snapshot()
        graph, _ = textbook_snapshot()
        loader = patch("app.services.learning_course_status_service.load_scope",
                       new=AsyncMock(return_value=(None, graph, {})))
        loader.start()
        self.addCleanup(loader.stop)
        path = "workspace/conversation"
        for goal_text, method, code in (
            ("复习 3.3 队列的定义与实现", "circular_queue", "3.3"),
            ("复习 4.1 KMP 的 next 数组", "kmp_next", "4.1"),
            ("复习 7.4 哈希表", "hash_probe", "7.4"),
        ):
            with self.subTest(topic=method):
                goal = await self.confirm(await self.goal(goal_text))
                step = (await self.route(goal))["next_step"]
                run = await self.adopt(await self.req("runs", self.create_body(goal, step)))
                while next(row for row in run["activities"] if row["id"] == run["current_activity_id"])["mode"] == "learn":
                    run = await self.ack((await self.enter(run))["run"])
                opened = await self.enter(run)
                run = opened["run"]
                current = next(row for row in run["activities"] if row["id"] == run["current_activity_id"])
                self.assertEqual(current["mode"], "practice")
                attempt_id = current["attempt"]["id"]
                resource = self.session.get(LearningResource, self.session.get(LearningAttempt, attempt_id).resource_id)
                content = resource.content
                if method == "kmp_next":
                    instance = content["source"]["instance"]
                    if instance.get("ask") == "entry":
                        wrong = next(key for key in "ABCD" if key != content["question_answer"])
                    else:
                        lengths = " ".join(["0", *(str(value - 1) for value in instance["next"][1:])])
                        wrong = next(key for key, value in content["question_options"].items() if value == lengths)
                else:
                    parts = content["question_answer"].split(",")
                    parts[0] = "9" if parts[0] != "9" else "8"
                    wrong = ",".join(parts)
                issue = checkpoint_issue(content, wrong)
                if issue is None and method == "kmp_next":
                    # 同一知识点可能随机落到“整个 next 数组”或“单个 next[k]”问法；
                    # 选项文本不保证都能触发错因，逐个找一个可定位的错误选项。
                    for key in content.get("question_options", {}):
                        if key == content["question_answer"]:
                            continue
                        candidate = checkpoint_issue(content, key)
                        if candidate is not None:
                            wrong, issue = key, candidate
                            break
                self.assertIsNotNone(issue)
                self.assertIsNotNone(issue.expected)
                result = await self.req(f"attempts/{attempt_id}/submit", self.cmd(run, answer=wrong))
                run = result["run"]
                self.assertEqual(result["receipt"]["status"], "synced")
                self.assertTrue(result["can_retry_practice"])
                graded_before = self.session.query(ExerciseRecord).count()

                def message(text):
                    return dict(course_id=10, request_id=str(uuid4()), message=text, run_id=run["id"], attempt_id=attempt_id)

                question = message("这题哪一步错了？先给我一个提示。")
                diagnosis = await self.req(path, question)
                self.assertEqual(diagnosis, await self.req(path, question))
                turn = diagnosis["turn"]
                self.assertEqual(turn["evidence"]["method"], method)
                self.assertEqual(turn["evidence"]["checkpoint"], issue.label)
                self.assertNotIn("expected", turn["evidence"])
                self.assertIsNone(turn["repair"]["correct"])
                updated = await self.req(path, message(f"修正填 {issue.expected + 80}"))
                self.assertFalse(updated["turn"]["repair"]["correct"])
                fixed = await self.req(path, message(f"修正填 {issue.expected}"))
                self.assertTrue(fixed["turn"]["repair"]["correct"])
                preview_request = message("给我一道变式。")
                preview = (await self.req(path, preview_request))["turn"]
                _, _, expected = checkpoint_preview(method, issue, f"{attempt_id}:{preview_request['request_id']}")
                self.assertIn("preview", preview)
                self.assertNotIn("_preview_request", preview)
                history = await self.req(path + f"?course_id=10&run_id={run['id']}")
                self.assertEqual(history["coaching"][-1], preview)
                await self.req(path, {**message(f"变式选 {expected}"), "coaching_preview_id": str(uuid4())}, 409)
                replied = await self.req(path, {**message(f"变式选 {expected}"),
                                                "coaching_preview_id": preview_request["request_id"]})
                self.assertEqual(replied["turn"]["reply"], "变式答对了。")
                self.assertEqual(self.session.query(ExerciseRecord).count(), graded_before)
                self.uid = 102
                try:
                    await self.req(path, preview_request, 404)
                finally:
                    self.uid = 101

                section_uid = next(node["uid"] for name, node in index.sections.items() if name.startswith(code + " "))
                before = await self.req("navigation/resolve", {"course_id": 10, "section_uid": section_uid})
                self.assertEqual(before["existing_run"]["id"], run["id"])
                course = await self.req("courses/status", {"course_id": 10})
                section = next(row for chapter in course["chapters"] for row in chapter["sections"]
                               if row["section_uid"] == section_uid)
                self.assertIn(issue.label, section["recommendation"]["reason_text"])
                self.assertEqual(section["evidence"]["checkpoint_feedback"]["attempt_id"], attempt_id)
                run = await self.req(f"attempts/{attempt_id}/retry-practice", self.cmd(run))
                run = await self.answer((await self.enter(run))["run"], method="")
                seen = {content["variant_id"]}
                for _ in range(2):
                    opened = await self.enter(run)
                    run = opened["run"]
                    current = next(row for row in run["activities"] if row["id"] == run["current_activity_id"])
                    check = self.session.get(LearningResource, self.session.get(
                        LearningAttempt, current["attempt"]["id"]).resource_id).content
                    if method != "kmp_next":
                        self.assertEqual(check["checkpoint_skill"], issue.skill)
                        self.assertEqual(opened["content"]["field_input"], "integer")
                        self.assertNotIn("question_answer", opened["content"])
                    variant = check["variant_id"]
                    self.assertNotIn(variant, seen)
                    seen.add(variant)
                    self.assertTrue((await self.req(path + "?course_id=10"))["restricted"])
                    run = await self.answer(run, method="")
                outcome = run["learning_outcome"]
                self.assertEqual((run["phase"], outcome["passed"], outcome["required"]), ("verified", 2, 2))
                self.assertEqual(outcome["last_difficulty"]["attempt_id"], attempt_id)
                self.assertTrue(outcome["verified_action"] and outcome["unverified"] and outcome["next_action"])
                course = await self.req("courses/status", {"course_id": 10})
                section = next(row for chapter in course["chapters"] for row in chapter["sections"]
                               if row["section_uid"] == section_uid)
                self.assertEqual(section["status"], "verified")
                self.assertIsNone(section["recommendation"])

    async def test_course_workspace_preserves_method_limits_and_current_source_access(self):
        self.load_textbook_snapshot()
        path = "workspace/conversation"

        async def ask(text, **fields):
            return await self.req(path, dict(course_id=10, request_id=str(uuid4()), message=text, **fields))

        for method, message in (("dfs", "讲讲 DFS，再给我一道题"), ("dijkstra", "讲讲 Dijkstra，再给我一道题")):
            turn = (await ask(message))["turn"]
            self.assertEqual(turn["section"]["method"], method)
            self.assertNotIn("preview", turn)
            self.assertIn("教材摘读", turn["reply"])
            self.assertIn("暂无与它匹配的自测", turn["reply"])
        self.assertIn("多个小节", (await ask("讲讲 2.3 和 8.5"))["reply"])
        self.assertIn("没有 9.8", (await ask("讲讲 9.8"))["reply"])
        turn = (await ask("讲讲 7.4 哈希表，再给我一道题"))["turn"]
        self.uid = 102
        self.assertEqual((await self.req(path + "?course_id=10"))["discussion"], [])
        await self.req(path + "/transition", dict(course_id=10, turn_id=turn["id"]), 404)
        self.uid = 101
        chunk = self.session.get(DocumentChunkRow, turn["source"]["chunk_id"])
        chunk.is_public = False
        chunk.owner_id = 102
        self.session.commit()
        self.assertNotIn(turn["id"], {row["id"] for row in (await self.req(path + "?course_id=10"))["discussion"]})
        await self.req(path + "/transition", dict(course_id=10, turn_id=turn["id"]), 409)

    async def test_workspace_blocks_explicitly_incompatible_trace_rules_even_if_model_calls_trace(self):

        for message, args, state, fragment in (
            ("无向图 A-B，从 A 做 BFS。出队才算一步。第1步队列[B]。", {"algorithm": "bfs"}, "clarify", "计步方式"),
            ("这是空一槽方案，容量3。第3步 rear=2。", {"algorithm": "circular_queue"}, "unsupported", "空一槽"),
            ("二叉树中序遍历，只有访问才算一步。第1步节点=B。", {"algorithm": "tree_inorder"}, "clarify", "计步方式"),
        ):
            with self.subTest(message=message), patch("app.services.planning_client.PlanningClient.workspace_step",
                       new=AsyncMock(return_value={"decision": {"action": "trace", "args": args}})):
                result = await self.checkpoint(dict(course_id=10, message=message))
            self.assertEqual((result["status"], result["tool_calls"], result["evidence"]), (state, 0, None))
            self.assertIn(fragment, result["reply"])

    async def test_workspace_does_not_use_reference_index_to_assert_an_unverified_solution(self):

        for message, status in (("图的 BFS，从 A 到 B 的最短路距离怎么算？", "clarify"),
                                ("帮我找一下 BFS 的公开资料。", "answered")):
            with self.subTest(message=message), patch("app.services.planning_client.PlanningClient.workspace_step",
                new=AsyncMock(side_effect=[
                    {"decision": {"action": "sources", "args": {"query": "BFS 图的遍历"}}},
                    {"decision": {"action": "finish", "reply": "A 到 B 的距离是 3，要经过 C 和 D。"}},
                ])):
                result = await self.checkpoint(dict(course_id=10, message=message))
            self.assertEqual((result["status"], result["actions"], result["evidence"]), (status, ["sources"], None))
            self.assertTrue(result["sources"])
            self.assertNotIn("距离是 3", result["reply"])

    async def test_workspace_held_out_queue_wrap_and_limited_fallback(self):
        from fastapi import HTTPException

        # 留出操作序列：第一次回绕后填满，再遇到入队失败；不能把失败算成 rear 前移。
        message = "容量3，依次进7、进9、出队、进4、进8、进6。第6步 rear=2,count=3。帮我找第一个偏差。"
        args = {"algorithm": "circular_queue", "capacity": 3, "operations": [7, 9, None, 4, 8, 6],
                "checkpoints": [{"step": 6, "rear": 2, "count": 3}], "quote": "第6步 rear=2,count=3"}
        before = await self.req("runs?summary=true")
        with patch("app.services.planning_client.PlanningClient.workspace_step",
                   new=AsyncMock(return_value={"decision": {"action": "trace", "args": args}})):
            replay = await self.checkpoint(dict(course_id=10, message=message))
        with patch("app.services.planning_client.PlanningClient.workspace_step",
                   new=AsyncMock(side_effect=HTTPException(503))) as model:
            failed = await self.checkpoint(dict(course_id=10, message=message))
            manual = await self.checkpoint(dict(course_id=10, message=(
                "核对步骤 循环队列\n容量：3\n操作：7,9,出队,4,8,6\n第6步：rear=2,count=3")))
            self.assertEqual(model.await_count, 1)
        self.assertEqual((failed["status"], failed["tool_calls"]), ("unavailable", 0))
        self.assertEqual((manual["model_steps"], manual["tool_calls"]), (0, 1))
        self.assertEqual((manual["evidence"]["step"], manual["evidence"]["field"]), (6, "rear"))
        self.assertEqual(manual["evidence"], replay["evidence"])
        self.assertEqual(await self.req("runs?summary=true"), before)

    async def test_workspace_rejects_invented_trace_and_stops_repeated_calls(self):

        with patch("app.services.planning_client.PlanningClient.workspace_step", new=AsyncMock(return_value={
            "decision": {"action": "trace", "args": {"algorithm": "bfs", "edges": [["A", "C"]], "start": "A",
                         "checkpoints": [{"step": 3, "queue": ["C", "C"]}], "quote": "第3步队列[C]"}}})) as model:
            result = await self.checkpoint(dict(course_id=10, message="边 A-C，起点 A，第3步队列[C]"))
        self.assertIn("不一致", model.await_args_list[1].args[1]["observations"][0]["error"])
        self.assertEqual((result["status"], result["evidence"], result["model_steps"], result["tool_calls"]),
                         ("clarify", None, 2, 1))

    async def test_workspace_recovers_verbatim_checkpoints_when_model_drops_one_or_all(self):

        quote = "第3步队列[S]，第6步队列[R,T,T]"
        message = f"无向边 M-R、M-S、R-T、S-T，从 M 开始，M 的邻点先看 S 再看 R。我的记录：{quote}。"
        args = {"algorithm": "bfs", "edges": [["M", "R"], ["M", "S"], ["R", "T"], ["S", "T"]],
                "start": "M", "neighbor_order": {"M": ["S", "R"]}, "quote": quote}
        for update in ({}, {"checkpoints": []}, {"checkpoints": [{"step": 3, "queue": ["S"]}]}):
            with self.subTest(update=update), patch("app.services.planning_client.PlanningClient.workspace_step",
                    new=AsyncMock(return_value={"decision": {"action": "trace", "args": {**args, **update}}})):
                answer = await self.checkpoint(dict(course_id=10, message=message))
            self.assertEqual((answer["status"], answer["evidence"]["step"], answer["evidence"]["observed"]),
                             ("answered", 6, 2))
            self.assertNotIn("expected", answer["evidence"])

    async def test_workspace_asks_agent_to_repair_a_missing_quote_instead_of_asking_student(self):

        quote = "第 3 步后队列为［V2］"
        message = f"无向边 V1-V2，V1-V3，从 V1 出发，邻点先 V2 再 V3。{quote}。"
        args = {"algorithm": "bfs", "edges": [["V1", "V2"], ["V1", "V3"]], "start": "V1"}
        with patch("app.services.planning_client.PlanningClient.workspace_step", new=AsyncMock(side_effect=[
            {"decision": {"action": "trace", "args": args}},
            {"decision": {"action": "trace", "args": {**args, "quote": quote}}},
        ])) as model:
            answer = await self.checkpoint(dict(course_id=10, message=message))
        retry = model.await_args_list[1].args[1]
        self.assertEqual(retry["observations"][0]["code"], "CHECKPOINT_BINDING")
        self.assertEqual((answer["status"], answer["evidence"]["status"], answer["tool_calls"]),
                         ("answered", "observed_match", 2))
        self.assertEqual(model.await_count, 2)

    async def test_workspace_clarifies_only_the_missing_field_without_model_facts(self):

        false_hint = "按默认规则从 K 入队后，第二步应出现第一个邻点。你还记得哪一步的队列状态吗？"
        question = "无向图 BFS，边 K-L、K-M、L-N、M-P，从 K 开始。我只记了最后的访问顺序，怎么找哪一步错了？"
        for args, fragment in (
            ({"reason": "checkpoint", "algorithm": "bfs"}, "步号和当时的队列内容"),
            ({"reason": "start", "algorithm": "bfs"}, "从哪个顶点开始"),
            ({}, "最想核对哪一部分"),
        ):
            with self.subTest(args=args), patch("app.services.planning_client.PlanningClient.workspace_step",
                    new=AsyncMock(return_value={"decision": {"action": "clarify", "args": args, "reply": false_hint}})):
                answer = await self.checkpoint(dict(course_id=10, message=question))
            self.assertEqual((answer["status"], answer["tool_calls"], answer["evidence"]), ("clarify", 0, None))
            self.assertIn(fragment, answer["reply"])
            self.assertNotIn("第二步应出现第一个邻点", answer["reply"])

    async def test_workspace_repairs_unnecessary_question_after_explicit_condition_correction(self):

        original = "BFS 无向边 A-B、A-C，从 A 开始。我的记录：第3步队列[B]。"
        latest = "邻点改为先 C 再 B，队列记录不变，帮我重新核对。"
        args = {"algorithm": "bfs", "edges": [["A", "B"], ["A", "C"]], "start": "A", "neighbor_order": {"A": ["C", "B"]}}
        with patch("app.services.planning_client.PlanningClient.workspace_step", new=AsyncMock(side_effect=[
            {"decision": {"action": "clarify", "args": {"reason": "checkpoint", "algorithm": "bfs"}}},
            {"decision": {"action": "trace", "args": {**args, "quote": "第3步队列[B]"}}},
        ])) as model:
            answer = await self.checkpoint(dict(course_id=10, history=[original], message=latest))
        self.assertEqual(model.await_args_list[1].args[1]["observations"][0]["code"], "CHECKPOINT_BINDING")
        self.assertEqual((answer["status"], answer["evidence"]["step"], answer["tool_calls"]), ("answered", 3, 1))

    async def test_bfs_first_practice_reuses_only_own_saved_queue_evidence(self):
        async def new_practice():
            session = await self.confirm(await self.goal("带我手推图的 BFS"))
            step = (await self.route(session))["next_step"]
            run = await self.adopt(await self.req("runs", self.create_body(session, step)))
            reading = await self.enter(run)
            run = await self.ack(reading["run"])
            return reading["content"]["study_points"], await self.enter(run)

        _, previous = await new_practice()
        run = previous["run"]
        attempt = next(activity["attempt"]["id"] for activity in run["activities"] if activity["attempt"])
        run = await self.answer(run, wrong=True)
        run = (await self.req(f"attempts/{attempt}/diagnose", self.cmd(run)))["run"]
        diagnosis = self.session.get(LearningDiagnosis, run["diagnoses"][-1]["id"])
        queue, discovery = diagnosis.model_input["skill_checks"]
        answers = {"bfs_queue": next(key for key in "ABCD" if key != queue["expected"]),
                   "bfs_discovery": discovery["expected"]}
        with patch("app.services.learning_diagnosis_service.PlanningClient.diagnose", new=AsyncMock(return_value=None)):
            run = (await self.req(f"diagnoses/{diagnosis.id}/checks", self.cmd(run, answers=answers)))["run"]
        await self.req(f"runs/{run['id']}/commands", self.cmd(run, action="end"))

        points, targeted = await new_practice()
        self.assertEqual([(point["id"], point["recommended"]) for point in points],
                         [("queue", True), ("discovery", False)])
        self.assertEqual(targeted["content"]["external_exercise"]["form"], "queue_state")
        self.assertNotEqual(targeted["content"]["external_exercise"]["graph"], previous["content"]["external_exercise"]["graph"])
        question = targeted["content"]
        visited = set(question["external_exercise"]["visited"])
        wrong = next(key for key, value in question["question_options"].items()
                     if visited.intersection(value.replace("→", " ").split()))
        run = targeted["run"]
        attempt = next(activity["attempt"]["id"] for activity in run["activities"]
                       if activity["id"] == run["current_activity_id"])
        feedback = await self.req(f"attempts/{attempt}/submit", self.cmd(run, answer=wrong))
        self.assertEqual(feedback["diagnosis"]["study_point"], points[1])
        self.uid = 102
        points, default = await new_practice()
        self.assertFalse(any(point["recommended"] for point in points))
        self.assertEqual(default["content"]["external_exercise"]["form"], "next_vertex")

    async def test_bfs_curated_tutoring_includes_submitted_answer_and_reference(self):
        session = await self.confirm(await self.goal("带我手推图的 BFS"))
        step = (await self.route(session))["next_step"]
        run = await self.adopt(await self.req("runs", self.create_body(session, step)))
        run = await self.ack((await self.enter(run))["run"])
        run = (await self.enter(run))["run"]
        activity = next(a for a in run["activities"] if a["id"] == run["current_activity_id"])
        attempt_id = activity["attempt"]["id"]
        run = await self.answer(run, wrong=True)

        stub = TutorStub()

        async def tutor(payload):
            values = payload["model_input"]
            receipt = values["receipt"]
            choice, = values["guidance_choices"]
            supplement, = values["supplementary_choices"]
            self.assertFalse(receipt["correct"])
            self.assertIn(f"本次选择 {receipt['answer']}，参考答案为 {receipt['reference_answer']}。", choice["text"])
            self.assertIn(receipt["reference_explanation"], choice["text"])
            self.assertEqual(choice["citation_resource_ids"], [values["source"]["resource_id"]])
            self.assertEqual(supplement["citation_resource_ids"], ["public:bfs-discovery"])
            result = await stub.tutor(payload)
            result["proposal"].update(supplementary_text=supplement["text"],
                                      supplementary_citation_ids=supplement["citation_resource_ids"])
            return result

        with patch("app.services.learning_tutoring_service.PlanningClient.tutor", side_effect=tutor):
            reply = await self.req(f"attempts/{attempt_id}/tutor", self.cmd(run, request_kind="explanation",
                student_question="我这道题哪里错了？为什么入队时就要标记？", knowledge_scope="related_sources"))
        record = reply["run"]["tutorings"][-1]
        self.assertEqual((record["status"], record["target_kind"]), ("completed", "submitted_attempt"))
        self.assertEqual(record["result"]["bfs_example"], "discovery")
        self.assertEqual(reply["run"]["independent_passed"], 0)

    async def test_floyd_partial_reading_never_counts_as_dijkstra_or_verified(self):
        draft = await self.goal("用 Floyd 算各点对最短路径")
        confirmed = await self.confirm(draft, accept_reading_only=True)
        route = await self.route(confirmed)
        self.assertEqual(route["gaps"], [])
        run = await self.req("runs", self.create_body(confirmed, route["next_step"]))
        self.assertEqual([row["mode"] for row in run["proposal"]["activities"]], ["learn"])
        entered = await self.enter(await self.adopt(run))
        self.assertIn("Floyd", entered["content"]["body"])
        self.assertNotIn("Dijkstra", entered["content"]["body"])
        run = await self.ack(entered["run"])
        self.assertEqual((run["phase"], run["independent_passed"]), ("learned", 0))
        self.assertIsNone((await self.route(confirmed))["next_step"])

    def load_textbook_snapshot(self):
        graph, chunks = textbook_snapshot()
        self.session.query(DocumentChunkRow).delete()
        self.session.add_all(chunks)
        self.session.commit()
        self.assertEqual(len(build_index(graph).sections), 47)
        for target in ("app.services.course_scope.load_scope", "app.services.learning_target_service.load_scope"):
            stub = patch(target, new=AsyncMock(return_value=(None, graph, {})))
            stub.start()
            self.addCleanup(stub.stop)
        return build_index(graph)

    async def test_colloquial_chapter_precedes_general_review_words(self):
        self.load_textbook_snapshot()
        for goal, chapter, count in (
            ("帮我把线性表这章从头过一遍", "第2章", 8),
            ("把排序这章系统复习一遍", "第8章", 8),
        ):
            session = await self.confirm(await self.goal(goal))
            self.assertTrue(session["confirmed"]["plan"]["scope"]["chapter_name"].startswith(chapter))
            self.assertEqual(len((await self.route(session))["steps"]), count)

    async def test_heap_sort_uses_dedicated_method_rule(self):
        self.load_textbook_snapshot()
        session = await self.confirm(await self.goal("我想练堆排序"))
        plan = session["confirmed"]["plan"]
        self.assertEqual((plan["method"], plan["verification_gap"]), ("heap_sort", ""))
        step = (await self.route(session))["next_step"]
        self.assertEqual((step["method"], step["capability"]["rule_id"]),
                         ("heap_sort", "section.8.4.heap_sort.v1"))
        self.assertEqual(step["capability"]["capability_id"], "section.8.4:heap_sort")
        run = await self.adopt(await self.req("runs", self.create_body(session, step)))
        run = await self.ack((await self.enter(run))["run"])
        for _ in range(3):
            run = await self.answer((await self.enter(run))["run"], method="heap_sort")
        self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))

    async def test_expression_and_hash_methods_use_dedicated_rules(self):
        self.load_textbook_snapshot()
        cases = (
            ("后缀表达式求值", "expression_eval", "section.3.2.expression_eval.v1"),
            ("十进制转二进制", "number_base_out", "section.3.2.number_base_out.v1"),
            ("二进制转十进制", "number_base_in", "section.3.2.number_base_in.v1"),
            ("链地址法插入", "hash_chain", "section.7.4.hash_chain.v1"),
            ("二次探测插入", "hash_quadratic", "section.7.4.hash_quadratic.v1"),
            ("双重散列插入", "hash_double", "section.7.4.hash_double.v1"),
        )
        for goal, method, rule in cases:
            with self.subTest(method=method):
                session = await self.confirm(await self.goal(goal))
                plan = session["confirmed"]["plan"]
                self.assertEqual((plan["method"], plan["verification_gap"]), (method, ""))
                step = (await self.route(session))["next_step"]
                self.assertEqual((step["method"], step["capability"]["rule_id"]), (method, rule))
                run = await self.adopt(await self.req("runs", self.create_body(session, step)))
                run = await self.ack((await self.enter(run))["run"])
                for _ in range(3):
                    run = await self.answer((await self.enter(run))["run"], method=method)
                self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))

    async def test_process_methods_use_dedicated_rules(self):
        self.load_textbook_snapshot()
        cases = (
            ("再散列插入", "hash_rehash", "section.7.4.hash_rehash.v1"),
            ("非递归中序遍历", "inorder_iterative", "section.5.3.inorder_iterative.v1"),
            ("非递归先序遍历", "preorder_iterative", "section.5.3.preorder_iterative.v1"),
            ("哈夫曼解码", "huffman_decode", "tree.huffman_wpl.huffman_decode.v1"),
            ("完整二路归并排序", "merge_sort_full", "section.8.5.merge_sort.v1"),
            ("基数排序第二趟", "radix_sort_full", "section.8.6.radix_sort.v1"),
        )
        for goal, method, rule in cases:
            with self.subTest(method=method):
                session = await self.confirm(await self.goal(goal))
                plan = session["confirmed"]["plan"]
                self.assertEqual((plan["method"], plan["verification_gap"]), (method, ""))
                step = (await self.route(session))["next_step"]
                self.assertEqual((step["method"], step["capability"]["rule_id"]), (method, rule))
                run = await self.adopt(await self.req("runs", self.create_body(session, step)))
                run = await self.ack((await self.enter(run))["run"])
                for _ in range(3):
                    run = await self.answer((await self.enter(run))["run"], method=method)
                self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))

    async def test_remaining_coverage_methods_use_dedicated_rules(self):
        self.load_textbook_snapshot()
        cases = (
            ("遍历算法的空间复杂度", "traversal_space", "section.1.5.traversal_space.v1"),
            ("稀疏矩阵三元组", "sparse_triple", "section.4.2.sparse_triple.v1"),
            ("稀疏矩阵十字链表", "sparse_cross", "section.4.2.sparse_cross.v1"),
            ("中序线索化", "threaded_inorder", "section.5.3.threaded_inorder.v1"),
            ("非递归后序遍历", "postorder_iterative", "section.5.3.postorder_iterative.v1"),
            ("哈夫曼最优性", "huffman_optimality", "tree.huffman_wpl.optimality.v1"),
            ("关键路径", "critical_path", "section.6.6.critical_path.v1"),
            ("AVL 旋转", "avl_rotate", "section.7.3.avl_rotate.v1"),
            ("B 树阶与关键字", "btree_order", "section.7.3.btree_order.v1"),
            ("B+ 树结构", "bplus_order", "section.7.3.bplus_order.v1"),
            ("多路归并", "multiway_merge", "section.8.5.multiway_merge.v1"),
            ("置换—选择", "replacement_selection", "section.8.7.replacement_selection.v1"),
            ("败者树", "loser_tree", "section.8.7.loser_tree.v1"),
        )
        for goal, method, rule in cases:
            with self.subTest(method=method):
                session = await self.confirm(await self.goal(goal))
                plan = session["confirmed"]["plan"]
                self.assertEqual((plan["method"], plan["verification_gap"]), (method, ""))
                step = (await self.route(session))["next_step"]
                self.assertEqual((step["method"], step["capability"]["rule_id"]), (method, rule))
                run = await self.adopt(await self.req("runs", self.create_body(session, step)))
                run = await self.ack((await self.enter(run))["run"])
                for _ in range(3):
                    run = await self.answer((await self.enter(run))["run"], method=method)
                self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))

    async def test_full_section_title_uses_section_uid_instead_of_shared_knowledge_node(self):
        self.load_textbook_snapshot()
        session = await self.confirm(await self.goal("哈希表冲突那一小节，带我过一遍"))
        plan = session["confirmed"]["plan"]
        section_id = plan["scope"]["section_uid"]
        self.assertIsNone(plan["node_uid"])
        step = (await self.route(session))["next_step"]
        self.assertEqual(step["scope"], f"node:{section_id}")
        run = await self.adopt(await self.req("runs", self.create_body(session, step)))
        for activity in run["activities"]:
            entered = await self.enter(run)
            run = (await self.ack(entered["run"]) if activity["mode"] == "learn"
                   else await self.answer(entered["run"], method=""))
        self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))
        self.assertIsNone((await self.route(session))["next_step"])

    async def test_exact_titles_precede_model_aliases_and_preserve_exclusion_and_order(self):
        index = self.load_textbook_snapshot()
        summary = GoalSummary(status="intent", object="存储结构", action="复习")
        for goal, included, excluded in (
            ("我想把图的存储结构这一小节捋一遍", ["6.2"], []),
            ("逻辑结构与存储结构这一小节", ["1.2"], []),
            ("先复习图的存储结构，再学逻辑结构与存储结构", ["6.2", "1.2"], []),
            ("复习第6章，跳过图的存储结构", ["第6章"], ["6.2"]),
            ("先复习第6章，再复习第3章，第6章跳过6.5，今晚只有25分钟", ["第6章", "第3章"], ["6.5"]),
        ):
            with self.subTest(goal=goal):
                plan = build_goal_plan(index, 10, [goal], summary)
                self.assertEqual([ref.name.split()[0] for ref in scope_refs(plan.scope)], included)
                self.assertEqual([ref.name.split()[0] for ref in plan.excluded], excluded)
        plan = build_goal_plan(index, 10, [
            "先复习第6章，再复习第3章，第6章跳过6.5，今晚只有25分钟",
            "现在只有5分钟",
        ], summary)
        self.assertEqual([ref.name.split()[0] for ref in scope_refs(plan.scope)], ["第6章", "第3章"])
        self.assertEqual([ref.name.split()[0] for ref in plan.excluded], ["6.5"])
        self.assertEqual(plan.preferences, ["现在只有5分钟"])
        plan = build_goal_plan(index, 10, ["图的存储结构和逻辑结构与存储结构，选哪个？"], summary)
        self.assertEqual(plan.scope.status, "needs_clarification")
        self.assertEqual([option.name.split()[0] for option in plan.scope.options], ["6.2", "1.2"])

    async def test_tree_traversal_colloquial_goal_starts_section_5_3(self):
        index = self.load_textbook_snapshot()
        text = "带我复习树的遍历"
        section = index.sections["5.3 二叉树的遍历"]
        # 课程导出中该术语是独立知识点，不能用它的 UID 创建 5.3 任务。
        self.assertNotEqual(index.nodes_by_name["树的遍历"]["uid"], section["uid"])
        for obj in ("树的遍历", "树", "数据结构"):
            plan = build_goal_plan(index, 10, [text], GoalSummary(status="intent", object=obj, action="复习"))
            self.assertEqual(plan.scope.section_uid, section["uid"])
            self.assertIsNone(plan.node_uid)
        draft = await self.goal(text)
        self.assertEqual(draft["plan"]["scope"]["section_name"], section["name"])
        self.assertEqual({item["method"] for item in draft["plan"]["action_options"]},
                         {"", "preorder", "inorder", "postorder", "levelorder",
                          "inorder_iterative", "preorder_iterative",
                          "postorder_iterative", "threaded_inorder"})
        session = await self.confirm(draft)
        step = (await self.route(session))["next_step"]
        self.assertEqual(step["scope"], f"node:{section['uid']}")
        run = await self.adopt(await self.req("runs", self.create_body(session, step)))
        reading = await self.enter(run)
        self.assertEqual(reading["run"]["section_uid"], section["uid"])
        self.assertEqual([item["mode"] for item in reading["run"]["activities"]],
                         ["learn", "practice", "independent_check", "independent_check"])
        points = reading["content"]["study_points"]
        self.assertEqual([point["id"] for point in points], ["tree_order", "tree_trace"])
        entered = await self.enter(await self.ack(reading["run"]))
        run = entered["run"]
        active = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
        attempt = self.session.get(LearningAttempt, active["attempt"]["id"])
        content = self.session.get(LearningResource, attempt.resource_id).content
        instance = content["source"]["instance"]
        root = str(instance["pre"][0])
        self.assertEqual(entered["content"]["external_exercise"]["form"], "tree_order")
        self.assertNotIn("question_answer", entered["content"])
        self.assertEqual({node["id"] for node in entered["content"]["diagram"]["nodes"]}, set(map(str, instance["values"])))
        reference = content["question_answer"].split(",")
        wrong = ",".join(reference[1:] + reference[:1])
        self.assertNotEqual(wrong.split(",").index(root), reference.index(root))
        result = await self.req(f"attempts/{attempt.id}/submit", self.cmd(run, answer=wrong))
        self.assertEqual(result["diagnosis"]["study_point"], points[0])
        self.assertEqual(result["run"]["independent_passed"], 0)
        graphs = {instance["tree"]}
        run = result["run"]
        for _ in range(2):
            entered = await self.enter(run)
            self.assertNotIn("study_points", entered["content"])
            run = entered["run"]
            active = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
            attempt = self.session.get(LearningAttempt, active["attempt"]["id"])
            instance = self.session.get(LearningResource, attempt.resource_id).content["source"]["instance"]
            self.assertNotIn(instance["tree"], graphs)
            graphs.add(instance["tree"])
            run = await self.answer(run, method="")
        self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))

    def test_tree_traversal_alias_keeps_scope_and_method_boundaries(self):
        graph, _ = textbook_snapshot()
        index = build_index(graph)
        summary = GoalSummary(status="intent", object="数据结构", action="复习")
        for text, method in (("想学二叉树遍历", ""), ("带我复习树遍历", ""),
                             ("带我复习树的遍历，只练中序遍历", "inorder")):
            with self.subTest(text=text):
                plan = build_goal_plan(index, 10, [text], summary)
                self.assertEqual((plan.scope.section_name, plan.method), ("5.3 二叉树的遍历", method))
        for text in ("复习 B 树遍历", "复习树和二叉树这一章", "复习图的遍历"):
            with self.subTest(text=text):
                self.assertNotEqual(build_goal_plan(index, 10, [text], summary).scope.section_name, "5.3 二叉树的遍历")

    async def test_huffman_code_rule_completes_with_two_written_checks(self):
        self.load_textbook_snapshot()
        session = await self.confirm(await self.goal("想练从哈夫曼树写出哈夫曼编码"))
        self.assertEqual(session["confirmed"]["plan"]["method"], "huffman_code")
        step = (await self.route(session))["next_step"]
        run = await self.adopt(await self.req("runs", self.create_body(session, step)))
        while run["current_activity_id"]:
            entered = await self.enter(run)
            run = entered["run"]
            if entered["content"].get("body"):
                run = await self.ack(run)
            else:
                run = await self.answer(run, method="huffman_code")
        self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))

    async def test_huffman_wrong_practice_can_insert_one_unseen_noncredit_remediation(self):
        self.load_textbook_snapshot()
        session = await self.confirm(await self.goal("想练从哈夫曼树写出哈夫曼编码"))
        run = await self.adopt(await self.req("runs", self.create_body(session, (await self.route(session))["next_step"])))
        reading = await self.enter(run)
        self.assertEqual(len(reading["content"]["worked_example"]["paths"]), 3)
        points = reading["content"]["study_points"]
        self.assertEqual([point["id"] for point in points], ["huffman_edges", "huffman_leaf"])
        run = (await self.enter(await self.ack(reading["run"])))["run"]
        practice = next(row for row in run["activities"] if row["id"] == run["current_activity_id"])
        attempt = practice["attempt"]["id"]
        resource = self.session.get(LearningResource, self.session.get(LearningAttempt, attempt).resource_id)
        reference = resource.content["question_answer"].split(",")
        answer = ",".join(value + "0" for value in reference)
        reply = await self.req(f"attempts/{attempt}/submit", self.cmd(run, answer=answer))
        self.assertTrue(reply["can_retry_practice"])
        self.assertEqual(len(reply["diagnosis"]["path_feedback"]), 3)
        self.assertEqual(reply["diagnosis"]["study_point"], points[1])
        self.assertEqual(reply["run"]["independent_passed"], 0)
        retry = self.cmd(reply["run"])
        remedial = await self.req(f"attempts/{attempt}/retry-practice", retry)
        self.assertEqual(await self.req(f"attempts/{attempt}/retry-practice", retry), remedial)
        await self.req(f"attempts/{attempt}/retry-practice", self.cmd(remedial), status=409)
        new_activity = next(row for row in remedial["activities"] if row["id"] == remedial["current_activity_id"])
        self.assertEqual(new_activity["mode"], "practice")
        self.assertNotEqual(new_activity["id"], practice["id"])
        opened = await self.enter(remedial)
        self.assertNotIn("question_answer", opened["content"])
        self.assertNotIn("paths", opened["content"])
        after = await self.answer(opened["run"], method="huffman_code")
        self.assertEqual(after["independent_passed"], 0)
        self.assertEqual(next(row["mode"] for row in after["activities"] if row["id"] == after["current_activity_id"]), "independent_check")

    async def test_huffman_study_order_uses_own_latest_submitted_path(self):
        self.load_textbook_snapshot()

        async def new_task():
            session = await self.confirm(await self.goal("想练从哈夫曼树写出哈夫曼编码"))
            step = (await self.route(session))["next_step"]
            return await self.adopt(await self.req("runs", self.create_body(session, step)))

        for student, topic in ((101, "huffman_leaf"), (102, "huffman_edges")):
            self.uid = student
            reading = await self.enter(await new_task())
            self.assertFalse(any(point["recommended"] for point in reading["content"]["study_points"]))
            run = (await self.enter(await self.ack(reading["run"])))["run"]
            activity = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
            attempt = self.session.get(LearningAttempt, activity["attempt"]["id"])
            resource = self.session.get(LearningResource, attempt.resource_id)
            reference = resource.content["question_answer"].split(",")
            first = reference[0]
            reference[0] = first + "0" if topic == "huffman_leaf" else str(1 - int(first[0])) + first[1:]
            result = await self.req(f"attempts/{attempt.id}/submit", self.cmd(run, answer=",".join(reference)))
            self.assertEqual(result["diagnosis"]["study_point"]["id"], topic)
            await self.req(f"runs/{run['id']}/commands", self.cmd(result["run"], action="end"))
            points = (await self.enter(await new_task()))["content"]["study_points"]
            self.assertEqual((points[0]["id"], points[0]["recommended"]), (topic, True))

    async def test_expanded_study_points_follow_own_wrong_answer_and_use_new_checks(self):
        self.load_textbook_snapshot()

        async def start(goal, section):
            session = await self.confirm(await self.goal(goal))
            self.assertEqual(session["confirmed"]["plan"]["scope"]["section_name"].split()[0], section)
            step = (await self.route(session))["next_step"]
            return await self.adopt(await self.req("runs", self.create_body(session, step)))

        for goal, section, expected_points in (
            ("复习栈的应用那一小节，主要看括号匹配", "3.2", ["bracket_close", "bracket_end"]),
            ("手推 3.3 循环队列的入队和出队，用 count 计数器", "3.3", ["circular_count", "circular_index"]),
            ("带我练 4.1 KMP 的 next 数组", "4.1", ["kmp_border", "kmp_index"]),
        ):
            with self.subTest(section=section):
                self.uid = 101
                reading = await self.enter(await start(goal, section))
                points = reading["content"]["study_points"]
                self.assertEqual([point["id"] for point in points], expected_points)
                self.assertFalse(any(point["recommended"] for point in points))
                first = await self.enter(await self.ack(reading["run"]))
                run = first["run"]
                activity = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
                self.assertEqual(activity["mode"], "practice")
                attempt = self.session.get(LearningAttempt, activity["attempt"]["id"])
                resource = self.session.get(LearningResource, attempt.resource_id).content
                instance = resource["source"]["instance"]
                wrong = next(key for key in "ABCD" if key != resource["question_answer"])
                if section == "3.2":
                    if instance["kind"] == "valid":
                        wrong = next(key for key, option in resource["question_options"].items() if option == "右括号多余")
                    expected = "bracket_end" if instance["kind"] == "unclosed" else "bracket_close"
                elif section == "3.3":
                    self.assertEqual(first["content"]["external_exercise"]["form"], "circular_trace")
                    values = resource["question_answer"].split(",")
                    values[0] = str((int(values[0]) + 1) % 10)
                    wrong = ",".join(values)
                    expected = "circular_index"
                else:
                    if instance.get("ask") == "entry":
                        wrong = next(key for key in "ABCD" if key != resource["question_answer"])
                    else:
                        lengths = " ".join(["0", *(str(value - 1) for value in instance["next"][1:])])
                        wrong = next(key for key, option in resource["question_options"].items() if option == lengths)
                    expected = "kmp_index"
                result = await self.req(f"attempts/{attempt.id}/submit", self.cmd(run, answer=wrong))
                review = result["diagnosis"]["study_point"]
                self.assertEqual(review["id"], expected)
                if section == "3.3":
                    self.assertEqual(result["diagnosis"]["checkpoint_deviation"]["label"], resource["answer_fields"][0])
                self.assertEqual((await self.req(f"attempts/{attempt.id}/result"))["diagnosis"]["study_point"], review)
                await self.req(f"runs/{run['id']}/commands", self.cmd(result["run"], action="end"))

                self.uid = 102
                separate = await self.enter(await start(goal, section))
                self.assertEqual(separate["content"]["study_points"], points)
                await self.req(f"attempts/{attempt.id}/result", status=404)
                await self.req(f"runs/{separate['run']['id']}/commands", self.cmd(separate["run"], action="end"))

                self.uid = 101
                reading = await self.enter(await start(goal, section))
                recommended = reading["content"]["study_points"][0]
                self.assertEqual((recommended["id"], recommended["recommended"]), (expected, True))
                run = await self.ack(reading["run"])
                seen = {first["content"]["question_description"]}
                for mode in ("practice", "independent_check", "independent_check"):
                    opened = await self.enter(run)
                    run, question = opened["run"], opened["content"]
                    current = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
                    self.assertEqual(current["mode"], mode)
                    self.assertFalse({"question_answer", "question_explanation", "study_points"} & question.keys())
                    self.assertNotIn(question["question_description"], seen)
                    seen.add(question["question_description"])
                    run = await self.answer(run, method="")
                self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))

    async def test_queue_recall_is_due_unseen_and_replayable_without_self_rating(self):

        self.load_textbook_snapshot()
        offer = await self.formal_proposal("circular_queue")
        self.assertEqual(offer["kind"], "confirm_goal")
        session = await self.confirm(await self.goal(offer["goal"]))
        step = (await self.route(session))["next_step"]
        run = await self.adopt(await self.req("runs", self.create_body(session, step)))
        continuing = await self.formal_proposal("circular_queue")
        self.assertEqual((continuing["kind"], continuing["run_id"]), ("resume", run["id"]))
        seen = set()
        while run["current_activity_id"]:
            opened = await self.enter(run)
            run = opened["run"]
            if opened["content"].get("body"):
                run = await self.ack(run)
                continue
            current = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
            attempt = self.session.get(LearningAttempt, current["attempt"]["id"])
            seen.add(self.session.get(LearningResource, attempt.resource_id).content["variant_id"])
            run = await self.answer(run, method="")
        self.assertEqual(run["phase"], "verified")
        item = next(row for row in self.session.query(ReviewItem).all() if (row.card_meta or {}).get("kind") == "learning_recall")
        path = f"http://test/api/review/{item.id}"
        future = await self.client.post(f"{path}/recall/enter")
        self.assertEqual(future.status_code, 409)
        item.due_date = datetime(2000, 1, 1)
        self.session.commit()
        entered = (await self.client.post(f"{path}/recall/enter")).json()
        self.assertEqual(set(entered), {"attempt_id", "question", "options"})
        self.assertEqual((await self.client.post(f"{path}/recall/enter")).json(), entered)
        cards = (await self.client.get("http://test/api/review/due")).json()["items"]
        public = next(row["card_meta"] for row in cards if row["id"] == item.id)
        self.assertEqual(set(public), {"kind", "title", "verified_at"})
        question = self.session.get(ReviewItem, item.id, populate_existing=True).card_meta["active"]["content"]
        self.assertNotIn(question["variant_id"], seen)
        self.assertEqual((await self.client.post(f"{path}/grade", json={"rating": "good"})).status_code, 409)
        body = {"attempt_id": entered["attempt_id"], "answer": question["question_answer"]}
        self.uid = 102
        self.assertEqual((await self.client.post(f"{path}/recall/submit", json=body)).status_code, 404)
        self.uid = 101
        response = await self.client.post(f"{path}/recall/submit", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIs(response.json()["correct"], True)
        self.assertTrue(response.json()["diagnostic_skill"].startswith("circular_queue/"))
        self.assertEqual(response.json()["course_id"], 10)
        self.assertEqual((await self.client.post(f"{path}/recall/submit", json=body)).json(), response.json())
        log = self.session.query(ReviewGradeLog).filter_by(review_item_id=item.id).one()
        self.assertEqual(log.course_id, 10)
        item = self.session.get(ReviewItem, item.id, populate_existing=True)
        item.due_date = datetime(2000, 1, 1) + timedelta(days=1)
        self.session.commit()
        new_question = (await self.client.post(f"{path}/recall/enter")).json()
        self.assertNotEqual(new_question["attempt_id"], entered["attempt_id"])
        resource = self.session.get(ReviewItem, item.id, populate_existing=True).card_meta["active"]["content"]
        self.assertNotEqual(resource["variant_id"], question["variant_id"])

    async def test_section_wpl_does_not_follow_client_huffman_code_label(self):
        self.load_textbook_snapshot()
        session = await self.confirm(await self.goal("复习 5.6 哈夫曼树与哈夫曼编码"))
        self.assertEqual(session["confirmed"]["plan"]["method"], "")
        step = (await self.route(session))["next_step"]
        self.assertIn("WPL", step["reason"])
        body = self.create_body(session, step)
        body["goal"] = "客户端展示文字：练哈夫曼编码"
        run = await self.adopt(await self.req("runs", body))
        while run["current_activity_id"]:
            entered = await self.enter(run)
            run = entered["run"]
            if entered["content"].get("body"):
                run = await self.ack(run)
            else:
                run = await self.answer(run, method="")
        self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))

    async def test_multi_selection_creates_independent_wpl_and_coding_tasks(self):
        self.load_textbook_snapshot()
        session = await self.confirm(
            await self.goal("全面学习哈夫曼树"),
            action_option_ids=["tree.huffman_wpl", "tree.huffman_wpl:huffman_code"],
        )
        self.assertEqual(
            [item["action_option_id"] for item in session["confirmed"]["selections"]],
            ["tree.huffman_wpl", "tree.huffman_wpl:huffman_code"],
        )
        route = await self.route(session)
        self.assertEqual(len(route["steps"]), 2)
        self.assertEqual(route["next_step"]["action_option_id"], "tree.huffman_wpl")
        first = await self.adopt(await self.req("runs", self.create_body(session, route["next_step"])))
        self.assertEqual(first["confirmed_goal"]["plan"]["method"], "")
        self.assertIn("WPL", first["goal"])
        while first["current_activity_id"]:
            entered = await self.enter(first)
            first = entered["run"]
            first = await self.ack(first) if entered["content"].get("body") else await self.answer(first, method="")
        self.assertEqual((first["phase"], first["independent_passed"]), ("verified", 2))

        route = await self.route(session)
        self.assertEqual(route["steps"][0]["state"], "done")
        self.assertEqual(route["next_step"]["action_option_id"], "tree.huffman_wpl:huffman_code")
        second = await self.adopt(await self.req("runs", self.create_body(session, route["next_step"])))
        self.assertEqual(second["confirmed_goal"]["plan"]["method"], "huffman_code")
        self.assertIn("哈夫曼编码", second["goal"])
        self.assertIn("哈夫曼编码", second["confirmed_goal"]["plan"]["evidence"])
        self.assertNotIn("WPL", second["confirmed_goal"]["plan"]["evidence"])
        while second["current_activity_id"]:
            entered = await self.enter(second)
            second = entered["run"]
            second = await self.ack(second) if entered["content"].get("body") else await self.answer(second, method="huffman_code")
        self.assertEqual((second["phase"], second["independent_passed"]), ("verified", 2))
        self.assertIsNone((await self.route(session))["next_step"])

    async def test_multi_selection_confirmation_is_idempotent_and_rejects_bad_options(self):
        self.load_textbook_snapshot()
        session = await self.goal("全面学习哈夫曼树")
        options = dict(action_option_ids=["tree.huffman_wpl", "tree.huffman_wpl:huffman_code"])
        first = await self.confirm(session, **options)
        second = await self.confirm(session, **options)
        self.assertEqual(first["confirmed"]["selections"], second["confirmed"]["selections"])
        for bad in (
            ["tree.huffman_wpl", "tree.huffman_wpl"],
            ["tree.huffman_wpl", "not-in-plan"],
            ["tree.huffman_wpl", "tree.huffman_wpl:huffman_code", "third", "fourth"],
        ):
            with self.subTest(bad=bad):
                await self.req(f"goals/sessions/{session['id']}/confirmation",
                               dict(expected_turn=session["current_turn"], action_option_ids=bad), 409)
        route = await self.route(second)
        later = next(step for step in route["steps"]
                     if step["action_option_id"] == "tree.huffman_wpl:huffman_code")
        await self.req("runs", self.create_body(second, later), 409)

    async def quick_partition_at_verification(self):
        self.load_textbook_snapshot()
        goal = await self.confirm(await self.goal("我想练快速排序的第一次划分"))
        step = (await self.route(goal))["next_step"]
        run = await self.adopt(await self.req("runs", self.create_body(goal, step)))
        activities = {item["id"]: item for item in run["activities"]}
        while activities[run["current_activity_id"]]["mode"] != "independent_check":
            opened = await self.enter(run)
            run = (await self.ack(opened["run"]) if "body" in opened["content"]
                   else await self.answer(opened["run"], method="quick_partition"))
        return run

    async def test_resume_replenishes_exhausted_quick_partition_forms_without_losing_attempts(self):
        from app.services.teaching_runtime.p4.pilot import partition_shape

        run = await self.quick_partition_at_verification()
        saved = self.session.get(LearningRun, run["id"])
        used = {row.resource_id for row in self.session.query(LearningActivity).filter_by(run_id=run["id"])}
        inputs = saved.planning_input
        saved.planning_input = {**inputs, "bound_resources": {key: value for key, value in inputs["bound_resources"].items()
                                                               if key in used}}
        self.session.commit()
        seen = set()

        async def fail_current(run):
            opened = await self.enter(run)
            run = opened["run"]
            activity = next(row for row in run["activities"] if row["id"] == run["current_activity_id"])
            attempt = self.session.get(LearningAttempt, activity["attempt"]["id"])
            resource = self.session.get(LearningResource, attempt.resource_id)
            shape = partition_shape(opened["content"]["quick_partition_verification"]["values"])
            self.assertNotIn(shape, seen)
            seen.add(shape)
            wrong = resource.content["question_answer"].split(",")
            wrong[0] = str(int(wrong[0]) + 1)
            result = await self.req(f"attempts/{attempt.id}/submit", self.cmd(run, answer=",".join(wrong)))
            self.assertFalse(result["receipt"]["correct"])
            return result["run"]

        # 复现已落库的旧受阻状态，后续走真实生成器而非伪造候选。
        with patch("app.services.learning_run_service.replacement_rule_resource", new=AsyncMock(return_value=None)):
            run = await fail_current(run)
            run = await fail_current(run)
        self.assertEqual((run["status"], run["independent_passed"]), ("blocked", 0))
        self.assertTrue(run["can_resume_verification"])
        original_ids = {item["id"] for item in run["activities"]}
        commands = f"runs/{run['id']}/commands"
        resume = self.cmd(run, action="resume")
        active = await self.req(commands, resume)
        self.assertEqual(active, await self.req(commands, resume))
        self.assertEqual((active["status"], active["independent_passed"]), ("active", 0))
        self.assertEqual({item["verification_form"] for item in active["activities"] if item["status"] == "pending"},
                         {"bounds", "partition"})
        self.assertTrue(original_ids.issubset(item["id"] for item in active["activities"]))
        active = await fail_current(active)
        self.assertEqual((active["status"], active["independent_passed"]), ("active", 0))
        for form in ("partition", "bounds"):
            opened = await self.enter(active)
            info = opened["content"]["quick_partition_verification"]
            self.assertEqual(info["form"], form)
            self.assertNotIn(partition_shape(info["values"]), seen)
            active = await self.answer(opened["run"], method="quick_partition")
        self.assertEqual((active["phase"], active["independent_passed"]), ("verified", 2))

    async def test_switch_to_chat_parks_formal_run_and_replaces_only_revealed_check(self):
        from app.services.learning_tool_registry import guard_independent

        run = await self.quick_partition_at_verification()
        run = (await self.enter(run))["run"]
        first = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
        run = await self.answer(run, method="quick_partition")
        run = (await self.enter(run))["run"]
        current = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
        with self.assertRaises(HTTPException):
            await guard_independent(self.db, 101, 10, exposed_only=True)
        commands = f"runs/{run['id']}/commands"
        suspend = self.cmd(run, action="suspend_for_chat")
        paused = await self.req(commands, suspend)
        self.assertEqual(paused, await self.req(commands, suspend))
        self.assertEqual((paused["status"], paused["independent_passed"]), ("paused", 1))
        self.assertEqual(next(item for item in paused["activities"] if item["id"] == first["id"])["status"], "completed")
        invalidated = next(item for item in paused["activities"] if item["id"] == current["id"])
        self.assertEqual(invalidated["attempt"]["status"], "replaced")
        self.assertFalse(invalidated["attempt"]["answer_saved"])
        await guard_independent(self.db, 101, 10, exposed_only=True)
        with self.assertRaises(HTTPException):
            await guard_independent(self.db, 101, 10)
        active = await self.req(commands, self.cmd(paused, action="resume"))
        next_item = next(item for item in active["activities"] if item["id"] == active["current_activity_id"])
        self.assertEqual(next_item["verification_form"], current["verification_form"])
        self.assertNotEqual(next_item["id"], current["id"])
        await self.req(f"attempts/{current['attempt']['id']}/submit", self.cmd(active, answer="0,1"), status=409)

    async def test_quick_partition_pilot_practises_checkpoints_then_verifies_whole_partition(self):
        self.load_textbook_snapshot()
        goal = await self.confirm(await self.goal("我想练快速排序的第一次划分"))
        step = (await self.route(goal))["next_step"]
        run = await self.adopt(await self.req("runs", self.create_body(goal, step)))
        reading_id = run["current_activity_id"]
        await self.req(f"activities/{reading_id}/review", status=409)
        while next(row for row in run["activities"] if row["id"] == run["current_activity_id"])["mode"] == "learn":
            opened_reading = await self.enter(run)
            guide = opened_reading["content"]["reading_guide"]
            frames = guide["example"]["data"]["steps"]
            self.assertEqual(frames[0]["hole"], 0)
            self.assertEqual(frames[-1]["array"], [4, 3, 5, 8, 7])
            self.assertEqual(frames[-1]["pivot_position"], 2)
            self.assertNotIn("**稳定**", opened_reading["content"]["body"].split("**快速排序**")[0])
            run = await self.ack(opened_reading["run"])
            activity_id = opened_reading["run"]["current_activity_id"]
            exposures = self.session.query(LearningExposure).count()
            review = await self.req(f"activities/{activity_id}/review")
            self.assertEqual(review, {"kind": "reading", "content": opened_reading["content"]})
            self.assertEqual(self.session.query(LearningExposure).count(), exposures)
            self.assertEqual((await self.req(f"runs/{run['id']}"))["version"], run["version"])
        self.uid = 102
        await self.req(f"activities/{reading_id}/review", status=404)
        self.uid = 101

        opened = await self.enter(run)
        run = opened["run"]
        current = next(row for row in run["activities"] if row["id"] == run["current_activity_id"])
        review_path = f"activities/{current['id']}/review"
        await self.req(review_path, status=409)
        attempt_id = current["attempt"]["id"]
        resource = self.session.get(LearningResource, self.session.get(LearningAttempt, attempt_id).resource_id)
        content = resource.content
        self.assertEqual(len(opened["content"]["answer_fields"]), 3)
        self.assertEqual(set(opened["content"]["quick_partition_practice"]), {"values", "instructions"})
        self.assertNotIn("question_answer", opened["content"])
        self.assertNotIn("question_explanation", opened["content"])
        self.assertEqual(opened["content"]["question_options"], {})
        await self.req(f"attempts/{attempt_id}/submit", self.cmd(run, answer="1"), 422)
        first, second, third = content["question_answer"].split(",")
        wrong = ",".join((str(int(first) + 1), second, str(int(third) + 1)))
        submitted = await self.req(f"attempts/{attempt_id}/submit", self.cmd(run, answer=wrong))
        self.assertFalse(submitted["receipt"]["correct"])
        self.assertTrue(submitted["can_retry_practice"])
        self.assertEqual(submitted["diagnosis"]["checkpoint_deviation"], {
            "label": content["answer_fields"][0], "chosen": str(int(first) + 1), "expected": first,
        })
        self.assertIn("从右向左", submitted["diagnosis"]["method"])
        run = submitted["run"]
        self.assertEqual(run["independent_passed"], 0)
        self.assertEqual((await self.req(f"attempts/{attempt_id}/result"))["diagnosis"],
                         submitted["diagnosis"])

        count = self.session.query(ExerciseRecord).count()
        review = await self.req(review_path)
        self.assertEqual(review["receipt"], submitted["receipt"])
        self.assertEqual(review["student_answer"], submitted["diagnosis"]["student_answer_text"])
        self.assertEqual(review["correct_answer"], submitted["diagnosis"]["correct_answer_text"])
        self.assertEqual(review["content"]["quick_partition_practice"], opened["content"]["quick_partition_practice"])
        self.assertEqual(self.session.query(ExerciseRecord).count(), count)
        self.assertEqual((await self.req(f"runs/{run['id']}"))["current_activity_id"], run["current_activity_id"])
        preview_id = str(uuid4())
        context = dict(course_id=10, run_id=run["id"], attempt_id=attempt_id)
        preview = await self.req("workspace/conversation", dict(
            **context, request_id=preview_id, message="给我一道检查点变式。",
        ))
        self.assertEqual(preview["turn"]["evidence"]["method"], "quick_partition")
        issue = checkpoint_issue(content, wrong)
        _, _, expected = checkpoint_preview("quick_partition", issue, f"{attempt_id}:{preview_id}")
        feedback = await self.req("workspace/conversation", dict(
            **context, request_id=str(uuid4()), message=f"变式选 {expected}", coaching_preview_id=preview_id,
        ))
        self.assertEqual(feedback["turn"]["reply"], "变式答对了。")
        self.assertEqual(self.session.query(ExerciseRecord).count(), count)

        run = await self.req(f"attempts/{attempt_id}/retry-practice", self.cmd(run))
        retry = await self.enter(run)
        self.assertNotEqual(retry["content"]["quick_partition_practice"]["values"],
                            opened["content"]["quick_partition_practice"]["values"])
        run = await self.answer(retry["run"], method="quick_partition")
        seen = {content["variant_id"]}
        for form in ("partition", "partition", "bounds", "bounds"):
            verification = await self.enter(run)
            run = verification["run"]
            current = next(row for row in run["activities"] if row["id"] == run["current_activity_id"])
            self.assertEqual(current["mode"], "independent_check")
            await self.req(f"activities/{current['id']}/review", status=409)
            await self.req(review_path, status=409)
            self.assertNotIn("quick_partition_practice", verification["content"])
            self.assertNotIn("question_answer", verification["content"])
            self.assertNotIn("question_explanation", verification["content"])
            info = verification["content"]["quick_partition_verification"]
            self.assertEqual(info["form"], form)
            attempt = self.session.get(LearningAttempt, current["attempt"]["id"])
            question = self.session.get(LearningResource, attempt.resource_id).content
            variant_id = question["variant_id"]
            self.assertNotIn(variant_id, seen)
            seen.add(variant_id)
            if form == "partition":
                self.assertEqual(len(verification["content"]["answer_fields"]), len(info["values"]) + 1)
                self.assertNotIn("reasons", info)
                if run["quick_partition_checks"]["checks"][0]["first_pass"] is None:
                    values = question["question_answer"].split(",")
                    values[-1] = str((int(values[-1]) + 1) % len(info["values"]))
                    result = await self.req(f"attempts/{attempt.id}/submit", self.cmd(run, answer=",".join(values)))
                    self.assertFalse(result["receipt"]["correct"])
                    self.assertEqual(result["diagnosis"]["quick_verification_review"]["missing"], "枢轴归位下标")
                    reading = result["diagnosis"]["reading_review"]
                    self.assertIn(":example:", reading["focus_id"])
                    material = self.session.get(LearningActivity, reading["activity_id"])
                    self.assertEqual((material.mode, material.status, material.run_id), ("learn", "completed", run["id"]))
                    run = result["run"]
                    self.assertEqual(run["independent_passed"], 0)
                    continue
            else:
                self.assertEqual(info["values"][0], info["values"][-1])
                self.assertEqual(len(info["reasons"]), 3)
                if run["quick_partition_checks"]["checks"][1]["first_pass"] is None:
                    await self.req(f"attempts/{attempt.id}/submit", self.cmd(run, answer="0,9"), 422)
                    _, reason = question["question_answer"].split(",")
                    wrong = f"{len(info['values']) - 1},{reason}"
                    result = await self.req(f"attempts/{attempt.id}/submit", self.cmd(run, answer=wrong))
                    self.assertFalse(result["receipt"]["correct"])
                    self.assertEqual(result["diagnosis"]["quick_verification_review"]["missing"], "首次停位下标")
                    run = result["run"]
                    self.assertEqual(run["independent_passed"], 1)
                    continue
            run = await self.answer(run, method="quick_partition")
        self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))
        self.assertEqual((await self.req(review_path))["kind"], "answer")
        report = run["quick_partition_checks"]
        self.assertEqual([(item["passed"], item["first_pass"]) for item in report["checks"]],
                         [(True, False), (True, False)])
        self.assertEqual(report["retest"]["status"], "scheduled")
        card = next(item for item in self.session.query(ReviewItem).all()
                    if (item.card_meta or {}).get("verification_run_id") == run["id"])
        path = f"http://test/api/review/{card.id}/recall"
        self.assertEqual((await self.client.post(f"{path}/enter")).status_code, 409)
        from app.services.consolidation_service import _utcnow
        card.due_date = _utcnow()
        self.session.commit()
        entered = await self.client.post(f"{path}/enter")
        self.assertEqual(entered.status_code, 200, entered.text)
        question = entered.json()
        self.assertIn("枢轴归位下标", question["answer_fields"])
        self.assertEqual(question["focus"], {"requested": "完整推演一次划分", "actual": "完整推演一次划分", "matched": True})
        self.assertEqual(question, (await self.client.post(f"{path}/enter")).json())
        due = (await self.client.get("http://test/api/review/due")).json()
        public = next(item["card_meta"] for item in due["items"] if item["id"] == card.id)
        self.assertEqual(public["preferred_label"], "完整推演一次划分")
        self.assertNotIn("active", public)
        self.assertEqual((await self.client.post(f"http://test/api/review/{card.id}/grade", json={"rating": "good"})).status_code, 409)
        invalid = await self.client.post(f"{path}/submit", json={"attempt_id": question["attempt_id"], "answer": "A"})
        self.assertEqual(invalid.status_code, 422)
        self.session.refresh(card)
        active = card.card_meta["active"]["content"]
        self.assertNotIn(active["variant_id"], seen)
        submitted = await self.client.post(f"{path}/submit", json={
            "attempt_id": question["attempt_id"], "answer": active["question_answer"],
        })
        self.assertEqual(submitted.status_code, 200, submitted.text)
        self.assertTrue(submitted.json()["correct"])
        self.assertEqual(submitted.json()["focus"], question["focus"])
        refreshed = await self.req(f"runs/{run['id']}")
        self.assertEqual(refreshed["quick_partition_checks"]["retest"]["status"], "passed")

    async def test_fine_method_rules_can_complete(self):
        self.load_textbook_snapshot()
        for goal, method in (
            ("复习栈的应用那一小节，主要看括号匹配", "bracket_match"),
            ("我想练快速排序的第一次划分", "quick_partition"),
            ("完全二叉树的编号和结点数我总搞混，带我算几遍", "binary_number"),
            ("带我练 Prim 最小生成树", "prim"),
            ("带我练希尔排序", "shell_sort"),
            ("带我练折半插入排序", "binary_insert"),
            ("用 Floyd 每一轮更新距离矩阵", "floyd_each"),
        ):
            with self.subTest(goal=goal):
                session = await self.confirm(await self.goal(goal))
                self.assertEqual(session["confirmed"]["plan"]["method"], method)
                step = (await self.route(session))["next_step"]
                run = await self.adopt(await self.req("runs", self.create_body(session, step)))
                while run["current_activity_id"]:
                    entered = await self.enter(run)
                    run = entered["run"]
                    if entered["content"].get("body"):
                        run = await self.ack(run)
                    else:
                        run = await self.answer(run, method=method)
                self.assertEqual((run["phase"], run["independent_passed"]), ("verified", 2))

    async def test_floyd_and_linked_joint_goal_keep_same_rule_after_failed_check(self):
        self.load_textbook_snapshot()
        for goal, method, phrases in (
            ("我要练会用 Floyd 更新各点间的距离矩阵", "floyd", ("A 这一轮", "全部三轮")),
            ("我想练 2.4 双链表插入和删除后的前驱、后继", "doubly_links", ("插到", "删除", "prev", "next")),
        ):
            with self.subTest(method=method):
                session = await self.confirm(await self.goal(goal))
                step = (await self.route(session))["next_step"]
                self.assertIsNotNone(step)
                run = await self.adopt(await self.req("runs", self.create_body(session, step)))
                seen, failed = set(), False
                while run["current_activity_id"]:
                    activity = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
                    entered = await self.enter(run)
                    run = entered["run"]
                    if activity["mode"] == "learn":
                        run = await self.ack(run)
                        continue
                    attempt_id = next(item["attempt"]["id"] for item in run["activities"]
                                      if item["id"] == activity["id"])
                    attempt = self.session.get(LearningAttempt, attempt_id)
                    resource = self.session.get(LearningResource, attempt.resource_id)
                    for phrase in phrases:
                        self.assertIn(phrase, resource.content["question_description"])
                    signature = resource.content["variant_id"]
                    self.assertNotIn(signature, seen)
                    seen.add(signature)
                    wrong = activity["mode"] == "independent_check" and not failed
                    failed = failed or wrong
                    run = await self.answer(run, wrong=wrong, method=method)
                self.assertEqual((run["phase"], run["independent_passed"], len(seen)), ("verified", 2, 4))

    async def test_textbook_snapshot_chapters_sections_and_algorithms(self):
        self.load_textbook_snapshot()

        for text, section_prefix, expected_steps, method in (
            ("带我复习串、数组和广义表这一整章", "4.", 3, ""),
            ("带我复习查找这一整章", "7.", 5, ""),
            ("我想复习 5.7 并查集", "5.7 ", 1, ""),
            ("带我复习 8.2 插入排序", "8.2 ", 1, ""),
            ("带我复习二叉树这一小节", "5.2 ", 1, ""),
            ("带我复习归并排序算法", "8.5 ", 1, ""),
            ("带我复习 DFS 算法", "6.3 ", 1, "dfs"),
            ("带我复习 Dijkstra 算法", "6.5 ", 1, "dijkstra"),
        ):
            with self.subTest(goal=text):
                draft = await self.goal(text)
                if text == "带我复习二叉树这一小节":
                    options = draft["plan"]["scope"]["options"]
                    self.assertEqual([row["name"].split()[0] for row in options], ["5.2"])
                    session = await self.confirm(draft, option_uid=options[0]["uid"])
                else:
                    session = await self.confirm(draft)
                route = await self.route(session)
                self.assertEqual(len(route["steps"]), expected_steps)
                self.assertTrue(all(step["title"].startswith(section_prefix) for step in route["steps"]))
                if method:
                    self.assertIsNone(route["next_step"])
                    self.assertIn("暂无匹配练习和独立验证", " ".join(route["gaps"]))
                    session = await self.confirm(await self.goal(text), accept_reading_only=True)
                    route = await self.route(session)
                for _ in range(expected_steps):
                    step = route["next_step"]
                    self.assertIsNotNone(step, route["gaps"])
                    run = await self.adopt(await self.req("runs", self.create_body(session, step, minutes=1)))
                    if not method:
                        run = await self.req(f"runs/{run['id']}/commands", self.cmd(run, action="pause"))
                        self.assertEqual((await self.route(session))["next_step"]["run_id"], run["id"])
                        run = await self.req(f"runs/{run['id']}/commands", self.cmd(run, action="resume"))
                    for activity in run["activities"]:
                        entered = await self.enter(run)
                        run = (await self.ack(entered["run"]) if activity["mode"] == "learn"
                               else await self.answer(entered["run"], method=""))
                    self.assertEqual((run["status"], run["phase"], run["independent_passed"]),
                                     ("completed", "learned", 0) if method else ("completed", "verified", 2))
                    route = await self.route(session)
                self.assertIsNone(route["next_step"])
                self.assertTrue(all(step["state"] == "done" for step in route["steps"]))
