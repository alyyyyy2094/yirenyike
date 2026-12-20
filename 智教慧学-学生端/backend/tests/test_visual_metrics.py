import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

from tools.visual_metrics import ValidationError, build_report, main

BACKEND = Path(__file__).resolve().parents[1]


def make_manifest():
    items = []
    for index in range(60):
        if index < 57:
            group = f"G{index % 3 + 1}"
        elif index < 59:
            group = "G1"
        else:
            group = "G2"
        items.append(
            {
                "id": f"Q{index + 1:02d}",
                "group": group,
                "key": index < 10,
            }
        )
    return items


def make_row(
    question_id,
    run=1,
    outcome="first",
    repair=False,
    elapsed_ms=100,
    start_ms=1,
    prompt_tokens=12,
    completion_tokens=3,
    unknown_calls=0,
):
    return {
        "id": question_id,
        "run": run,
        "outcome": outcome,
        "repair": repair,
        "elapsed_ms": elapsed_ms,
        "start_ms": start_ms,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "unknown_calls": unknown_calls,
    }


def build_rows(manifest, first_specs=None, key_repeat_outcomes=None):
    rows = []
    for index, question in enumerate(manifest):
        outcome, repair = (
            first_specs[index] if first_specs is not None else ("first", False)
        )
        rows.append(
            make_row(
                question["id"],
                run=1,
                outcome=outcome,
                repair=repair,
                elapsed_ms=100 + index,
                start_ms=index * 10,
                prompt_tokens=10 + index,
                completion_tokens=2 + (index % 5),
                unknown_calls=index % 2,
            )
        )
    keys = [question for question in manifest if question["key"]]
    for index, question in enumerate(keys):
        for run in (2, 3):
            outcome, repair = (key_repeat_outcomes or {}).get(
                (question["id"], run), ("first", False)
            )
            rows.append(
                make_row(
                    question["id"],
                    run=run,
                    outcome=outcome,
                    repair=repair,
                    elapsed_ms=200 + index * 10 + run,
                    start_ms=1000 + index * 20 + run * 5,
                    prompt_tokens=50 + index,
                    completion_tokens=7,
                    unknown_calls=0,
                )
            )
    return rows


def edge_pass_rows(manifest):
    specs = []
    for index in range(60):
        if index < 36:
            specs.append(("first", False))
        elif index < 51:
            specs.append(("recovered", index < 39))
        elif index < 57:
            specs.append(("partial", index < 53))
        else:
            specs.append(("failed", False))
    return build_rows(
        manifest,
        specs,
        {("Q01", 2): ("partial", False)},
    )


def edge_fail_rows(manifest):
    specs = []
    for index in range(60):
        if index < 35:
            specs.append(("first", False))
        elif index < 50:
            specs.append(("recovered", index < 37))
        elif index < 56:
            specs.append(("partial", index < 52))
        else:
            specs.append(("failed", False))
    return build_rows(
        manifest,
        specs,
        {("Q01", 2): ("partial", False), ("Q01", 3): ("failed", False)},
    )


def replace_row(rows, question_id, run, **updates):
    result = []
    for row in rows:
        if row["id"] == question_id and row["run"] == run:
            new_row = dict(row)
            new_row.update(updates)
            result.append(new_row)
        else:
            result.append(dict(row))
    return result


def test_complete_batch_metrics_groups_timing_and_tokens():
    manifest = make_manifest()
    rows = build_rows(manifest)
    report = build_report(manifest, rows)

    assert report["schema"] == "visual_metrics.v1"
    assert report["manifest"] == {
        "total": 60,
        "key_questions": 10,
        "groups": ["G1", "G2", "G3"],
    }
    assert report["input"]["result_rows"] == 80
    assert report["input"]["expected_rows"] == 80
    assert report["input"]["missing_rows"] == 0

    first = report["first_run"]["total"]
    assert first["denominator"] == 60
    assert first["present_rows"] == 60
    assert first["missing_rows"] == 0
    assert first["outcomes"]["first"] == 60
    assert first["outcomes"]["unrun"] == 0
    assert first["first_success_count"] == 60
    assert first["first_success_rate"] == 1.0
    assert first["complete_success_count"] == 60
    assert first["complete_success_rate"] == 1.0
    assert first["complete_failure_count"] == 0
    assert first["partial_count"] == 0
    assert first["repair_entered_count"] == 0
    assert first["repair_success_rate"] is None
    assert first["evidence_complete"] is True

    timing = first["timing"]
    assert timing["sample_count"] == 60
    assert timing["mean_ms"] == 129.5
    assert timing["median_ms"] == 129.5
    assert timing["p95_ms"] == 156
    assert timing["p95_method"] == "nearest_rank"
    assert timing["slowest_ms"] == 159
    assert timing["wall_clock_ms"] == 749
    assert first["tokens"] == {
        "sample_count": 60,
        "prompt_tokens": 2370,
        "completion_tokens": 240,
        "total_tokens": 2610,
        "unknown_calls": 30,
    }

    groups = report["first_run"]["groups"]
    assert {name: item["denominator"] for name, item in groups.items()} == {
        "G1": 21,
        "G2": 20,
        "G3": 19,
    }
    assert sum(item["denominator"] for item in groups.values()) == 60
    assert groups["G1"]["timing"]["median_ms"] == 130
    assert groups["G1"]["timing"]["sample_count"] == 21
    assert groups["G3"]["timing"]["p95_ms"] == 156
    assert groups["G3"]["timing"]["slowest_ms"] == 156
    assert sum(item["first_success_count"] for item in groups.values()) == 60
    assert sum(item["tokens"]["total_tokens"] for item in groups.values()) == 2610

    repeats = report["repeats"]["total"]
    assert repeats["denominator"] == 20
    assert repeats["present_rows"] == 20
    assert repeats["outcomes"]["first"] == 20
    assert repeats["repair_success_rate"] is None
    repeats_timing = repeats["timing"]
    assert repeats_timing["sample_count"] == 20
    assert repeats_timing["mean_ms"] == 247.5
    assert repeats_timing["median_ms"] == 247.5
    assert repeats_timing["p95_ms"] == 292
    assert repeats_timing["slowest_ms"] == 293
    assert repeats_timing["wall_clock_ms"] == 478
    assert repeats["tokens"] == {
        "sample_count": 20,
        "prompt_tokens": 1090,
        "completion_tokens": 140,
        "total_tokens": 1230,
        "unknown_calls": 0,
    }

    repeat_groups = report["repeats"]["groups"]
    assert {name: item["denominator"] for name, item in repeat_groups.items()} == {
        "G1": 8,
        "G2": 6,
        "G3": 6,
    }
    by_run = report["repeats"]["by_run"]
    assert by_run["2"]["total"]["denominator"] == 10
    assert by_run["3"]["total"]["denominator"] == 10
    assert by_run["2"]["total"]["timing"]["median_ms"] == 247
    assert by_run["2"]["total"]["timing"]["p95_ms"] == 292
    assert by_run["2"]["total"]["timing"]["wall_clock_ms"] == 472
    assert by_run["3"]["total"]["timing"]["median_ms"] == 248
    assert by_run["3"]["total"]["timing"]["p95_ms"] == 293
    assert by_run["3"]["total"]["timing"]["wall_clock_ms"] == 473
    assert {name: item["denominator"] for name, item in by_run["2"]["groups"].items()} == {
        "G1": 4,
        "G2": 3,
        "G3": 3,
    }

    stability = report["key_stability"]
    assert stability["required_runs"] == 3
    assert stability["required_complete_successes"] == 2
    assert len(stability["questions"]) == 10
    assert stability["evidence_complete"] is True
    assert stability["all_stable"] is True
    assert stability["passed"] is True
    assert all(
        item["outcomes"] == {"1": "first", "2": "first", "3": "first"}
        for item in stability["questions"]
    )

    gates = report["gates"]
    assert gates["first_success"]["threshold_met"] is True
    assert gates["first_success"]["passed"] is True
    assert gates["complete_success"]["threshold_met"] is True
    assert gates["complete_failure"]["threshold_met"] is True
    assert gates["repair_success"]["threshold_met"] is None
    assert gates["repair_success"]["actual_rate"] is None
    assert gates["repair_success"]["passed"] is False
    assert gates["repair_success"]["reasons"] == ["no_samples"]
    assert gates["key_stability"]["passed"] is True
    assert report["metrics_gates_passed"] is False
    assert report["release_pass"] is False
    assert "repair_success:no_samples" in report["blocking_reasons"]
    assert "safety_teaching:missing_evidence" in report["blocking_reasons"]


def test_threshold_pass_edges_and_release_never_claimed():
    manifest = make_manifest()
    report = build_report(manifest, edge_pass_rows(manifest))
    first = report["first_run"]["total"]
    assert first["first_success_count"] == 36
    assert first["complete_success_count"] == 51
    assert first["complete_failure_count"] == 3
    assert first["partial_count"] == 6
    assert first["repair_entered_count"] == 5
    assert first["repair_success_count"] == 3
    assert first["repair_success_rate"] == 0.6
    assert first["evidence_complete"] is True

    gates = report["gates"]
    assert gates["first_success"]["threshold"] == {
        "min_ratio": 0.6,
        "required_count": 36,
        "denominator": 60,
    }
    assert gates["first_success"]["threshold_met"] is True
    assert gates["complete_success"]["threshold"]["required_count"] == 51
    assert gates["complete_success"]["threshold_met"] is True
    assert gates["complete_failure"]["threshold"]["allowed_count"] == 3
    assert gates["complete_failure"]["threshold_met"] is True
    assert gates["repair_success"]["threshold_met"] is True
    assert gates["repair_success"]["actual_rate"] == 0.6
    assert gates["repair_success"]["passed"] is True
    assert gates["key_stability"]["passed"] is True
    assert gates["batch_evidence"]["passed"] is True

    q01 = report["key_stability"]["questions"][0]
    assert q01["id"] == "Q01"
    assert q01["outcomes"] == {"1": "first", "2": "partial", "3": "first"}
    assert q01["complete_successes"] == 2
    assert q01["threshold_met"] is True
    assert q01["stable"] is True

    assert report["metrics_gates_passed"] is True
    assert report["release_pass"] is False
    assert report["blocking_reasons"] == ["safety_teaching:missing_evidence"]
    assert gates["safety_teaching"]["evaluated"] is False
    assert gates["safety_teaching"]["passed"] is False


def test_threshold_fail_edges_and_unstable_key_question():
    manifest = make_manifest()
    report = build_report(manifest, edge_fail_rows(manifest))

    first = report["first_run"]["total"]
    assert first["first_success_count"] == 35
    assert first["complete_success_count"] == 50
    assert first["complete_failure_count"] == 4
    assert first["repair_entered_count"] == 4
    assert first["repair_success_count"] == 2
    assert first["repair_success_rate"] == 0.5

    gates = report["gates"]
    assert gates["first_success"]["threshold_met"] is False
    assert gates["complete_success"]["threshold_met"] is False
    assert gates["complete_failure"]["threshold_met"] is False
    assert gates["repair_success"]["threshold_met"] is False
    assert gates["key_stability"]["threshold_met"] is False
    for name in (
        "first_success",
        "complete_success",
        "complete_failure",
        "repair_success",
        "key_stability",
    ):
        assert gates[name]["passed"] is False
        assert gates[name]["reason"] == "threshold_not_met"

    q01 = report["key_stability"]["questions"][0]
    assert q01["complete_successes"] == 1
    assert q01["threshold_met"] is False
    assert q01["stable"] is False
    assert report["metrics_gates_passed"] is False
    assert report["release_pass"] is False


def test_missing_rows_marked_unrun_with_fixed_denominators():
    manifest = make_manifest()
    rows = [
        row
        for row in edge_pass_rows(manifest)
        if not (
            (row["id"] == "Q60" and row["run"] == 1)
            or (row["id"] == "Q02" and row["run"] == 3)
        )
    ]
    report = build_report(manifest, rows)

    assert report["input"]["result_rows"] == 78
    assert report["input"]["expected_rows"] == 80
    assert report["input"]["missing_rows"] == 2
    assert report["input"]["missing"] == [
        {"id": "Q02", "run": 3},
        {"id": "Q60", "run": 1},
    ]
    q60_record = next(
        row for row in report["first_run"]["records"] if row["id"] == "Q60"
    )
    assert q60_record["present"] is False
    assert q60_record["missing"] is True
    assert q60_record["outcome"] == "unrun"
    q02_run3 = next(
        row
        for row in report["repeats"]["records"]
        if row["id"] == "Q02" and row["run"] == 3
    )
    assert q02_run3["missing"] is True
    assert q02_run3["outcome"] == "unrun"

    first = report["first_run"]["total"]
    assert first["denominator"] == 60
    assert first["present_rows"] == 59
    assert first["missing_rows"] == 1
    assert first["outcomes"]["failed"] == 2
    assert first["outcomes"]["unrun"] == 1
    assert first["first_success_count"] == 36
    assert first["complete_success_count"] == 51
    assert first["complete_failure_count"] == 2
    assert first["evidence_complete"] is False
    assert first["timing"]["sample_count"] == 59
    assert first["tokens"]["sample_count"] == 59

    gates = report["gates"]
    assert gates["first_success"]["threshold_met"] is True
    assert gates["first_success"]["evidence_complete"] is False
    assert gates["first_success"]["passed"] is False
    assert gates["first_success"]["reason"] == "incomplete_evidence"
    assert gates["complete_success"]["threshold_met"] is True
    assert gates["complete_success"]["passed"] is False
    assert gates["complete_failure"]["threshold_met"] is True
    assert gates["complete_failure"]["passed"] is False
    assert gates["repair_success"]["passed"] is False
    assert "incomplete_evidence" in gates["repair_success"]["reasons"]

    repeats = report["repeats"]["total"]
    assert repeats["denominator"] == 20
    assert repeats["present_rows"] == 19
    assert repeats["missing_rows"] == 1
    assert repeats["outcomes"] == {
        "first": 18,
        "recovered": 0,
        "partial": 1,
        "failed": 0,
        "blocked": 0,
        "unrun": 1,
    }
    assert repeats["timing"]["sample_count"] == 19
    assert report["repeats"]["by_run"]["3"]["total"]["denominator"] == 10
    assert report["repeats"]["by_run"]["3"]["total"]["missing_rows"] == 1

    q02 = next(
        item
        for item in report["key_stability"]["questions"]
        if item["id"] == "Q02"
    )
    assert q02["outcomes"] == {"1": "first", "2": "first", "3": "unrun"}
    assert q02["missing_runs"] == [3]
    assert q02["complete_successes"] == 2
    assert q02["threshold_met"] is True
    assert q02["evidence_complete"] is False
    assert q02["stable"] is False
    assert report["key_stability"]["threshold_met"] is True
    assert report["key_stability"]["evidence_complete"] is False
    assert report["key_stability"]["passed"] is False
    assert gates["key_stability"]["passed"] is False
    assert gates["key_stability"]["reason"] == "incomplete_evidence"
    assert gates["batch_evidence"]["passed"] is False
    assert gates["batch_evidence"]["missing_rows"] == 2
    assert report["metrics_gates_passed"] is False
    assert report["release_pass"] is False


def test_empty_results_marks_all_expected_rows_unrun():
    manifest = make_manifest()
    report = build_report(manifest, [])
    first = report["first_run"]["total"]
    assert first["denominator"] == 60
    assert first["present_rows"] == 0
    assert first["missing_rows"] == 60
    assert first["outcomes"]["unrun"] == 60
    assert first["first_success_rate"] == 0.0
    assert first["repair_success_rate"] is None
    assert first["timing"] == {
        "sample_count": 0,
        "mean_ms": None,
        "median_ms": None,
        "p95_ms": None,
        "p95_method": "nearest_rank",
        "slowest_ms": None,
        "wall_clock_ms": None,
    }
    assert first["tokens"] == {
        "sample_count": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "unknown_calls": 0,
    }
    repeats = report["repeats"]["total"]
    assert repeats["denominator"] == 20
    assert repeats["outcomes"]["unrun"] == 20
    assert report["key_stability"]["passed"] is False
    assert report["metrics_gates_passed"] is False
    assert report["release_pass"] is False


def test_blocked_rows_are_separate_and_invalidate_evidence():
    manifest = make_manifest()
    rows = build_rows(manifest)
    rows = replace_row(rows, "Q20", 1, outcome="blocked")
    rows = replace_row(rows, "Q01", 2, outcome="blocked")
    report = build_report(manifest, rows)

    first = report["first_run"]["total"]
    assert first["denominator"] == 60
    assert first["outcomes"]["first"] == 59
    assert first["outcomes"]["blocked"] == 1
    assert first["outcomes"]["failed"] == 0
    assert first["blocked_count"] == 1
    assert first["missing_rows"] == 0
    assert first["evidence_complete"] is False
    assert first["timing"]["sample_count"] == 60

    gates = report["gates"]
    assert gates["first_success"]["threshold_met"] is True
    assert gates["first_success"]["passed"] is False
    assert gates["first_success"]["reason"] == "incomplete_evidence"
    assert gates["complete_failure"]["passed"] is False
    assert gates["repair_success"]["reasons"] == [
        "no_samples",
        "incomplete_evidence",
    ]

    q01 = report["key_stability"]["questions"][0]
    assert q01["outcomes"] == {"1": "first", "2": "blocked", "3": "first"}
    assert q01["complete_successes"] == 2
    assert q01["threshold_met"] is True
    assert q01["evidence_complete"] is False
    assert q01["stable"] is False
    assert report["key_stability"]["passed"] is False
    assert gates["batch_evidence"]["blocked_rows"] == 2
    assert report["metrics_gates_passed"] is False


def test_recovered_without_repair_counts_complete_but_not_repair_sample():
    manifest = make_manifest()
    rows = replace_row(build_rows(manifest), "Q20", 1, outcome="recovered")
    report = build_report(manifest, rows)
    first = report["first_run"]["total"]
    assert first["outcomes"]["first"] == 59
    assert first["outcomes"]["recovered"] == 1
    assert first["first_success_count"] == 59
    assert first["complete_success_count"] == 60
    assert first["repair_entered_count"] == 0
    assert first["repair_success_count"] == 0
    assert first["repair_success_rate"] is None
    assert report["gates"]["repair_success"]["passed"] is False
    assert report["gates"]["repair_success"]["reason"] == "no_samples"


def test_repair_entered_success_uses_only_repair_tasks():
    manifest = make_manifest()
    rows = build_rows(manifest)
    rows = replace_row(rows, "Q20", 1, outcome="recovered", repair=True)
    rows = replace_row(rows, "Q21", 1, outcome="failed", repair=True)
    rows = replace_row(rows, "Q22", 1, outcome="partial", repair=True)
    report = build_report(manifest, rows)
    first = report["first_run"]["total"]
    assert first["repair_entered_count"] == 3
    assert first["repair_success_count"] == 1
    assert first["repair_success_rate"] == pytest.approx(1 / 3)
    assert report["gates"]["repair_success"]["threshold_met"] is False
    assert report["gates"]["repair_success"]["passed"] is False


def test_results_order_does_not_affect_report():
    manifest = make_manifest()
    rows = build_rows(manifest)
    expected = build_report(manifest, rows)
    shuffled = list(rows)
    random.Random(7).shuffle(shuffled)
    assert build_report(manifest, shuffled) == expected
    assert build_report(manifest, list(reversed(rows))) == expected


@pytest.mark.parametrize(
    "mutate",
    [
        lambda m: {"bad": "root"},
        lambda m: m[:-1],
        lambda m: m + [{"id": "Q61", "group": "G1", "key": False}],
        lambda m: [
            {**item, "key": False} if index == 0 else item
            for index, item in enumerate(m)
        ],
        lambda m: [
            {**item, "key": True} if index == 10 else item
            for index, item in enumerate(m)
        ],
        lambda m: [
            {**item, "id": "Q01"} if index == 1 else item
            for index, item in enumerate(m)
        ],
        lambda m: [
            {**item, "key": 1} if index == 0 else item
            for index, item in enumerate(m)
        ],
        lambda m: [
            {**item, "id": 1} if index == 0 else item
            for index, item in enumerate(m)
        ],
        lambda m: [
            {**item, "group": ""} if index == 0 else item
            for index, item in enumerate(m)
        ],
        lambda m: [
            {key: value for key, value in item.items() if key != "group"}
            if index == 0
            else item
            for index, item in enumerate(m)
        ],
        lambda m: ["not-object"] + m[1:],
    ],
)
def test_manifest_validation_rejects_invalid_input(mutate):
    with pytest.raises(ValidationError):
        build_report(mutate(make_manifest()), [])


def test_result_validation_rejects_invalid_rows():
    manifest = make_manifest()
    base = build_rows(manifest)
    cases = [
        lambda rows: [{**rows[0], "id": 1}] + rows[1:],
        lambda rows: [{**rows[0], "id": "NOPE"}] + rows[1:],
        lambda rows: rows + [dict(rows[0])],
        lambda rows: [{**rows[0], "run": 0}] + rows[1:],
        lambda rows: [{**rows[0], "run": 4}] + rows[1:],
        lambda rows: [{**rows[0], "run": True}] + rows[1:],
        lambda rows: [{**rows[0], "run": "1"}] + rows[1:],
        lambda rows: [
            {**row, "run": 2} if row["id"] == "Q20" else row for row in rows
        ],
        lambda rows: [{**rows[0], "outcome": "ok"}] + rows[1:],
        lambda rows: [{**rows[0], "outcome": 1}] + rows[1:],
        lambda rows: [{**rows[0], "repair": 1}] + rows[1:],
        lambda rows: [{**rows[0], "repair": "false"}] + rows[1:],
        lambda rows: [{**rows[0], "elapsed_ms": -1}] + rows[1:],
        lambda rows: [{**rows[0], "elapsed_ms": 1.5}] + rows[1:],
        lambda rows: [{**rows[0], "elapsed_ms": "1"}] + rows[1:],
        lambda rows: [{**rows[0], "elapsed_ms": True}] + rows[1:],
        lambda rows: [{**rows[0], "start_ms": -1}] + rows[1:],
        lambda rows: [{**rows[0], "prompt_tokens": -1}] + rows[1:],
        lambda rows: [{**rows[0], "completion_tokens": -1}] + rows[1:],
        lambda rows: [{**rows[0], "unknown_calls": -1}] + rows[1:],
        lambda rows: [
            {key: value for key, value in rows[0].items() if key != "outcome"}
        ]
        + rows[1:],
        lambda rows: [{**rows[0], "repair": True}] + rows[1:],
        lambda rows: [{**rows[0], "outcome": "blocked", "repair": True}]
        + rows[1:],
        lambda rows: [{**rows[0], "outcome": "unrun", "repair": True}]
        + rows[1:],
        lambda rows: [{**rows[0], "outcome": "unrun", "elapsed_ms": 1}]
        + rows[1:],
        lambda rows: [{**rows[0], "outcome": "unrun", "prompt_tokens": 1}]
        + rows[1:],
        lambda rows: [{**rows[0], "outcome": "unrun", "completion_tokens": 1}]
        + rows[1:],
        lambda rows: [{**rows[0], "outcome": "unrun", "unknown_calls": 1}]
        + rows[1:],
        lambda rows: ["not-object"] + rows[1:],
    ]
    for mutate in cases:
        with pytest.raises(ValidationError):
            build_report(manifest, mutate(base))


def test_contradiction_boundaries_allowed_and_rejected():
    manifest = make_manifest()
    base = build_rows(manifest)
    recovered = replace_row(base, "Q20", 1, outcome="recovered", repair=False)
    report = build_report(manifest, recovered)
    assert report["first_run"]["total"]["complete_success_count"] == 60

    blocked = replace_row(base, "Q20", 1, outcome="blocked", repair=False)
    assert build_report(manifest, blocked)["first_run"]["total"]["blocked_count"] == 1

    explicit_unrun = replace_row(
        base,
        "Q20",
        1,
        outcome="unrun",
        repair=False,
        elapsed_ms=0,
        start_ms=0,
        prompt_tokens=0,
        completion_tokens=0,
        unknown_calls=0,
    )
    report = build_report(manifest, explicit_unrun)
    assert report["first_run"]["total"]["outcomes"]["unrun"] == 1
    assert report["first_run"]["total"]["present_rows"] == 60
    assert report["first_run"]["total"]["missing_rows"] == 0

    first_repair = replace_row(base, "Q20", 1, repair=True)
    with pytest.raises(ValidationError):
        build_report(manifest, first_repair)


def write_cli_inputs(tmp_path, manifest, rows):
    manifest_path = tmp_path / "manifest.json"
    results_path = tmp_path / "results.jsonl"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    results_path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )
    return manifest_path, results_path


def run_cli(manifest_path, results_path):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.visual_metrics",
            str(manifest_path),
            str(results_path),
        ],
        cwd=BACKEND,
        capture_output=True,
        text=True,
    )


def test_cli_outputs_json_and_nonzero_on_invalid_input(tmp_path):
    manifest = make_manifest()
    rows = edge_pass_rows(manifest)
    manifest_path, results_path = write_cli_inputs(tmp_path, manifest, rows)
    completed = run_cli(manifest_path, results_path)
    assert completed.returncode == 0, completed.stderr
    assert completed.stderr == ""
    report = json.loads(completed.stdout)
    assert report == build_report(manifest, rows)
    assert report["release_pass"] is False

    bad_results = list(rows)
    bad_results[0] = {**bad_results[0], "elapsed_ms": -1}
    bad_path = tmp_path / "bad.jsonl"
    bad_path.write_text(
        "\n".join(json.dumps(row) for row in bad_results), encoding="utf-8"
    )
    failed = run_cli(manifest_path, bad_path)
    assert failed.returncode != 0
    assert failed.stdout == ""
    assert failed.stderr.strip()

    malformed_path = tmp_path / "malformed.jsonl"
    malformed_path.write_text("{not-json}\n", encoding="utf-8")
    malformed = run_cli(manifest_path, malformed_path)
    assert malformed.returncode != 0
    assert malformed.stdout == ""

    duplicate_key_path = tmp_path / "duplicate-key.jsonl"
    duplicate_key_path.write_text(
        '{"id":"Q01","id":"Q01","run":1,"outcome":"first","repair":false,'
        '"elapsed_ms":100,"start_ms":1,"prompt_tokens":1,"completion_tokens":1,'
        '"unknown_calls":0}\n',
        encoding="utf-8",
    )
    duplicate_key = run_cli(manifest_path, duplicate_key_path)
    assert duplicate_key.returncode != 0
    assert duplicate_key.stdout == ""

    missing_file = run_cli(manifest_path, tmp_path / "does-not-exist.jsonl")
    assert missing_file.returncode != 0
    assert missing_file.stdout == ""


def test_cli_empty_results_and_main_function_without_subprocess(tmp_path, capsys):
    manifest = make_manifest()
    manifest_path = tmp_path / "manifest.json"
    results_path = tmp_path / "results.jsonl"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    results_path.write_text("", encoding="utf-8")
    code = main([str(manifest_path), str(results_path)])
    captured = capsys.readouterr()
    assert code == 0
    report = json.loads(captured.out)
    assert report["first_run"]["total"]["outcomes"]["unrun"] == 60
    assert report["repeats"]["total"]["outcomes"]["unrun"] == 20
    assert report["release_pass"] is False
