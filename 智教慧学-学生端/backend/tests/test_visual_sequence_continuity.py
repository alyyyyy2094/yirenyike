"""W03-G 连续序列接续轨迹独立交叉测试。"""
import asyncio
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.services import visual_pipeline as pipeline
from app.services.visual_sequence_trace import check_sequence, replay_sequence
from tools import visual_sequence_audit as audit

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _details_by_kind(details, kind):
    return [item for item in details if item["kind"] == kind]


def _run_check_plan(acceptance, scripted):
    calls = []

    async def call(phase, **kwargs):
        calls.append((phase, kwargs))
        index = len(calls) - 1
        if index >= len(scripted):
            raise AssertionError("unexpected extra plan_check call")
        entry = scripted[index]
        if entry == "invalid_output":
            raise pipeline.InvalidVisualOutput()
        return copy.deepcopy(entry)

    task = pipeline.check_plan(
        call, {}, {"acceptance": copy.deepcopy(acceptance)}
    )
    try:
        result = asyncio.run(task)
    except Exception as exc:  # noqa: BLE001 - 测试收集真实异常类型
        return calls, exc, None
    return calls, None, result


def test_reference_model_matches_production_replay_on_generated_specs():
    groups = audit.generate_groups(audit.DEFAULT_SEED)
    specs = []
    for group in groups:
        for criterion in group["base"] + [group["reset"]]:
            specs.append(
                {
                    "initial": criterion["trace"]["initial"],
                    "steps": criterion["trace"]["steps"],
                }
            )
    specs.extend(
        [
            {
                "initial": [],
                "steps": [
                    {"op": "remove", "end": "left"},
                    {"op": "peek", "end": "right"},
                    {"op": "insert", "end": "left", "value": 1},
                    {"op": "reset"},
                ],
            },
            {
                "initial": ["1", 1, "1", 1],
                "steps": [
                    {"op": "remove", "end": "left"},
                    {"op": "insert", "end": "right", "value": "1"},
                    {"op": "peek", "end": "right"},
                ],
            },
        ]
    )
    for spec in specs:
        independent = audit.reference_replay(spec)
        produced = replay_sequence(spec)
        assert independent == produced
        assert check_sequence(spec, independent) == {
            "status": "agree",
            "differences": [],
        }


def test_reference_model_is_type_strict_and_isolates_frames():
    spec = {
        "initial": ["1", 1, 1],
        "steps": [
            {"op": "peek", "end": "left"},
            {"op": "peek", "end": "right"},
            {"op": "remove", "end": "left"},
            {"op": "reset"},
        ],
    }
    snapshot = copy.deepcopy(spec)
    frames = audit.reference_replay(spec)
    assert spec == snapshot
    assert [frame["result"] for frame in frames[:3]] == ["1", 1, "1"]
    assert frames[2]["items"] == [1, 1]
    assert frames[3]["items"] == ["1", 1, 1]
    frames[0]["items"].append("mutated")
    assert frames[1]["items"] == ["1", 1, 1]
    assert frames[3]["items"] == ["1", 1, 1]

    for bad_spec in (
        {"initial": [True], "steps": [{"op": "reset"}]},
        {"initial": [1.0], "steps": [{"op": "reset"}]},
        {"initial": [""], "steps": [{"op": "reset"}]},
        {"initial": [], "steps": [{"op": "insert", "end": "middle", "value": 1}]},
    ):
        with pytest.raises(ValueError):
            audit.reference_replay(bad_spec)


def test_generated_groups_cover_required_synthetic_features():
    first = audit.generate_groups(audit.DEFAULT_SEED)
    second = audit.generate_groups(audit.DEFAULT_SEED)
    other = audit.generate_groups(audit.DEFAULT_SEED + 1)
    assert first == second
    assert first != other
    assert {group["structure"] for group in first} == set(audit.STRUCTURES)
    for structure in audit.STRUCTURES:
        assert sum(group["structure"] == structure for group in first) == audit.GROUPS_PER_STRUCTURE

    empty_groups = 0
    duplicate_groups = 0
    mixed_groups = 0
    branch_parents = 0
    independent_starts = 0
    reset_count = 0
    empty_read_frames = 0
    for group in first:
        initial = group["initial"]
        base = group["base"]
        c0, c1, c2, c3 = base
        chain = group["chain"]
        assert c0["parent"] is None
        assert c1["parent"] == c0["id"]
        assert c2["parent"] == c0["id"]
        assert c3["parent"] is None
        assert chain["parent"] == c1["id"]
        assert chain["trace"]["initial"] == c1["trace"]["items"]
        keys = [(type(value).__name__, value) for value in initial]
        if not initial:
            empty_groups += 1
        if len(keys) != len(set(keys)):
            duplicate_groups += 1
        if any(isinstance(value, str) for value in initial) and any(
            type(value) is int for value in initial
        ):
            mixed_groups += 1

        c0_frames = audit.reference_replay(
            {"initial": c0["trace"]["initial"], "steps": c0["trace"]["steps"]}
        )
        terminal0 = c0_frames[-1]["items"]
        assert terminal0 and terminal0 != initial
        assert c1["trace"]["initial"] == terminal0
        assert c2["trace"]["initial"] == terminal0
        assert c3["trace"]["initial"] not in (
            initial,
            terminal0,
            c1["trace"]["items"],
            c2["trace"]["items"],
        )
        branch_parents += 1
        independent_starts += 1
        for criterion in base + [chain, group["reset"]]:
            for step in criterion["trace"]["steps"]:
                if step["op"] == "reset":
                    continue
                if group["structure"] == "queue":
                    expected_end = "right" if step["op"] == "insert" else "left"
                    assert step["end"] == expected_end
                elif group["structure"] == "stack":
                    assert step["end"] == "right"
                else:
                    assert step["end"] in audit.ENDS
            frames = audit.reference_replay(
                {
                    "initial": criterion["trace"]["initial"],
                    "steps": criterion["trace"]["steps"],
                }
            )
            empty_read_frames += sum(
                1
                for frame in frames
                if frame["accepted"] is False and frame["result"] is None
            )
        reset = group["reset"]
        assert reset["parent"] is None
        assert reset["trace"]["steps"][-1] == {"op": "reset"}
        reset_frames = audit.reference_replay(
            {"initial": reset["trace"]["initial"], "steps": reset["trace"]["steps"]}
        )
        assert reset_frames[-1] == {
            "accepted": True,
            "result": None,
            "items": initial,
        }
        reset_count += 1

    assert empty_groups == len(audit.STRUCTURES)
    assert duplicate_groups > 0
    assert mixed_groups > 0
    assert branch_parents == len(first)
    assert independent_starts == len(first)
    assert reset_count == len(first)
    assert empty_read_frames >= 2 * len(audit.STRUCTURES)


def test_randomized_trace_generation_uses_fixed_seed():
    groups = audit.generate_groups(20261220)
    signatures = [
        json.dumps(group, ensure_ascii=False, sort_keys=True) for group in groups
    ]
    assert signatures == [
        json.dumps(group, ensure_ascii=False, sort_keys=True)
        for group in audit.generate_groups(20261220)
    ]
    assert len(set(signatures)) == len(groups)


def test_audit_has_no_structural_misclassification_and_reports_gaps():
    report, details = audit.run_audit(audit.DEFAULT_SEED)
    assert report["schema"] == audit.SCHEMA
    assert report["seed"] == audit.DEFAULT_SEED
    assert report["denominator"]["generated_groups"] == 12
    assert report["denominator"]["curated_groups"] == 3
    assert report["denominator"]["scenarios"] == len(details)
    assert sum(report["reference"].values()) == len(details)
    assert sum(report["outcomes"].values()) == len(details)
    assert report["outcomes"] == {
        "confirmed_block": report["outcomes"]["confirmed_block"],
        "confirmed_allow": report["outcomes"]["confirmed_allow"],
        "coverage_gap": report["outcomes"]["coverage_gap"],
        "false_accept": 0,
        "false_block": 0,
        "category_mismatch": 0,
        "tracking_mismatch": 0,
        "unexpected_block": 0,
        "audit_error": 0,
    }, report["repros"]
    assert report["outcomes"]["confirmed_block"] > 0
    assert report["outcomes"]["confirmed_allow"] > 0
    assert report["outcomes"]["coverage_gap"] > 0
    assert report["repros"] == []
    assert all(detail["actual_calls"] <= 2 for detail in details)
    assert all(detail["expected_calls"] <= 2 for detail in details)
    assert all(
        detail["actual_calls"] == detail["expected_calls"] for detail in details
    )
    assert all(
        detail["actual_modes"] == detail["expected_modes"] for detail in details
    )


def test_declared_continuation_wrong_initial_and_undeclared_link_are_distinguished():
    _, details = audit.run_audit(audit.DEFAULT_SEED)
    wrong_initial = _details_by_kind(details, "wrong_initial_declared")
    assert len(wrong_initial) == 12
    for detail in wrong_initial:
        assert detail["expected_class"] == "must_block"
        assert detail["expected_category"] == "sequence_continuity"
        assert detail["actual_category"] == "sequence_continuity"
        assert detail["expected_position"] == detail["actual_position"] == 2
        assert detail["actual_round"] == 1
        assert detail["outcome"] == "confirmed_block"

    undeclared = _details_by_kind(details, "link_dropped_undeclared")
    assert len(undeclared) == 12
    for detail in undeclared:
        assert detail["expected_class"] == "insufficient_evidence"
        assert detail["expected_reason"] == "undeclared_continuation"
        assert detail["actual_status"] == "accepted"
        assert detail["outcome"] == "coverage_gap"

    reset_wrong_initial = _details_by_kind(details, "reset_wrong_initial")
    assert len(reset_wrong_initial) == 12
    for detail in reset_wrong_initial:
        assert detail["expected_class"] == "insufficient_evidence"
        assert detail["expected_reason"] == "reset_origin_unverified"
        assert detail["actual_status"] == "accepted"
        assert detail["outcome"] == "coverage_gap"

    for kind, category in (
        ("reset_linked", "sequence_link"),
        ("missing_trace_linked", "sequence_link"),
    ):
        selected = _details_by_kind(details, kind)
        assert len(selected) == 12
        assert all(item["expected_category"] == category for item in selected)
        assert all(item["actual_category"] == category for item in selected)
        assert all(item["outcome"] == "confirmed_block" for item in selected)


def test_duplicate_values_and_intermediate_frames_do_not_overclaim():
    _, details = audit.run_audit(audit.DEFAULT_SEED)
    ambiguous = _details_by_kind(details, "duplicate_endpoint_ambiguous")
    assert len(ambiguous) == len(audit.STRUCTURES)
    for detail in ambiguous:
        assert detail["expected_class"] == "insufficient_evidence"
        assert detail["expected_reason"] == "duplicate_endpoint_ambiguous"
        assert detail["actual_status"] == "accepted"
        assert detail["outcome"] == "coverage_gap"

    intermediate = _details_by_kind(details, "intermediate_frame_unverified")
    assert len(intermediate) == len(audit.STRUCTURES)
    for detail in intermediate:
        assert detail["expected_class"] == "insufficient_evidence"
        assert detail["expected_reason"] == "intermediate_frame_unverified"
        assert detail["actual_status"] == "accepted"
        assert detail["outcome"] == "coverage_gap"

    mixed_duplicate = _details_by_kind(details, "mixed_duplicate_observable")
    assert len(mixed_duplicate) == len(audit.STRUCTURES)
    assert all(item["expected_category"] == "sequence_items" for item in mixed_duplicate)
    assert all(item["actual_category"] == "sequence_items" for item in mixed_duplicate)
    assert all(item["outcome"] == "confirmed_block" for item in mixed_duplicate)

    typed = _details_by_kind(details, "typed_result_mismatch")
    assert len(typed) == len(audit.STRUCTURES)
    assert all(item["expected_category"] == "sequence_result" for item in typed)
    assert all(item["actual_category"] == "sequence_result" for item in typed)
    assert all(item["outcome"] == "confirmed_block" for item in typed)

    empty_read = _details_by_kind(details, "empty_read_allowed")
    assert len(empty_read) == len(audit.STRUCTURES)
    assert all(item["outcome"] == "confirmed_allow" for item in empty_read)


def test_single_factor_mutations_are_confirmed_blocked_when_provable():
    _, details = audit.run_audit(audit.DEFAULT_SEED)
    move = [
        item
        for item in details
        if item["kind"] == "move_endpoint" and not item["curated"]
    ]
    assert len(move) == 12
    assert all(item["expected_class"] == "must_block" for item in move)
    assert all(item["outcome"] == "confirmed_block" for item in move)
    assert {item["actual_category"] for item in move} <= {
        "sequence_result",
        "sequence_items",
    }

    drops = _details_by_kind(details, "drop_element")
    assert len(drops) == 12
    assert all(item["actual_category"] == "sequence_items" for item in drops)
    assert all(item["outcome"] == "confirmed_block" for item in drops)

    wrong_return_read = _details_by_kind(details, "wrong_return_read")
    assert len(wrong_return_read) == 12
    for detail in wrong_return_read:
        assert detail["actual_category"] == "sequence_result"
        assert detail["actual_round"] == 1
        assert detail["actual_calls"] == 1
        assert detail["outcome"] == "confirmed_block"

    altered_parent = _details_by_kind(details, "alter_previous_item")
    assert len(altered_parent) == 12
    for detail in altered_parent:
        assert detail["actual_category"] == "sequence_continuity"
        assert detail["actual_position"] == 2
        assert detail["actual_round"] == 1
        assert detail["outcome"] == "confirmed_block"


def test_feedback_order_branch_and_independent_start_are_allowed():
    groups = audit.generate_groups(audit.DEFAULT_SEED)
    _, details = audit.run_audit(audit.DEFAULT_SEED)
    for kind in ("baseline_ordered", "feedback_shuffled"):
        selected = _details_by_kind(details, kind)
        assert len(selected) == 12
        assert all(item["expected_class"] == "allowed" for item in selected)
        assert all(item["actual_status"] == "accepted" for item in selected)
        assert all(item["outcome"] == "confirmed_allow" for item in selected)
    scenarios = audit.build_scenarios(audit.DEFAULT_SEED)
    shuffled = [item for item in scenarios if item["kind"] == "feedback_shuffled"]
    assert len(shuffled) == 12
    for scenario in shuffled:
        acceptance_order = [item["id"] for item in scenario["acceptance"]]
        finding_order = [
            item["id"] for item in scenario["rounds"][0]["findings"]
        ]
        assert finding_order != acceptance_order
        assert set(finding_order) == set(acceptance_order)
    # 每组同时存在 c0 的两个分支子项、三级接续链和独立起点 c3。
    for group in groups:
        c0, c1, c2, c3 = group["base"]
        assert c1["parent"] == c2["parent"] == c0["id"]
        assert group["chain"]["parent"] == c1["id"]
        assert c3["parent"] is None
        assert c3["trace"]["initial"] != c1["trace"]["initial"]


def test_multilevel_chain_continuation_uses_verified_parent_terminal():
    _, details = audit.run_audit(audit.DEFAULT_SEED)
    continuation = _details_by_kind(details, "chain_continuation")
    assert len(continuation) == 12
    assert all(item["expected_class"] == "allowed" for item in continuation)
    assert all(item["actual_status"] == "accepted" for item in continuation)
    assert all(item["outcome"] == "confirmed_allow" for item in continuation)

    for kind in ("chain_wrong_initial", "alter_middle_item"):
        selected = _details_by_kind(details, kind)
        assert len(selected) == 12
        for detail in selected:
            assert detail["expected_class"] == "must_block"
            assert detail["expected_category"] == "sequence_continuity"
            assert detail["actual_category"] == "sequence_continuity"
            assert detail["expected_position"] == detail["actual_position"] == 3
            assert detail["actual_round"] == 1
            assert detail["outcome"] == "confirmed_block"


def test_revision_continuation_retention_and_budget_paths():
    _, details = audit.run_audit(audit.DEFAULT_SEED)
    expected = {
        "revision_link_kept": ("allowed", "accepted", None, None),
        "revision_link_dropped": ("must_block", "sequence_changed", 2, 2),
        "revision_spec_changed": ("must_block", "sequence_changed", 2, 2),
        "revision_trace_dropped": ("must_block", "sequence_missing", 4, 2),
        "revision_unresolved": ("must_block", "plan_unresolved", None, 2),
        "format_retry_recover": ("allowed", "accepted", None, None),
        "format_retry_exhausted": ("must_block", "invalid_output", None, None),
        "wrong_return_void": ("must_block", "sequence_result", 1, 2),
        "void_recheck_recovered": ("allowed", "accepted", None, None),
        "void_recheck_changed": ("must_block", "sequence_changed", 1, 2),
        "reset_result_recheck": ("must_block", "sequence_result", 2, 2),
        "reset_baseline": ("insufficient_evidence", "accepted", 2, None),
    }
    for kind, (expected_class, category, position, round_number) in expected.items():
        selected = _details_by_kind(details, kind)
        assert len(selected) == 12, kind
        for detail in selected:
            assert detail["expected_class"] == expected_class, kind
            assert detail["expected_category"] == category, kind
            assert detail["actual_category"] == category, kind
            if position is not None:
                assert detail["expected_position"] == position, kind
            if round_number is not None:
                assert detail["actual_round"] == round_number, kind
            assert detail["actual_calls"] == detail["expected_calls"], kind
            assert detail["actual_calls"] <= 2, kind
    for kind, modes in (
        ("revision_link_kept", ["first", "revision"]),
        ("format_retry_recover", ["first", "format_retry"]),
        ("void_recheck_recovered", ["first", "recheck"]),
    ):
        selected = _details_by_kind(details, kind)
        assert all(item["actual_modes"] == modes for item in selected), kind
    kept = _details_by_kind(details, "revision_link_kept")
    assert all(item["actual_changes"] == 1 for item in kept)
    scenarios = audit.build_scenarios(audit.DEFAULT_SEED)
    kept_scenarios = [
        item for item in scenarios if item["kind"] == "revision_link_kept"
    ]
    assert len(kept_scenarios) == 12
    for scenario in kept_scenarios:
        first_round = {
            item["id"]: item for item in scenario["rounds"][0]["findings"]
        }
        second_round = {
            item["id"]: item for item in scenario["rounds"][1]["findings"]
        }
        failed_ids = [
            item["id"]
            for item in first_round.values()
            if item["status"] == "fail"
        ]
        assert len(failed_ids) == 1
        target_id = failed_ids[0]
        assert first_round[target_id]["continues_from"] is not None
        assert (
            second_round[target_id]["continues_from"]
            == first_round[target_id]["continues_from"]
        )
        assert (
            second_round[target_id]["sequence"]
            == first_round[target_id]["sequence"]
        )
        assert second_round[target_id]["status"] == "pass"


def test_check_plan_protocol_budget_and_input_immutability():
    group = audit.generate_groups(audit.DEFAULT_SEED)[0]
    base = group["base"]
    acceptance = audit._base_acceptance(base)
    round0 = audit._report(audit._base_findings(base))
    acceptance_before = copy.deepcopy(acceptance)
    round0_before = copy.deepcopy(round0)

    # 格式重试共享两轮预算，第二次只带 issues 清单，不附 observations。
    calls, error, result = _run_check_plan(
        acceptance, ["invalid_output", round0]
    )
    assert error is None
    assert result == ({"acceptance": acceptance}, [])
    assert len(calls) == 2
    assert calls[1][1]["issues"] == ["invalid_output"]
    assert "observations" not in calls[1][1]
    assert acceptance == acceptance_before
    assert round0 == round0_before

    # 插入返回误填触发一次重核；重核只带轨迹与关系，不带参考答案。
    insert_index = next(
        index
        for index, criterion in enumerate(base)
        if criterion["trace"]["steps"][-1]["op"] == "insert"
    )
    target = base[insert_index]
    wrong_seq = copy.deepcopy(target["trace"])
    wrong_seq["result"] = "WRONG"
    wrong_findings = audit._base_findings(base)
    wrong_findings[insert_index] = audit._finding(target, sequence=wrong_seq)
    calls, error, result = _run_check_plan(
        acceptance,
        [audit._report(wrong_findings), round0],
    )
    assert error is None
    assert result == ({"acceptance": acceptance}, [])
    assert len(calls) == 2
    observations = calls[1][1]["observations"]
    assert observations["recheck"]
    assert observations["criteria"] == [target["id"]]
    assert set(observations["sequences"]) == {item["id"] for item in base}
    assert all(
        set(spec) == {"initial", "steps"}
        for spec in observations["sequences"].values()
    )
    # 主控新协议要求显式保留无前项的编号，复核不得根据相等初态猜测关联。
    assert observations["continues_from"] == {item["id"]: item["parent"] for item in base}
    assert "result" not in observations and "items" not in observations
    assert acceptance == acceptance_before

    # 修订轮必须原样携带初始验收清单，且不修改原始 slot。
    linked_index = next(
        index for index, criterion in enumerate(base) if criterion["parent"] is not None
    )
    failed = audit._base_findings(base)
    failed[linked_index] = audit._finding(
        base[linked_index],
        status="fail",
        reason="synthetic-revision-needed",
        correction="revised-" + base[linked_index]["id"],
    )
    calls, error, result = _run_check_plan(
        acceptance,
        [audit._report(failed), round0],
    )
    assert error is None
    assert len(calls) == 2
    assert calls[1][1]["observations"]["original"] == acceptance_before
    revised_slot, changes = result
    assert revised_slot["acceptance"][linked_index]["check"] == (
        "revised-" + base[linked_index]["id"]
    )
    assert [change["id"] for change in changes] == [base[linked_index]["id"]]
    assert acceptance == acceptance_before

    # 两轮格式错误后直接抛出 invalid_output，不再发起第三次调用。
    calls, error, result = _run_check_plan(
        acceptance, ["invalid_output", "invalid_output"]
    )
    assert isinstance(error, pipeline.InvalidVisualOutput)
    assert result is None
    assert len(calls) == 2


def test_summary_attaches_minimal_repro_only_for_defects():
    report, details = audit.run_audit(audit.DEFAULT_SEED)
    clean = audit.summarize(
        details,
        audit.DEFAULT_SEED,
        report["denominator"]["generated_groups"],
        report["denominator"]["curated_groups"],
    )
    assert clean["repros"] == []
    assert audit.exit_code(clean) == 0

    scenarios = audit.build_scenarios(audit.DEFAULT_SEED)
    target = next(
        scenario for scenario in scenarios if scenario["kind"] == "wrong_initial_declared"
    )
    assessment = audit.assess_scenario(target)
    assert assessment.expected_class == "must_block"
    # 注入一次错误放行，验证失败路径的最小合成复现与退出码。
    actual = {
        "status": "accepted",
        "category": "accepted",
        "position": None,
        "round": None,
        "changes": 0,
        "calls": 1,
        "modes": ["first"],
    }
    detail = audit._evaluate_detail(target, assessment, actual)
    assert detail["outcome"] == "false_accept"
    assert "repro" in detail
    repro = detail["repro"]
    assert repro["group"] == target["group"]
    assert repro["kind"] == "wrong_initial_declared"
    assert len(repro["acceptance"]) <= 2
    assert {
        item["id"] for item in repro["acceptance"]
    } <= {"a", "b", "c"}
    failing = audit.summarize(
        [detail], audit.DEFAULT_SEED, 12, 3
    )
    assert failing["outcomes"]["false_accept"] == 1
    assert failing["repros"] == [repro]
    assert audit.exit_code(failing) == 1
    assert failing["positions"]["defects"] == [
        {
            "group": target["group"],
            "position": assessment.position,
            "outcome": "false_accept",
            "expected": assessment.expected_category,
            "actual": "accepted",
        }
    ]


def test_cli_outputs_only_fixed_categories_counts_seed_and_positions():
    command = [sys.executable, "-B", "-m", "tools.visual_sequence_audit"]
    first = subprocess.run(
        command,
        cwd=BACKEND_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert first.returncode == 0, first.stderr
    payload = json.loads(first.stdout)
    assert set(payload) == {
        "schema",
        "seed",
        "denominator",
        "reference",
        "outcomes",
        "categories",
        "positions",
        "repros",
    }
    assert payload["schema"] == audit.SCHEMA
    assert payload["seed"] == audit.DEFAULT_SEED
    assert payload["repros"] == []
    assert payload["outcomes"]["false_accept"] == 0
    assert payload["outcomes"]["false_block"] == 0
    assert payload["outcomes"]["coverage_gap"] > 0
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    for forbidden in ('"initial"', '"steps"', '"findings"', '"items"'):
        assert forbidden not in serialized

    second = subprocess.run(
        command,
        cwd=BACKEND_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert second.returncode == 0
    assert second.stdout == first.stdout

    alternate = subprocess.run(
        command + ["--seed", "12345"],
        cwd=BACKEND_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert alternate.returncode == 0, alternate.stderr
    assert json.loads(alternate.stdout)["seed"] == 12345
