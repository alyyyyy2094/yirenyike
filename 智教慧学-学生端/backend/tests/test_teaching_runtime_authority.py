# -*- coding: utf-8 -*-
"""AM-08：教学运行时权威版本与 P4/P5 退场状态。"""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from app.api.teaching_runtime import _runtime_for_turn
from app.core.deps import get_current_user
from app.main import app
from app.services.teaching_runtime.authority import (
    AUTHORITATIVE_VERSION,
    P4_P5_RETIRED_AT,
    authority_status,
    version_policies,
)
from app.services.teaching_runtime.factory import build_teaching_runtime
from app.services.teaching_runtime.p3.runtime import TeachingRuntime
from app.services.teaching_runtime.rollout import (
    VERSION_P3,
    VERSION_P4,
    VERSION_P5,
    runtime_version_for_turn,
    target_version,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_ROOT = PROJECT_ROOT / "app" / "services" / "teaching_runtime"


class RuntimeAuthorityTests(unittest.TestCase):
    def test_default_authority_is_p3(self):
        self.assertEqual(target_version(), VERSION_P3)
        status = authority_status()
        self.assertEqual(AUTHORITATIVE_VERSION, VERSION_P3)
        self.assertEqual(status["authoritative_version"], VERSION_P3)
        self.assertEqual(status["default_target_version"], VERSION_P3)
        self.assertIn("LearningWriteEntry", status["formal_write_entry"])

    def test_p4_p5_are_retired(self):
        policies = {item["version"]: item for item in version_policies()}
        self.assertEqual(policies[VERSION_P3]["status"], "authoritative")
        self.assertTrue(policies[VERSION_P3]["enabled"])
        self.assertIsNone(policies[VERSION_P3]["review_by"])
        for version in (VERSION_P4, VERSION_P5):
            self.assertEqual(policies[version]["status"], "retired")
            self.assertFalse(policies[version]["enabled"])
            self.assertEqual(policies[version]["retired_at"], P4_P5_RETIRED_AT)
            self.assertTrue(policies[version]["retirement_condition"])
            self.assertTrue(policies[version]["decision_ref"])

    def test_old_and_unknown_turns_read_as_p3(self):
        self.assertEqual(runtime_version_for_turn(None), VERSION_P3)
        self.assertEqual(runtime_version_for_turn(SimpleNamespace(input={})), VERSION_P3)
        self.assertEqual(
            runtime_version_for_turn(SimpleNamespace(input={"_runtime_version": "bad"})),
            VERSION_P3,
        )


class RuntimeFacadeTests(unittest.TestCase):
    def test_p3_responsibilities_live_in_separate_modules(self):
        self.assertEqual(TeachingRuntime.accept_turn.__module__, "app.services.teaching_runtime.p3.session")
        self.assertEqual(TeachingRuntime.snapshot.__module__, "app.services.teaching_runtime.p3.teaching")
        self.assertEqual(TeachingRuntime.cleanup.__module__, "app.services.teaching_runtime.p3.cleanup")
        self.assertEqual(TeachingRuntime.claim_turn.__module__, "app.services.teaching_runtime.p3.lease")
        self.assertEqual(TeachingRuntime.run_turn.__module__, "app.services.teaching_runtime.p3.execution")
        self.assertEqual(TeachingRuntime.node_decide.__module__, "app.services.teaching_runtime.p3.nodes")
        self.assertLess(
            len((RUNTIME_ROOT / "p3" / "runtime.py").read_text(encoding="utf-8").splitlines()),
            200,
        )
        for path in sorted((RUNTIME_ROOT / "p3").glob("*.py")):
            self.assertLessEqual(
                len(path.read_text(encoding="utf-8").splitlines()), 800, path.name,
            )

    def test_build_always_returns_p3(self):
        db = object()
        self.assertIsInstance(build_teaching_runtime(db), TeachingRuntime)
        self.assertIsInstance(build_teaching_runtime(db, runtime_version=VERSION_P4), TeachingRuntime)
        self.assertIsInstance(build_teaching_runtime(db, runtime_version=VERSION_P5), TeachingRuntime)

    def test_p4_p5_packages_are_removed(self):
        self.assertFalse((RUNTIME_ROOT / "p4").exists())
        self.assertFalse((RUNTIME_ROOT / "p5").exists())


class RuntimeReadRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_turn_read_falls_back_to_p3_for_old_turn(self):
        turn = SimpleNamespace(input={})
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
            scalars=lambda: SimpleNamespace(first=lambda: turn),
        )))
        with patch("app.api.teaching_runtime.build_teaching_runtime") as build:
            await _runtime_for_turn(db, 101, "turn-old")
        build.assert_called_once_with(db, runtime_version=VERSION_P3)


class RuntimeAuthorityApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app.dependency_overrides[get_current_user] = lambda: {"id": 101, "user_type": "student"}
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        app.dependency_overrides.pop(get_current_user, None)

    async def test_authority_endpoint_reports_p3_and_retirement(self):
        response = await self.client.get("/api/learning/workspace/runtime/authority")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["authoritative_version"], VERSION_P3)
        self.assertEqual(body["default_target_version"], VERSION_P3)
        statuses = {item["version"]: item["status"] for item in body["versions"]}
        self.assertEqual(statuses, {"p3": "authoritative", "p4": "retired", "p5": "retired"})

    async def test_rollout_includes_authority(self):
        response = await self.client.get(
            "/api/learning/workspace/runtime/rollout", params={"course_id": 1},
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["target_version"], VERSION_P3)
        self.assertEqual(body["authority"]["authoritative_version"], VERSION_P3)


if __name__ == "__main__":
    unittest.main()
