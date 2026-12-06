# -*- coding: utf-8 -*-
"""Capability 层只读部分：注册表、上下文预算、路由解析与公开清单。

P4/P5 执行栈于 2026-12-06 退场，原 CapabilityRuntimeTests/CapabilityApiTests
依赖已删除的 P4TeachingRuntime/P5TeachingRuntime，随执行栈一并删除。本文件
只保留不依赖执行栈、针对课程域与能力注册表的只读测试。
"""
from __future__ import annotations

import unittest

from app.services.teaching_runtime.capabilities import (
    CAPABILITIES,
    get_capability,
    parse_route,
    public_capabilities,
    tools_for,
)


class CapabilityRegistryTests(unittest.TestCase):
    def test_course_checkpoint_registry_supplies_each_stage_and_keeps_exact_scope(self):
        from app.services.teaching_domain import course_checkpoints, pilot

        registry, _, _ = course_checkpoints.course_registry()
        self.assertEqual(sum(key.startswith("section:") for key in registry), 47)
        self.assertEqual(len(registry), 94)
        self.assertEqual(course_checkpoints.request("KMP 带练"), ("带练", ("section:4.1",), False))
        self.assertEqual(course_checkpoints.request("中序遍历小测"), ("小测", ("method:inorder",), False))
        self.assertEqual(course_checkpoints.request("链地址法带练"), ("带练", ("method:hash_chain",), False))
        self.assertEqual(course_checkpoints.request("红黑树带练"), ("带练", ("section:7.3",), True))
        for topic in registry.values():
            with self.subTest(topic=topic.key):
                focus = {"bfs": "fifo", "quick_partition": "scan"}.get(topic.key, "")
                seen = set()
                for stage in ("probe", "practice", "contrast", "transfer", "recall"):
                    question, _ = pilot.choose_question(topic.key, focus, stage, seen, "fixed")
                    self.assertIsNotNone(question)
                    self.assertEqual(question.topic, topic.key)
                    self.assertNotIn(question.shape, seen)
                    seen.add(question.shape)
                    expected = pilot.expected(question)
                    if isinstance(question, course_checkpoints.RuleQuestion):
                        focus = question.field
                        answer = ",".join(expected)
                    else:
                        answer = pilot.display_answer(question, expected)
                    self.assertEqual(pilot.parse_answer(question, answer), expected)

    def test_checkpoint_pilot_exposure_excludes_equivalent_formal_variants(self):
        from app.services.learning_verification_rules import generate_variants
        from app.services.teaching_domain import pilot

        def small_plan(item):
            instance = item.source["instance"]
            return instance["method"] != "bfs" or instance["size"] <= 6

        for method, section in pilot.SECTIONS.items():
            first = generate_variants(section, 1, "pilot-shape", method=method, suitable=small_plan)[0]
            signature = pilot.source_shape(first.source["instance"], method)
            self.assertTrue(signature)
            following = generate_variants(section, 1, "pilot-shape", method=method, suitable=small_plan,
                                          excluded={signature})[0]
            self.assertNotEqual(pilot.source_shape(following.source["instance"], method), signature)
        problem = pilot.parse_prompt("quick_partition", "快排核对 [3,5,7,5]，枢轴下标 1")
        self.assertEqual(problem.shape, pilot.partition_shape([50, 30, 70, 50]))

    def test_checkpoint_pilot_context_budget_keeps_current_input_and_permissions(self):
        from app.services.teaching_runtime.context_budget import fit_payload

        policy = {f"note_{index}": "说明" * 125 for index in range(8)}
        policy.update(answer_policy="hints_only", max_hint_rung=2)
        payload = {"message": "当前图从 A 出发", "scope": {"course_id": 10},
                   "tool_permissions": ["compare_trace"], "teaching_policy": policy}
        result = fit_payload(payload, max_tokens=512)
        self.assertEqual(result["teaching_policy"], {"answer_policy": "hints_only", "max_hint_rung": 2})
        self.assertEqual(result["tool_permissions"], ["compare_trace"])
        self.assertEqual(result["_context_budget"]["dropped_fields"], ["teaching_policy.details"])
        self.assertTrue(result["_context_budget"]["fits"])
        result = fit_payload(payload, max_tokens=16)
        self.assertFalse(result["_context_budget"]["fits"])
        self.assertEqual(result["message"], payload["message"])

    def test_registry_has_seven_core_capabilities_and_tools(self):
        self.assertEqual(set(CAPABILITIES), {
            "tutor", "practice", "demo", "diagnose", "plan", "review", "task",
        })
        self.assertEqual(get_capability(None).id, "tutor")
        self.assertIn("simulate_example", tools_for("practice"))
        self.assertNotIn("find_visible_source", tools_for("practice"))
        self.assertEqual(tools_for("practice", independent=True), ("compare_trace",))
        public = public_capabilities()
        self.assertEqual(len(public), 7)
        self.assertTrue(all(item["label"] for item in public))

    def test_route_parser_rejects_unknown_and_low_confidence(self):
        self.assertEqual(parse_route({"capability": "practice", "confidence": 0.8}).capability,
                         "practice")
        self.assertFalse(parse_route({"capability": "practice", "confidence": 0.4}).safe)
        self.assertEqual(parse_route({"capability": "unknown", "confidence": 1}).capability, "tutor")
        self.assertEqual(parse_route(None).capability, "tutor")


if __name__ == "__main__":
    unittest.main()
