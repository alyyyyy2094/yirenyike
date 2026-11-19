# -*- coding: utf-8 -*-
"""P2/A201～A204：两候选在同一合同、测试模型与工具下的结构/故障对比。

默认 backend 虚拟环境未安装候选依赖时，候选测试显式跳过；实验环境通过
`P2_CANDIDATE_LIBS` 指向隔离依赖目录（见 requirements-p2-experiment.txt）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from app.services.teaching_runtime.p2.store import CursorExpired, ExperimentStore


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _env() -> dict[str, str]:
    env = os.environ.copy()
    libs = os.environ.get("P2_CANDIDATE_LIBS")
    if libs:
        env["PYTHONPATH"] = libs + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYDANTIC_AI_NO_BANNER"] = "1"
    return env


def _import_ok(code: str) -> bool:
    try:
        completed = subprocess.run(
            [sys.executable, "-c", code],
            cwd=BACKEND_ROOT,
            env=_env(),
            capture_output=True,
            timeout=60,
        )
    except Exception:
        return False
    return completed.returncode == 0


LANGGRAPH_AVAILABLE = _import_ok("import langgraph, langchain_openai")
PYDANTIC_AI_AVAILABLE = _import_ok("import pydantic_ai, dbos")


def cli(candidate: str, directory: Path, *args: str, extra_env: dict[str, str] | None = None) -> dict:
    env = _env()
    env.update(extra_env or {})
    completed = subprocess.run(
        [sys.executable, "-m", "app.services.teaching_runtime.p2.cli",
         "--candidate", candidate, "--dir", str(directory), *args],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    if completed.returncode not in (0, 44):
        raise AssertionError(
            f"CLI 失败 {candidate} {args} rc={completed.returncode}\n{completed.stderr[-2500:]}"
        )
    out = completed.stdout.strip()
    return json.loads(out) if out.startswith(("{", "[")) else {"raw": out, "rc": completed.returncode}


class StoreContractTests(unittest.TestCase):
    def test_request_id_is_idempotent_and_events_are_monotonic(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store = ExperimentStore(Path(tmp) / "app.sqlite")
            first = store.accept("哈夫曼", request_id="r1")
            second = store.accept("不同载荷", request_id="r1")
            self.assertEqual(first["turn_id"], second["turn_id"])
            self.assertEqual(len(store.events(first["turn_id"])), 1)
            store.add_event(first["turn_id"], "text_delta", {"text": "a"})
            seqs = [item["seq"] for item in store.events(first["turn_id"])]
            self.assertEqual(seqs, [1, 2])
            store.close()

    def test_effect_receipt_is_idempotent_and_cursor_can_expire(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store = ExperimentStore(Path(tmp) / "app.sqlite")
            turn = store.accept("确认")
            store.effect_begin("e1", "submit")
            first = store.submit_receipt("e1", {"answer": "A"})
            second = store.submit_receipt("e1", {"answer": "A"})
            self.assertTrue(first["created"])
            self.assertFalse(second["created"])
            self.assertEqual(store.counter("system", "business_writes"), 1)
            store.set_retention_floor(turn["turn_id"], 2)
            with self.assertRaises(CursorExpired):
                store.events(turn["turn_id"], after_seq=1)
            store.close()


class _CandidateMixin:
    candidate = ""
    available = False

    def setUp(self):
        if not self.available:
            self.skipTest(f"未安装 {self.candidate} 候选依赖；设置 P2_CANDIDATE_LIBS")
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.directory = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_wait_survives_process_restart(self):
        accepted = cli(self.candidate, self.directory, "accept", "--message", "画一个 BFS。")
        waited = cli(self.candidate, self.directory, "run", "--turn-id", accepted["turn_id"])
        self.assertEqual(waited["status"], "waiting")
        snapshot = cli(self.candidate, self.directory, "snapshot", "--turn-id", accepted["turn_id"])
        wait_id = snapshot["wait"]["wait_id"]
        self.assertEqual(snapshot["wait"]["status"], "open")
        resumed = cli(
            self.candidate, self.directory, "resume",
            "--wait-id", wait_id, "--answer", "顶点 ABC，起点 A",
        )
        self.assertEqual(resumed["status"], "finished")
        events = cli(self.candidate, self.directory, "events", "--turn-id", accepted["turn_id"])
        types = [item["type"] for item in events]
        self.assertEqual(types.count("wait"), 1)
        self.assertIn("wait_consumed", types)
        self.assertIn("execution_resumed", types)
        self.assertIn("turn_finished", types)

    def test_crash_after_tool_commit_is_not_repeated(self):
        accepted = cli(self.candidate, self.directory, "accept", "--message", "确认这道练习的答案。")
        crashed = cli(
            self.candidate, self.directory, "run", "--turn-id", accepted["turn_id"],
            extra_env={"P2_CRASH_AFTER_TOOL": "1"},
        )
        self.assertEqual(crashed.get("rc"), 44)
        time.sleep(2.4)  # 等实验租约过期，模拟原执行者失联
        recovered = cli(
            self.candidate, self.directory, "run", "--turn-id", accepted["turn_id"],
            extra_env={"P2_CRASH_AFTER_TOOL": "1"},
        )
        self.assertEqual(recovered["status"], "finished")
        metrics = cli(self.candidate, self.directory, "metrics", "--turn-id", accepted["turn_id"])["metrics"]
        self.assertEqual(metrics["business_writes"], 1)
        events = cli(self.candidate, self.directory, "events", "--turn-id", accepted["turn_id"])
        types = [item["type"] for item in events]
        self.assertIn("tool_finished", types)
        self.assertIn("artifact_submitted", types)
        self.assertEqual(types.count("turn_finished"), 1)

    def test_unknown_effect_is_not_retried(self):
        accepted = cli(self.candidate, self.directory, "accept", "--message", "确认这道练习的答案。")
        store = ExperimentStore(self.directory / "app.sqlite")
        store.effect_begin(f"{accepted['turn_id']}:demo-submit", "submit_demo_answer")
        store.close()
        result = cli(self.candidate, self.directory, "run", "--turn-id", accepted["turn_id"])
        self.assertEqual(result["status"], "failed")
        snapshot = cli(self.candidate, self.directory, "snapshot", "--turn-id", accepted["turn_id"])
        self.assertEqual(snapshot["error"]["code"], "EFFECT_UNKNOWN")
        metrics = cli(self.candidate, self.directory, "metrics", "--turn-id", accepted["turn_id"])["metrics"]
        self.assertEqual(metrics["business_writes"], 0)
        types = [item["type"] for item in cli(
            self.candidate, self.directory, "events", "--turn-id", accepted["turn_id"]
        )]
        self.assertIn("tool_error", types)
        self.assertIn("error", types)

    def test_cancel_before_run_has_no_model_or_tool_calls(self):
        accepted = cli(self.candidate, self.directory, "accept", "--message", "详细讲一遍所有排序算法。")
        cli(self.candidate, self.directory, "cancel", "--turn-id", accepted["turn_id"])
        result = cli(self.candidate, self.directory, "run", "--turn-id", accepted["turn_id"])
        self.assertEqual(result["status"], "cancelled")
        metrics = cli(self.candidate, self.directory, "metrics", "--turn-id", accepted["turn_id"])["metrics"]
        self.assertEqual(metrics["model_calls"], 0)
        self.assertEqual(metrics["tool_calls"], 0)
        types = [item["type"] for item in cli(
            self.candidate, self.directory, "events", "--turn-id", accepted["turn_id"]
        )]
        self.assertIn("cancel_requested", types)
        self.assertIn("turn_finished", types)

    def test_late_result_after_cancel_is_ignored(self):
        accepted = cli(self.candidate, self.directory, "accept", "--message", "先讲 BFS。")
        env = _env()
        env["P2_FAULT"] = "late"
        env["P2_LATE_SECONDS"] = "8"
        env["P2_LEASE_TTL"] = "15"
        process = subprocess.Popen(
            [sys.executable, "-m", "app.services.teaching_runtime.p2.cli",
             "--candidate", self.candidate, "--dir", str(self.directory),
             "run", "--turn-id", accepted["turn_id"]],
            cwd=BACKEND_ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        store = ExperimentStore(self.directory / "app.sqlite")
        deadline = time.time() + 30
        while time.time() < deadline:
            if any(item["type"] == "tool_finished" for item in store.events(accepted["turn_id"])):
                break
            time.sleep(0.1)
        else:
            process.kill()
            self.fail("候选启动超时，未观察到 tool_finished")
        store.request_cancel(accepted["turn_id"])
        process.communicate(timeout=90)
        events = cli(self.candidate, self.directory, "events", "--turn-id", accepted["turn_id"])
        types = [item["type"] for item in events]
        self.assertIn("late_result_ignored", types)
        metrics = cli(self.candidate, self.directory, "metrics", "--turn-id", accepted["turn_id"])["metrics"]
        self.assertGreaterEqual(metrics["late_results"], 1)
        self.assertEqual(cli(self.candidate, self.directory, "snapshot",
                             "--turn-id", accepted["turn_id"])["status"], "cancelled")
        store.close()

    def test_concurrent_workers_serialize_on_conversation_lease(self):
        accepted = cli(self.candidate, self.directory, "accept", "--message", "先讲 BFS。")
        env = _env()
        env["P2_FAULT"] = "late"
        env["P2_LATE_SECONDS"] = "8"
        env["P2_LEASE_TTL"] = "15"
        process = subprocess.Popen(
            [sys.executable, "-m", "app.services.teaching_runtime.p2.cli",
             "--candidate", self.candidate, "--dir", str(self.directory),
             "run", "--turn-id", accepted["turn_id"]],
            cwd=BACKEND_ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        store = ExperimentStore(self.directory / "app.sqlite")
        deadline = time.time() + 30
        while time.time() < deadline:
            if any(item["type"] == "tool_finished" for item in store.events(accepted["turn_id"])):
                break
            time.sleep(0.1)
        else:
            process.kill()
            self.fail("候选启动超时，未观察到 tool_finished")
        second = cli(
            self.candidate, self.directory, "run", "--turn-id", accepted["turn_id"],
            extra_env={"P2_LEASE_TTL": "15"},
        )
        self.assertTrue(second.get("lease_conflict"), second)
        store.request_cancel(accepted["turn_id"])
        process.communicate(timeout=90)
        metrics = cli(self.candidate, self.directory, "metrics", "--turn-id", accepted["turn_id"])["metrics"]
        self.assertGreaterEqual(metrics["lease_conflicts"], 1)
        store.close()

    def test_event_replay_and_cursor_expiry(self):
        accepted = cli(self.candidate, self.directory, "accept", "--message", "分步讲 Dijkstra。")
        cli(self.candidate, self.directory, "run", "--turn-id", accepted["turn_id"])
        first = cli(self.candidate, self.directory, "events", "--turn-id", accepted["turn_id"], "--after-seq", "3")
        second = cli(self.candidate, self.directory, "events", "--turn-id", accepted["turn_id"], "--after-seq", "3")
        self.assertEqual(first, second)
        self.assertTrue(all(item["seq"] > 3 for item in first))
        cli(self.candidate, self.directory, "set-retention", "--turn-id", accepted["turn_id"], "--floor", "2")
        expired = cli(self.candidate, self.directory, "events", "--turn-id", accepted["turn_id"], "--after-seq", "1")
        self.assertEqual(expired.get("error"), "CURSOR_EXPIRED")

    def test_all_24_frozen_scenarios_are_drivable(self):
        completed = subprocess.run(
            [sys.executable, "-m", "app.services.teaching_runtime.p2.host_runner",
             "--candidate", self.candidate, "--dir", str(self.directory / "host")],
            cwd=BACKEND_ROOT,
            env=_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=600,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr[-2500:])
        summary = json.loads(completed.stdout)
        self.assertEqual(summary["total"], 24)
        self.assertEqual(summary["completed"], 24)


class LangGraphCandidateTests(_CandidateMixin, unittest.IsolatedAsyncioTestCase):
    candidate = "langgraph"
    available = LANGGRAPH_AVAILABLE


class PydanticAICandidateTests(_CandidateMixin, unittest.IsolatedAsyncioTestCase):
    candidate = "pydantic_ai"
    available = PYDANTIC_AI_AVAILABLE


if __name__ == "__main__":
    unittest.main()
