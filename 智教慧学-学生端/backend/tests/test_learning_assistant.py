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
            if any(o["tool"] == "submitted_probe" for o in payload["observations"]):
                return dict(success=True, decision=dict(kind="tool", tool="resolve_learning_target", arguments=dict(course_id=10, node_uid="s63")))
            content = json.dumps(observations[0]["result"], ensure_ascii=False)
            challenge = "discovery" if "漏记" in content else "queue_state"
            return dict(success=True, decision=dict(kind="tool", tool="simulate_example", arguments=dict(
                algorithm="bfs", edges=[["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]],
                start="A", mode="practice", challenge=challenge)))
        return dict(success=True, decision=dict(kind="finish", action_id=payload["actions"][0]["id"] if payload["actions"] else None,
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

    async def test_probe_followup_uses_rule_result_and_does_not_reoffer_probe(self):
        await self.setup_scope()
        from app.models.document_chunk import DocumentChunkRow
        from pathlib import Path
        textbook = (Path(__file__).resolve().parents[2] / "corpus/数据结构教材.md").read_text(encoding="utf-8")
        content = textbook.split("### 6.3 图的遍历", 1)[1].split("\n### ", 1)[0]
        async with self.sessions() as db:
            db.add(DocumentChunkRow(id=9901, kg_graph_id=20, is_public=True, chunk_text=content,
                chunk_metadata=dict(source="合成教材.md", chapter_path="6.3 图的遍历")))
            await db.commit()
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=self.scripted_selector):
            original = await self.ask()
        replies = []
        for prediction, correct in (("是", False), ("否", True)):
            receipt = await self.post(f"/learning/assistant/turns/{original['id']}/probe", dict(
                request_id=str(uuid4()), action_id=original["actions"][0]["id"], prediction=prediction))
            with patch.object(PlanningClient, "choose_learning_tool", side_effect=self.scripted_selector) as model:
                result = await self.ask(previous_probe=receipt["id"])
            self.assertEqual(result["status"], "completed", result)
            self.assertFalse(any(a["kind"] == "probe" for a in result["actions"]))
            first = model.call_args_list[0].args[0]
            self.assertNotIn("simulate_example", [tool["name"] for tool in first["tools"]])
            self.assertEqual(first["observations"][0]["result"]["correct"], correct)
            replies.append(result["message"])
        self.assertNotEqual(*replies)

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

    async def budget_selector(self, payload):
        step = payload["context"]["step"]
        if step < 3:
            return await self.scripted_selector(payload)
        if step == 3:
            return dict(success=True, decision=dict(kind="tool", tool="find_exercise",
                arguments=dict(section_code="6.3", method="bfs")))
        self.assertTrue(payload["context"]["finalize_only"])
        self.assertEqual(payload["tools"], [])
        # 即使旧服务未遵守收尾协议，也不能执行第四个新工具。
        return dict(success=True, decision=dict(kind="tool", tool="find_reference", arguments=dict(query="BFS")))

    async def test_budget_closure_retains_checked_probe_and_no_fourth_tool(self):
        await self.setup_scope()
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=self.budget_selector) as model:
            turn = await self.ask()
        self.assertEqual(model.await_count, 4)
        self.assertEqual(turn["status"], "completed", turn)
        self.assertEqual(turn["close_reason"], "model_budget")
        self.assertEqual(turn["tool_calls"], 3)
        self.assertEqual(turn["actions"][0]["kind"], "probe")
        self.assertTrue(turn["gaps"])
        self.assertFalse(any(t["tool"] == "find_reference" for t in turn["trace"]))
        self.assertEqual(turn, await self.get(f"/learning/assistant/turns/{turn['id']}"))
        feedback = await self.post(f"/learning/assistant/turns/{turn['id']}/probe", dict(
            request_id=str(uuid4()), action_id=turn["actions"][0]["id"], prediction="否"))
        self.assertTrue(feedback["feedback"]["correct"])
        self.assertFalse(feedback["counted"])
        async with self.sessions() as db:
            saved = await db.get(LearningReceipt, (101, turn["id"]))
            self.assertEqual(saved.effects["agent"], "not_applicable")

    async def test_summary_timeout_retains_action_but_not_authority_failure(self):
        from fastapi import HTTPException
        await self.setup_scope()
        async def selector(payload):
            if payload["context"]["step"] == 4:
                raise HTTPException(503, "隔离整理超时")
            return await self.budget_selector(payload)
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=selector):
            turn = await self.ask()
        self.assertEqual(turn["status"], "completed", turn)
        self.assertEqual(turn["close_reason"], "summary_unavailable")
        async def unauthorized(payload):
            if payload["context"]["step"] == 4:
                raise HTTPException(401, "隔离鉴权失败")
            return await self.budget_selector(payload)
        with patch.object(PlanningClient, "choose_learning_tool", side_effect=unauthorized):
            failed = await self.ask()
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["actions"], [])

    async def test_wall_timeout_revalidates_and_preserves_already_saved_probe(self):
        import asyncio
        await self.setup_scope()
        async def delayed(payload):
            if payload["context"]["step"] == 3:
                await asyncio.sleep(20)
            return await self.scripted_selector(payload)
        # 保留前两步的执行时间；最终整理模拟被总时限取消。
        with patch("app.services.learning_assistant_service.TURN_TIMEOUT", 10), \
             patch("app.services.learning_assistant_service.FINAL_TIME_RESERVE", -100), \
             patch.object(PlanningClient, "choose_learning_tool", side_effect=delayed):
            turn = await self.ask()
        self.assertEqual(turn["status"], "completed", turn)
        self.assertEqual(turn["close_reason"], "time_budget")
        self.assertEqual(turn["actions"][0]["kind"], "probe")

    async def test_real_adapter_preserves_authority_failure_instead_of_503(self):
        import httpx
        from fastapi import HTTPException
        for status in (401, 403):
            with patch.object(settings, "PLANNING_AGENT_URL", "http://synthetic.invalid"), \
                 patch("app.services.planning_client.httpx.AsyncClient") as factory:
                client = factory.return_value.__aenter__.return_value
                client.post = AsyncMock(return_value=httpx.Response(status, json=dict(detail="合成委托失败")))
                with self.assertRaises(HTTPException) as error:
                    await PlanningClient().choose_learning_tool(dict(context=dict(student_id="101")))
                self.assertEqual(error.exception.status_code, status)
                self.assertEqual(client.post.await_count, 1)

    async def test_fallback_rejects_changed_graph_and_revoked_personalization(self):
        await self.setup_scope()
        for revoke in (False, True):
            async def selector(payload):
                if payload["context"]["step"] == 4:
                    if revoke:
                        async with self.sessions() as db:
                            db.add(UserPreference(stu_id=101, personalization=False))
                            await db.commit()
                    else:
                        return dict(success=False, error=dict(code="FINALIZATION_REQUIRED"))
                return await self.budget_selector(payload)
            from app.services.learning_assistant_service import bind_scope as real_bind
            async def binding(*args):
                value = await real_bind(*args)
                # 只在收尾复核时改变图谱，不能消费先前候选。
                if not revoke and model.await_count >= 4:
                    value["graph_version"] = "changed"
                return value
            with patch.object(PlanningClient, "choose_learning_tool", side_effect=selector) as model, \
                 patch("app.services.learning_assistant_service.bind_scope", side_effect=binding):
                turn = await self.ask()
            self.assertEqual(turn["status"], "failed", turn)
            self.assertEqual(turn["actions"], [])
