"""P8 灰度只读字段、排空与按回合版本兼容的单元测试（P4/P5 退场后）。"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import settings
from app.services.teaching_runtime.factory import build_teaching_runtime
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

    def test_target_version_is_always_p3(self):
        self.assertEqual(target_version(), VERSION_P3)
        self.assertEqual(assigned_version("course:1:1"), VERSION_P3)
        self.assertEqual(assigned_version_for_command("course:1:1", "formal"), VERSION_P3)
        self.assertEqual(assigned_version_for_command("course:1:1", "note"), VERSION_P3)

    def test_build_runtime_always_returns_p3(self):
        db = object()
        self.assertIsInstance(build_teaching_runtime(db), TeachingRuntime)
        self.assertIsInstance(build_teaching_runtime(db, runtime_version=VERSION_P3), TeachingRuntime)
        # 已退场的版本号只用于读旧回合，构造时仍回落到 P3。
        self.assertIsInstance(build_teaching_runtime(db, runtime_version=VERSION_P4), TeachingRuntime)
        self.assertIsInstance(build_teaching_runtime(db, runtime_version=VERSION_P5), TeachingRuntime)

    def test_turn_version_reads_recorded_value_with_p3_fallback(self):
        # runtime_version_for_turn 仍识别历史 p4/p5，用于读取旧回合。
        self.assertEqual(runtime_version_for_turn(SimpleNamespace(input={"_runtime_version": "p4"})), VERSION_P4)
        self.assertEqual(runtime_version_for_turn(SimpleNamespace(input={"_runtime_version": "p5"})), VERSION_P5)
        self.assertEqual(runtime_version_for_turn(SimpleNamespace(input={})), VERSION_P3)
        self.assertEqual(runtime_version_for_turn(SimpleNamespace(input={"_runtime_version": "bad"})), VERSION_P3)
        self.assertEqual(runtime_version_for_turn(None), VERSION_P3)

    def test_rollout_status_reports_p3_and_no_formal_version(self):
        with patch.object(settings, "TEACHING_RUNTIME_CANARY_PERCENT", 25):
            status = rollout_status("course:1:1")
        self.assertEqual(status["target_version"], VERSION_P3)
        self.assertEqual(status["control_version"], VERSION_P3)
        self.assertEqual(status["assigned_version"], VERSION_P3)
        self.assertIsNone(status["formal_command_version"])
        self.assertEqual(status["canary_percent"], 25)
        self.assertIn("bucket", status)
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
