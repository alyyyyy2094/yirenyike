"""AgentArts 代理和入站适配共用原 FastAPI 工作台的端到端测试。"""
from datetime import timedelta
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agentarts_entrypoint import app as cloud_app
from app.core.agentarts_workspace import WORKSPACE_AUDIENCE
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.main import app
from app.models import Course, KgGraph, Student


class WorkspacePortTests(unittest.IsolatedAsyncioTestCase):
    def test_only_workspace_proxy_is_registered(self):
        paths = {route.path for route in app.routes if "/agentarts/" in getattr(route, "path", "")}
        self.assertEqual(paths, {"/api/agentarts/workspace/runtime/{path:path}"})

    def test_workspace_session_prefix_is_configurable(self):
        from app.core.agentarts_workspace import workspace_session
        self.assertEqual(workspace_session(7), "workspace-exec1-u7")
        with patch.object(settings, "AGENTARTS_WORKSPACE_SESSION_PREFIX", "workspace-exec2-u"):
            self.assertEqual(workspace_session(7), "workspace-exec2-u7")

    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        self.sessions = sessions
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="合成甲"),
                Student(stu_id=102, stu_name="合成乙"),
                KgGraph(id=20, graph_name="fixture", original_filename="fixture.txt",
                        status="completed", is_public=True),
                Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
            ])
            await db.commit()

        async def test_db():
            async with sessions() as db:
                yield db

        app.dependency_overrides[get_db] = test_db
        self.addCleanup(app.dependency_overrides.pop, get_db)
        self.enterContext(patch.multiple(
            settings,
            AGENTARTS_DEMO_ENABLED=True,
            AGENTARTS_WORKSPACE_INVOKE_URL="https://runtime.example/invocations",
            AGENTARTS_WORKSPACE_API_KEY=SecretStr("cloud-key"),
            TEACHING_RUNTIME_INLINE_RUN=True,
            TEACHING_RUNTIME_FOLLOW_TIMEOUT_SECONDS=1,
        ))

        async_client = httpx.AsyncClient
        self.client = async_client(transport=httpx.ASGITransport(app=app), base_url="http://backend")
        self.addAsyncCleanup(self.client.aclose)
        self.cloud = async_client(transport=httpx.ASGITransport(app=cloud_app), base_url="http://cloud")
        self.addAsyncCleanup(self.cloud.aclose)
        self.agentarts_requests = []

        async def cloud_call(request):
            assert request.url.host == "runtime.example" and request.url.path == "/invocations"
            assert request.headers["Authorization"] == "Bearer cloud-key"
            self.agentarts_requests.append(request.headers["X-Hw-Agentarts-Session-Id"])
            with patch.object(settings, "AGENTARTS_WORKSPACE_RUNTIME", True):
                return await httpx.ASGITransport(app=cloud_app).handle_async_request(request)

        def upstream_client(**kwargs):
            return async_client(transport=httpx.MockTransport(cloud_call), **kwargs)

        self.enterContext(patch("app.api.agentarts_workspace.httpx.AsyncClient", upstream_client))
        self.prefix = "/api/agentarts/workspace/runtime"
        self.auth = self.authorization(101)

    @staticmethod
    def authorization(student):
        token = create_access_token({"sub": str(student), "user_type": "student"})
        return {"Authorization": f"Bearer {token}"}

    async def test_native_conversation_wait_event_stream_and_cross_account(self):
        conversation = await self.client.post(
            f"{self.prefix}/conversations", headers=self.auth, json={"course_id": 10},
        )
        self.assertEqual(conversation.status_code, 200, conversation.text)
        conversation_id = conversation.json()["id"]
        created = await self.client.post(f"{self.prefix}/turns", headers=self.auth, json={
            "course_id": 10, "conversation_id": conversation_id,
            "request_id": "cloud-wait", "message": "图遍历的资料",
            "command": {"kind": "find_reference", "arguments": {}},
        })
        self.assertEqual(created.status_code, 200, created.text)
        turn_id = created.json()["turn_id"]
        snapshot_path = f"{self.prefix}/turns/{turn_id}"
        snapshot = (await self.client.get(snapshot_path, headers=self.auth)).json()
        self.assertEqual(snapshot["status"], "waiting")

        trace = await self.client.get(snapshot_path + "/trace", headers=self.auth)
        self.assertEqual(trace.status_code, 200, trace.text)
        self.assertEqual(trace.json()["accepted_site"], "agentarts")
        self.assertEqual(trace.json()["steps"][0]["site"], "agentarts")
        self.assertNotIn("图遍历的资料", trace.text)
        self.assertEqual((await self.client.get(
            snapshot_path + "/trace", headers=self.authorization(102))).status_code, 404)
        events = await self.client.get(
            f"{snapshot_path}/events?after_seq=0&follow=true",
            headers={**self.auth, "Accept": "text/event-stream"},
        )
        self.assertEqual(events.status_code, 200, events.text)
        self.assertTrue(events.headers["Content-Type"].startswith("text/event-stream"))
        self.assertIn("event: turn_accepted", events.text)
        self.assertIn("id: ", events.text)

        resume = await self.client.post(
            f"{self.prefix}/waits/{snapshot['wait']['wait_id']}/resume",
            headers=self.auth,
            json={"request_id": "cloud-resume", "answer": "BFS", "expected_revision": snapshot["revision"]},
        )
        self.assertEqual(resume.status_code, 200, resume.text)
        resumed_path = f"{self.prefix}/turns/{resume.json()['turn_id']}"
        finished = await self.client.get(resumed_path, headers=self.auth)
        self.assertEqual(finished.json()["status"], "finished")
        audit = (await self.client.get(resumed_path + "/trace", headers=self.auth)).json()
        self.assertEqual(audit["accepted_site"], "agentarts")
        self.assertEqual(audit["steps"][0]["site"], "agentarts")
        local = await self.client.get(resumed_path.replace("/agentarts/", "/learning/"), headers=self.auth)
        self.assertEqual(finished.json(), local.json())
        foreign = await self.client.get(resumed_path, headers=self.authorization(102))
        self.assertEqual(foreign.status_code, 404, foreign.text)
        self.assertEqual(self.agentarts_requests[-1], "workspace-exec1-u102")

    async def test_prerequisite_probe_wait_resume_through_agentarts(self):
        from app.models.learning_run import LearningPreviewExposure
        from app.models.teaching_runtime import LearningTurn
        from app.services.teaching_runtime.p4 import course_checkpoints
        from app.services.teaching_runtime.p4.roles import RolesMixin

        question = course_checkpoints.select_question("section:3.3", "", "probe", set())
        self.assertIsNotNone(question)
        gap = {
            "schema_version": "prerequisite-gap.v1",
            "status": "ok",
            "message": "",
            "current": {
                "node_uid": "uid-bfs", "node_name": "广度优先搜索",
                "section_uid": "uid-6.3", "focus": "fifo",
            },
            "gaps": [{
                "node_uid": "uid-fifo", "node_name": "先进先出", "depth": 2,
                "mastery": {"degree": 2.33, "answered": 3, "status": "weak"},
                "evidence": {"text": "先进先出 FIFO"},
                "why": {"available": True, "text": "先进先出 FIFO"},
                "where": {"available": False, "text": ""},
                "what_if_missing": {"available": True, "text": "只看入队顺序会先出 D。"},
                "probe": {"available": True, "topic_key": "section:3.3", "section_code": "3.3",
                          "kind": "queue_fifo", "question_hint": "判断队列顺序。"},
            }],
            "decision": {
                "recommended": "probe_prerequisite", "reason": "测试",
                "current_action": "keep_current", "fallback": "继续当前补练。",
                "node_uid": "uid-fifo", "node_name": "先进先出",
            },
            "writes_mastery": False,
        }
        report = SimpleNamespace(model_dump=lambda mode="json": {
            "status": "resolved", "section_name": "6.3 图的遍历",
            "recent_errors": [], "stuck_points": [], "mistake_patterns": [],
        })
        from app.services.kg_knowledge_pack_pure import empty_knowledge_pack
        with patch.multiple(
            settings,
            TEACHING_RUNTIME_TEACHING_ENABLED=True,
            TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS="on",
            TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED=False,
            TEACHING_RUNTIME_CANARY_PERCENT=100,
        ), patch.object(
            RolesMixin, "_resolve_node_context",
            new=AsyncMock(return_value=("uid-bfs", "uid-6.3")),
        ), patch(
            "app.services.learning_section_service.LearningSectionService.diagnose",
            new=AsyncMock(return_value=report),
        ), patch(
            "app.services.kg_knowledge_pack.KnowledgePackService.build_with_gap",
            new=AsyncMock(return_value=(empty_knowledge_pack(10), gap)),
        ), patch(
            "app.services.prerequisite_probe.select_probe",
            new=lambda *args, **kwargs: question,
        ):
            conversation = await self.client.post(
                f"{self.prefix}/conversations", headers=self.auth, json={"course_id": 10},
            )
            self.assertEqual(conversation.status_code, 200, conversation.text)
            created = await self.client.post(
                f"{self.prefix}/turns", headers=self.auth, json={
                    "course_id": 10, "conversation_id": conversation.json()["id"],
                    "request_id": "cloud-prereq-diagnose",
                    "message": "我 BFS 广度优先搜索第 3 步队首搞反了，是不是前面没学好、前置的知识没掌握？",
                    "capability": "diagnose",
                    "command": {"kind": "auto", "arguments": {}},
                },
            )
            self.assertEqual(created.status_code, 200, created.text)
            turn_id = created.json()["turn_id"]
            snapshot_path = f"{self.prefix}/turns/{turn_id}"
            snapshot = (await self.client.get(snapshot_path, headers=self.auth)).json()
            self.assertEqual(snapshot["status"], "waiting")
            self.assertTrue(snapshot["wait"]["binding"]["prerequisite_probe"])
            self.assertNotIn('"key"', json.dumps(snapshot["wait"], ensure_ascii=False))
            artifact = next(
                item for item in snapshot["artifacts"] if item["type"] == "diagnosis_report")
            self.assertTrue(artifact["data"].get("probe_issued"))
            self.assertEqual(
                artifact["data"]["prerequisite_gap"]["decision"]["recommended"],
                "probe_prerequisite",
            )
            trace = await self.client.get(snapshot_path + "/trace", headers=self.auth)
            self.assertEqual(trace.json()["accepted_site"], "agentarts")
            events = await self.client.get(
                f"{snapshot_path}/events?after_seq=0&follow=true",
                headers={**self.auth, "Accept": "text/event-stream"},
            )
            self.assertEqual(events.status_code, 200, events.text)
            self.assertIn("prerequisite_gap", events.text)

            async with self.sessions() as db:
                row = await db.get(LearningTurn, turn_id)
                key = row.wait_payload["prerequisite_probe"]["question"]["key"]
                exposure = (await db.execute(select(LearningPreviewExposure).where(
                    LearningPreviewExposure.source_id == f"probe:{turn_id}",
                ))).scalars().first()
                self.assertIsNotNone(exposure)
                self.assertEqual(exposure.source_kind, "runtime_preview")
                self.assertEqual(exposure.variant_signature, question.shape)
            self.assertEqual(snapshot["wait"]["prompt"], question.prompt())

            resume = await self.client.post(
                f"{self.prefix}/waits/{snapshot['wait']['wait_id']}/resume",
                headers=self.auth,
                json={"request_id": "cloud-prereq-resume", "selected_option": key,
                      "answer_kind": "choice"},
            )
            self.assertEqual(resume.status_code, 200, resume.text)
            resumed_path = f"{self.prefix}/turns/{resume.json()['turn_id']}"
            finished = (await self.client.get(resumed_path, headers=self.auth)).json()
            self.assertEqual(finished["status"], "finished")
            feedback = next(
                item for item in finished["artifacts"] if item["type"] == "practice_feedback")
            self.assertEqual(feedback["data"]["branch"], "return_to_current")
            self.assertTrue(feedback["data"]["correct"])
            self.assertFalse(feedback["data"]["recorded_grade"])
            resumed_trace = (
                await self.client.get(resumed_path + "/trace", headers=self.auth)
            ).json()
            self.assertEqual(resumed_trace["accepted_site"], "agentarts")
            self.assertEqual(resumed_trace["steps"][0]["site"], "agentarts")

    async def test_cloud_scope_and_short_lived_credential(self):
        health = await self.cloud.get("/ping")
        self.assertEqual(health.json(), {"status": "Healthy"})
        token = create_access_token(
            {"sub": "101", "user_type": "student", "aud": WORKSPACE_AUDIENCE},
            expires_delta=timedelta(seconds=-1),
        )
        invoke = {"method": "GET", "path": "capabilities", "credential": token}
        expired = await self.cloud.post("/invocations", json=invoke)
        self.assertEqual(expired.status_code, 401)
        invoke["credential"] = self.auth["Authorization"].split()[1]
        direct = await self.cloud.post("/invocations", json=invoke)
        self.assertEqual(direct.status_code, 401)
        outside = await self.cloud.get("/api/learning/workspace/runtime/capabilities", headers=self.auth)
        self.assertEqual(outside.status_code, 404)
        rejected = await self.cloud.post("/invocations", json={**invoke, "path": "../auth/login"})
        self.assertEqual(rejected.status_code, 400)
        self.assertNotIn(invoke["credential"], rejected.text)

    async def test_switch_and_configuration_fail_without_calling_runtime(self):
        path = f"{self.prefix}/capabilities"
        with patch.object(settings, "AGENTARTS_DEMO_ENABLED", False):
            self.assertEqual((await self.client.get(path, headers=self.auth)).status_code, 404)
        with patch.object(settings, "AGENTARTS_WORKSPACE_INVOKE_URL", ""):
            self.assertEqual((await self.client.get(path, headers=self.auth)).status_code, 503)
        self.assertEqual(self.agentarts_requests, [])

    async def test_recovery_checks_owner_signature_account_and_lease(self):
        from app.models.teaching_runtime import LearningTurn
        from app.services import agentarts_recovery as recovery
        from app.services.teaching_runtime.p3 import TeachingRuntime

        with patch.object(settings, "TEACHING_RUNTIME_INLINE_RUN", False), patch("app.api.teaching_runtime._spawn"):
            async def submit(prefix, key):
                result = await self.client.post(prefix + "/turns", headers=self.auth, json={
                    "course_id": 10, "request_id": key, "message": "图遍历的资料",
                    "command": {"kind": "find_reference", "arguments": {}},
                })
                self.assertEqual(result.status_code, 200, result.text)
                return result.json()["turn_id"]
            cloud_id = await submit(self.prefix, "cloud-recovery")
        async with self.sessions() as db:
            turn = await db.get(LearningTurn, cloud_id)
            turn.created_at -= timedelta(seconds=20)
            await db.commit()
            ecs = TeachingRuntime(db)
            self.assertNotIn(cloud_id, await ecs.recoverable_turns())
            self.assertFalse(await ecs.claim_turn(cloud_id, owner="ecs"))

        self.assertEqual((await self.client.post(self.prefix + "/_recover", headers=self.auth)).status_code, 404)
        async def recover(student, audience):
            token = create_access_token({"sub": str(student), "aud": audience, "kind": "turn", "job_id": cloud_id})
            return await self.cloud.post("/invocations", json={
                "method": "POST", "path": "_recover", "credential": token,
            })
        with patch.object(settings, "AGENTARTS_WORKSPACE_RUNTIME", True), patch.object(
                recovery, "async_session", self.sessions):
            self.assertEqual((await recover(101, WORKSPACE_AUDIENCE)).status_code, 401)
            self.assertFalse((await recover(102, recovery.AUDIENCE)).json()["handled"])
            self.assertTrue((await recover(101, recovery.AUDIENCE)).json()["handled"])
            self.assertFalse((await recover(101, recovery.AUDIENCE)).json()["handled"])
        trace = (await self.client.get(self.prefix + "/turns/" + cloud_id + "/trace", headers=self.auth)).json()
        self.assertEqual(trace["status"], "waiting")
        self.assertEqual(trace["steps"][0]["detail"], "恢复执行")
        self.assertEqual({item["site"] for item in trace["steps"]}, {"agentarts"})

    async def test_legacy_and_resident_turns_are_never_claimed_by_cloud(self):
        from app.models.teaching_runtime import LearningTurn
        from app.services.teaching_runtime.p3 import TeachingRuntime

        with patch.object(settings, "TEACHING_RUNTIME_INLINE_RUN", False), patch("app.api.teaching_runtime._spawn"):
            response = await self.client.post("/api/learning/workspace/runtime/turns", headers=self.auth, json={
                "course_id": 10, "request_id": "ecs-original", "message": "图遍历的资料",
                "command": {"kind": "find_reference", "arguments": {}},
            })
        key = response.json()["turn_id"]
        async with self.sessions() as db:
            turn = await db.get(LearningTurn, key)
            self.assertEqual(turn.execution_site, "ecs")
            for origin in ("ecs", None):
                turn.execution_site = origin
                await db.commit()
                runtime = TeachingRuntime(db)
                with patch.object(settings, "AGENTARTS_WORKSPACE_RUNTIME", True):
                    self.assertNotIn(key, await runtime.recoverable_turns())
                    self.assertFalse(await runtime.claim_turn(key, owner="cloud"))
                self.assertIn(key, await runtime.recoverable_turns())
        trace = (await self.client.get(self.prefix + "/turns/" + key + "/trace", headers=self.auth)).json()
        self.assertIsNone(trace["accepted_site"])
        self.assertEqual(trace["steps"], [])

    async def test_cloud_agent_call_cannot_use_resident_url_or_leak_body(self):
        from app.core.execution_site import trace_dispatch
        from app.services import planning_client

        async def respond(request):
            self.assertEqual(str(request.url), "http://127.0.0.1:8081/route-capability")
            return httpx.Response(200, json={"capability": "task", "route_path": "model", "message": "敏感回答"})

        async with type(self.client)(transport=httpx.MockTransport(respond)) as client:
            with patch.object(planning_client, "_shared_client", client), patch.multiple(
                settings, AGENTARTS_WORKSPACE_RUNTIME=True, PLANNING_AGENT_URL="http://ecs:8081",
            ), trace_dispatch("turn") as audit:
                await planning_client.PlanningClient().route_capability(101, {"message": "敏感输入"})
                self.assertEqual(audit.calls[0]["route_path"], "model")
                self.assertEqual(audit.calls[0]["status"], "returned")
                self.assertNotIn("敏感", str(audit.calls))

    async def test_task_proxy_only_exposes_student_commands(self):
        base = self.prefix + "/actions/"
        for action in ("auth/login", "admin/export", "runs/abc/unknown"):
            self.assertEqual((await self.client.post(base + action, headers=self.auth, json={})).status_code, 404)
        result = await self.client.post(base + "goals/resolve", headers=self.auth, json={})
        self.assertEqual(result.status_code, 422)
