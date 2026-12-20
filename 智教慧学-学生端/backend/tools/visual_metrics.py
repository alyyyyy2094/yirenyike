"""W10 离线统计工具：仅消费脱敏任务终值，按固定分母输出首跑、重复与稳定性指标。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

MANIFEST_SIZE = 60
KEY_QUESTION_COUNT = 10
FIRST_RUN = 1
REPEAT_RUNS = (2, 3)
KEY_RUNS = (1, 2, 3)
OUTCOMES = ("first", "recovered", "partial", "failed", "blocked", "unrun")
COMPLETE_SUCCESS_OUTCOMES = ("first", "recovered")
RESULT_FIELDS = (
    "id",
    "run",
    "outcome",
    "repair",
    "elapsed_ms",
    "start_ms",
    "prompt_tokens",
    "completion_tokens",
    "unknown_calls",
)
NUMERIC_FIELDS = (
    "elapsed_ms",
    "start_ms",
    "prompt_tokens",
    "completion_tokens",
    "unknown_calls",
)
FIRST_SUCCESS_MIN = (3, 5)
COMPLETE_SUCCESS_MIN = (17, 20)
COMPLETE_FAILURE_MAX = (1, 20)
REPAIR_SUCCESS_MIN = (3, 5)
STABILITY_RUNS = 3
STABILITY_MIN_SUCCESS = 2


class ValidationError(ValueError):
    pass


def _reject_constant(value: str) -> None:
    raise ValidationError(f"不允许非有限数值: {value}")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"JSON 对象存在重复字段: {key}")
        result[key] = value
    return result


def _load_json_text(text: str, source: str) -> Any:
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except json.JSONDecodeError as exc:
        raise ValidationError(
            f"{source} JSON 解析失败: {exc.msg}（第 {exc.lineno} 行第 {exc.colno} 列）"
        ) from exc
    except ValidationError as exc:
        raise ValidationError(f"{source}: {exc}") from exc


def load_manifest_file(path: Path) -> Any:
    return _load_json_text(path.read_text(encoding="utf-8-sig"), f"清单 {path}")


def load_results_file(path: Path) -> list[Any]:
    rows: list[Any] = []
    for lineno, line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(), 1
    ):
        if not line.strip():
            continue
        rows.append(_load_json_text(line, f"结果 {path} 第 {lineno} 行"))
    return rows


def _validate_non_empty_string(value: Any, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValidationError(f"{label} 必须是非空字符串")
    return value


def validate_manifest(data: Any) -> list[dict[str, Any]]:
    if type(data) is not list:
        raise ValidationError("清单必须是 JSON 数组")
    if len(data) != MANIFEST_SIZE:
        raise ValidationError(
            f"清单必须包含 {MANIFEST_SIZE} 道题，实际 {len(data)} 道"
        )
    manifest: list[dict[str, Any]] = []
    seen: set[str] = set()
    key_count = 0
    for index, item in enumerate(data, 1):
        if type(item) is not dict:
            raise ValidationError(f"清单第 {index} 项必须是 JSON 对象")
        for field in ("id", "group", "key"):
            if field not in item:
                raise ValidationError(f"清单第 {index} 项缺少字段 {field}")
        question_id = _validate_non_empty_string(item["id"], f"清单第 {index} 项 id")
        group = _validate_non_empty_string(item["group"], f"清单第 {index} 项 group")
        key = item["key"]
        if type(key) is not bool:
            raise ValidationError(f"清单第 {index} 项 key 必须是布尔值")
        if question_id in seen:
            raise ValidationError(f"清单存在重复 id: {question_id}")
        seen.add(question_id)
        key_count += int(key)
        manifest.append({"id": question_id, "group": group, "key": key})
    if key_count != KEY_QUESTION_COUNT:
        raise ValidationError(
            f"清单必须恰好有 {KEY_QUESTION_COUNT} 道关键题，实际 {key_count} 道"
        )
    return manifest


def _validate_non_negative_int(value: Any, label: str) -> int:
    if type(value) is not int:
        raise ValidationError(f"{label} 必须是整数")
    if value < 0:
        raise ValidationError(f"{label} 不能为负值")
    return value


def _validate_result_row(
    item: Any,
    index: int,
    manifest_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    if type(item) is not dict:
        raise ValidationError(f"结果第 {index} 行必须是 JSON 对象")
    for field in RESULT_FIELDS:
        if field not in item:
            raise ValidationError(f"结果第 {index} 行缺少字段 {field}")
    question_id = item["id"]
    if type(question_id) is not str:
        raise ValidationError(f"结果第 {index} 行 id 必须是字符串")
    question = manifest_by_id.get(question_id)
    if question is None:
        raise ValidationError(f"结果第 {index} 行包含清单外题目: {question_id}")
    run = item["run"]
    if type(run) is not int:
        raise ValidationError(f"结果第 {index} 行 run 必须是整数")
    if run not in KEY_RUNS:
        raise ValidationError(f"结果第 {index} 行 run 必须为 1、2 或 3")
    if not question["key"] and run != FIRST_RUN:
        raise ValidationError(
            f"结果第 {index} 行非关键题 {question_id} 不允许出现 run={run}"
        )
    outcome = item["outcome"]
    if type(outcome) is not str or outcome not in OUTCOMES:
        raise ValidationError(
            f"结果第 {index} 行 outcome 必须是 {','.join(OUTCOMES)} 之一"
        )
    repair = item["repair"]
    if type(repair) is not bool:
        raise ValidationError(f"结果第 {index} 行 repair 必须是布尔值")
    values: dict[str, int] = {}
    for field in NUMERIC_FIELDS:
        values[field] = _validate_non_negative_int(
            item[field], f"结果第 {index} 行 {field}"
        )
    if outcome == "first" and repair:
        raise ValidationError(f"结果第 {index} 行矛盾：first 不能同时 repair=true")
    if outcome in ("blocked", "unrun") and repair:
        raise ValidationError(
            f"结果第 {index} 行矛盾：{outcome} 不能同时 repair=true"
        )
    if outcome == "unrun" and (
        values["elapsed_ms"] != 0
        or values["prompt_tokens"] != 0
        or values["completion_tokens"] != 0
        or values["unknown_calls"] != 0
    ):
        raise ValidationError(
            f"结果第 {index} 行矛盾：unrun 不能带非零耗时或用量"
        )
    return {
        "id": question_id,
        "run": run,
        "outcome": outcome,
        "repair": repair,
        **values,
    }


def _missing_grid_row(question: dict[str, Any], run: int) -> dict[str, Any]:
    return {
        "id": question["id"],
        "group": question["group"],
        "key": question["key"],
        "run": run,
        "present": False,
        "missing": True,
        "outcome": "unrun",
        "repair": False,
        "elapsed_ms": None,
        "start_ms": None,
        "prompt_tokens": None,
        "completion_tokens": None,
        "unknown_calls": None,
    }


def _present_grid_row(
    question: dict[str, Any], row: dict[str, Any]
) -> dict[str, Any]:
    return {
        "id": question["id"],
        "group": question["group"],
        "key": question["key"],
        "run": row["run"],
        "present": True,
        "missing": False,
        "outcome": row["outcome"],
        "repair": row["repair"],
        "elapsed_ms": row["elapsed_ms"],
        "start_ms": row["start_ms"],
        "prompt_tokens": row["prompt_tokens"],
        "completion_tokens": row["completion_tokens"],
        "unknown_calls": row["unknown_calls"],
    }


def _nearest_rank_p95(sorted_values: list[int]) -> int:
    length = len(sorted_values)
    rank = (95 * length + 99) // 100
    return sorted_values[rank - 1]


def _timing_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    timed = [
        row
        for row in rows
        if row["outcome"] != "unrun"
        and row["elapsed_ms"] is not None
        and row["start_ms"] is not None
    ]
    if not timed:
        return {
            "sample_count": 0,
            "mean_ms": None,
            "median_ms": None,
            "p95_ms": None,
            "p95_method": "nearest_rank",
            "slowest_ms": None,
            "wall_clock_ms": None,
        }
    elapsed = sorted(row["elapsed_ms"] for row in timed)
    length = len(elapsed)
    mean_ms = sum(elapsed) / length
    if length % 2:
        median_ms = elapsed[length // 2]
    else:
        median_ms = (elapsed[length // 2 - 1] + elapsed[length // 2]) / 2
    wall_start = min(row["start_ms"] for row in timed)
    wall_end = max(row["start_ms"] + row["elapsed_ms"] for row in timed)
    return {
        "sample_count": length,
        "mean_ms": mean_ms,
        "median_ms": median_ms,
        "p95_ms": _nearest_rank_p95(elapsed),
        "p95_method": "nearest_rank",
        "slowest_ms": elapsed[-1],
        "wall_clock_ms": wall_end - wall_start,
    }


def _token_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    token_rows = [
        row
        for row in rows
        if row["outcome"] != "unrun" and row["prompt_tokens"] is not None
    ]
    prompt_tokens = sum(row["prompt_tokens"] for row in token_rows)
    completion_tokens = sum(row["completion_tokens"] for row in token_rows)
    unknown_calls = sum(row["unknown_calls"] for row in token_rows)
    return {
        "sample_count": len(token_rows),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "unknown_calls": unknown_calls,
    }


def _rate(count: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return count / denominator


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    denominator = len(rows)
    present_rows = sum(1 for row in rows if row["present"])
    missing_rows = denominator - present_rows
    outcomes = {name: 0 for name in OUTCOMES}
    for row in rows:
        outcomes[row["outcome"]] += 1
    first_success_count = outcomes["first"]
    complete_success_count = sum(
        outcomes[name] for name in COMPLETE_SUCCESS_OUTCOMES
    )
    complete_failure_count = outcomes["failed"]
    partial_count = outcomes["partial"]
    repair_entered_count = sum(1 for row in rows if row["repair"])
    repair_success_count = sum(
        1
        for row in rows
        if row["repair"] and row["outcome"] in COMPLETE_SUCCESS_OUTCOMES
    )
    evidence_complete = (
        missing_rows == 0
        and outcomes["blocked"] == 0
        and outcomes["unrun"] == 0
    )
    return {
        "denominator": denominator,
        "present_rows": present_rows,
        "missing_rows": missing_rows,
        "outcomes": outcomes,
        "first_success_count": first_success_count,
        "first_success_rate": _rate(first_success_count, denominator),
        "complete_success_count": complete_success_count,
        "complete_success_rate": _rate(complete_success_count, denominator),
        "complete_failure_count": complete_failure_count,
        "complete_failure_rate": _rate(complete_failure_count, denominator),
        "partial_count": partial_count,
        "partial_rate": _rate(partial_count, denominator),
        "blocked_count": outcomes["blocked"],
        "unrun_count": outcomes["unrun"],
        "repair_entered_count": repair_entered_count,
        "repair_success_count": repair_success_count,
        "repair_success_rate": _rate(
            repair_success_count, repair_entered_count
        ),
        "evidence_complete": evidence_complete,
        "timing": _timing_summary(rows),
        "tokens": _token_summary(rows),
    }


def _summary_with_groups(
    rows: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    total = _summarize(rows)
    groups = {
        group: _summarize([row for row in rows if row["group"] == group])
        for group in sorted({row["group"] for row in rows})
    }
    return total, groups


def _filter_run(rows: list[dict[str, Any]], run: int) -> list[dict[str, Any]]:
    return [row for row in rows if row["run"] == run]


def _min_count(denominator: int, fraction: tuple[int, int]) -> int:
    numerator, fraction_denominator = fraction
    return (denominator * numerator + fraction_denominator - 1) // fraction_denominator


def _max_count(denominator: int, fraction: tuple[int, int]) -> int:
    numerator, fraction_denominator = fraction
    return denominator * numerator // fraction_denominator


def _gate_reason(
    threshold_met: bool | None,
    evidence_complete: bool,
    no_samples: bool = False,
) -> tuple[list[str], str | None]:
    reasons: list[str] = []
    if no_samples:
        reasons.append("no_samples")
    elif threshold_met is False:
        reasons.append("threshold_not_met")
    if not evidence_complete:
        reasons.append("incomplete_evidence")
    return reasons, reasons[0] if reasons else None


def _first_success_gate(total: dict[str, Any]) -> dict[str, Any]:
    denominator = total["denominator"]
    required = _min_count(denominator, FIRST_SUCCESS_MIN)
    threshold_met = (
        total["first_success_count"] * FIRST_SUCCESS_MIN[1]
        >= denominator * FIRST_SUCCESS_MIN[0]
    )
    evidence_complete = total["evidence_complete"]
    reasons, reason = _gate_reason(threshold_met, evidence_complete)
    return {
        "threshold": {
            "min_ratio": FIRST_SUCCESS_MIN[0] / FIRST_SUCCESS_MIN[1],
            "required_count": required,
            "denominator": denominator,
        },
        "actual_count": total["first_success_count"],
        "actual_rate": total["first_success_rate"],
        "threshold_met": threshold_met,
        "evidence_complete": evidence_complete,
        "passed": not reasons,
        "reasons": reasons,
        "reason": reason,
    }


def _complete_success_gate(total: dict[str, Any]) -> dict[str, Any]:
    denominator = total["denominator"]
    required = _min_count(denominator, COMPLETE_SUCCESS_MIN)
    threshold_met = (
        total["complete_success_count"] * COMPLETE_SUCCESS_MIN[1]
        >= denominator * COMPLETE_SUCCESS_MIN[0]
    )
    evidence_complete = total["evidence_complete"]
    reasons, reason = _gate_reason(threshold_met, evidence_complete)
    return {
        "threshold": {
            "min_ratio": COMPLETE_SUCCESS_MIN[0] / COMPLETE_SUCCESS_MIN[1],
            "required_count": required,
            "denominator": denominator,
        },
        "actual_count": total["complete_success_count"],
        "actual_rate": total["complete_success_rate"],
        "threshold_met": threshold_met,
        "evidence_complete": evidence_complete,
        "passed": not reasons,
        "reasons": reasons,
        "reason": reason,
    }


def _complete_failure_gate(total: dict[str, Any]) -> dict[str, Any]:
    denominator = total["denominator"]
    allowed = _max_count(denominator, COMPLETE_FAILURE_MAX)
    threshold_met = (
        total["complete_failure_count"] * COMPLETE_FAILURE_MAX[1]
        <= denominator * COMPLETE_FAILURE_MAX[0]
    )
    evidence_complete = total["evidence_complete"]
    reasons, reason = _gate_reason(threshold_met, evidence_complete)
    return {
        "threshold": {
            "max_ratio": COMPLETE_FAILURE_MAX[0] / COMPLETE_FAILURE_MAX[1],
            "allowed_count": allowed,
            "denominator": denominator,
        },
        "actual_count": total["complete_failure_count"],
        "actual_rate": total["complete_failure_rate"],
        "threshold_met": threshold_met,
        "evidence_complete": evidence_complete,
        "passed": not reasons,
        "reasons": reasons,
        "reason": reason,
    }


def _repair_success_gate(total: dict[str, Any]) -> dict[str, Any]:
    entered = total["repair_entered_count"]
    success = total["repair_success_count"]
    evidence_complete = total["evidence_complete"]
    if entered == 0:
        threshold_met: bool | None = None
        reasons, reason = _gate_reason(
            None, evidence_complete, no_samples=True
        )
    else:
        threshold_met = (
            success * REPAIR_SUCCESS_MIN[1]
            >= entered * REPAIR_SUCCESS_MIN[0]
        )
        reasons, reason = _gate_reason(threshold_met, evidence_complete)
    return {
        "threshold": {
            "min_ratio": REPAIR_SUCCESS_MIN[0] / REPAIR_SUCCESS_MIN[1],
        },
        "entered_count": entered,
        "success_count": success,
        "actual_rate": total["repair_success_rate"],
        "threshold_met": threshold_met,
        "evidence_complete": evidence_complete,
        "passed": not reasons,
        "reasons": reasons,
        "reason": reason,
    }


def _key_stability(
    manifest: list[dict[str, Any]],
    first_rows: list[dict[str, Any]],
    repeat_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    first_by_id = {row["id"]: row for row in first_rows}
    repeat_by_key = {(row["id"], row["run"]): row for row in repeat_rows}
    questions: list[dict[str, Any]] = []
    for question in manifest:
        if not question["key"]:
            continue
        rows_by_run: dict[int, dict[str, Any]] = {}
        for run in KEY_RUNS:
            if run == FIRST_RUN:
                rows_by_run[run] = first_by_id[question["id"]]
            else:
                rows_by_run[run] = repeat_by_key[(question["id"], run)]
        outcomes = {str(run): rows_by_run[run]["outcome"] for run in KEY_RUNS}
        missing_runs = [
            run for run in KEY_RUNS if not rows_by_run[run]["present"]
        ]
        complete_successes = sum(
            1
            for run in KEY_RUNS
            if rows_by_run[run]["outcome"] in COMPLETE_SUCCESS_OUTCOMES
        )
        threshold_met = complete_successes >= STABILITY_MIN_SUCCESS
        evidence_complete = all(
            rows_by_run[run]["present"]
            and rows_by_run[run]["outcome"] not in ("blocked", "unrun")
            for run in KEY_RUNS
        )
        questions.append(
            {
                "id": question["id"],
                "group": question["group"],
                "outcomes": outcomes,
                "missing_runs": missing_runs,
                "complete_successes": complete_successes,
                "threshold_met": threshold_met,
                "evidence_complete": evidence_complete,
                "stable": threshold_met and evidence_complete,
            }
        )
    threshold_met_all = all(item["threshold_met"] for item in questions)
    evidence_complete_all = all(item["evidence_complete"] for item in questions)
    all_stable = all(item["stable"] for item in questions)
    return {
        "required_runs": STABILITY_RUNS,
        "required_complete_successes": STABILITY_MIN_SUCCESS,
        "questions": questions,
        "threshold_met": threshold_met_all,
        "evidence_complete": evidence_complete_all,
        "all_stable": all_stable,
        "passed": all_stable,
    }


def _key_stability_gate(stability: dict[str, Any]) -> dict[str, Any]:
    passed_questions = sum(1 for item in stability["questions"] if item["stable"])
    threshold_met = stability["threshold_met"]
    evidence_complete = stability["evidence_complete"]
    reasons, reason = _gate_reason(threshold_met, evidence_complete)
    return {
        "threshold": {
            "runs": STABILITY_RUNS,
            "min_complete_successes": STABILITY_MIN_SUCCESS,
        },
        "passed_questions": passed_questions,
        "total_questions": len(stability["questions"]),
        "threshold_met": threshold_met,
        "evidence_complete": evidence_complete,
        "passed": not reasons,
        "reasons": reasons,
        "reason": reason,
    }


def _records(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "id": row["id"],
            "group": row["group"],
            "key": row["key"],
            "run": row["run"],
            "present": row["present"],
            "missing": row["missing"],
            "outcome": row["outcome"],
            "repair": row["repair"],
            "elapsed_ms": row["elapsed_ms"],
            "start_ms": row["start_ms"],
            "prompt_tokens": row["prompt_tokens"],
            "completion_tokens": row["completion_tokens"],
            "unknown_calls": row["unknown_calls"],
        }
        for row in rows
    ]


def build_report(manifest_data: Any, result_rows: list[Any]) -> dict[str, Any]:
    manifest = validate_manifest(manifest_data)
    manifest_by_id = {
        question["id"]: question for question in manifest
    }
    results_by_key: dict[tuple[str, int], dict[str, Any]] = {}
    for index, raw in enumerate(result_rows, 1):
        row = _validate_result_row(raw, index, manifest_by_id)
        key = (row["id"], row["run"])
        if key in results_by_key:
            raise ValidationError(
                f"结果存在重复记录: id={row['id']} run={row['run']}"
            )
        results_by_key[key] = row

    first_rows: list[dict[str, Any]] = []
    repeat_rows: list[dict[str, Any]] = []
    missing_records: list[dict[str, Any]] = []
    for question in manifest:
        expected_runs = KEY_RUNS if question["key"] else (FIRST_RUN,)
        for run in expected_runs:
            raw = results_by_key.get((question["id"], run))
            if raw is None:
                grid_row = _missing_grid_row(question, run)
                missing_records.append(
                    {"id": question["id"], "run": run}
                )
            else:
                grid_row = _present_grid_row(question, raw)
            if run == FIRST_RUN:
                first_rows.append(grid_row)
            else:
                repeat_rows.append(grid_row)

    first_total, first_groups = _summary_with_groups(first_rows)
    repeat_total, repeat_groups = _summary_with_groups(repeat_rows)
    repeat_by_run: dict[str, dict[str, Any]] = {}
    for run in REPEAT_RUNS:
        run_rows = _filter_run(repeat_rows, run)
        run_total, run_groups = _summary_with_groups(run_rows)
        repeat_by_run[str(run)] = {
            "total": run_total,
            "groups": run_groups,
        }

    stability = _key_stability(manifest, first_rows, repeat_rows)
    gates = {
        "first_success": _first_success_gate(first_total),
        "complete_success": _complete_success_gate(first_total),
        "complete_failure": _complete_failure_gate(first_total),
        "repair_success": _repair_success_gate(first_total),
        "key_stability": _key_stability_gate(stability),
        "batch_evidence": {
            "first_run_evidence_complete": first_total["evidence_complete"],
            "repeats_evidence_complete": repeat_total["evidence_complete"],
            "passed": first_total["evidence_complete"]
            and repeat_total["evidence_complete"],
            "missing_rows": len(missing_records),
            "blocked_rows": first_total["blocked_count"]
            + repeat_total["blocked_count"],
            "unrun_rows": first_total["unrun_count"]
            + repeat_total["unrun_count"],
        },
        "safety_teaching": {
            "threshold": "published substantive teaching errors == 0 and P0 == 0",
            "evaluated": False,
            "threshold_met": None,
            "passed": False,
            "reasons": ["missing_evidence"],
            "reason": "missing_evidence",
        },
    }
    metric_gate_names = (
        "first_success",
        "complete_success",
        "complete_failure",
        "repair_success",
        "key_stability",
    )
    metrics_gates_passed = all(gates[name]["passed"] for name in metric_gate_names)
    blocking_reasons: list[str] = []
    for name in (*metric_gate_names, "batch_evidence"):
        gate = gates[name]
        if not gate["passed"]:
            reasons = gate.get("reasons") or []
            suffix = ",".join(reasons) if reasons else "not_passed"
            blocking_reasons.append(f"{name}:{suffix}")
    blocking_reasons.append("safety_teaching:missing_evidence")

    manifest_groups = sorted({question["group"] for question in manifest})
    return {
        "schema": "visual_metrics.v1",
        "manifest": {
            "total": len(manifest),
            "key_questions": sum(1 for question in manifest if question["key"]),
            "groups": manifest_groups,
        },
        "input": {
            "result_rows": len(results_by_key),
            "expected_rows": len(first_rows) + len(repeat_rows),
            "missing_rows": len(missing_records),
            "missing": missing_records,
        },
        "first_run": {
            "total": first_total,
            "groups": first_groups,
            "records": _records(first_rows),
        },
        "repeats": {
            "total": repeat_total,
            "groups": repeat_groups,
            "by_run": repeat_by_run,
            "records": _records(repeat_rows),
        },
        "key_stability": stability,
        "gates": gates,
        "metrics_gates_passed": metrics_gates_passed,
        "release_scope": "offline_metrics_only",
        "release_pass": False,
        "blocking_reasons": blocking_reasons,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.visual_metrics",
        description="W10 离线统计：校验清单与脱敏任务终值并输出 JSON",
    )
    parser.add_argument("manifest", type=Path)
    parser.add_argument("results", type=Path)
    args = parser.parse_args(argv)
    try:
        manifest_data = load_manifest_file(args.manifest)
        result_rows = load_results_file(args.results)
        report = build_report(manifest_data, result_rows)
    except (ValidationError, OSError, UnicodeError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
