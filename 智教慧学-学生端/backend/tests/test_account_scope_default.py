# -*- coding: utf-8 -*-
"""AM-10：账号范围应用级默认、公开路径白名单、raw SQL 审计与 worker actor。"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from app.core.account_scope import (
    PUBLIC_PREFIXES,
    account_scope,
    actor_id,
    is_public_path,
)
from app.main import app
from app.services import learning_agent_worker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = BACKEND_ROOT / "app"


class PublicPathTests(unittest.TestCase):
    def test_known_public_paths_are_explicit(self):
        for path in ("/health", "/ready", "/metrics", "/docs", "/openapi.json"):
            self.assertTrue(is_public_path(path), path)
        for path in (
            "/api/auth/login",
            "/api/auth/register/student",
            "/api/learning/assistant/mcp",
            "/api/internal/learning-memory/maintenance/plan",
        ):
            self.assertTrue(is_public_path(path), path)

    def test_data_routes_are_not_public_by_default(self):
        for path in (
            "/api/mistakes/patterns",
            "/api/materials",
            "/api/practice/questions",
            "/api/learning/runs",
            "/api/learning/workspace/runtime/turns",
            "/api/agentarts/workspace/runtime/turns",
            "/api/agentarts/sessions/example",
            "/api/internal/agentarts/workbench/runs",
            "/api/kg/graphs",
            "/api/operation/records",
        ):
            self.assertFalse(is_public_path(path), path)

    def test_public_registry_has_no_broad_api_prefix(self):
        self.assertNotIn("/api", PUBLIC_PREFIXES)
        self.assertNotIn("/api/", PUBLIC_PREFIXES)
        self.assertIn("/api/auth/login", PUBLIC_PREFIXES)


class AccountScopeDependencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_app_has_application_level_scope_dependency(self):
        dependencies = getattr(app.router, "dependencies", [])
        self.assertTrue(
            any(getattr(item, "dependency", None) is account_scope for item in dependencies),
            dependencies,
        )

    async def test_health_and_login_are_not_blocked(self):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        ) as client:
            health = await client.get("/health")
            login = await client.post("/api/auth/login", json={})
        self.assertEqual(health.status_code, 200, health.text)
        self.assertNotIn(login.status_code, (401, 403), login.text)

    async def test_data_route_without_student_token_is_rejected(self):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        ) as client:
            response = await client.get("/api/learning/runs")
        self.assertIn(response.status_code, (401, 403), response.text)


class RawSqlAuditTests(unittest.TestCase):
    ALLOWED = {
        "app/main.py",
        "app/services/exam_service.py",
        "app/services/learning_chapter_service.py",
        "app/services/learning_target_service.py",
    }

    def test_every_raw_sql_call_has_allow_marker(self):
        found: set[str] = set()
        roots = [APP_ROOT / "main.py", APP_ROOT / "api", APP_ROOT / "services"]
        paths = []
        for root in roots:
            paths.extend([root] if root.is_file() else sorted(root.rglob("*.py")))
        for path in sorted(paths):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            lines = path.read_text(encoding="utf-8").splitlines()
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if not (isinstance(func, ast.Name) and func.id == "text"):
                    continue
                relative = str(path.relative_to(BACKEND_ROOT)).replace("\\", "/")
                found.add(relative)
                window = lines[max(0, node.lineno - 6):node.lineno - 1]
                self.assertTrue(
                    any("# raw-sql: allowed" in line for line in window),
                    f"{relative}:{node.lineno} 缺少 raw-sql 白名单标记",
                )
        self.assertEqual(found, self.ALLOWED)


class WorkerActorTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_sets_actor_for_each_decision_and_resets(self):
        seen: list[int | None] = []

        class FakeResult:
            def all(self):
                return [("decision-1", 7)]

        class FakeSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def execute(self, _statement):
                return FakeResult()

        class FakeDecisionService:
            async def process(self, _db, _student, _decision_id):
                seen.append(actor_id.get())

        token = actor_id.set(None)
        actor_id.reset(token)
        with patch.object(learning_agent_worker, "async_session", FakeSession), \
             patch.object(learning_agent_worker, "LearningAgentDecisionService", FakeDecisionService):
            await learning_agent_worker.consume_once()

        self.assertEqual(seen, [7])
        self.assertIsNone(actor_id.get())


if __name__ == "__main__":
    unittest.main()
