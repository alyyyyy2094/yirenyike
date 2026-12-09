import json
from types import SimpleNamespace
import unittest

from app.services.teaching_runtime.context_budget import estimate_tokens, fit_payload
from app.services.teaching_runtime.p4.state import TeachingState, add_evidence
from app.services.teaching_runtime.p4.turn_context import (
    add_tool_outcomes, bound_turn_context, build_turn_context, public_reference, public_wait,
)


class TurnContextTests(unittest.TestCase):
    def setUp(self):
        self.teaching = TeachingState(topic={"section_code": "6.3", "method": "bfs", "algorithm": "bfs"})
        self.rows = [SimpleNamespace(id="turn-prev", input={}, result={"artifacts": [
            {"type": "simulate_example", "status": "validated", "artifact_id": "graph-a",
             "data": {"parameters": {"algorithm": "bfs", "edges": [["A", "B"], ["A", "C"]], "start": "A",
                                     "expected": "private-answer"}, "answer": "private-answer"}},
        ]})]

    def test_reference_matches_subject_and_keeps_only_validated_parameters(self):
        observed = public_reference(self.rows, self.teaching, "用刚才那张图，换做 DFS")
        self.assertEqual(observed["artifact_id"], "graph-a")
        self.assertEqual(observed["parameters"]["edges"], [["A", "B"], ["A", "C"]])
        self.assertNotIn("private-answer", str(observed))
        self.assertEqual(public_reference(self.rows, self.teaching, "刚才的归并排序"), {})
        self.assertEqual(public_reference(self.rows, self.teaching, "请讲解堆排序"), {})

    def test_reference_does_not_cross_learning_task(self):
        self.rows[0].input = {"task_context": {"run_id": "old-task", "section_uid": "6.3"}}
        self.assertEqual(public_reference(self.rows, self.teaching, "刚才那张图"), {})
        self.teaching.run_id = "old-task"
        self.teaching.section_uid = "another-section"
        self.assertEqual(public_reference(self.rows, self.teaching, "刚才那张图"), {})

    def test_context_includes_all_applicable_sections_but_no_private_wait(self):
        add_evidence(self.teaching, kind="learner.observation", ref="good", summary="一次受助的练习观察", section_uid="6.3",
                     data={"diagnostics": [{"section_uid": "6.3", "label": "邻接顺序", "status": "observed",
                                            "latest": {"assisted": True, "difference": "入队顺序", "answer": "private-answer"}}]})
        add_evidence(self.teaching, kind="learner.fact", ref="other", summary="另一小节", section_uid="8.3")
        state = {"current_action": {"capability": "demo", "method": "bfs", "reuse_example": True},
                 "tool_activity": [{"name": "simulate_example", "status": "failed", "code": "BAD_INPUT"}],
                 "pending_actions": [{"capability": "tutor", "step_id": 2}],
                 "demo_expectation": {"parameters": {"algorithm": "bfs", "start": "C"}}}
        turn_input = {"message": "用刚才那张图，把起点改成 C", "wait_kind": "clarification",
                      "wait_payload": {"prompt": "要从哪个点开始？", "expected_fields": ["start"],
                                       "scenario_practice": {"expected": "private-answer"}}}
        context = build_turn_context(state=state, teaching=self.teaching, turn_input=turn_input,
                                     message="从 C 开始", reference=public_reference(self.rows, self.teaching, "刚才那张图"),
                                     phase="coordinate", observation={"kind": "tool_error"}, remaining={},
                                     protected=False, personalization=True, section_uid="6.3")
        add_tool_outcomes(context, [{"name": "simulate_example"}, {"name": "unauthorized"}])
        self.assertEqual(context["intent"]["original"], turn_input["message"])
        self.assertEqual(context["requested_changes"], {"start": "C"})
        self.assertEqual(context["planned_changes"], {"start": "C"})
        self.assertNotIn("applied_changes", context)
        self.assertEqual(context["wait"]["transition"], "new_request")
        self.assertEqual(context["progress"]["last_result"]["status"], "failed")
        self.assertEqual([tool["name"] for tool in context["tool_outcomes"]], ["simulate_example"])
        self.assertEqual(len(context["learning_evidence"]), 1)
        self.assertTrue(context["learning_evidence"][0]["detail"]["assisted"])
        self.assertNotIn("private-answer", str(context))
        self.assertNotIn("另一小节", str(context))

    def test_independent_check_does_not_include_reference_or_learning_evidence(self):
        add_evidence(self.teaching, kind="learner.fact", ref="private", summary="答案", section_uid="6.3")
        context = build_turn_context(state={}, teaching=self.teaching, turn_input={}, message="刚才那题",
                                     reference={"parameters": {"edges": [["A", "B"]]}}, phase="route",
                                     observation={}, remaining={"tool_calls": 2}, protected=True,
                                     personalization=True, section_uid="6.3")
        self.assertNotIn("reference", context)
        self.assertNotIn("learning_evidence", context)
        self.assertEqual(context["remaining"]["tool_calls"], 2)
        self.assertEqual(public_wait({"prompt": "当前题", "expected": "X"}, "learner_answer"),
                         {"kind": "learner_answer", "prompt": "当前题"})

    def test_additions_are_dropped_before_required_context_when_budget_is_tight(self):
        context = bound_turn_context({"version": "v", "phase": "route", "intent": {"original": "请保留原图"},
                                      "tool_outcomes": [{"name": "tool", "delivers": "很长" * 700}]})
        self.assertEqual(context["dropped"], ["tool_outcomes"])
        self.assertLessEqual(estimate_tokens(json.dumps(context, ensure_ascii=False)), 640)
        fitted = fit_payload({"message": "请保留原图", "turn_context": {"reference": "字" * 800}}, max_tokens=400)
        self.assertEqual(fitted["message"], "请保留原图")
        self.assertNotIn("turn_context", fitted)
        self.assertIn("turn_context", fitted["_context_budget"]["dropped_fields"])
