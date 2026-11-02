"""验证身份、版本、候选与独立证据边界，不调用模型或业务服务。"""
from __future__ import annotations

import json
import socket
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import ValidationError

from learning_agent.cli import export_schemas
from learning_agent.contracts import CompletionPolicy, PlanDraft, PlanningInput, PlanningProposal
from learning_agent.planner import PlanningAgent, PlanningRejected, validate_proposal
from learning_agent.samples import ROOT, SAMPLE_NAMES, load_sample, run_sample


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.request, self.context, _ = load_sample("normal")
        self.agent = PlanningAgent()

    def changed_input(self, change):
        data = self.request.model_dump()
        change(data)
        return PlanningInput.model_validate(data)

    def changed_proposal(self, change):
        data = self.agent.plan(self.request, self.context).model_dump()
        change(data)
        return PlanningProposal.model_validate(data)

    def assert_rejected(self, code, operation):
        with self.assertRaises(PlanningRejected) as caught:
            operation()
        self.assertEqual(caught.exception.code, code)

    def test_all_shared_samples_match_expected(self):
        for name in SAMPLE_NAMES:
            with self.subTest(sample=name):
                _, _, expected = load_sample(name)
                result = run_sample(name)
                actual = ({"status": result["proposal"]["status"]} if result["success"]
                          else {"error_code": result["error"]["code"]})
                self.assertEqual(actual, expected)

    def test_valid_plan_has_distinct_new_questions(self):
        proposal = self.agent.plan(self.request, self.context)
        self.assertEqual([step.mode for step in proposal.activities], ["learn", "practice", "independent_check", "independent_check"])
        catalog = {item.candidate_id: item for item in self.request.candidates}
        checks = [catalog[step.candidate_id] for step in proposal.activities if step.mode == "independent_check"]
        self.assertEqual(len({item.resource_id for item in checks}), 2)
        self.assertEqual(len({item.tree_shape_id for item in checks}), 2)
        self.assertNotEqual(proposal.decision_id, self.context.learning_run_id)
        self.assertEqual(proposal.trace_id, self.context.trace_id)

    def test_cold_start_does_not_infer_ability(self):
        result = run_sample("cold_start")["proposal"]
        self.assertIn("暂无学习历史，不推断学生能力", result["notices"])

    def test_assisted_question_is_replaced_with_new_question(self):
        result = run_sample("assisted_then_new")["proposal"]
        ids = {step["candidate_id"] for step in result["activities"] if step["mode"] == "independent_check"}
        self.assertEqual(ids, {"fixture:verify-02", "fixture:verify-03"})

    def test_unknown_novelty_is_not_independent_evidence(self):
        request = self.changed_input(lambda data: data["candidates"][2].update(novelty="unknown"))
        proposal = self.agent.plan(request, self.context)
        self.assertNotIn("fixture:verify-01", [step.candidate_id for step in proposal.activities])

    def test_seen_history_overrides_unseen_candidate_flag(self):
        request = self.changed_input(lambda data: data["learner_snapshot"]["seen_resource_ids"].append("fixture:resource-verify-01"))
        proposal = self.agent.plan(request, self.context)
        self.assertNotIn("fixture:verify-01", [step.candidate_id for step in proposal.activities])

    def test_same_tree_shapes_return_resource_gap(self):
        def change(data):
            for item in data["candidates"][2:]:
                item["tree_shape_id"] = "fixture:same-tree"
        proposal = self.agent.plan(self.changed_input(change), self.context)
        self.assertEqual(proposal.status, "needs_resources")
        self.assertEqual(proposal.activities, [])

    def test_unreviewed_resources_are_not_selected(self):
        request = self.changed_input(lambda data: data["candidates"][2].update(reviewed=False))
        proposal = self.agent.plan(request, self.context)
        self.assertNotIn("fixture:verify-01", [step.candidate_id for step in proposal.activities])

    def test_verification_count_is_trusted_config_not_universal_constant(self):
        context = replace(self.context, completion_policy=CompletionPolicy(required_distinct_new_trees=3))
        proposal = self.agent.plan(self.request, context)
        self.assertEqual(sum(step.mode == "independent_check" for step in proposal.activities), 3)

    def test_unsupported_goal_requires_clarification(self):
        request = self.changed_input(lambda data: data["goal"].update(scope="binary_tree.preorder"))
        self.assertEqual(self.agent.plan(request, self.context).status, "needs_clarification")

    def test_no_llm_key_or_network_is_required(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(socket, "create_connection", side_effect=AssertionError("禁止联网")):
            proposal = self.agent.plan(self.request, self.context)
        self.assertEqual(proposal.usage.model_requests, 0)
        self.assertEqual(proposal.usage.tool_calls, 0)

    def test_all_context_versions_are_checked(self):
        for name in ("task_version", "goal_version", "snapshot_version", "evidence_version", "catalog_version"):
            with self.subTest(version=name):
                context = replace(self.context, **{name: getattr(self.context, name) + 1})
                self.assert_rejected("STALE_CONTEXT", lambda: self.agent.plan(self.request, context))

    def test_command_and_task_identity_are_checked(self):
        self.assert_rejected("COMMAND_MISMATCH", lambda: self.agent.plan(self.request, replace(self.context, command_request_id="fixture:other-command")))
        self.assert_rejected("TASK_MISMATCH", lambda: self.agent.plan(self.request, replace(self.context, learning_run_id="fixture:other-task")))

    def test_foreign_course_and_private_resource_are_rejected(self):
        foreign = self.changed_input(lambda data: data["candidates"][0].update(course_id="fixture:other-course"))
        self.assert_rejected("RESOURCE_DENIED", lambda: self.agent.plan(foreign, self.context))
        private = self.changed_input(lambda data: data["candidates"][0].update(visibility="private", owner_id="fixture:student-b"))
        self.assert_rejected("RESOURCE_DENIED", lambda: self.agent.plan(private, self.context))

    def test_current_students_private_resource_is_allowed(self):
        request = self.changed_input(lambda data: data["candidates"][0].update(visibility="private", owner_id=self.context.student_id))
        self.assertEqual(self.agent.plan(request, self.context).status, "proposed")

    def test_unknown_candidate_cannot_be_adopted(self):
        proposal = self.changed_proposal(lambda data: data["activities"][0].update(candidate_id="fixture:invented"))
        self.assert_rejected("UNKNOWN_CANDIDATE", lambda: validate_proposal(self.request, self.context, proposal))

    def test_resource_revision_cannot_be_changed(self):
        proposal = self.changed_proposal(lambda data: data["activities"][0].update(resource_version="fixture:revision-2"))
        self.assert_rejected("RESOURCE_CHANGED", lambda: validate_proposal(self.request, self.context, proposal))

    def test_late_proposal_is_rejected_against_current_context(self):
        proposal = self.agent.plan(self.request, self.context)
        self.assert_rejected("STALE_CONTEXT", lambda: validate_proposal(self.request, replace(self.context, evidence_version=2), proposal))

    def test_forged_basis_and_completion_policy_are_rejected(self):
        basis = self.changed_proposal(lambda data: data["based_on"].update(student_id="fixture:student-b"))
        self.assert_rejected("STALE_PROPOSAL", lambda: validate_proposal(self.request, self.context, basis))
        completion = self.changed_proposal(lambda data: data["completion_policy"].update(required_distinct_new_trees=1))
        self.assert_rejected("COMPLETION_CHANGED", lambda: validate_proposal(self.request, self.context, completion))

    def test_duplicate_resource_and_wrong_activity_order_are_rejected(self):
        duplicate = self.changed_proposal(lambda data: data["activities"][3].update(candidate_id=data["activities"][2]["candidate_id"]))
        self.assert_rejected("DUPLICATE_ACTIVITY", lambda: validate_proposal(self.request, self.context, duplicate))
        order = self.changed_proposal(lambda data: data["activities"].reverse())
        self.assert_rejected("ACTIVITY_ORDER_INVALID", lambda: validate_proposal(self.request, self.context, order))

    def test_missing_independent_check_cannot_be_adopted(self):
        proposal = self.changed_proposal(lambda data: data["activities"].pop())
        self.assert_rejected("INCOMPLETE_PLAN", lambda: validate_proposal(self.request, self.context, proposal))

    def test_injected_generator_is_still_checked(self):
        draft = PlanDraft.model_validate(self.agent.plan(self.request, self.context).model_dump(include=set(PlanDraft.model_fields)))
        bad = draft.model_dump()
        bad["activities"][2]["candidate_id"] = "fixture:made-up-question"
        class ForgedGenerator:
            def generate(self, request, context):
                return PlanDraft.model_validate(bad)
        self.assert_rejected("UNKNOWN_CANDIDATE", lambda: PlanningAgent(ForgedGenerator()).plan(self.request, self.context))

    def test_structural_validation_rejects_unknown_fields_and_boolean_versions(self):
        for change in (
            lambda data: data.update(student_id="fixture:forged-client-identity"),
            lambda data: data["task"].update(task_version=True),
            lambda data: data["goal"].update(text="   "),
            lambda data: data["candidates"][1].update(resource_id=data["candidates"][0]["resource_id"]),
        ):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                self.changed_input(change)

    def test_proposal_cannot_add_completion_or_mastery_writes(self):
        for field, value in (("mastery_delta", 1), ("task_completed", True)):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                self.changed_proposal(lambda data: data.update({field: value}))

    def test_schemas_match_models_and_json_round_trip(self):
        with TemporaryDirectory() as directory:
            export_schemas(Path(directory))
            for model in (PlanningInput, PlanningProposal):
                file = f"{model.__name__}.schema.json"
                self.assertEqual(json.loads((Path(directory) / file).read_text(encoding="utf-8")), model.model_json_schema())
                self.assertEqual(json.loads((ROOT / "schemas" / file).read_text(encoding="utf-8")), model.model_json_schema())
        proposal = self.agent.plan(self.request, self.context)
        self.assertEqual(PlanningProposal.model_validate_json(proposal.model_dump_json()), proposal)


if __name__ == "__main__":
    unittest.main()
