# -*- coding: utf-8 -*-
"""P1/A104：24 例结构场景可加载，同一宿主可驱动不同候选且不产生业务写入。"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from app.services.teaching_runtime.contracts import ErrorCode
from app.services.teaching_runtime.scenario_host import ScenarioHost, load_scenarios


class RecordingCandidate:
    """测试替身：只记录生命周期调用，不连接数据库或模型。"""

    name = "recording"

    def __init__(self):
        self.calls = []
        self.writes = 0

    async def accept(self, payload):
        self.calls.append(("accept", payload))
        return {"turn_id": f"turn-{len(self.calls)}"}

    async def run(self, turn_id):
        self.calls.append(("run", turn_id))
        return {"turn_id": turn_id, "status": "finished", "wait_id": "wait-1"}

    async def snapshot(self, turn_id):
        self.calls.append(("snapshot", turn_id))
        return {"turn_id": turn_id, "status": "waiting"}

    async def resume_wait(self, wait_id, payload):
        self.calls.append(("resume_wait", wait_id, payload))
        return {"turn_id": "turn-next", "wait_id": wait_id}

    async def cancel(self, turn_id):
        self.calls.append(("cancel", turn_id))
        return {"turn_id": turn_id, "status": "cancelled"}

    async def events(self, turn_id, after_seq):
        self.calls.append(("events", turn_id, after_seq))
        return [{"turn_id": turn_id, "seq": after_seq + 1, "type": "text_delta"}]

    def metrics(self):
        return {
            "model_calls": 0, "tool_calls": 0, "prompt_tokens": 0,
            "completion_tokens": 0, "cost_usd": 0.0, "business_writes": self.writes,
        }


class FailingCandidate(RecordingCandidate):
    name = "failing"

    async def run(self, turn_id):
        raise RuntimeError("模拟候选崩溃")


class ScenarioContractTests(unittest.IsolatedAsyncioTestCase):
    def test_scenario_set_is_frozen_and_balanced(self):
        scenarios = load_scenarios()
        self.assertGreaterEqual(len(scenarios), 24)
        groups = {}
        for scenario in scenarios:
            groups.setdefault(scenario.group, []).append(scenario)
            self.assertTrue(scenario.operations)
            self.assertEqual(scenario.operations[0].op, "accept")
            self.assertTrue(any(op.op in {"run", "snapshot", "cancel", "events"} for op in scenario.operations))
        self.assertEqual(set(groups), {f"V{index:02d}" for index in range(1, 13)})
        for group, items in groups.items():
            self.assertGreaterEqual(len(items), 2, group)
            def boundary(item):
                text = " ".join((*item.expected.event_types, *item.expected.invariants))
                return bool(item.fault_injection or item.expected.error_code or item.expected.wait_kind) or any(
                    word in text for word in (
                        "stale", "invalidated", "expired", "cancel", "duplicate", "bounded",
                        "misconception", "counterexample",
                    )
                )

            self.assertTrue(any(boundary(item) for item in items), f"{group} 缺少失败或边界用例")

    def test_scenario_codes_and_events_match_frozen_contract(self):
        schema_path = Path(__file__).resolve().parents[2] / "docs" / "interfaces" / "schemas" / "teaching-runtime-v1.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        event_types = set(schema["$defs"]["Event"]["properties"]["type"]["enum"])
        error_codes = {code.value for code in ErrorCode}
        for scenario in load_scenarios():
            if scenario.expected.error_code:
                self.assertIn(scenario.expected.error_code, error_codes, scenario.id)
            for event_type in scenario.expected.event_types:
                self.assertIn(event_type, event_types, f"{scenario.id}: {event_type}")

    async def test_same_host_drives_candidate_without_business_writes(self):
        host = ScenarioHost()
        for scenario in load_scenarios():
            candidate = RecordingCandidate()
            run = await host.run(scenario, candidate)
            self.assertTrue(run.completed, scenario.id)
            self.assertEqual(run.metrics["business_writes"], 0, scenario.id)
            self.assertEqual(len(run.steps), len(scenario.operations), scenario.id)
            self.assertTrue(all(step.error is None for step in run.steps), scenario.id)

    async def test_candidate_failure_is_recorded_not_hidden(self):
        scenario = load_scenarios()[0]
        run = await ScenarioHost().run(scenario, FailingCandidate())
        self.assertFalse(run.completed)
        self.assertIn("RuntimeError", run.error)
        self.assertTrue(any(step.error for step in run.steps))

    async def test_two_candidates_share_identical_scenario_inputs(self):
        scenario = load_scenarios()[0]
        first, second = RecordingCandidate(), RecordingCandidate()
        await ScenarioHost().run(scenario, first)
        await ScenarioHost().run(scenario, second)
        self.assertEqual(first.calls, second.calls)
