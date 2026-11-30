"""验证时点 1 的角色结构、诊断证据边界与共用调用记录。"""
from __future__ import annotations

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError

from learning_agent.cli import export_schemas
from learning_agent.diagnosis_samples import DIAGNOSIS_SAMPLE_NAMES, inspect_diagnosis_sample, load_diagnosis_sample
from learning_agent.planner import PlanningAgent as LegacyPlanningAgent
from learning_agent.role_registry import describe_roles
from learning_agent.roles.diagnosis import DiagnosisInput, DiagnosisResult, assess_trigger, validate_diagnosis_result
from learning_agent.roles.planning import PlanningAgent
from learning_agent.roles.tutoring import TutoringInput, TutoringResult, validate_tutoring_input, validate_tutoring_result
from learning_agent.samples import ROOT, load_sample
from learning_agent.shared import CallBudget, CallRecord, RoleRejected, basis_from_input, make_call_record


class RoleContractTests(unittest.TestCase):
    def setUp(self):
        self.request, self.context, self.result, _ = load_diagnosis_sample("stuck_after_help")

    def input_with(self, change):
        data = self.request.model_dump()
        change(data)
        return DiagnosisInput.model_validate(data)

    def result_with(self, change):
        data = self.result.model_dump()
        change(data)
        return DiagnosisResult.model_validate(data)

    def assert_rejected(self, code, operation):
        with self.assertRaises(RoleRejected) as caught:
            operation()
        self.assertEqual(caught.exception.code, code)

    def test_two_contract_examples_are_not_live_diagnoses(self):
        for name in DIAGNOSIS_SAMPLE_NAMES:
            with self.subTest(sample=name):
                _, _, _, expected = load_diagnosis_sample(name)
                data = inspect_diagnosis_sample(name)
                self.assertFalse(data["diagnosis_performed"])
                self.assertEqual(data["mode"], "contract_example")
                self.assertEqual(data["trigger_assessment"]["reason_code"], expected["trigger_code"])
                self.assertEqual(data["example_result"]["status"], expected["status"])
                self.assertEqual(data["call_record"]["usage"], {"model_requests": 0, "tool_calls": 0})

    def test_automatic_gate_requires_two_different_failed_questions(self):
        self.assertEqual(assess_trigger(self.request, self.context).reason_code, "eligible_automatic")
        changes = (
            lambda data: data["evidence"].pop(),
            lambda data: data["evidence"][1].update(resource_id=data["evidence"][0]["resource_id"]),
            lambda data: data["evidence"][1].update(outcome="pass"),
            lambda data: data["evidence"][1].update(outcome="ungraded"),
        )
        for change in changes:
            with self.subTest(change=change):
                self.assertEqual(assess_trigger(self.input_with(change), self.context).reason_code, "not_enough_failures")

    def test_help_and_same_evidence_guard_do_not_change_task_state(self):
        request = self.input_with(lambda data: data.update(standard_help_unresolved=False))
        self.assertEqual(assess_trigger(request, self.context).reason_code, "help_not_exhausted")
        duplicate = self.input_with(lambda data: data.update(already_diagnosed_for_evidence=True))
        self.assertEqual(assess_trigger(duplicate, self.context).reason_code, "already_diagnosed")
        self.assertEqual(self.context.task_version, 1)

    def test_student_request_allows_insufficient_evidence_without_inventing_hypotheses(self):
        request = self.input_with(lambda data: data.update(trigger="student_request", evidence=[], already_diagnosed_for_evidence=True))
        self.assertEqual(assess_trigger(request, self.context).reason_code, "eligible_requested")
        result = self.result_with(lambda data: data.update(status="insufficient_evidence", hypotheses=[], verification_needs=[], planning_review_requested=False))
        validate_diagnosis_result(request, self.context, result)

    def test_business_faults_take_priority_over_ability_hypotheses(self):
        for fault in ("question_issue", "grading_issue", "writeback_issue", "pending_receipt"):
            with self.subTest(fault=fault):
                request = self.input_with(lambda data: data["evidence"][1].update(validity=fault))
                self.assertEqual(assess_trigger(request, self.context).reason_code, "business_issue")
                self.assert_rejected("DIAGNOSIS_NOT_ELIGIBLE", lambda: validate_diagnosis_result(request, self.context, self.result))

    def test_foreign_evidence_and_unauthorized_capabilities_are_rejected(self):
        other = self.input_with(lambda data: data["evidence"][0].update(student_id="fixture:student-b"))
        self.assert_rejected("EVIDENCE_SCOPE_DENIED", lambda: assess_trigger(other, self.context))
        scope = self.input_with(lambda data: data.update(focus_capability_id="fixture:unknown-capability"))
        self.assert_rejected("CAPABILITY_DENIED", lambda: assess_trigger(scope, self.context))

    def test_diagnosis_reuses_shared_context_and_version_checks(self):
        for field in ("task_version", "goal_version", "snapshot_version", "evidence_version", "catalog_version"):
            with self.subTest(field=field):
                current = replace(self.context, **{field: 2})
                self.assert_rejected("STALE_CONTEXT", lambda: assess_trigger(self.request, current))

    def test_hypotheses_cannot_invent_evidence_or_capability_ids(self):
        evidence = self.result_with(lambda data: data["hypotheses"][0].update(supporting_evidence_ids=["fixture:invented-evidence"]))
        self.assert_rejected("UNKNOWN_EVIDENCE", lambda: validate_diagnosis_result(self.request, self.context, evidence))
        scope = self.result_with(lambda data: data["hypotheses"][0].update(capability_id="fixture:invented-capability"))
        self.assert_rejected("CAPABILITY_DENIED", lambda: validate_diagnosis_result(self.request, self.context, scope))

    def test_passing_record_cannot_be_presented_as_failure_support(self):
        request = self.input_with(lambda data: (data.update(trigger="student_request"), data["evidence"][0].update(outcome="pass")))
        self.assert_rejected("INVALID_SUPPORT", lambda: validate_diagnosis_result(request, self.context, self.result))

    def test_verification_need_cannot_reference_unknown_hypothesis(self):
        result = self.result_with(lambda data: data["verification_needs"][0].update(related_hypothesis_ids=["fixture:unknown-hypothesis"]))
        self.assert_rejected("UNKNOWN_HYPOTHESIS", lambda: validate_diagnosis_result(self.request, self.context, result))

    def test_hard_conclusion_and_direct_writes_are_not_in_contract(self):
        for change in (
            lambda data: data["hypotheses"][0].update(assessment="confirmed"),
            lambda data: data["hypotheses"][0].update(uncertainty="  "),
            lambda data: data.update(mastery_delta=1),
            lambda data: data.update(task_completed=True),
            lambda data: data.update(activities=[]),
        ):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                self.result_with(change)

    def test_duplicate_attempts_cannot_count_as_multiple_failures(self):
        with self.assertRaises(ValidationError):
            self.input_with(lambda data: data["evidence"][1].update(attempt_id=data["evidence"][0]["attempt_id"]))

    def test_call_record_has_role_trace_basis_and_zero_usage(self):
        record = make_call_record("diagnosis", self.result, self.result.status, self.context)
        self.assertEqual(record.role, "diagnosis")
        self.assertEqual(record.trace_id, self.context.trace_id)
        self.assertEqual(record.based_on.evidence_version, self.context.evidence_version)
        self.assertEqual(CallRecord.model_validate_json(record.model_dump_json()), record)
        forged = self.result_with(lambda data: data.update(trace_id="fixture:other-trace"))
        self.assert_rejected("TRACE_MISMATCH", lambda: make_call_record("diagnosis", forged, forged.status, self.context))

    def test_records_cannot_hide_budget_overflow_or_fake_real_calls(self):
        over = self.result_with(lambda data: data.update(usage={"model_requests": 5, "tool_calls": 0}))
        self.assert_rejected("BUDGET_EXCEEDED", lambda: make_call_record("diagnosis", over, over.status, self.context))
        fake = self.result_with(lambda data: data.update(usage={"model_requests": 1, "tool_calls": 0}))
        self.assert_rejected("FIXTURE_USAGE_INVALID", lambda: make_call_record("diagnosis", fake, fake.status, self.context))
        with self.assertRaises(ValidationError):
            CallBudget(model_requests=5)

    def test_planning_import_and_optional_record_remain_compatible(self):
        self.assertIs(LegacyPlanningAgent, PlanningAgent)
        request, context, _ = load_sample("normal")
        proposal, record = PlanningAgent().plan_with_record(request, context)
        self.assertEqual(proposal.status, "proposed")
        self.assertEqual(record.role, "planning")
        self.assertEqual(record.decision_id, proposal.decision_id)

    def test_registry_marks_three_roles_as_model_ready(self):
        roles = {item["role"]: item for item in describe_roles()}
        self.assertEqual(set(roles), {"planning", "diagnosis", "tutoring"})
        self.assertTrue(all(item["status"] == "model_ready" for item in roles.values()))
        self.assertTrue(all(item["tool_ports_status"] == "declared_only" for item in roles.values()))

    def test_capability_registry_uses_three_roles_and_marks_fallbacks_and_deprecations(self):
        from learning_agent.role_registry import capability_for_endpoint, describe_capabilities

        capabilities = {item["capability_id"]: item for item in describe_capabilities()}
        self.assertEqual({item["role"] for item in capabilities.values()},
                         {"planning", "diagnosis", "tutoring"})
        self.assertEqual(capabilities["planning.understand_goal"]["role"], "planning")
        self.assertEqual(capabilities["planning.generic_plan"]["endpoint"], "/v2/plan")
        self.assertEqual(capabilities["planning.legacy_plan"]["status"], "deprecated")
        self.assertTrue(capabilities["planning.legacy_plan"]["deprecated"])
        self.assertEqual(capabilities["planning.local_replan"]["status"], "fallback")
        self.assertEqual(capabilities["tutoring.section_qa"]["role"], "tutoring")
        self.assertEqual(capabilities["tutoring.section_tutoring"]["role"], "tutoring")
        self.assertEqual(capability_for_endpoint("/v2/plan")["capability_id"], "planning.generic_plan")
        self.assertIsNone(capability_for_endpoint("/plan", "GET"))

    def test_service_registry_covers_every_http_route_once(self):
        from learning_agent.role_registry import SERVICE_ENDPOINTS, describe_capabilities

        registered = {(item["method"], item["endpoint"]) for item in describe_capabilities()}
        registered.update((item["method"], item["endpoint"]) for item in SERVICE_ENDPOINTS)
        expected = {
            ("POST", "/plan"), ("POST", "/v2/plan"), ("POST", "/diagnose"),
            ("POST", "/tutor"), ("POST", "/replan-local"), ("POST", "/understand-goal"),
            ("POST", "/ask-section"), ("POST", "/tutor-section"), ("POST", "/extract-drawing-intent"),
            ("POST", "/teaching/step"), ("POST", "/route-capability"), ("POST", "/workspace/step"),
            ("GET", "/health"), ("GET", "/ready"), ("GET", "/version"), ("GET", "/metrics"),
            ("GET", "/capabilities"), ("POST", "/choose-learning-tool"),
        }
        self.assertEqual(registered, expected)
        self.assertEqual(len(registered), len(describe_capabilities()) + len(SERVICE_ENDPOINTS))

    def test_all_new_schemas_match_exported_models(self):
        with TemporaryDirectory() as directory:
            export_schemas(Path(directory))
            for model in (DiagnosisInput, DiagnosisResult, TutoringInput, TutoringResult, CallRecord):
                file = model.__name__ + ".schema.json"
                self.assertEqual(json.loads((Path(directory) / file).read_text(encoding="utf-8")), model.model_json_schema())
                self.assertEqual(json.loads((ROOT / "schemas" / file).read_text(encoding="utf-8")), model.model_json_schema())


class TutoringBoundaryTests(unittest.TestCase):
    def setUp(self):
        planning, context, _ = load_sample("normal")
        self.context = replace(context, activity_id="fixture:activity-1")
        data = planning.model_dump()
        data.update(schema_version="learning-tutoring.v0.1", activity_id=self.context.activity_id,
                    candidate_id="fixture:practice-01", request_kind="hint", student_question="第一步应该先看哪里？")
        self.request = TutoringInput.model_validate(data)
        self.result = TutoringResult(
            decision_id="fixture:tutoring-decision", trace_id=context.trace_id, based_on=basis_from_input(self.request),
            activity_id=self.context.activity_id, candidate_id=self.request.candidate_id, help_mode="hint",
            text="先指出你认为应该最早访问的结点，并说明依据。", citation_candidate_ids=["fixture:material-01"],
        )

    def test_hint_contract_returns_same_activity_and_shared_call_record(self):
        validate_tutoring_result(self.request, self.context, self.result)
        record = make_call_record("tutoring", self.result, "assistance", self.context)
        self.assertEqual(record.role, "tutoring")

    def test_explanation_requires_explicit_backend_answer_permission(self):
        data = self.request.model_dump()
        data["request_kind"] = "explanation"
        request = TutoringInput.model_validate(data)
        with self.assertRaises(RoleRejected) as caught:
            validate_tutoring_input(request, self.context)
        self.assertEqual(caught.exception.code, "ANSWER_ACCESS_DENIED")
        validate_tutoring_input(request, replace(self.context, answer_permission="reference_allowed"))

    def test_hint_cannot_include_reference_or_switch_activity(self):
        for update, code in (({"reference_answer_included": True}, "ANSWER_ACCESS_DENIED"), ({"activity_id": "fixture:other-activity"}, "TUTORING_TARGET_MISMATCH")):
            result = TutoringResult.model_validate(dict(self.result.model_dump(), **update))
            with self.subTest(code=code), self.assertRaises(RoleRejected) as caught:
                validate_tutoring_result(self.request, self.context, result)
            self.assertEqual(caught.exception.code, code)

    def test_unrelated_verification_question_cannot_be_used_as_teaching_material(self):
        result = TutoringResult.model_validate(dict(self.result.model_dump(), citation_candidate_ids=["fixture:verify-01"]))
        with self.assertRaises(RoleRejected) as caught:
            validate_tutoring_result(self.request, self.context, result)
        self.assertEqual(caught.exception.code, "CITATION_DENIED")
