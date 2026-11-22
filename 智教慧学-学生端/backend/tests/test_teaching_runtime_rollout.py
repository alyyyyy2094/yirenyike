"""P8 灰度、排空与按回合版本恢复的单元测试。"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import settings
from app.services.teaching_runtime.p4 import build_teaching_runtime
from app.services.teaching_runtime.p5.runtime import P5TeachingRuntime
from app.services.teaching_runtime.p3.runtime import TeachingRuntime
from app.services.teaching_runtime.rollout import (
    VERSION_P3,
    VERSION_P4,
    VERSION_P5,
    assigned_version,
    assigned_version_for_command,
    conversation_bucket,
    rollout_status,
    runtime_version_for_turn,
    target_version,
)


class RolloutTests(unittest.TestCase):
    def test_bucket_is_stable_and_bounded(self):
        first = conversation_bucket("course:1:1")
        self.assertEqual(first, conversation_bucket("course:1:1"))
        self.assertGreaterEqual(first, 0)
        self.assertLess(first, 100)
        self.assertNotEqual(first, conversation_bucket("course:1:2"))

    def test_target_version_follows_existing_switches(self):
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", False):
            self.assertEqual(target_version(), VERSION_P3)
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True):
            self.assertEqual(target_version(), VERSION_P4)
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", True):
            self.assertEqual(target_version(), VERSION_P5)

    def test_percent_boundaries_and_stable_assignment(self):
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", True), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True):
            with patch.object(settings, "TEACHING_RUNTIME_CANARY_PERCENT", 100):
                self.assertEqual(assigned_version("course:1:1"), VERSION_P5)
            with patch.object(settings, "TEACHING_RUNTIME_CANARY_PERCENT", 0):
                self.assertEqual(assigned_version("course:1:1"), VERSION_P3)
            with patch.object(settings, "TEACHING_RUNTIME_CANARY_PERCENT", 50), \
                 patch("app.services.teaching_runtime.rollout.conversation_bucket", return_value=49):
                self.assertEqual(assigned_version("course:1:1"), VERSION_P5)
            with patch.object(settings, "TEACHING_RUNTIME_CANARY_PERCENT", 50), \
                 patch("app.services.teaching_runtime.rollout.conversation_bucket", return_value=50):
                self.assertEqual(assigned_version("course:1:1"), VERSION_P3)

    def test_build_runtime_respects_explicit_version(self):
        db = object()
        self.assertIsInstance(build_teaching_runtime(db, runtime_version=VERSION_P3), TeachingRuntime)
        self.assertIsInstance(build_teaching_runtime(db, runtime_version=VERSION_P5), P5TeachingRuntime)
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False), \
             patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", False):
            self.assertIsInstance(build_teaching_runtime(db, runtime_version=VERSION_P3), TeachingRuntime)
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", True), \
             patch("app.services.teaching_runtime.rollout.conversation_bucket", return_value=99):
            with patch.object(settings, "TEACHING_RUNTIME_CANARY_PERCENT", 50):
                runtime = build_teaching_runtime(db, conversation_id="course:1:1")
                self.assertIsInstance(runtime, TeachingRuntime)

    def test_formal_command_always_uses_p5_when_enabled(self):
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", True), \
             patch.object(settings, "TEACHING_RUNTIME_CANARY_PERCENT", 0):
            self.assertEqual(assigned_version_for_command("course:1:1", "formal"), VERSION_P5)
            self.assertEqual(assigned_version_for_command("course:1:1", "note"), VERSION_P3)
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False), \
             patch.object(settings, "TEACHING_RUNTIME_CANARY_PERCENT", 0):
            self.assertEqual(assigned_version_for_command("course:1:1", "formal"), VERSION_P3)

    def test_turn_version_reads_recorded_value_with_p3_fallback(self):
        self.assertEqual(runtime_version_for_turn(SimpleNamespace(input={"_runtime_version": "p5"})), VERSION_P5)
        self.assertEqual(runtime_version_for_turn(SimpleNamespace(input={})), VERSION_P3)
        self.assertEqual(runtime_version_for_turn(SimpleNamespace(input={"_runtime_version": "bad"})), VERSION_P3)
        self.assertEqual(runtime_version_for_turn(None), VERSION_P3)

    def test_rollout_status_has_no_secret_fields(self):
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", True), \
             patch.object(settings, "TEACHING_RUNTIME_CANARY_PERCENT", 25):
            status = rollout_status("course:1:1")
        self.assertEqual(status["target_version"], VERSION_P5)
        self.assertEqual(status["canary_percent"], 25)
        self.assertIn("bucket", status)
        self.assertIn("assigned_version", status)
        self.assertNotIn("API_KEY", status)

    def test_drain_rejects_new_turn_with_503(self):
        from app.api.teaching_runtime import _draining

        with patch.object(settings, "TEACHING_RUNTIME_DRAIN_ENABLED", True):
            with self.assertRaises(HTTPException) as ctx:
                _draining()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertEqual(ctx.exception.detail["code"], "RUNTIME_DRAINING")
        with patch.object(settings, "TEACHING_RUNTIME_DRAIN_ENABLED", False):
            _draining()


if __name__ == "__main__":
    unittest.main()
