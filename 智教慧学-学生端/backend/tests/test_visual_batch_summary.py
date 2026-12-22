import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tools.visual_batch_summary import (
    EVIDENCE_FILES,
    ENTRIES,
    MAX_ISSUES,
    SCHEMA,
    ValidationError,
    exit_code,
    main,
    summarize_batch,
)

BASE_TIME = datetime(2026, 12, 21, 15, 0, 0, tzinfo=timezone.utc)


def ts(offset_seconds):
    return (BASE_TIME + timedelta(seconds=offset_seconds)).isoformat().replace("+00:00", "Z")


def clean_checks(entry, edit, *, reference_status="not_run", round_no=1):
    return {
        "source": entry,
        "edit": edit,
        "restore_cases": 0,
        "runs": 4,
        "matched": 4,
        "checks": ["pass", "pass"],
        "verdict": "pass",
        "passed": 4,
        "summary": {
            "category": None, "categories": [], "width": None, "case_index": None,
            "stop_reason": None, "failed": 0, "runs": 4, "failures": [], "truncated": False,
        },
        "mismatch_audit": {
            "schema": "visual_mismatch_audit.v1",
            "round": round_no,
            "phase": "review",
            "case_count": 2,
            "run_count": 4,
            "failed_runs": 0,
            "difference_count": 0,
            "failure_count": 0,
            "truncated": False,
            "first_failure": None,
            "categories": [],
            "sources": {
                "reference": 0, "model_tests": 2, "historical_regression": 0,
                "supplement": 0, "unknown": 0,
            },
            "reference": {
                "status": reference_status,
                "basis": "none" if reference_status == "not_run" else "program",
                "verified_case_count": 0 if reference_status == "not_run" else 2,
            },
            "failures": [],
        },
    }


def task_steps(entry, app, version, job, offset, *, login=False, failed=False):
    steps = []
    if login:
        steps.extend([
            {"kind": entry, "stage": "登录", "at": ts(offset)},
            {"kind": entry, "stage": "accepted", "at": ts(offset + 1), "code": None},
        ])
    else:
        steps.append({"kind": entry, "stage": "accepted", "at": ts(offset + 1), "code": None})
    steps.extend([
        {"kind": entry, "stage": "任务已受理", "at": ts(offset + 1), "version": version, "job": job},
        {"kind": entry, "stage": "planning", "at": ts(offset + 2), "code": None},
        {"kind": entry, "stage": "composing", "at": ts(offset + 3), "code": None},
        {"kind": entry, "stage": "validating", "at": ts(offset + 4), "code": None},
    ])
    if failed:
        steps.extend([
            {"kind": entry, "stage": "repairing", "at": ts(offset + 5), "code": None},
            {"kind": entry, "stage": "validating", "at": ts(offset + 6), "code": None},
            {"kind": entry, "stage": "failed", "at": ts(offset + 30), "code": "generation_failed"},
            {"kind": entry, "stage": "中断", "at": ts(offset + 31), "error": "expected ready"},
        ])
        return steps
    steps.extend([
        {"kind": entry, "stage": "ready", "at": ts(offset + 5), "code": None},
        {"kind": entry, "stage": "版本已挂载", "at": ts(offset + 5), "version": version},
        {"kind": entry, "stage": "快照响应", "at": ts(offset + 6), "status": 200, "version": str(version), "length": 0},
        {"kind": entry, "stage": "点击位置", "at": ts(offset + 6), "x": 10, "y": 20, "frames": 3},
        {"kind": entry, "stage": "快照响应", "at": ts(offset + 7), "status": 200, "version": str(version), "length": 1},
        {
            "kind": entry, "stage": "鼠标链路", "at": ts(offset + 7), "version": version,
            "buttons": {"down": 1, "up": 1, "click": 1},
            "hit": {"down": 1, "up": 1, "click": 1, "inside": True, "offset": [1, 2], "connected": True},
            "messages": 1, "puts": 1,
        },
        {"kind": entry, "stage": "保存回执", "at": ts(offset + 7), "app": app, "version": version, "revision": 2, "seq": 2},
        {"kind": entry, "stage": "入队已保存", "at": ts(offset + 7), "version": version, "queue": [17]},
    ])
    if version == 2:
        steps.extend([
            {"kind": entry, "stage": "收藏", "at": ts(offset + 8)},
            {"kind": entry, "stage": "刷新恢复", "at": ts(offset + 9)},
            {"kind": entry, "stage": "复问正确", "at": ts(offset + 10)},
        ])
    return steps


def task_rows(entry, app, *, edit, calls=4, tokens=1000, repairs=0, supplements=0,
              status="ready", failed=False, reference_status="not_run"):
    version = 2 if edit else 1
    mode = "edit" if edit else "explicit"
    job = f"job-{entry}-{mode}"
    rows = {name: [] for name in EVIDENCE_FILES}
    rows["discovery.jsonl"].append(
        {"source": entry, "edit": edit, "stage": "discovery", "status": "ready"}
    )
    rows["checks.jsonl"].append(clean_checks(entry, edit, reference_status=reference_status))
    rows["usage.jsonl"].append({
        "kind": entry,
        "mode": mode,
        "status": status,
        "pending": 0,
        "usage": {
            "calls": calls, "tokens": tokens, "repairs": repairs, "supplements": supplements,
            "prompt_tokens": tokens - 100, "completion_tokens": 100,
        },
        "job": job,
        "slots": [] if failed else [{"slot_id": "s1", "status": "ready", "app_id": app, "version": version}],
    })
    if not failed:
        rows["versions.jsonl"].append({
            "app": app, "version": version, "digest": "a" * 64,
            "state_revision": 2, "receipt_match": True,
        })
    offset = ENTRIES.index(entry) * 100 + (20 if edit else 0)
    rows["steps.jsonl"].extend(task_steps(entry, app, version, job, offset, login=not edit, failed=failed))
    return rows


def merge_rows(*parts):
    merged = {name: [] for name in EVIDENCE_FILES}
    for part in parts:
        for name in EVIDENCE_FILES:
            merged[name].extend(part.get(name, []))
    return merged


def clean_batch():
    parts = [task_rows(entry, f"app-{entry}", edit=False) for entry in ENTRIES]
    parts += [task_rows(entry, f"app-{entry}", edit=True) for entry in ENTRIES]
    return merge_rows(*parts)


def write_batch(directory, rows):
    directory.mkdir(parents=True, exist_ok=True)
    for name in (*EVIDENCE_FILES, "budget.jsonl"):
        if name not in rows:
            continue
        lines = [json.dumps(row, ensure_ascii=False) for row in rows[name]]
        (directory / name).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return directory


def codes(report):
    return [item["code"] for item in report["issues"]]


def task_of(report, entry, mode):
    return report["entries"][entry][mode]


def failed_browser_checks(entry, edit, round_no, case_index, source, passed, *, runs=12, runs_total=12):
    base = clean_checks(entry, edit, round_no=round_no)
    return {
        **base,
        "runs": runs_total,
        "matched": passed,
        "passed": passed,
        "checks": [],
        "verdict": None,
        "summary": {
            "category": "snapshot_mismatch", "categories": ["snapshot_mismatch"], "width": 960,
            "case_index": case_index, "stop_reason": None, "failed": runs_total - passed,
            "runs": runs_total,
            "failures": [{"category": "snapshot_mismatch", "width": 960, "case_index": case_index}],
            "truncated": False,
        },
        "mismatch_audit": {
            **base["mismatch_audit"],
            "phase": "browser",
            "case_count": 3,
            "run_count": runs_total,
            "failed_runs": runs_total - passed,
            "difference_count": 4,
            "failure_count": 4,
            "first_failure": {
                "case_index": case_index, "width": 960, "source": source, "category": "value_mismatch",
                "count": 1, "matched": False, "restore": False,
            },
            "categories": ["value_mismatch"],
            "sources": {
                "reference": 0, "model_tests": 3, "historical_regression": 0,
                "supplement": 0, "unknown": 0,
            },
        },
    }


def w12_rows():
    parts = [
        task_rows("workspace", "app-workspace", edit=False, calls=4, tokens=30666),
        task_rows("workspace", "app-workspace", edit=True, calls=4, tokens=38534),
        task_rows("wrong", "app-wrong", edit=False, calls=5, tokens=44204, repairs=1),
        task_rows("wrong", "app-wrong", edit=True, calls=4, tokens=44688),
        task_rows("diagnosis", "app-diagnosis", edit=False, calls=4, tokens=50951),
        task_rows("diagnosis", "app-diagnosis", edit=True, calls=6, tokens=85061, repairs=1,
                  supplements=1, status="failed", failed=True),
        task_rows("material", "app-material", edit=False, calls=4, tokens=29240),
        task_rows("material", "app-material", edit=True, calls=5, tokens=44970, repairs=2,
                  status="failed", failed=True),
    ]
    rows = merge_rows(*parts)

    # 错题首版：先 8/12 失败一次，复查 12/12 通过。
    wrong_create = next(r for r in rows["checks.jsonl"] if r["source"] == "wrong" and r["edit"] is False)
    wrong_create.update(runs=12, matched=12, passed=12)
    failed_wrong = failed_browser_checks("wrong", False, 1, 3, "model_tests", 8)
    rows["checks.jsonl"].remove(wrong_create)
    rows["checks.jsonl"].append(failed_wrong)
    rows["checks.jsonl"].append({
        **copy.deepcopy(wrong_create),
        "mismatch_audit": {**wrong_create["mismatch_audit"], "round": 2},
    })

    # 诊断修改：审查 unknown、补测 20/24、修复 24/24 后预算不足。
    diag_review = {
        **clean_checks("diagnosis", True, round_no=1),
        "runs": 12, "matched": 12, "passed": 12, "restore_cases": 1,
        "checks": ["pass", "pass", "pass", "pass", "unknown", "pass", "unknown"],
        "verdict": "unknown",
    }
    diag_supplement = failed_browser_checks("diagnosis", True, 2, 6, "supplement", 20, runs_total=24)
    diag_supplement["restore_cases"] = 1
    diag_supplement["mismatch_audit"].update(
        case_count=6, run_count=24, failed_runs=4, difference_count=12, failure_count=12,
    )
    diag_supplement["mismatch_audit"]["sources"] = {
        "reference": 0, "model_tests": 3, "historical_regression": 0, "supplement": 3, "unknown": 0,
    }
    diag_budget = {
        **clean_checks("diagnosis", True, round_no=3),
        "runs": 24, "matched": 24, "passed": 24, "restore_cases": 1,
        "checks": [], "verdict": None,
        "summary": {
            "category": "budget_insufficient", "categories": ["budget_insufficient"], "width": None,
            "case_index": None, "stop_reason": "budget_insufficient", "failed": 0, "runs": 24,
            "failures": [], "truncated": False,
        },
        "mismatch_audit": {
            **clean_checks("diagnosis", True, round_no=3)["mismatch_audit"],
            "phase": "browser", "case_count": 6, "run_count": 24, "failed_runs": 0,
            "difference_count": 0, "failure_count": 0,
            "sources": {
                "reference": 0, "model_tests": 3, "historical_regression": 0, "supplement": 3, "unknown": 0,
            },
        },
    }
    rows["checks.jsonl"] = [
        row for row in rows["checks.jsonl"]
        if not (row["source"] == "diagnosis" and row["edit"] is True)
    ]
    rows["checks.jsonl"].extend([diag_review, diag_supplement, diag_budget])

    # 资料修改：两轮 8/12，第 1 例四宽值差异。
    material_first = failed_browser_checks("material", True, 1, 1, "model_tests", 8)
    material_second = failed_browser_checks("material", True, 2, 1, "model_tests", 8)
    rows["checks.jsonl"] = [
        row for row in rows["checks.jsonl"]
        if not (row["source"] == "material" and row["edit"] is True)
    ]
    rows["checks.jsonl"].extend([material_first, material_second])

    rows["steps.jsonl"].append({
        "kind": "wrong", "stage": "接口错误", "at": ts(140 + 25),
        "path": "/api/learning/time-log", "status": 404,
    })
    rows["steps.jsonl"].sort(key=lambda row: row.get("at", ""))

    rows["failures.jsonl"] = [
        {"source": "diagnosis", "causes": [
            ["ValueError", [["visual_entries_probe.py", 116], ["visual_pipeline.py", 1264]]],
            ["BudgetExceeded", [["visual_pipeline.py", 806], ["visual_pipeline.py", 1132], ["visual_pipeline.py", 726]]],
        ]},
        {"source": "material", "causes": [
            ["ValueError", [["visual_entries_probe.py", 116], ["visual_pipeline.py", 1264]]],
            ["RepeatedArtifact", [["visual_pipeline.py", 806], ["visual_pipeline.py", 1030]]],
        ]},
    ]
    return rows


def test_clean_batch_complete_and_totals(tmp_path):
    directory = write_batch(tmp_path / "batch", clean_batch())
    report = summarize_batch(directory)
    assert report["schema"] == SCHEMA
    assert report["issue_count"] == 0
    assert report["issues"] == []
    assert report["files_present"] == list(EVIDENCE_FILES)
    assert report["manifest"] is None
    totals = report["totals"]
    assert totals["tasks"] == 8
    assert totals["complete"] == 8
    assert totals["failed"] == 0
    assert totals["incomplete"] == 0
    assert totals["unknown"] == 0
    assert totals["first_version_complete"] == 4
    assert totals["closed_loop_complete"] == 4
    assert totals["ledger_tasks"] == 8
    assert totals["calls"] == 32
    assert totals["tokens"] == 8000
    assert totals["repairs"] == 0
    assert totals["supplements"] == 0
    assert totals["pending"] == 0
    assert totals["unknown_calls"] is None
    assert totals["reference_status"] == {"not_run": 8}
    assert totals["elapsed_ms"] > 0
    assert exit_code(report) == 0

    task = task_of(report, "workspace", "modify")
    assert task["outcome"] == "complete"
    assert task["favorite"] is True
    assert task["refresh"] is True
    assert task["reask"] is True
    assert task["click"]["ok"] is True
    assert task["receipt"]["slot_match"] is True
    assert task["job_linked"] is True
    assert task["published"] is True
    assert task["timing"]["elapsed_ms"] > 0
    assert task["reference"] == {"status": "not_run", "basis": "none", "verified_case_count": 0}


def test_w12_like_batch_reproduces_failures_and_cost(tmp_path):
    report = summarize_batch(write_batch(tmp_path / "w12", w12_rows()))
    totals = report["totals"]
    assert totals["calls"] == 36
    assert totals["tokens"] == 368314
    assert totals["repairs"] == 4
    assert totals["first_version_complete"] == 4
    assert totals["closed_loop_complete"] == 2
    assert totals["complete"] == 6
    assert totals["failed"] == 2
    assert totals["supplements"] == 1
    assert totals["reference_status"] == {"not_run": 8}
    assert exit_code(report) == 1

    for entry in ENTRIES:
        assert task_of(report, entry, "create")["outcome"] == "complete"
    assert task_of(report, "workspace", "modify")["outcome"] == "complete"
    assert task_of(report, "wrong", "modify")["outcome"] == "complete"

    diag = task_of(report, "diagnosis", "modify")
    assert diag["outcome"] == "failed"
    assert diag["ledger"]["calls"] == 6
    assert diag["ledger"]["tokens"] == 85061
    assert diag["checks"]["review"]["verdict"] == "unknown"
    assert diag["checks"]["browser"]["passed"] == 24
    assert diag["checks"]["browser"]["runs"] == 24
    assert diag["failure"]["code"] == "generation_failed"
    assert diag["failure"]["frontend_last_stage"] == "validating"
    assert diag["failure"]["stop_reason"] == "budget_insufficient"
    assert diag["failure"]["checks_phase"] == "browser"
    assert [item["error"] for item in diag["failure"]["error_chain"]] == ["ValueError", "BudgetExceeded"]
    assert diag["reference"] == {"status": "not_run", "basis": "none", "verified_case_count": 0}
    assert diag["published"] is False

    material = task_of(report, "material", "modify")
    assert material["outcome"] == "failed"
    assert material["ledger"]["tokens"] == 44970
    assert material["checks"]["browser"]["passed"] == 8
    assert material["checks"]["browser"]["summary"]["category"] == "snapshot_mismatch"
    assert material["checks"]["review"] is None
    assert [item["error"] for item in material["failure"]["error_chain"]] == ["ValueError", "RepeatedArtifact"]

    found = codes(report)
    assert found.count("task_failed") == 2
    assert found.count("interface_error") == 1
    wrong_modify = task_of(report, "wrong", "modify")
    assert wrong_modify["interface_errors"] == [
        {"path": "/api/learning/time-log", "status": 404, "at": ts(165)},
    ]


def test_missing_file_marks_unknown(tmp_path):
    rows = clean_batch()
    directory = write_batch(tmp_path / "batch", rows)
    (directory / "checks.jsonl").unlink()
    report = summarize_batch(directory)
    assert "checks.jsonl" not in report["files_present"]
    assert {"code": "missing_file", "file": "checks.jsonl"} in report["issues"]
    task = task_of(report, "workspace", "create")
    assert task["checks"] is None
    assert "checks_missing" in task["reasons"]
    assert task["outcome"] == "incomplete"
    assert report["totals"]["closed_loop_complete"] < 4
    assert exit_code(report) == 1


def test_ledger_missing_marks_totals_unknown(tmp_path):
    rows = clean_batch()
    rows["usage.jsonl"] = [
        row for row in rows["usage.jsonl"]
        if not (row["kind"] == "workspace" and row["mode"] == "edit")
    ]
    report = summarize_batch(write_batch(tmp_path / "batch", rows))
    task = task_of(report, "workspace", "modify")
    assert task["ledger"] is None
    assert task["published"] is None
    assert "ledger_missing" in task["reasons"]
    assert task["outcome"] == "incomplete"
    assert {"code": "ledger_missing", "entry": "workspace", "mode": "modify"} in report["issues"]
    totals = report["totals"]
    assert totals["ledger_tasks"] == 7
    assert totals["calls"] is None
    assert totals["tokens"] is None
    assert totals["repairs"] is None
    assert totals["pending"] is None
    assert exit_code(report) == 1


def test_task_failure_details_and_no_raw_error_leak(tmp_path):
    sentinel = "SECRET_MODEL_TEXT_SENTINEL_12345"
    rows = merge_rows(
        task_rows("workspace", "app-workspace", edit=False),
        task_rows("workspace", "app-workspace", edit=True),
        task_rows("wrong", "app-wrong", edit=False),
        task_rows("wrong", "app-wrong", edit=True, status="failed", failed=True),
        task_rows("diagnosis", "app-diagnosis", edit=False),
        task_rows("diagnosis", "app-diagnosis", edit=True),
        task_rows("material", "app-material", edit=False),
        task_rows("material", "app-material", edit=True),
    )
    rows["checks.jsonl"] = [
        {
            **row,
            "summary": {
                **row["summary"], "stop_reason": "budget_insufficient",
                "category": "budget_insufficient", "note": sentinel,
            },
        } if row["source"] == "wrong" and row["edit"] is True else row
        for row in rows["checks.jsonl"]
    ]
    rows["steps.jsonl"] = [
        {**row, "error": sentinel} if row["stage"] == "中断" and row["kind"] == "wrong" else row
        for row in rows["steps.jsonl"]
    ]
    rows["steps.jsonl"].append({"kind": "wrong", "stage": "页面异常", "at": ts(160), "error": sentinel})
    rows["failures.jsonl"] = [
        {"source": "wrong", "causes": [["BudgetExceeded", [["visual_pipeline.py", 806]]]], "note": sentinel},
    ]
    directory = write_batch(tmp_path / "batch", rows)
    report = summarize_batch(directory)
    dumped = json.dumps(report, ensure_ascii=False)
    assert sentinel not in dumped
    assert str(tmp_path) not in dumped
    task = task_of(report, "wrong", "modify")
    assert task["outcome"] == "failed"
    assert task["published"] is False
    failure = task["failure"]
    assert failure["step_stage"] == "failed"
    assert failure["code"] == "generation_failed"
    assert failure["frontend_last_stage"] == "validating"
    assert failure["stop_reason"] == "budget_insufficient"
    assert failure["at"] == ts(150)
    assert failure["error_chain"] == [{"error": "BudgetExceeded", "frames": [["visual_pipeline.py", 806]]}]
    assert {"code": "task_failed", "entry": "wrong", "mode": "modify", "status": "failed"} in report["issues"]
    assert {"code": "page_error", "entry": "wrong", "mode": "modify", "count": 1} in report["issues"]
    assert exit_code(report) == 1


def test_duplicate_records_deduplicated(tmp_path):
    rows = clean_batch()
    rows["usage.jsonl"].append(copy.deepcopy(rows["usage.jsonl"][0]))
    rows["checks.jsonl"].append(copy.deepcopy(rows["checks.jsonl"][0]))
    rows["versions.jsonl"].append(copy.deepcopy(rows["versions.jsonl"][0]))
    rows["discovery.jsonl"].append(copy.deepcopy(rows["discovery.jsonl"][0]))
    report = summarize_batch(write_batch(tmp_path / "batch", rows))
    found = report["issues"]
    assert {
        "code": "duplicate_record", "file": "usage.jsonl",
        "entry": "workspace", "mode": "create", "field": "usage",
    } in found
    assert any(item.get("file") == "checks.jsonl" and item.get("field") == "round" for item in found)
    assert any(item.get("file") == "versions.jsonl" and item.get("field") == "version" for item in found)
    assert any(item.get("file") == "discovery.jsonl" for item in found)
    assert report["totals"]["calls"] == 32
    assert report["totals"]["tokens"] == 8000
    assert task_of(report, "workspace", "create")["outcome"] == "complete"
    assert report["totals"]["closed_loop_complete"] == 4
    assert exit_code(report) == 1


def test_version_mismatch_and_chain_break(tmp_path):
    rows = merge_rows(
        task_rows("workspace", "app-workspace", edit=False),
        task_rows("workspace", "app-workspace", edit=True),
        *[task_rows(entry, f"app-{entry}", edit=edit) for entry in ENTRIES[1:] for edit in (False, True)],
    )
    for row in rows["steps.jsonl"]:
        if row["kind"] == "workspace" and row.get("at", "") >= ts(20):
            if row["stage"] == "鼠标链路":
                row["version"] = 1
            elif row["stage"] == "保存回执":
                row["app"] = "app-material"
                row["version"] = 1
    report = summarize_batch(write_batch(tmp_path / "mismatch", rows))
    task = task_of(report, "workspace", "modify")
    mismatch = [item for item in report["issues"] if item["code"] == "version_mismatch"]
    assert {item.get("field") for item in mismatch} >= {"click", "receipt"}
    assert task["outcome"] == "incomplete"
    assert "version_mismatch" in task["reasons"]
    assert task["receipt"]["slot_match"] is False
    assert exit_code(report) == 1

    rows = merge_rows(
        task_rows("workspace", "app-workspace", edit=False),
        task_rows("workspace", "app-workspace", edit=True),
        *[task_rows(entry, f"app-{entry}", edit=edit) for entry in ENTRIES[1:] for edit in (False, True)],
    )
    for row in rows["usage.jsonl"]:
        if row["kind"] == "workspace" and row["mode"] == "edit":
            row["slots"][0]["version"] = 1
    rows["versions.jsonl"] = [
        row for row in rows["versions.jsonl"]
        if not (row["app"] == "app-workspace" and row["version"] == 2)
    ]
    for row in rows["steps.jsonl"]:
        if (
            row["kind"] == "workspace"
            and row.get("at", "") >= ts(20)
            and isinstance(row.get("version"), int)
        ):
            row["version"] = 1
    report = summarize_batch(write_batch(tmp_path / "chain", rows))
    assert {
        "code": "cross_version", "entry": "workspace", "mode": "modify", "field": "slot_chain",
    } in report["issues"]
    assert task_of(report, "workspace", "modify")["outcome"] == "incomplete"


def test_job_mismatch_and_duplicate_job_reject_mixed_batches(tmp_path):
    rows = clean_batch()
    for row in rows["steps.jsonl"]:
        if row["stage"] == "任务已受理" and row["kind"] == "workspace" and row["version"] == 1:
            row["job"] = "job-other-batch"
    report = summarize_batch(write_batch(tmp_path / "job", rows))
    task = task_of(report, "workspace", "create")
    assert task["job_linked"] is False
    assert "job_mismatch" in task["reasons"]
    assert task["outcome"] == "incomplete"
    assert {"code": "job_mismatch", "entry": "workspace", "mode": "create"} in report["issues"]

    rows = clean_batch()
    for row in rows["usage.jsonl"]:
        if row["kind"] == "wrong" and row["mode"] == "edit":
            row["job"] = "job-workspace-explicit"
    for row in rows["steps.jsonl"]:
        if row["stage"] == "任务已受理" and row["kind"] == "wrong" and row["version"] == 2:
            row["job"] = "job-workspace-explicit"
    report = summarize_batch(write_batch(tmp_path / "dupjob", rows))
    assert any(
        item["code"] == "duplicate_job" and item.get("entry") == "wrong"
        for item in report["issues"]
    )
    assert task_of(report, "wrong", "modify")["outcome"] == "incomplete"
    assert task_of(report, "wrong", "modify")["job_linked"] is False


def test_unpublished_version_missing_and_orphan(tmp_path):
    rows = clean_batch()
    for row in rows["usage.jsonl"]:
        if row["kind"] == "workspace" and row["mode"] == "edit":
            row["slots"] = []
    rows["versions.jsonl"] = [
        row for row in rows["versions.jsonl"]
        if not (row["app"] == "app-workspace" and row["version"] == 2)
    ]
    report = summarize_batch(write_batch(tmp_path / "unpublished", rows))
    task = task_of(report, "workspace", "modify")
    assert task["published"] is False
    assert "unpublished" in task["reasons"]
    assert task["outcome"] == "incomplete"
    assert {"code": "unpublished", "entry": "workspace", "mode": "modify"} in report["issues"]

    rows = clean_batch()
    rows["versions.jsonl"] = [
        row for row in rows["versions.jsonl"]
        if not (row["app"] == "app-material" and row["version"] == 2)
    ]
    report = summarize_batch(write_batch(tmp_path / "version-missing", rows))
    task = task_of(report, "material", "modify")
    assert "version_missing" in task["reasons"]
    assert task["outcome"] == "incomplete"
    assert task["versions"][0]["found"] is False
    assert any(
        item["code"] == "version_missing" and item.get("entry") == "material"
        for item in report["issues"]
    )

    rows = clean_batch()
    rows["versions.jsonl"].append({
        "app": "ghost-app", "version": 9, "digest": "b" * 64,
        "state_revision": 2, "receipt_match": True,
    })
    report = summarize_batch(write_batch(tmp_path / "orphan", rows))
    assert {"code": "orphan_version", "app": "ghost-app", "version": 9} in report["issues"]


def test_receipt_mismatch_and_missing_evidence(tmp_path):
    rows = clean_batch()
    for row in rows["versions.jsonl"]:
        if row["app"] == "app-wrong" and row["version"] == 1:
            row["receipt_match"] = False
    report = summarize_batch(write_batch(tmp_path / "receipt-false", rows))
    task = task_of(report, "wrong", "create")
    assert "receipt_mismatch" in task["reasons"]
    assert task["outcome"] == "incomplete"
    assert any(
        item["code"] == "receipt_mismatch" and item.get("entry") == "wrong"
        for item in report["issues"]
    )
    assert task["versions"][0]["receipt_match"] is False

    rows = clean_batch()
    for row in rows["versions.jsonl"]:
        if row["app"] == "app-wrong" and row["version"] == 1:
            del row["receipt_match"]
    report = summarize_batch(write_batch(tmp_path / "receipt-none", rows))
    task = task_of(report, "wrong", "create")
    assert "receipt_unknown" in task["reasons"]
    assert task["outcome"] == "incomplete"
    assert any(
        item["code"] == "receipt_missing" and item.get("entry") == "wrong"
        for item in report["issues"]
    )

    rows = clean_batch()
    rows["steps.jsonl"] = [
        row for row in rows["steps.jsonl"]
        if not (row["kind"] == "diagnosis" and row["stage"] == "保存回执")
    ]
    report = summarize_batch(write_batch(tmp_path / "receipt-step", rows))
    task = task_of(report, "diagnosis", "create")
    assert "receipt_missing" in task["reasons"]
    assert task["outcome"] == "incomplete"
    assert task["click"]["ok"] is True


def test_click_and_modify_closure_requirements(tmp_path):
    rows = clean_batch()
    rows["steps.jsonl"] = [
        row for row in rows["steps.jsonl"]
        if not (row["kind"] == "workspace" and row["stage"] == "刷新恢复")
    ]
    report = summarize_batch(write_batch(tmp_path / "refresh", rows))
    task = task_of(report, "workspace", "modify")
    assert "refresh_missing" in task["reasons"]
    assert task["refresh"] is False
    assert task["outcome"] == "incomplete"
    assert task_of(report, "workspace", "create")["outcome"] == "complete"

    rows = clean_batch()
    for row in rows["steps.jsonl"]:
        if row["kind"] == "workspace" and row["stage"] == "鼠标链路" and row["version"] == 1:
            row["buttons"] = {"down": 1, "up": 1, "click": 2}
    report = summarize_batch(write_batch(tmp_path / "click", rows))
    task = task_of(report, "workspace", "create")
    assert task["click"]["ok"] is False
    assert {"code": "click_mismatch", "entry": "workspace", "mode": "create"} in report["issues"]
    assert task["outcome"] == "incomplete"

    rows = clean_batch()
    rows["steps.jsonl"] = [
        row for row in rows["steps.jsonl"]
        if not (row["kind"] == "workspace" and row["stage"] == "鼠标链路" and row["version"] == 1)
    ]
    report = summarize_batch(write_batch(tmp_path / "no-click", rows))
    task = task_of(report, "workspace", "create")
    assert task["click"] is None
    assert "click_missing" in task["reasons"]
    assert task["outcome"] == "incomplete"


def test_reference_status_and_input_bytes_unmodified(tmp_path):
    rows = merge_rows(
        task_rows("workspace", "app-workspace", edit=False, reference_status="verified"),
        task_rows("workspace", "app-workspace", edit=True),
        *[task_rows(entry, f"app-{entry}", edit=edit) for entry in ENTRIES[1:] for edit in (False, True)],
    )
    directory = write_batch(tmp_path / "batch", rows)
    before = {name: (directory / name).read_bytes() for name in EVIDENCE_FILES}
    report = summarize_batch(directory)
    after = {name: (directory / name).read_bytes() for name in EVIDENCE_FILES}
    assert before == after
    assert report["totals"]["reference_status"] == {"verified": 1, "not_run": 7}
    assert task_of(report, "workspace", "create")["reference"] == {
        "status": "verified", "basis": "program", "verified_case_count": 2,
    }


def test_invalid_inputs_and_cli_exit_codes(tmp_path, capsys):
    with pytest.raises(ValidationError):
        summarize_batch(tmp_path / "missing-dir")

    file_path = tmp_path / "not-a-dir.txt"
    file_path.write_text("x", encoding="utf-8")
    with pytest.raises(ValidationError):
        summarize_batch(file_path)

    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "unrelated.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValidationError):
        summarize_batch(empty)
    assert main([str(empty)]) == 2
    error = json.loads(capsys.readouterr().out)
    assert error == {"schema": SCHEMA, "error": "invalid_input", "message": "目录内没有可读取的证据文件"}

    bad = tmp_path / "bad-json"
    bad.mkdir()
    (bad / "usage.jsonl").write_text("{not json}\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        summarize_batch(bad)

    dup = tmp_path / "dup-key"
    dup.mkdir()
    (dup / "discovery.jsonl").write_text(
        '{"source":"workspace","source":"wrong","edit":false,"stage":"discovery","status":"ready"}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        summarize_batch(dup)

    nonfinite = tmp_path / "nonfinite"
    nonfinite.mkdir()
    (nonfinite / "discovery.jsonl").write_text(
        '{"source":"workspace","edit":false,"stage":"discovery","status":"ready","x":NaN}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        summarize_batch(nonfinite)

    bad_kind = tmp_path / "bad-kind"
    bad_kind.mkdir()
    (bad_kind / "steps.jsonl").write_text(
        '{"kind":"unknown","stage":"登录","at":"2026-12-21T15:00:00Z"}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        summarize_batch(bad_kind)

    bool_int = tmp_path / "bool-int"
    bool_int.mkdir()
    (bool_int / "checks.jsonl").write_text(
        '{"source":"workspace","edit":false,"restore_cases":0,"runs":true,"matched":0,'
        '"passed":0,"checks":[],"verdict":null,"summary":null,"mismatch_audit":null}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        summarize_batch(bool_int)

    good = write_batch(tmp_path / "good", clean_batch())
    assert main([str(good)]) == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["schema"] == SCHEMA
    assert captured["totals"]["closed_loop_complete"] == 4

    failing = write_batch(tmp_path / "failing", clean_batch())
    (failing / "checks.jsonl").unlink()
    assert main([str(failing)]) == 1
    captured = json.loads(capsys.readouterr().out)
    assert captured["issue_count"] >= 1


def test_issue_cap_truncates(tmp_path):
    rows = clean_batch()
    for index in range(MAX_ISSUES + 20):
        rows["versions.jsonl"].append({
            "app": f"ghost{index}", "version": 1, "digest": "c" * 64,
            "state_revision": 2, "receipt_match": True,
        })
    report = summarize_batch(write_batch(tmp_path / "many", rows))
    assert report["truncated"] is True
    assert report["issue_count"] == MAX_ISSUES + 20
    assert len(report["issues"]) == MAX_ISSUES
    assert exit_code(report) == 1


def test_success_batch_without_failures_file_is_clean(tmp_path):
    rows = clean_batch()
    del rows["failures.jsonl"]
    report = summarize_batch(write_batch(tmp_path / "success", rows))
    assert "failures.jsonl" not in report["files_present"]
    assert not any(item.get("code") == "missing_file" for item in report["issues"])
    assert report["issue_count"] == 0
    assert exit_code(report) == 0


def test_reference_coverage_states_are_separate_and_conflict_blocks(tmp_path):
    rows = clean_batch()
    for row in rows["checks.jsonl"]:
        if row["source"] == "workspace" and row["edit"] is False:
            row["reference_coverage"] = {"status": "verified", "checked_count": 1, "conflicts": []}
        elif row["source"] == "wrong" and row["edit"] is False:
            row["reference_coverage"] = {"status": "partial", "checked_count": 0, "conflicts": []}
        elif row["source"] == "diagnosis" and row["edit"] is False:
            row["reference_coverage"] = {"status": "unsupported", "checked_count": 0, "conflicts": []}
        elif row["source"] == "material" and row["edit"] is False:
            row["reference_coverage"] = {
                "status": "conflict", "checked_count": 1,
                "conflicts": [{"case_index": 1, "step_index": None, "reason": "value_mismatch"}],
            }
    report = summarize_batch(write_batch(tmp_path / "coverage", rows))
    assert task_of(report, "workspace", "create")["reference_coverage"]["status"] == "verified"
    assert task_of(report, "wrong", "create")["reference_coverage"]["status"] == "partial"
    assert task_of(report, "diagnosis", "create")["reference_coverage"]["status"] == "unsupported"
    blocked = task_of(report, "material", "create")
    assert blocked["reference_coverage"]["status"] == "conflict"
    assert blocked["outcome"] == "incomplete"
    assert "reference_coverage_conflict" in blocked["reasons"]
    assert {
        "code": "reference_coverage_conflict", "entry": "material", "mode": "create",
    } in report["issues"]
    assert report["totals"]["coverage_status"] == {
        "verified": 1, "partial": 1, "unsupported": 1, "conflict": 1,
    }
    assert exit_code(report) == 1


def test_budget_events_record_and_terminal_round_kept(tmp_path):
    rows = clean_batch()
    rows["budget.jsonl"] = [
        {
            "source": "diagnosis", "edit": True, "phase": "review",
            "reason": "tokens_insufficient", "calls_used": 6, "tokens_used": 85061,
            "reserved_tokens": 0, "estimate_tokens": 9000, "reserve_tokens": 9000,
            "calls_left": 10, "tokens_left": 4939, "seconds_left": 300,
        },
        {
            "source": "diagnosis", "edit": True, "phase": "browser",
            "reason": "deadline_insufficient", "calls_used": 6, "tokens_used": 85061,
            "calls_left": 10, "tokens_left": 4939, "seconds_left": 4,
        },
    ]
    for row in rows["usage.jsonl"]:
        if row["kind"] == "diagnosis" and row["mode"] == "edit":
            row["status"] = "failed"
            row["slots"] = []
    rows["versions.jsonl"] = [
        row for row in rows["versions.jsonl"]
        if not (row["app"] == "app-diagnosis" and row["version"] == 2)
    ]
    report = summarize_batch(write_batch(tmp_path / "budget", rows))
    task = task_of(report, "diagnosis", "modify")
    assert [event["reason"] for event in task["budget"]] == [
        "tokens_insufficient", "deadline_insufficient",
    ]
    assert task["budget"][-1]["phase"] == "browser"
    assert report["totals"]["budget_events"] == 2
    assert "budget.jsonl" in report["files_present"]

    rows = clean_batch()
    rows["budget.jsonl"] = [
        {"source": "workspace", "edit": False, "phase": "compose", "reason": "calls_exhausted"},
    ]
    report = summarize_batch(write_batch(tmp_path / "unexpected", rows))
    assert {"code": "unexpected_budget_event", "entry": "workspace", "mode": "create"} in report["issues"]

    bad = clean_batch()
    bad["budget.jsonl"] = [{"source": "workspace", "edit": False, "phase": "nope", "reason": "calls_exhausted"}]
    with pytest.raises(ValidationError):
        summarize_batch(write_batch(tmp_path / "bad-budget", bad))


def test_manifest_is_sanitized_and_validated(tmp_path):
    rows = clean_batch()
    manifest = {
        "schema": "visual_batch_manifest.v1",
        "candidate_sha": "53C64DA6" + "a" * 32,
        "entries": [
            {"kind": "workspace", "level": "route"},
            {"kind": "wrong", "level": "route"},
            {"kind": "diagnosis", "level": "component"},
            {"kind": "material", "level": "route"},
        ],
        "versions": {"backend": "v1", "agent": "v1"},
        "params": {"browser": "chrome", "width": 1366, "height": 950, "isolation": "docker"},
    }
    directory = write_batch(tmp_path / "manifest", rows)
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    report = summarize_batch(directory)
    assert report["manifest"] == {
        **manifest,
        "candidate_sha": manifest["candidate_sha"].lower(),
    }
    assert report["manifest"]["entries"][2] == {"kind": "diagnosis", "level": "component"}

    bad_manifests = [
        {**manifest, "candidate_sha": "not-a-sha"},
        {**manifest, "entries": [{"kind": "workspace", "level": "screen"}]},
        {**manifest, "params": {"token": "secret"}},
        {**manifest, "params": {"browser": "chrome", "unknown_param": 1}},
        {**manifest, "extra": "unexpected"},
        {**manifest, "versions": {"secret_value": "x", "password": "y"}},
    ]
    for index, bad in enumerate(bad_manifests):
        folder = write_batch(tmp_path / f"bad-manifest-{index}", clean_batch())
        (folder / "manifest.json").write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValidationError):
            summarize_batch(folder)


def test_environment_optional_interface_errors_are_recorded_but_not_issues(tmp_path):
    rows = clean_batch()
    env_error = {
        "kind": "workspace", "stage": "接口错误", "at": ts(4),
        "path": "/api/learning/learning-spine", "status": 503, "environment": True,
    }
    rows["steps.jsonl"].append(env_error)
    rows["steps.jsonl"].sort(key=lambda row: row.get("at", ""))
    report = summarize_batch(write_batch(tmp_path / "env", rows))
    assert report["issue_count"] == 0
    assert exit_code(report) == 0
    task = task_of(report, "workspace", "create")
    assert task["interface_errors"] == [{
        "path": "/api/learning/learning-spine", "status": 503,
        "at": ts(4), "environment": True,
    }]

    rows["steps.jsonl"].append({
        "kind": "workspace", "stage": "接口错误", "at": ts(5),
        "path": "/api/learning/time-log", "status": 503, "environment": True,
    })
    rows["steps.jsonl"].sort(key=lambda row: row.get("at", ""))
    report = summarize_batch(write_batch(tmp_path / "env-bad", rows))
    assert codes(report).count("interface_error") == 1
    assert exit_code(report) == 1
    task = task_of(report, "workspace", "create")
    assert task["interface_errors"][-1] == {
        "path": "/api/learning/time-log", "status": 503, "at": ts(5),
    }
