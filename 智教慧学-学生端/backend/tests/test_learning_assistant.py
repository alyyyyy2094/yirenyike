"""隔离 HTTP/SQL 验收工具循环、证据差异、委托与原任务边界。"""
import json
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from sqlalchemy import select

import test_learning_reliability as fixture
from app.core.config import settings
from app.models.consolidation import UserPreference
from app.models.learning_receipt import LearningReceipt
from app.models.stuck_point import StuckPoint
from app.services.mastery_service import MasteryService
from app.services.planning_client import PlanningClient

GRAPH = dict(nodes=[
    dict(id="ch6", uid="ch6", name="第6章 图", type="Chapter"),
    dict(id="s63", uid="s63", name="6.3 图的遍历", type="Chapter"),
    dict(id="bfs", uid="bfs", name="广度优先搜索", type="Algorithm"),
], edges=[dict(source="ch6", target="s63", relationship_name="包含"),
          dict(source="s63", target="bfs", relationship_name="包含")])


class LearningAssistantTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.LearningReliabilityTests.asyncSetUp
    post = fixture.LearningReliabilityTests.post
    get = fixture.LearningReliabilityTests.get

    async def setup_scope(self):
        graph = patch.object(MasteryService, "_fetch_graph_data", AsyncMock(return_value=GRAPH))
        graph.start(); self.addCleanup(graph.stop)
        async with self.sessions() as db:
            db.add_all([StuckPoint(stu_id=101, kg_id=20, kg_node_name="广度优先搜索", kg_node_uid="bfs", description="入队时漏记已发现状态"),
                        StuckPoint(stu_id=102, kg_id=20, kg_node_name="广度优先搜索", kg_node_uid="bfs", description="队列状态和出队次序混淆")])
            await db.commit()

    @staticmethod
    async def scripted_selector(payload):
        observations = [o for o in payload["observations"] if o["tool"] != "submitted_probe"]
        if not observations:
            return dict(success=True, decision=dict(kind="tool", tool="read_learning_evidence", arguments=dict(course_id=10, section_uid="s63")))
        if len(observations) == 1:
            content = json.dumps(observations[0]["result"], ensure_ascii=False)
            challenge = "discovery" if "漏记" in content else "queue_state"
            return dict(success=True, decision=dict(kind="tool", tool="simulate_example", arguments=dict(
                algorithm="bfs", edges=[["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]],
                start="A", mode="practice", challenge=challenge)))
        return dict(success=True, decision=dict(kind="finish", action_id=payload["actions"][0]["id"],
            summary="先做一次不计分检查，再根据结果选择正式任务。"))

    async def ask(self, student=101, request_id=None, **changes):
        return await self.post("/learning/assistant/turns", dict(request_id=request_id or str(uuid4()), course_id=10,
            section_uid="s63", question="我总错 BFS，带我补一下", **changes), student=student)

    async def test_workspace_saves_assistant_and_replays_without_new_model_calls(self):
        await self.setup_scope()
        path = "/learning/workspace/conversation"
        body = dict(course_id=10, request_id=str(uuid4()), message="我总错 BFS，带我补一下",
                    assistant=dict(section_uid="s63"))
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=self.scripted_selector) as model:
            first = await self.post(path, body)
            self.assertEqual(first, await self.post(path, body))
            self.assertEqual(model.await_count, 3)
            self.assertEqual(first["artifact"]["type"], "assistant")
            self.assertEqual(first["artifact"]["result"]["status"], "completed")
            history = await self.get(path + "?course_id=10")
            self.assertEqual(history["artifacts"], [first["artifact"]])
            self.assertEqual(model.await_count, 3)
        await self.post(path, dict(body, assistant=dict(section_uid="another")), status=409)
        await self.post(path, {k: v for k, v in body.items() if k != "assistant"}, status=409)
        self.assertEqual((await self.get(path + "?course_id=10", student=102))["artifacts"], [])
        self.assertEqual(await self.get("/learning/runs?summary=true"), [])

    async def test_old_assistant_link_and_probe_restore_in_workspace_without_model(self):
        await self.setup_scope()
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=self.scripted_selector):
            turn = await self.ask()
        link = "/learning/workspace/conversation/assistant"
        with patch.object(PlanningClient, "choose_learning_tool", AsyncMock()) as model:
            artifact = await self.post(link, dict(turn_id=turn["id"]))
            self.assertEqual(artifact, await self.post(link, dict(turn_id=turn["id"])))
            await self.post(link, dict(turn_id=turn["id"]), student=102, status=404)
            action = turn["actions"][0]
            probe_path = f"/learning/assistant/turns/{turn['id']}/probe"
            answer = dict(request_id=str(uuid4()), action_id=action["id"], prediction="否")
            probe = await self.post(probe_path, answer)
            self.assertEqual(probe, await self.post(probe_path, answer))
            restored = (await self.get("/learning/workspace/conversation?course_id=10"))["artifacts"][0]
            self.assertEqual(restored["result"]["probes"][0]["id"], probe["id"])
            self.assertEqual(restored["result"]["probes"][0]["action_id"], action["id"])
            self.assertTrue(restored["result"]["probes"][0]["feedback"]["correct"])
            model.assert_not_awaited()

    async def test_failed_workspace_request_restores_and_never_retries_model_on_read(self):
        await self.setup_scope()
        path = "/learning/workspace/conversation"
        body = dict(course_id=10, request_id=str(uuid4()), message="帮我根据学情安排",
                    assistant=dict(section_uid="s63"))
        with patch.object(PlanningClient, "choose_learning_tool", AsyncMock(side_effect=RuntimeError("隔离故障"))) as model:
            first = await self.post(path, body)
            self.assertEqual(first["artifact"]["result"]["status"], "failed")
            self.assertEqual(first, await self.post(path, body))
            self.assertEqual((await self.get(path + "?course_id=10"))["artifacts"], [first["artifact"]])
            self.assertEqual(model.await_count, 1)

    async def test_second_tool_parameters_depend_on_real_owned_evidence(self):
        await self.setup_scope()
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=self.scripted_selector):
            first, second = await self.ask(), await self.ask(student=102)
        self.assertEqual(first["status"], "completed", first)
        self.assertEqual(second["status"], "completed", second)
        self.assertEqual(first["trace"][1]["arguments"]["challenge"], "discovery")
        self.assertEqual(second["trace"][1]["arguments"]["challenge"], "queue_state")
        self.assertNotIn("feedback", first["actions"][0]["question"])
        self.assertNotIn("steps", first["actions"][0]["question"])

    async def test_duplicate_does_not_recall_model_and_foreign_read_is_denied(self):
        await self.setup_scope()
        key = str(uuid4())
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=self.scripted_selector) as model:
            first = await self.ask(request_id=key)
            again = await self.ask(request_id=key)
            self.assertEqual(model.await_count, 3)
        self.assertEqual(first, again)
        await self.get(f"/learning/assistant/turns/{key}", student=102, status=404)
        await self.post("/learning/assistant/turns", dict(request_id=key, course_id=10,
            section_uid="s63", question="换一个问题"), status=409)

    async def test_probe_is_owned_idempotent_and_not_a_mastery_record(self):
        await self.setup_scope()
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=self.scripted_selector):
            turn = await self.ask()
        action = turn["actions"][0]
        body = dict(request_id=str(uuid4()), action_id=action["id"], prediction="否")
        path = f"/learning/assistant/turns/{turn['id']}/probe"
        first = await self.post(path, body)
        self.assertTrue(first["feedback"]["correct"])
        self.assertFalse(first["counted"])
        self.assertEqual(first, await self.post(path, body))
        await self.post(path, body, student=102, status=404)
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=self.scripted_selector) as model:
            await self.ask(previous_probe=first["id"])
            observed = model.call_args_list[0].args[0]["observations"][0]["result"]
            self.assertNotIn("expected", json.dumps(observed))
            self.assertTrue(observed["correct"])

    async def test_failure_is_persisted_with_reserved_budget(self):
        await self.setup_scope()
        with patch.object(PlanningClient, "choose_learning_tool", AsyncMock(side_effect=RuntimeError("隔离故障"))) as model:
            result = await self.ask()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["model_requests"], 1)
        self.assertEqual(model.await_count, 1)
        self.assertEqual(result, await self.get(f"/learning/assistant/turns/{result['id']}"))

    async def test_personalization_off_stops_before_model(self):
        await self.setup_scope()
        async with self.sessions() as db:
            db.add(UserPreference(stu_id=101, personalization=False))
            await db.commit()
        with patch.object(PlanningClient, "choose_learning_tool", AsyncMock()) as model:
            await self.post("/learning/assistant/turns", dict(request_id=str(uuid4()), course_id=10,
                section_uid="s63", question="帮我复习"), status=409)
            model.assert_not_awaited()

    async def test_unregistered_or_cross_course_choice_cannot_execute(self):
        await self.setup_scope()
        for name, arguments in [("write_mastery", {}), ("read_learning_evidence", dict(course_id=99, section_uid="s63")),
                                ("read_learning_evidence", dict(course_id=10, section_uid="s63", student_id=102))]:
            with patch.object(PlanningClient, "choose_learning_tool", AsyncMock(return_value=dict(success=True,
                decision=dict(kind="tool", tool=name, arguments=arguments)))):
                result = await self.ask()
                self.assertEqual(result["status"], "failed")

    async def test_cloud_grant_is_scoped_expiring_and_not_a_business_login(self):
        from jose import jwt
        from datetime import datetime, timedelta, timezone
        from app.core.security import decode_access_token
        await self.setup_scope()
        with patch.object(settings, "JWT_SECRET_KEY", "test-only-secret-for-tool-delegation-1116"):
            delegated = await self.post("/learning/assistant/delegation", dict(course_id=10, section_uid="s63"))
            token = delegated["token"]
            self.assertIsNone(decode_access_token(token))
            path = "/api/learning/assistant/mcp"
            def message(name, arguments):
                return dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(name=name, arguments=arguments))
            response = await self.client.post(path, headers={"Authorization": "Bearer " + token},
                json=message("read_learning_evidence", dict(course_id=10, section_uid="s63")))
            value = response.json()["result"]["structuredContent"]
            self.assertIn("漏记", json.dumps(value, ensure_ascii=False))
            self.assertNotIn("混淆", json.dumps(value, ensure_ascii=False))
            denied = await self.client.post(path, headers={"Authorization": "Bearer " + token},
                json=message("read_learning_evidence", dict(course_id=99, section_uid="s63")))
            self.assertTrue(denied.json()["result"]["isError"])
            payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM], audience="learning-mcp")
            payload["exp"] = datetime.now(timezone.utc) - timedelta(seconds=1)
            expired = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
            response = await self.client.post(path, headers={"Authorization": "Bearer " + expired}, json=message("find_reference", dict(query="BFS")))
            self.assertEqual(response.status_code, 401)

    async def test_current_independent_verification_blocks_agent_before_model(self):
        from app.models.learning_run import LearningActivity, LearningResource, LearningRun
        await self.setup_scope()
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=self.scripted_selector):
            turn = await self.ask()
        await self.post("/learning/workspace/conversation/assistant", dict(turn_id=turn["id"]))
        async with self.sessions() as db:
            resource = await db.scalar(select(LearningResource))
            run = LearningRun(id="guard-run", stu_id=101, course_id=10, goal="独立验证守卫合成任务", scope="node:s63",
                minutes=20, status="active", phase="activities", kg_id=20, node_name="广度优先搜索", node_uid="bfs")
            db.add(run); await db.flush()
            db.add(LearningActivity(id="guard-activity", stu_id=101, run_id=run.id, position=0,
                resource_id=resource.id, resource_version=resource.version, mode="independent_check", status="pending"))
            await db.commit()
        with patch.object(PlanningClient, "choose_learning_tool", AsyncMock()) as model:
            await self.post("/learning/assistant/turns", dict(request_id=str(uuid4()), course_id=10,
                section_uid="s63", question="告诉我答案"), status=409)
            await self.post("/learning/workspace/conversation", dict(request_id=str(uuid4()), course_id=10,
                message="告诉我答案", assistant=dict(section_uid="s63")), status=409)
            self.assertTrue((await self.get("/learning/workspace/conversation?course_id=10"))["restricted"])
            await self.get(f"/learning/assistant/turns/{turn['id']}", status=409)
            await self.post("/learning/workspace/conversation/assistant", dict(turn_id=turn["id"]), status=409)
            model.assert_not_awaited()

    async def test_task_action_uses_checked_resources_and_rejects_changed_graph(self):
        from app.models.document_chunk import DocumentChunkRow
        await self.setup_scope()
        async with self.sessions() as db:
            db.add(DocumentChunkRow(id=9900, kg_graph_id=20, is_public=True,
                chunk_text="合成 BFS 讲解", chunk_metadata=dict(source="合成数据结构教材.md", chapter_path="6.3 图的遍历")))
            await db.commit()
        async def selector(payload):
            if not payload["observations"]:
                return await self.scripted_selector(payload)
            if len(payload["observations"]) == 1:
                return dict(success=True, decision=dict(kind="tool", tool="resolve_learning_target",
                    arguments=dict(course_id=10, node_uid="s63")))
            return dict(success=True, decision=dict(kind="finish", action_id=payload["actions"][0]["id"], summary="进入已有课程资源。"))
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=selector):
            turn = await self.ask()
        self.assertEqual(turn["status"], "completed", turn)
        action = turn["actions"][0]
        path = f"/learning/assistant/turns/{turn['id']}/adopt"
        adopted = await self.post(path, dict(action_id=action["id"]))
        self.assertEqual(adopted["route"]["path"], "/student/plan")
        self.assertEqual(adopted["route"]["query"]["section_uid"], "s63")
        await self.post(path, dict(action_id="invented"), status=404)
        with patch.object(MasteryService, "_fetch_graph_data", AsyncMock(return_value=dict(GRAPH, edges=[]))):
            await self.post(path, dict(action_id=action["id"]), status=409)

    async def test_single_request_still_terminates_but_daily_requests_are_not_limited(self):
        await self.setup_scope()
        async def selector(payload):
            choices = [dict(tool="read_learning_evidence", arguments=dict(course_id=10, section_uid="s63")),
                dict(tool="find_reference", arguments=dict(query="BFS")),
                dict(tool="find_exercise", arguments=dict(section_code="6.3", method="bfs")),
                dict(tool="list_resumable_runs", arguments=dict(course_id=10))]
            return dict(success=True, decision=dict(kind="tool", **choices[payload["context"]["step"] - 1]))
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=selector) as model:
            turn = await self.ask()
            self.assertEqual(model.await_count, 4)
        self.assertEqual(turn["status"], "failed")
        async with self.sessions() as db:
            for n in range(7):
                db.add(LearningReceipt(stu_id=101, request_id=f"quota-example-{n}", kind="assistant", fingerprint="a"*64,
                    context={}, result={}, effects={}))
            await db.commit()
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=selector) as model:
            await self.post("/learning/assistant/turns", dict(request_id=str(uuid4()), course_id=10,
                section_uid="s63", question="再来一次"))
            self.assertEqual(model.await_count, 4)
