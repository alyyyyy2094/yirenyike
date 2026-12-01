"""架构扩展路线：契约版本、换教法、上下文清单和算法口径登记。"""
from __future__ import annotations

import pytest

from app.services.learning_algorithm_conventions import (
    bfs_observation,
    convention_for,
    kmp_next_conventions,
    queue_steps,
)
from app.services.teaching_runtime.context_budget import compile_context, fit_payload
from app.services.teaching_runtime.p4 import actions, contract, pilot
from app.services.teaching_experiment import assign_group, summarize
from app.services.teaching_runtime.p4.state import TeachingState, TeachingStrategyAttempt


def _attempt(outcome: str, evidence_ref: str) -> TeachingStrategyAttempt:
    return TeachingStrategyAttempt(outcome=outcome, evidence_ref=evidence_ref, action="")


def test_contract_freezes_versions_and_rejects_changed_stage():
    graph = pilot.Graph(
        edges=[("A", "B1"), ("A", "B2"), ("B1", "D"), ("B2", "D")],
        start="A", neighbor_order={"A": ["B2", "B1"]},
    )
    question = pilot.Question(problem=graph, field="queue", vertex="A")
    wait = pilot.PilotWait(case_id="turn-1", mode="fixed", question=question, stage="probe", focus="fifo")

    frozen = contract.freeze(wait)
    assert frozen.contract_id
    assert frozen.problem_version == "pilot-bfs/1"
    assert frozen.bank_version == "teaching-pilot-v1"
    assert contract.verify(frozen)
    assert not contract.verify(frozen.model_copy(update={"stage": "practice"}))

    # 旧快照没有契约字段时仍可恢复，不把历史等待判成损坏。
    assert contract.verify(wait)


def test_contract_keeps_rule_version_for_course_question():
    from app.services.teaching_runtime.p4.course_checkpoints import select_question

    question = select_question("bfs", "queue_state", "probe", set())
    assert question is not None
    wait = pilot.PilotWait(case_id="turn-2", mode="fixed", question=question, stage="probe", focus="queue_state")
    frozen = contract.freeze(wait)
    assert frozen.problem_version == question.rule_version
    assert frozen.bank_version == "course-checkpoint-v1"
    assert contract.verify(frozen)
    restored = pilot.PilotWait.model_validate(frozen.model_dump(mode="json"))
    assert contract.verify(restored)


def test_action_switch_only_moves_on_new_verified_misses():
    state = TeachingState()
    state.strategy_attempts = [_attempt("hint_requested", "practice:1")]
    first = actions.decide_action(state, outcome="independent_incorrect", focus="fifo")
    assert first.action == "continue_hint"
    assert first.consecutive_misses == 1

    state.strategy_attempts.append(_attempt("independent_incorrect", "practice:fifo:1"))
    second = actions.decide_action(state, outcome="independent_incorrect", focus="fifo")
    assert second.action == "short_example"
    assert second.consecutive_misses == 2

    state.strategy_attempts.append(_attempt("independent_incorrect", "practice:fifo:2"))
    third = actions.decide_action(state, outcome="independent_incorrect", focus="fifo")
    assert third.action == "prerequisite"

    # 请求提示不推动动作变化。
    hint = actions.decide_action(state, outcome="hint_requested", focus="fifo")
    assert hint.action == "continue_hint"


def test_action_switch_prefers_orientation_and_respects_independent_check():
    state = TeachingState()
    orientation = actions.decide_action(state, outcome="independent_incorrect", focus="orientation")
    assert orientation.action == "check_orientation"
    independent = actions.decide_action(
        state, outcome="independent_incorrect", focus="fifo", independent_check=True,
    )
    assert independent.action == "independent_transfer"


def test_pilot_action_sequence_keeps_stage_order():
    probe = actions.next_pilot_action(
        stage="probe", focus="fifo", correct=False, direction_needed=True, probes=0,
    )
    assert probe.action == "check_orientation"
    practice = actions.next_pilot_action(
        stage="probe", focus="fifo", correct=False, direction_needed=False, probes=1,
    )
    assert practice.action == "continue_hint"
    contrast = actions.next_pilot_action(
        stage="practice", focus="fifo", correct=False, direction_needed=False, probes=1,
    )
    assert contrast.action == "contrast_rule"
    transfer = actions.next_pilot_action(
        stage="contrast", focus="fifo", correct=False, direction_needed=False, probes=1,
    )
    assert transfer.action == "independent_transfer"
    finish = actions.next_pilot_action(
        stage="transfer", focus="fifo", correct=True, direction_needed=False, probes=1,
    )
    assert finish.action == "finish"


def test_context_manifest_keeps_required_and_records_optional_drops():
    payload = {
        "schema_version": "v1",
        "role": "coordinator",
        "student_id": "1",
        "course_id": 10,
        "capability": "tutor",
        "message": "请演示 BFS",
        "last_observation": {"kind": "practice"},
        "teaching_state": {
            "task": {}, "capability": "tutor", "goal": {}, "constraints": [],
            "strategy": {}, "scaffold": {}, "evidence": [{"id": "ev1"}],
            "pending": None, "version": 1, "history": ["h" * 500] * 20,
        },
        "teaching_policy": {
            "answer_policy": "hints_only", "max_hint_rung": 2, "hint_rung": 1,
            "scaffold_level": 1, "recommended_strategy": "contrast",
            "next_action": "short_example", "details": "长" * 2000,
        },
        "permissions": {"independent_check": False},
        "budget": {"model_calls_left": 1},
        "personalization_context": {"weakness": "x" * 5000},
        "available_actions": [{"name": "simulate_example", "description": "d" * 500}],
    }
    compiled = compile_context(payload, max_tokens=1500)
    fitted, meta = compiled.payload, compiled.manifest
    assert compiled.fits
    assert "_context_budget" not in fitted
    assert meta["manifest_version"] == "teaching-context/1.0.0"
    assert meta["missing_required"] == []
    assert "personalization_context" not in fitted
    assert "teaching_policy.details" in meta["dropped_fields"]
    assert "teaching_state.history" in meta["dropped_fields"]
    assert "next_action" in meta["required_policy_kept"]
    assert "evidence" in meta["required_state_kept"]
    assert meta["program_finalize"] is False


def test_context_manifest_marks_required_overflow_for_program_finalize():
    fitted = fit_payload({"teaching_policy": {"answer_policy": "hints_only", "max_hint_rung": 2}},
                         max_tokens=16)
    meta = fitted["_context_budget"]
    assert meta["fits"] is False
    assert meta["program_finalize"] is True
    assert meta["required_policy_kept"] == ["answer_policy", "max_hint_rung"]


def test_circular_queue_counter_and_spare_slot_agree_on_legal_sequence():
    operations = [1, 2, None, 3]
    counter = queue_steps(4, operations, mode="counter")
    spare = queue_steps(4, operations, mode="spare_slot")
    assert [step["count"] for step in counter] == [1, 2, 1, 2]
    assert [step["count"] for step in spare] == [1, 2, 1, 2]
    assert counter[-1]["slots"] == spare[-1]["slots"] == [None, 2, 3, None]

    # 预留空位口径的数组长度 4 只能放 3 个元素。
    full = queue_steps(4, [1, 2, 3, 4], mode="spare_slot")
    assert full[-1]["count"] == 3
    assert "队满" in full[-1]["text"]


def test_kmp_dual_conventions_and_registry():
    arrays = kmp_next_conventions("ABABA")
    assert arrays["zero_based"] == [value - 1 for value in arrays["textbook_1based"]]
    assert convention_for("quicksort").key == "quick_partition"
    assert convention_for("kmp").index_bases == (1, 0)
    assert convention_for("circular_queue").capacity_modes == ("counter", "spare_slot")
    with pytest.raises(ValueError):
        queue_steps(4, [1], mode="unknown")


def test_shadow_decision_audits_active_choice_without_changing_fixed():
    fixed, _ = pilot.choose_question("bfs", "fifo", "probe", set(), "fixed")
    shadow = pilot.shadow_decision("bfs", "fifo", "probe", set())
    assert fixed is not None
    assert shadow is not None
    assert shadow["fixed_field"] == fixed.field
    assert shadow["active_field"] in {"queue", "added"}
    assert shadow["steps_saved"] >= 0
    # 非诊断阶段不产生影子推荐。
    assert pilot.shadow_decision("bfs", "fifo", "practice", set()) is None


def test_experiment_assignment_is_stable_and_balanced():
    assert assign_group(66, 10) == assign_group(66, 10)
    assert {assign_group(student, 10) for student in range(1, 40)} == {"A", "B", "C"}
    assert assign_group(66, 10, version="bfs-transfer/2") in {"A", "B", "C"}


def test_experiment_summary_keeps_missing_followup_in_denominator():
    rows = [
        {"group": "A", "first_attempt": True, "first_correct": True, "assisted": False,
         "returned": True, "delayed_attempt": True, "delayed_correct": False, "minutes": 4, "steps": 3},
        {"group": "A", "first_attempt": True, "first_correct": False, "assisted": True,
         "returned": False, "delayed_attempt": False, "delayed_correct": False, "minutes": 6, "steps": 5},
        {"group": "B", "first_attempt": True, "first_correct": True, "assisted": False,
         "returned": True, "delayed_attempt": True, "delayed_correct": True, "minutes": 3, "steps": 2},
    ]
    report = summarize(rows)
    groups = {item["group"]: item for item in report["groups"]}
    assert groups["A"]["assigned"] == 2
    assert groups["A"]["first_accuracy"] == 0.5
    assert groups["A"]["return_rate"] == 0.5
    assert groups["A"]["delayed_accuracy"] == 0.0
    assert groups["B"]["delayed_accuracy"] == 1.0
    assert groups["C"]["assigned"] == 0
    assert groups["C"]["first_accuracy"] is None


def test_bfs_observation_uses_frozen_neighbor_order():
    edges = [("A", "B1"), ("A", "B2"), ("B1", "D"), ("B2", "D")]
    assert bfs_observation(edges, "A", vertex="A", neighbor_order={"A": ["B2", "B1"]}) == ("B2", "B1")
    assert bfs_observation(
        edges, "A", vertex="A", neighbor_order={"A": ["B2", "B1"]}, field="added",
    ) == ("B2", "B1")
