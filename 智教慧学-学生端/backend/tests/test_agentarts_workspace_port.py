"""AgentArts 代理和入站适配共用原 FastAPI 工作台的端到端测试。"""
from datetime import timedelta
import unittest
from unittest.mock import patch

import httpx
from pydantic import SecretStr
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

    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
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
        local = await self.client.get(resumed_path.replace("/agentarts/", "/learning/"), headers=self.auth)
        self.assertEqual(finished.json(), local.json())
        foreign = await self.client.get(resumed_path, headers=self.authorization(102))
        self.assertEqual(foreign.status_code, 404, foreign.text)
        self.assertEqual(self.agentarts_requests[-1], "workspace-u102")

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
