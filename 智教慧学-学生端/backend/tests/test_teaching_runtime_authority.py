# -*- coding: utf-8 -*-
"""AM-08：教学运行时权威版本、P4/P5 退场条件与 P3 职责拆分。"""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from app.api.teaching_runtime import _runtime_for_turn
from app.core.config import settings
from app.core.deps import get_current_user
from app.main import app
from app.services.teaching_runtime.authority import (
    AUTHORITATIVE_VERSION,
    FORMAL_WRITE_ENTRY,
    P4_REVIEW_BY,
    P5_REVIEW_BY,
    authority_status,
    version_policies,
)
from app.services.teaching_runtime.p3.runtime import TeachingRuntime
from app.services.teaching_runtime.p4 import build_teaching_runtime
from app.services.teaching_runtime.p4.runtime import P4TeachingRuntime
from app.services.teaching_runtime.p5.runtime import P5TeachingRuntime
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
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", False):
            self.assertEqual(target_version(), VERSION_P3)
            status = authority_status()
        self.assertEqual(AUTHORITATIVE_VERSION, VERSION_P3)
        self.assertEqual(status["authoritative_version"], VERSION_P3)
        self.assertEqual(status["default_target_version"], VERSION_P3)
        self.assertEqual(status["formal_write_entry"], FORMAL_WRITE_ENTRY)

    def test_p4_p5_have_owner_review_date_and_retirement(self):
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", False):
            policies = {item["version"]: item for item in version_policies()}
        self.assertEqual(policies[VERSION_P3]["status"], "authoritative")
        self.assertTrue(policies[VERSION_P3]["enabled"])
        self.assertIsNone(policies[VERSION_P3]["review_by"])
        self.assertEqual(policies[VERSION_P4]["status"], "disabled")
        self.assertFalse(policies[VERSION_P4]["enabled"])
        self.assertEqual(policies[VERSION_P4]["review_by"], P4_REVIEW_BY)
        self.assertEqual(policies[VERSION_P5]["status"], "disabled")
        self.assertFalse(policies[VERSION_P5]["enabled"])
        self.assertEqual(policies[VERSION_P5]["review_by"], P5_REVIEW_BY)
        for version in (VERSION_P4, VERSION_P5):
            self.assertTrue(policies[version]["owner"])
            self.assertTrue(policies[version]["retirement_condition"])

    def test_flags_only_enable_experimental_versions(self):
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True):
            policies = {item["version"]: item for item in version_policies()}
            self.assertEqual(policies[VERSION_P4]["status"], "experimental")
            self.assertTrue(policies[VERSION_P4]["enabled"])
            self.assertEqual(policies[VERSION_P5]["status"], "disabled")
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", True), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True):
            policies = {item["version"]: item for item in version_policies()}
            self.assertEqual(policies[VERSION_P5]["status"], "experimental")
            self.assertTrue(policies[VERSION_P5]["enabled"])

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

    def test_default_build_returns_p3_and_explicit_versions_keep_old_turns(self):
        db = object()
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", False):
            self.assertIsInstance(build_teaching_runtime(db), TeachingRuntime)
            self.assertNotIsInstance(build_teaching_runtime(db), P4TeachingRuntime)
        self.assertIsInstance(build_teaching_runtime(db, runtime_version=VERSION_P4), P4TeachingRuntime)
        self.assertIsInstance(build_teaching_runtime(db, runtime_version=VERSION_P5), P5TeachingRuntime)


class FormalWriteEntryTests(unittest.TestCase):
    def test_formal_writes_have_only_one_entry(self):
        write_owners: list[str] = []
        turn_effect_owners: list[str] = []
        adapter_owners: list[str] = []
        for path in RUNTIME_ROOT.rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            relative = str(path.relative_to(RUNTIME_ROOT)).replace("\\", "/")
            if "LearningWriteEntry(" in source:
                write_owners.append(relative)
            if "LearningTurnEffect(" in source:
                turn_effect_owners.append(relative)
            if "FormalCommandAdapter(" in source:
                adapter_owners.append(relative)
        self.assertEqual(write_owners, ["p5/formal.py"])
        self.assertEqual(turn_effect_owners, ["p5/formal.py"])
        self.assertEqual(adapter_owners, ["p5/runtime.py"])

    def test_p3_and_p4_do_not_write_formal_effects(self):
        for folder in ("p3", "p4"):
            for path in (RUNTIME_ROOT / folder).rglob("*.py"):
                source = path.read_text(encoding="utf-8")
                self.assertNotIn("LearningWriteEntry(", source, str(path))
                self.assertNotIn("LearningTurnEffect(", source, str(path))
                self.assertNotIn("FormalCommandAdapter(", source, str(path))


class RuntimeReadRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_turn_read_uses_recorded_version(self):
        turn = SimpleNamespace(input={"_runtime_version": VERSION_P4})
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
            scalars=lambda: SimpleNamespace(first=lambda: turn),
        )))
        with patch("app.api.teaching_runtime.build_teaching_runtime") as build:
            await _runtime_for_turn(db, 101, "turn-p4")
        build.assert_called_once_with(db, runtime_version=VERSION_P4)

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
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", False):
            response = await self.client.get("/api/learning/workspace/runtime/authority")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["authoritative_version"], VERSION_P3)
        self.assertEqual(body["default_target_version"], VERSION_P3)
        self.assertEqual({item["version"] for item in body["versions"]}, {"p3", "p4", "p5"})

    async def test_rollout_includes_authority(self):
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", False):
            response = await self.client.get(
                "/api/learning/workspace/runtime/rollout", params={"course_id": 1},
            )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["target_version"], VERSION_P3)
        self.assertEqual(body["authority"]["authoritative_version"], VERSION_P3)


if __name__ == "__main__":
    unittest.main()
