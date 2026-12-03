"""分层回归：审计/评测实现位于 app.audits，app.services 只保留兼容 shim。"""
from __future__ import annotations

import unittest
from pathlib import Path

SERVICES = Path(__file__).resolve().parents[1] / "app" / "services"
AUDITS = Path(__file__).resolve().parents[1] / "app" / "audits"
MOVED = [
    "chunk_sharing", "external_resource_matrix", "learning_agent_usage",
    "learning_algorithm_conventions", "learning_first_person_eval",
    "learning_routing_eval", "learning_workbench_eval", "operation_seeds",
    "question_sharing", "stack_resources", "teaching_experiment",
    "workbench_capability_matrix",
]


class ServiceLayeringTests(unittest.TestCase):
    def test_moved_modules_live_in_audits(self):
        for name in MOVED:
            self.assertTrue((AUDITS / f"{name}.py").is_file(), name)
            self.assertFalse((SERVICES / f"{name}.py").read_text(encoding="utf-8").count("def ") > 1, name)

    def test_old_service_paths_are_compat_shims(self):
        for name in MOVED:
            text = (SERVICES / f"{name}.py").read_text(encoding="utf-8")
            self.assertIn("兼容旧路径", text, name)
            self.assertIn(f"from app.audits.{name} import *", text, name)

    def test_scenario_host_moved_and_shimmed(self):
        self.assertTrue((AUDITS / "scenario_host.py").is_file())
        text = (SERVICES / "teaching_runtime" / "scenario_host.py").read_text(encoding="utf-8")
        self.assertIn("兼容旧路径", text)
        self.assertIn("from app.audits.scenario_host import *", text)
