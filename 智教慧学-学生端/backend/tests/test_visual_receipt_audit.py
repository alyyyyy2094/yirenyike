import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools.visual_receipt_audit import (
    ENTRIES,
    MAX_ISSUES,
    MODIFICATION_KINDS,
    ROUNDS,
    SCHEMA,
    STAGES,
    THEMES,
    build_report,
    exit_code,
    load_jsonl_text,
    main,
)

BACKEND = Path(__file__).resolve().parents[1]
ISSUE_KEYS = {"row", "code", "entry", "stage", "theme", "round", "field"}


def to_lines(rows):
    return [
        (index, json.dumps(row, ensure_ascii=False))
        for index, row in enumerate(rows, 1)
    ]


def report_of(rows):
    return build_report(to_lines(rows))


def issue_codes(report):
    return [item["code"] for item in report["issues"]]


def make_entry_rows(
    entry,
    *,
    account="acct-a",
    app_id=None,
    evidence_kind="real",
    source_account=None,
):
    app = app_id or f"app-{entry}"
    rows = []
    for index, stage in enumerate(STAGES):
        row = {
            "type": "entry_step",
            "entry": entry,
            "stage": stage,
            "account": account,
            "task_id": f"task-{entry}-{index}",
            "evidence_kind": evidence_kind,
        }
        if stage == "read_source":
            row["source_account"] = (
                account if source_account is None else source_account
            )
        if stage in STAGES[2:]:
            row["app_id"] = app
            row["version"] = 1 if stage in ("generate", "operate") else 2
        rows.append(row)
    return rows


def make_theme_rows(
    theme,
    *,
    account="acct-a",
    app_id=None,
    evidence_kind="real",
):
    app = app_id or f"app-{theme}"
    rows = []
    version = 1
    for index, round_number in enumerate(ROUNDS):
        base_version = version
        success = round_number != 10
        version = base_version + 1 if success else base_version
        rows.append(
            {
                "type": "theme_round",
                "theme": theme,
                "round": round_number,
                "account": account,
                "task_id": f"task-{theme}-{round_number}",
                "evidence_kind": evidence_kind,
                "app_id": app,
                "kind": MODIFICATION_KINDS[index % len(MODIFICATION_KINDS)],
                "base_version": base_version,
                "version": version,
                "success": success,
                "new_requirement_met": success,
                "old_features_kept": True,
                "state_snapshot_ok": True,
                "previous_restorable": True,
            }
        )
    return rows


def make_batch(*, claim="real", evidence_kind="real", account="acct-a"):
    rows = []
    if claim is not None:
        rows.append({"type": "batch", "claim": claim})
    for entry in ENTRIES:
        rows.extend(
            make_entry_rows(
                entry,
                account=account,
                evidence_kind=evidence_kind,
            )
        )
    for theme in THEMES:
        rows.extend(
            make_theme_rows(
                theme,
                account=account,
                evidence_kind=evidence_kind,
            )
        )
    return rows


def find_row(rows, *, entry=None, stage=None, theme=None, round_number=None):
    for row in rows:
        if entry is not None and row.get("entry") != entry:
            continue
        if stage is not None and row.get("stage") != stage:
            continue
        if theme is not None and row.get("theme") != theme:
            continue
        if round_number is not None and row.get("round") != round_number:
            continue
        return row
    raise AssertionError("样本行不存在")


def test_complete_batch_has_fixed_denominators_and_no_issues():
    report = report_of(make_batch())

    assert set(report) == {
        "schema",
        "scope",
        "formal_score",
        "release_pass",
        "status",
        "batch",
        "counts",
        "entries",
        "themes",
        "issue_count",
        "truncated",
        "issues",
    }
    assert report["schema"] == SCHEMA
    assert report["scope"] == "offline_evidence_integrity_only"
    assert report["formal_score"] is False
    assert report["release_pass"] is False
    assert report["status"] == "complete"
    assert report["batch"] == {"claim": "real", "records": 1}
    assert report["issue_count"] == 0
    assert report["issues"] == []
    assert report["truncated"] is False
    assert report["counts"] == {
        "rows": 87,
        "evidence_rows": 86,
        "invalid_rows": 0,
        "entries_complete": 4,
        "themes_complete": 5,
        "evidence_kinds": {"real": 86, "mock": 0},
    }
    for entry in ENTRIES:
        item = report["entries"][entry]
        assert item == {
            "present_stages": list(STAGES),
            "missing_stages": [],
            "last_stage": "ask_followup",
            "rows": 9,
            "complete": True,
        }
    for theme in THEMES:
        item = report["themes"][theme]
        assert item == {
            "present_rounds": list(ROUNDS),
            "missing_rounds": [],
            "duplicate_rounds": [],
            "substantive_rounds": 10,
            "success_count": 9,
            "success_rate": 0.9,
            "old_feature_kept_count": 10,
            "old_feature_kept_rate": 1.0,
            "rows": 10,
            "complete": True,
        }
    assert exit_code(report) == 0


def test_mock_batch_is_complete_without_claiming_real():
    report = report_of(make_batch(claim="mock", evidence_kind="mock"))
    assert report["status"] == "complete"
    assert report["batch"] == {"claim": "mock", "records": 1}
    assert report["counts"]["evidence_kinds"] == {"real": 0, "mock": 86}
    assert report["issue_count"] == 0
    assert exit_code(report) == 0

    unspecified = report_of(make_batch(claim=None, evidence_kind="mock"))
    assert unspecified["status"] == "complete"
    assert unspecified["batch"] == {"claim": "unspecified", "records": 0}
    assert exit_code(unspecified) == 0


def test_missing_entry_stage_and_theme_are_listed():
    rows = make_batch()
    rows.remove(find_row(rows, entry="workspace", stage="ask_followup"))
    report = report_of(rows)
    workspace = report["entries"]["workspace"]
    assert workspace["present_stages"] == list(STAGES[:-1])
    assert workspace["missing_stages"] == ["ask_followup"]
    assert workspace["last_stage"] == "restore_state"
    assert workspace["rows"] == 8
    assert workspace["complete"] is False
    assert report["counts"]["entries_complete"] == 3
    assert report["status"] == "incomplete"
    assert issue_codes(report) == ["missing_entry_stage"]
    issue = report["issues"][0]
    assert issue == {
        "row": None,
        "code": "missing_entry_stage",
        "entry": "workspace",
        "stage": "ask_followup",
        "theme": None,
        "round": None,
        "field": None,
    }
    assert exit_code(report) == 1

    rows = make_batch()
    rows = [row for row in rows if row.get("theme") != "sorting"]
    report = report_of(rows)
    theme = report["themes"]["sorting"]
    assert theme["present_rounds"] == []
    assert theme["missing_rounds"] == list(ROUNDS)
    assert theme["substantive_rounds"] == 0
    assert theme["success_rate"] == 0.0
    assert theme["old_feature_kept_rate"] == 0.0
    assert theme["complete"] is False
    assert report["counts"]["themes_complete"] == 4
    assert issue_codes(report) == ["missing_theme_round"] * 10
    assert {item["theme"] for item in report["issues"]} == {"sorting"}


def test_missing_theme_round_keeps_fixed_denominator():
    rows = make_batch()
    rows.remove(find_row(rows, theme="shared_stack", round_number=5))
    report = report_of(rows)
    item = report["themes"]["shared_stack"]
    assert item["present_rounds"] == [1, 2, 3, 4, 6, 7, 8, 9, 10]
    assert item["missing_rounds"] == [5]
    assert item["substantive_rounds"] == 9
    assert item["success_count"] == 8
    assert item["success_rate"] == 0.8
    assert item["old_feature_kept_count"] == 9
    assert item["old_feature_kept_rate"] == 0.9
    assert item["complete"] is False
    assert issue_codes(report) == ["missing_theme_round"]


def test_duplicate_entry_stage_and_theme_round():
    rows = make_batch()
    entry_index = next(
        index
        for index, row in enumerate(rows)
        if row.get("entry") == "workspace" and row.get("stage") == "login"
    )
    rows.insert(entry_index + 1, copy.deepcopy(rows[entry_index]))
    theme_index = next(
        index
        for index, row in enumerate(rows)
        if row.get("theme") == "circular_queue" and row.get("round") == 3
    )
    rows.insert(theme_index + 1, copy.deepcopy(rows[theme_index]))
    report = report_of(rows)

    assert report["issue_count"] == 2
    assert issue_codes(report) == ["duplicate_record", "duplicate_record"]
    assert report["entries"]["workspace"]["rows"] == 10
    assert report["entries"]["workspace"]["complete"] is False
    assert report["themes"]["circular_queue"]["rows"] == 11
    assert report["themes"]["circular_queue"]["duplicate_rounds"] == [3]
    assert report["themes"]["circular_queue"]["present_rounds"] == list(ROUNDS)
    assert report["themes"]["circular_queue"]["complete"] is False
    assert "out_of_order" not in issue_codes(report)
    assert exit_code(report) == 1


def test_out_of_order_stage_and_round_are_reported():
    rows = make_batch()
    first = find_row(rows, entry="wrong", stage="login")
    second = find_row(rows, entry="wrong", stage="read_source")
    first_index = rows.index(first)
    second_index = rows.index(second)
    rows[first_index], rows[second_index] = rows[second_index], rows[first_index]
    round2 = find_row(rows, theme="graph_traversal", round_number=2)
    round3 = find_row(rows, theme="graph_traversal", round_number=3)
    r2_index = rows.index(round2)
    r3_index = rows.index(round3)
    rows[r2_index], rows[r3_index] = rows[r3_index], rows[r2_index]
    report = report_of(rows)

    assert issue_codes(report).count("out_of_order") == 2
    assert report["entries"]["wrong"]["complete"] is False
    assert report["themes"]["graph_traversal"]["complete"] is False
    assert report["themes"]["graph_traversal"]["duplicate_rounds"] == []
    assert "version_chain_break" not in issue_codes(report)


def test_cross_account_link_and_source_account_mismatch():
    rows = make_batch()
    find_row(rows, theme="shared_stack", round_number=3)["account"] = "acct-b"
    report = report_of(rows)
    assert "cross_account_link" in issue_codes(report)
    assert "cross_account_app" in issue_codes(report)
    assert report["themes"]["shared_stack"]["complete"] is False
    assert exit_code(report) == 1

    rows = make_batch()
    find_row(rows, entry="wrong", stage="read_source")[
        "source_account"
    ] = "acct-other"
    report = report_of(rows)
    assert issue_codes(report) == ["source_account_mismatch"]
    issue = report["issues"][0]
    assert issue["entry"] == "wrong"
    assert issue["stage"] == "read_source"
    assert issue["field"] == "source_account"
    assert report["entries"]["wrong"]["complete"] is False


def test_cross_account_task_and_app_detected_across_chains():
    rows = make_batch()
    find_row(rows, theme="shared_stack", round_number=1)[
        "task_id"
    ] = "task-sorting-1"
    for row in rows:
        if row.get("theme") == "sorting":
            row["account"] = "acct-b"
    report = report_of(rows)
    assert issue_codes(report) == ["cross_account_task"]
    assert report["issues"][0]["theme"] == "sorting"
    assert report["issues"][0]["round"] == 1
    assert report["themes"]["sorting"]["complete"] is False

    rows = make_batch()
    for row in rows:
        if row.get("theme") == "circular_queue":
            row["account"] = "acct-b"
            row["app_id"] = "app-shared_stack"
    report = report_of(rows)
    assert issue_codes(report) == ["cross_account_app"]
    assert report["issues"][0]["theme"] == "circular_queue"
    assert report["issues"][0]["round"] == 1
    assert report["themes"]["circular_queue"]["complete"] is False


def test_entry_chain_app_mismatch_and_version_break():
    rows = make_batch()
    find_row(rows, entry="diagnosis", stage="favorite")["app_id"] = "app-other"
    report = report_of(rows)
    assert "chain_app_mismatch" in issue_codes(report)
    assert report["entries"]["diagnosis"]["complete"] is False

    rows = make_batch()
    find_row(rows, entry="material", stage="favorite")["version"] = 1
    report = report_of(rows)
    assert "version_chain_break" in issue_codes(report)
    assert report["entries"]["material"]["complete"] is False


def test_theme_version_chain_rules():
    rows = make_batch()
    target = find_row(rows, theme="binary_tree", round_number=4)
    target["base_version"] = 99
    target["version"] = 100
    report = report_of(rows)
    assert "version_chain_break" in issue_codes(report)
    assert "version_mismatch" not in issue_codes(report)
    assert report["themes"]["binary_tree"]["complete"] is False

    rows = make_batch()
    target = find_row(rows, theme="graph_traversal", round_number=10)
    target["version"] = target["base_version"] + 1
    report = report_of(rows)
    assert issue_codes(report) == ["version_mismatch"]
    assert report["issues"][0]["theme"] == "graph_traversal"
    assert report["issues"][0]["round"] == 10
    assert report["issues"][0]["field"] == "version"

    rows = make_batch()
    target = find_row(rows, theme="sorting", round_number=1)
    target["version"] = target["base_version"]
    report = report_of(rows)
    assert "version_mismatch" in issue_codes(report)
    assert "version_chain_break" in issue_codes(report)


@pytest.mark.parametrize(
    "updates,expected_code",
    [
        ({"previous_restorable": False}, "old_version_unrecoverable"),
        ({"old_features_kept": False}, "old_feature_regression"),
        ({"new_requirement_met": False}, "success_without_requirement"),
        ({"state_snapshot_ok": False}, "state_snapshot_invalid"),
    ],
)
def test_theme_evidence_contradictions(updates, expected_code):
    rows = make_batch()
    find_row(rows, theme="shared_stack", round_number=4).update(updates)
    report = report_of(rows)
    assert issue_codes(report) == [expected_code]
    issue = report["issues"][0]
    assert issue["theme"] == "shared_stack"
    assert issue["round"] == 4
    assert issue["field"] == next(iter(updates))
    assert report["themes"]["shared_stack"]["complete"] is False
    assert exit_code(report) == 1


def test_question_only_round_is_not_substantive_modification():
    rows = make_batch()
    target = find_row(rows, theme="shared_stack", round_number=5)
    target["kind"] = "question_only"
    report = report_of(rows)
    assert issue_codes(report) == ["non_substantive_round"]
    item = report["themes"]["shared_stack"]
    assert item["present_rounds"] == list(ROUNDS)
    assert item["substantive_rounds"] == 9
    assert item["success_count"] == 8
    assert item["success_rate"] == 0.8
    assert item["old_feature_kept_count"] == 9
    assert item["old_feature_kept_rate"] == 0.9
    assert item["complete"] is False


def test_mock_evidence_in_real_batch_and_mixed_chain():
    rows = make_batch()
    find_row(rows, theme="shared_stack", round_number=2)[
        "evidence_kind"
    ] = "mock"
    report = report_of(rows)
    assert issue_codes(report) == ["mixed_evidence", "mock_in_real"]
    assert report["counts"]["evidence_kinds"] == {"real": 85, "mock": 1}
    assert report["themes"]["shared_stack"]["complete"] is False
    assert exit_code(report) == 1

    rows = make_batch(claim="mock", evidence_kind="mock")
    find_row(rows, entry="workspace", stage="operate")["evidence_kind"] = "real"
    report = report_of(rows)
    assert issue_codes(report) == ["mixed_evidence", "real_in_mock"]
    assert report["entries"]["workspace"]["complete"] is False

    rows = make_batch(claim=None)
    find_row(rows, theme="sorting", round_number=7)["evidence_kind"] = "mock"
    report = report_of(rows)
    assert issue_codes(report) == ["mixed_evidence"]
    assert report["counts"]["evidence_kinds"] == {"real": 85, "mock": 1}


def test_duplicate_and_invalid_batch_headers():
    rows = make_batch()
    rows.insert(1, {"type": "batch", "claim": "real"})
    report = report_of(rows)
    assert report["batch"] == {"claim": "real", "records": 2}
    assert issue_codes(report) == ["duplicate_batch"]
    assert report["status"] == "incomplete"

    rows = make_batch()
    rows[0] = {"type": "batch", "claim": "synthetic"}
    report = report_of(rows)
    assert report["batch"] == {"claim": "unspecified", "records": 0}
    assert report["counts"]["invalid_rows"] == 1
    assert issue_codes(report) == ["invalid_field"]
    assert report["issues"][0]["field"] == "claim"

    rows = make_batch()
    rows[0] = {"type": "batch"}
    report = report_of(rows)
    assert issue_codes(report) == ["missing_field"]
    assert report["issues"][0]["field"] == "claim"


def test_parse_and_schema_errors_are_row_level_issues_and_redacted():
    sentinel = "SENSITIVE-PRIVATE-TEXT-001"
    lines = [
        (1, "{not-json-" + sentinel),
        (2, "[]"),
        (3, '{"type":"batch","claim":"real","claim":"mock"}'),
        (4, '{"type":"batch","claim":"real","x":NaN}'),
        (5, "{}"),
        (6, '{"type":"unknown"}'),
    ]
    report = build_report(lines)
    assert report["counts"]["invalid_rows"] == 6
    assert report["counts"]["rows"] == 6
    assert issue_codes(report)[:6] == [
        "invalid_json",
        "invalid_record",
        "invalid_json",
        "invalid_json",
        "missing_field",
        "invalid_record",
    ]
    assert [item["row"] for item in report["issues"][:6]] == [1, 2, 3, 4, 5, 6]
    assert [item["field"] for item in report["issues"][:6]] == [
        None,
        None,
        None,
        None,
        "type",
        "type",
    ]
    assert sentinel not in json.dumps(report, ensure_ascii=False)
    for issue in report["issues"]:
        assert set(issue) == ISSUE_KEYS


def make_entry_step(**overrides):
    row = {
        "type": "entry_step",
        "entry": "workspace",
        "stage": "generate",
        "account": "acct-a",
        "task_id": "task-1",
        "evidence_kind": "real",
        "app_id": "app-1",
        "version": 1,
    }
    row.update(overrides)
    return row


def make_theme_round(**overrides):
    row = {
        "type": "theme_round",
        "theme": "shared_stack",
        "round": 1,
        "account": "acct-a",
        "task_id": "task-1",
        "evidence_kind": "real",
        "app_id": "app-1",
        "kind": "parameter",
        "base_version": 1,
        "version": 2,
        "success": True,
        "new_requirement_met": True,
        "old_features_kept": True,
        "state_snapshot_ok": True,
        "previous_restorable": True,
    }
    row.update(overrides)
    return row


@pytest.mark.parametrize(
    "row,code,field",
    [
        (make_entry_step(stage="unknown"), "invalid_field", "stage"),
        (
            {k: v for k, v in make_entry_step().items() if k != "account"},
            "missing_field",
            "account",
        ),
        (make_entry_step(version=True), "invalid_field", "version"),
        (make_entry_step(stage="read_source"), "missing_field", "source_account"),
        (
            {k: v for k, v in make_entry_step().items() if k != "app_id"},
            "missing_field",
            "app_id",
        ),
        (make_entry_step(evidence_kind="live"), "invalid_field", "evidence_kind"),
        (make_theme_round(round=0), "invalid_field", "round"),
        (make_theme_round(success=1), "invalid_field", "success"),
        (make_theme_round(base_version=0), "invalid_field", "base_version"),
        (
            {k: v for k, v in make_theme_round().items() if k != "previous_restorable"},
            "missing_field",
            "previous_restorable",
        ),
        (make_theme_round(kind="rewrite"), "invalid_field", "kind"),
    ],
)
def test_field_validation_rejects_invalid_or_missing(row, code, field):
    report = report_of([row])
    assert code in issue_codes(report)
    matched = [item for item in report["issues"] if item["code"] == code]
    assert any(item["field"] == field for item in matched)
    assert report["counts"]["invalid_rows"] == 1
    assert report["counts"]["evidence_rows"] == 0
    assert report["status"] == "incomplete"


def test_unexpected_round_after_ten_is_reported():
    rows = make_batch()
    extra = copy.deepcopy(find_row(rows, theme="sorting", round_number=10))
    extra["round"] = 11
    extra["base_version"] = extra["version"]
    rows.append(extra)
    report = report_of(rows)
    assert "unexpected_round" in issue_codes(report)
    assert 11 in report["themes"]["sorting"]["present_rounds"]
    assert report["themes"]["sorting"]["complete"] is False


def test_empty_input_lists_all_missing_entries_and_themes():
    report = build_report([])
    assert report["counts"]["rows"] == 0
    assert report["counts"]["entries_complete"] == 0
    assert report["counts"]["themes_complete"] == 0
    assert report["issue_count"] == len(ENTRIES) * len(STAGES) + len(THEMES) * len(ROUNDS)
    assert issue_codes(report).count("missing_entry_stage") == len(ENTRIES) * len(STAGES)
    assert issue_codes(report).count("missing_theme_round") == len(THEMES) * len(ROUNDS)
    assert report["status"] == "incomplete"
    assert report["truncated"] is False
    assert exit_code(report) == 1


def test_issue_cap_and_truncation_flag():
    lines = [(index, "[]") for index in range(1, 121)]
    report = build_report(lines)
    expected_missing = len(ENTRIES) * len(STAGES) + len(THEMES) * len(ROUNDS)
    assert report["issue_count"] == 120 + expected_missing
    assert report["truncated"] is True
    assert len(report["issues"]) == MAX_ISSUES
    assert report["counts"]["invalid_rows"] == 120


def test_blank_lines_keep_original_line_numbers_and_report_is_deterministic():
    text = '\n{"type":"unknown"}\n\n{"type":"batch","claim":"real"}\n'
    lines = load_jsonl_text(text)
    assert lines == [
        (2, '{"type":"unknown"}'),
        (4, '{"type":"batch","claim":"real"}'),
    ]
    first = build_report(lines)
    second = build_report(load_jsonl_text(text))
    assert first == second
    assert first["counts"]["rows"] == 2
    assert first["issues"][0]["row"] == 2


def write_jsonl(path, rows):
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )


def run_cli(path_arg, *extra_args):
    args = [
        sys.executable,
        "-B",
        "-m",
        "tools.visual_receipt_audit",
        path_arg,
        *extra_args,
    ]
    return subprocess.run(
        args,
        cwd=BACKEND,
        capture_output=True,
        text=True,
    )


def test_cli_complete_and_issue_exit_codes_and_redaction(tmp_path):
    sentinel = "SECRET-SENTINEL-ACCOUNT-OR-PROMPT"
    rows = make_batch(account=sentinel)
    for index, row in enumerate(rows):
        if row["type"] == "batch":
            continue
        row["account"] = sentinel
        row["task_id"] = f"{sentinel}-task-{index}"
        if "evidence_kind" in row:
            row["evidence_kind"] = "real"
        if row.get("stage") == "read_source":
            row["source_account"] = sentinel
        if "app_id" in row:
            row["app_id"] = f"{sentinel}-app-{row.get('entry') or row.get('theme')}"
        row["prompt"] = sentinel
        row["selection"] = sentinel
    good_path = tmp_path / "good.jsonl"
    write_jsonl(good_path, rows)
    completed = run_cli(str(good_path))
    assert completed.returncode == 0, completed.stderr
    assert completed.stderr == ""
    assert sentinel not in completed.stdout
    report = json.loads(completed.stdout)
    assert report["status"] == "complete"
    assert report["formal_score"] is False
    assert report["release_pass"] is False
    assert report["batch"] == {"claim": "real", "records": 1}

    issue_rows = copy.deepcopy(rows)
    issue_rows.remove(
        find_row(issue_rows, entry="workspace", stage="ask_followup")
    )
    issue_path = tmp_path / "issue.jsonl"
    write_jsonl(issue_path, issue_rows)
    issue_run = run_cli(str(issue_path))
    assert issue_run.returncode == 1
    assert issue_run.stderr == ""
    issue_report = json.loads(issue_run.stdout)
    assert issue_report["status"] == "incomplete"
    assert sentinel not in issue_run.stdout
    assert "missing_entry_stage" in issue_codes(issue_report)

    malformed_path = tmp_path / "malformed.jsonl"
    malformed_path.write_text(
        "{not-json-" + sentinel + "\n",
        encoding="utf-8",
    )
    malformed_run = run_cli(str(malformed_path))
    assert malformed_run.returncode == 1
    assert malformed_run.stderr == ""
    assert sentinel not in malformed_run.stdout
    malformed_report = json.loads(malformed_run.stdout)
    assert "invalid_json" in issue_codes(malformed_report)


def test_cli_invalid_input_exits_two_without_leaking_path(tmp_path):
    sentinel_path = tmp_path / "SENSITIVE-PATH-NAME.jsonl"
    missing = run_cli(str(sentinel_path))
    assert missing.returncode == 2
    assert missing.stderr == ""
    assert sentinel_path.name not in missing.stdout
    assert json.loads(missing.stdout) == {
        "schema": SCHEMA,
        "error": "invalid_input",
    }

    directory = run_cli(str(tmp_path))
    assert directory.returncode == 2
    assert directory.stderr == ""
    assert json.loads(directory.stdout)["error"] == "invalid_input"

    extra = run_cli(str(sentinel_path), str(tmp_path))
    assert extra.returncode == 2
    assert sentinel_path.name not in extra.stdout

    assert main([]) == 2


def test_whole_mock_theme_cannot_complete_unclaimed_real_batch():
    rows = make_batch(claim=None)
    for row in rows:
        if row.get("theme") == "sorting":
            row["evidence_kind"] = "mock"
    report = report_of(rows)
    assert issue_codes(report) == ["mixed_evidence"]
    assert exit_code(report) == 1
