"""离线回放架构扩展路线：契约、上下文、换教法、算法口径和选题对照。

只读运行，不连数据库、不调用模型、不写正式账本。输出用于工程回放和
变更前后对比；真人学习效果、真实设备和目标生产环境仍需单独验收。
"""
from __future__ import annotations

import json
from itertools import product

from app.services.learning_algorithm_conventions import (
    bfs_observation,
    convention_for,
    kmp_next_conventions,
    queue_steps,
)
from app.services.learning_example_algorithms import quick_partition_trace
from app.services.teaching_experiment import assign_group, summarize
from app.services.teaching_runtime.context_budget import compile_context, fit_payload
from app.services.teaching_runtime.p4 import actions, contract, pilot
from app.services.teaching_runtime.p4.course_checkpoints import select_question
from app.services.teaching_runtime.p4.state import TeachingState, TeachingStrategyAttempt
from tools.evaluate_checkpoint_pilot import check_choice


def _attempt(outcome: str, evidence_ref: str) -> TeachingStrategyAttempt:
    return TeachingStrategyAttempt(outcome=outcome, evidence_ref=evidence_ref)


def check_contract() -> dict:
    graph = pilot.Graph(
        edges=[("A", "B1"), ("A", "B2"), ("B1", "D"), ("B2", "D")],
        start="A", neighbor_order={"A": ["B2", "B1"]},
    )
    question = pilot.Question(problem=graph, field="queue", vertex="A")
    wait = pilot.PilotWait(case_id="turn-1", mode="fixed", question=question, stage="probe", focus="fifo")
    frozen = contract.freeze(wait)
    assert contract.verify(frozen)
    assert not contract.verify(frozen.model_copy(update={"stage": "practice"}))
    assert contract.verify(wait)  # 旧快照兼容

    rule = select_question("bfs", "queue_state", "probe", set())
    assert rule is not None
    rule_wait = contract.freeze(pilot.PilotWait(
        case_id="turn-2", mode="fixed", question=rule, stage="probe", focus="queue_state",
    ))
    assert contract.verify(rule_wait)
    return {
        "pilot_contracts": 1,
        "course_contracts": 1,
        "tamper_rejected": 1,
        "legacy_snapshots_accepted": 1,
        "problem_versions": [frozen.problem_version, rule_wait.problem_version],
    }


def check_context() -> dict:
    payload = {
        "schema_version": "v1", "role": "coordinator", "student_id": "1", "course_id": 10,
        "capability": "tutor", "message": "请演示 BFS", "last_observation": {"kind": "practice"},
        "teaching_state": {
            "task": {}, "capability": "tutor", "goal": {}, "constraints": [], "strategy": {},
            "scaffold": {}, "evidence": [{"id": "ev1"}], "pending": None, "version": 1,
            "history": ["h" * 500] * 20,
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
    assert meta["missing_required"] == []
    assert "personalization_context" not in fitted
    assert "teaching_policy.details" in meta["dropped_fields"]
    assert "teaching_state.history" in meta["dropped_fields"]
    assert "evidence" in meta["required_state_kept"]

    overflow = fit_payload({"teaching_policy": {"answer_policy": "hints_only", "max_hint_rung": 2}},
                           max_tokens=16)
    assert overflow["_context_budget"]["program_finalize"] is True
    return {
        "required_fields_kept": len(meta["required_fields"]),
        "optional_dropped": len(meta["dropped_fields"]),
        "required_overflow_program_finalize": overflow["_context_budget"]["program_finalize"],
        "manifest_version": meta["manifest_version"],
    }


def check_actions() -> dict:
    state = TeachingState()
    first = actions.decide_action(state, outcome="independent_incorrect", focus="fifo")
    state.strategy_attempts.append(_attempt("independent_incorrect", "practice:fifo:1"))
    second = actions.decide_action(state, outcome="independent_incorrect", focus="fifo")
    state.strategy_attempts.append(_attempt("independent_incorrect", "practice:fifo:2"))
    third = actions.decide_action(state, outcome="independent_incorrect", focus="fifo")
    hint = actions.decide_action(state, outcome="hint_requested", focus="fifo")
    independent = actions.decide_action(
        state, outcome="independent_incorrect", focus="fifo", independent_check=True,
    )
    assert [first.action, second.action, third.action] == [
        "continue_hint", "short_example", "prerequisite",
    ]
    assert hint.action == "continue_hint"
    assert independent.action == "independent_transfer"
    return {
        "sequence": [first.action, second.action, third.action],
        "hint_request_kept_stage": hint.action == "continue_hint",
        "independent_check_transfer": independent.action == "independent_transfer",
    }


def check_conventions() -> dict:
    operations = [1, 2, None, 3]
    counter = queue_steps(4, operations, mode="counter")
    spare = queue_steps(4, operations, mode="spare_slot")
    assert [step["count"] for step in counter] == [step["count"] for step in spare]
    assert counter[-1]["slots"] == spare[-1]["slots"]

    arrays = kmp_next_conventions("ABABA")
    assert arrays["zero_based"] == [value - 1 for value in arrays["textbook_1based"]]
    edges = [("A", "B1"), ("A", "B2"), ("B1", "D"), ("B2", "D")]
    assert bfs_observation(edges, "A", vertex="A", neighbor_order={"A": ["B2", "B1"]}) == ("B2", "B1")

    partitions = 0
    for length in range(2, 6):
        for sequence in product((-1, 0, 1), repeat=length):
            for index, pivot in enumerate(sequence):
                problem = pilot.Partition(values=list(sequence), pivot_index=index)
                question = pilot.Question(problem=problem, field="partition")
                final = tuple(map(int, pilot.expected(question)))
                position = int(pilot.expected(pilot.Question(problem=problem, field="pivot_index"))[0])
                assert sorted(final) == sorted(sequence)
                assert final[position] == pivot
                assert all(item <= pivot for item in final[:position])
                assert all(item >= pivot for item in final[position + 1:])
                assert quick_partition_trace(problem.values, pivot_index=index)[-1]["pivot_position"] == position
                partitions += 1
    return {
        "queue_modes": list(convention_for("circular_queue").capacity_modes),
        "queue_legal_sequence_agrees": True,
        "kmp_bases": list(convention_for("kmp").index_bases),
        "quick_partition_invariants": partitions,
        "bfs_custom_order": True,
    }


def check_experiment() -> dict:
    distribution = {"A": 0, "B": 0, "C": 0}
    for student in range(1, 601):
        distribution[assign_group(student, 10)] += 1
    assert sum(distribution.values()) == 600
    assert max(distribution.values()) - min(distribution.values()) <= 30
    demo = summarize([
        {"group": "A", "first_attempt": True, "first_correct": True, "assisted": False,
         "returned": True, "delayed_attempt": True, "delayed_correct": False, "minutes": 4, "steps": 3},
        {"group": "A", "first_attempt": True, "first_correct": False, "assisted": True,
         "returned": False, "delayed_attempt": False, "delayed_correct": False, "minutes": 6, "steps": 5},
    ])
    assert demo["groups"][0]["return_rate"] == 0.5
    return {
        "distribution_600": distribution,
        "max_min_gap": max(distribution.values()) - min(distribution.values()),
        "missing_followup_kept_in_denominator": True,
        "window_hours": demo["window_hours"],
    }


def main() -> None:
    report = {
        "contract": check_contract(),
        "context": check_context(),
        "actions": check_actions(),
        "conventions": check_conventions(),
        "experiment": check_experiment(),
        "selection": {
            "bfs": check_choice("bfs", ("fifo", "discovery", "orientation")),
            "quick_partition": check_choice("quick_partition", ("scan", "hole", "pivot")),
        },
        "boundaries": [
            "不连数据库、不调用模型、不写正式账本",
            "真人学习效果、真实设备、弱网和目标生产环境未覆盖",
        ],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
