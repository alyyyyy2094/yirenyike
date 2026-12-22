"""W14 开放主题与四入口证据规范化/一致性回归。合成目录，不读取真实学生数据。"""
import json
from pathlib import Path

import pytest

from app.services.visual_w14_contracts import EVIDENCE_CONSISTENCY_SCHEMA
from tools import visual_w14_evidence as ev


def write_jsonl(path: Path, rows):
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def matrix_log(directory: Path, *, manifest_sha="a" * 40):
    directory.mkdir(parents=True, exist_ok=True)
    rows = [
        {"index": 1, "event": "start", "instruction": "学生原题哨兵不得进入日志"},
        {"index": 1, "event": "evidence", "usage": {"calls": 9, "tokens": 99999}},
        {"index": 1, "event": "finished", "status": "ready", "usage": {
            "calls": 4, "tokens": 27349, "repairs": 0, "reference_calls": 0,
        }},
        {"index": 2, "event": "start", "instruction": "第二题哨兵"},
        {"index": 2, "event": "finished", "status": "failed", "error": "ReferenceConflict",
         "detail": "reference_value", "usage": {"calls": 5, "tokens": 28820,
                                                "repairs": 0, "reference_calls": 1}},
    ]
    log = directory / "generic.jsonl"
    write_jsonl(log, rows)
    if manifest_sha:
        (directory / "manifest.json").write_text(json.dumps({
            "schema": "visual_batch_manifest.v1", "candidate_sha": manifest_sha,
            "suite": "open_matrix", "indices": [1, 2],
        }, ensure_ascii=False), encoding="utf-8")
    return log


def entries_dir(directory: Path, *, candidate_sha="a" * 40):
    directory.mkdir(parents=True, exist_ok=True)
    sources = ("workspace", "wrong", "diagnosis", "material")
    checks = []
    usage = []
    discovery = []
    versions = []
    for source in sources:
        for edit in (False, True):
            checks.append({
                "source": source, "edit": edit, "runs": 12, "matched": 12,
                "checks": ["pass", "pass"], "verdict": "pass",
                "reference_coverage": {
                    "status": "verified" if source in ("diagnosis", "material") else "partial",
                    "checked_count": 2 if source in ("diagnosis", "material") else 0,
                    "conflicts": [],
                },
            })
            usage.append({
                "kind": source, "mode": "edit" if edit else "explicit",
                "status": "ready", "pending": 0,
                "usage": {"calls": 4, "tokens": 30000, "repairs": 0},
            })
            discovery.append({"source": source, "edit": edit, "stage": "discovery", "status": "ready"})
            versions.append({"app": "hidden-app-id", "version": 2 if edit else 1,
                             "state_revision": 2, "receipt_match": True})
    write_jsonl(directory / "checks.jsonl", checks)
    write_jsonl(directory / "usage.jsonl", usage)
    write_jsonl(directory / "discovery.jsonl", discovery)
    write_jsonl(directory / "versions.jsonl", versions)
    (directory / "manifest.json").write_text(json.dumps({
        "schema": "visual_batch_manifest.v1", "candidate_sha": candidate_sha,
        "entries": [{"kind": source, "level": "route"} for source in sources],
        "versions": {"runtime_version": "2"},
        "params": {"browser": "chrome", "width": 1366, "height": 950},
    }, ensure_ascii=False), encoding="utf-8")
    return directory


def test_open_matrix_uses_finished_ledger_and_never_leaks_instruction_text(tmp_path):
    log = matrix_log(tmp_path / "matrix")
    report = ev.normalize_open_matrix(log)
    rows = {row["task_id"]: row for row in report["rows"]}
    assert rows["open-case-1"]["usage"] == {
        "calls": 4, "tokens": 27349, "repairs": 0, "unknown_calls": None,
        "reference_calls": 0, "known": True,
    }
    assert rows["open-case-1"]["final_status"] == "ready"
    assert rows["open-case-2"]["final_status"] == "failed"
    assert rows["open-case-2"]["failure_class"] == "ReferenceConflict"
    assert rows["open-case-2"]["dynamic_reference_called"] is True
    assert rows["open-case-2"]["independent_evidence"]["status"] == "not_recorded"
    assert rows["open-case-1"]["independent_evidence"]["status"] == "not_recorded"
    dumped = json.dumps(report, ensure_ascii=False)
    assert "学生原题哨兵" not in dumped
    assert "第二题哨兵" not in dumped
    assert report["summary"]["usage"]["calls_known_sum"] == 9
    assert report["summary"]["usage"]["tokens_known_sum"] == 56169
    assert report["candidate_sha"] == "a" * 40


def test_open_matrix_missing_manifest_is_unknown_not_pass(tmp_path):
    log = matrix_log(tmp_path / "matrix", manifest_sha=None)
    report = ev.normalize_open_matrix(log)
    assert report["candidate_sha"] is None
    assert report["manifest_present"] is False
    assert "manifest_missing" in report["metadata_warnings"]
    assert "independent_reference_not_recorded" in report["metadata_warnings"]
    with pytest.raises(ValueError):
        ev.validate_evidence_row(dict(report["rows"][0], suite="unknown"))


def test_four_entry_normalization_counts_receipts_and_partial_reference(tmp_path):
    directory = entries_dir(tmp_path / "entries")
    report = ev.normalize_four_entry(directory)
    assert len(report["rows"]) == 8
    assert report["summary"]["ready_count"] == 8
    assert report["summary"]["usage"]["calls_known_sum"] == 32
    assert report["summary"]["usage"]["tokens_known_sum"] == 8 * 30000
    assert report["summary"]["version_receipts"] == {"matched": 8, "total": 8}
    by_task = {row["task_id"]: row for row in report["rows"]}
    assert by_task["workspace-create"]["discovery_status"] == "ready"
    assert by_task["workspace-create"]["independent_evidence"]["status"] == "partial"
    assert by_task["diagnosis-edit"]["independent_evidence"]["status"] == "verified"
    assert "independent_reference_not_complete" in by_task["workspace-create"]["metadata_warnings"]
    dumped = json.dumps(report, ensure_ascii=False)
    assert "hidden-app-id" not in dumped


def test_consistency_keeps_denominators_separate_and_treats_missing_sha_as_partial(tmp_path):
    log = matrix_log(tmp_path / "matrix", manifest_sha=None)
    directory = entries_dir(tmp_path / "entries")
    report = ev.check_consistency(log, directory)
    assert report["schema"] == EVIDENCE_CONSISTENCY_SCHEMA
    assert report["status"] == "partial"
    assert report["denominators_separate"] is True
    assert report["combined"] is None
    assert report["suites"]["open_matrix"]["summary"]["row_count"] == 2
    assert report["suites"]["four_entry"]["summary"]["row_count"] == 8
    checks = {(item["suite"], item["id"]): item for item in report["checks"]}
    assert checks[("open_matrix", "candidate_sha")]["status"] == "unknown"
    assert checks[("four_entry", "candidate_sha")]["status"] == "pass"
    assert checks[("both", "candidate_sha_match")]["status"] == "unknown"
    assert checks[("open_matrix", "independent_evidence")]["status"] == "unknown"
    assert checks[("four_entry", "independent_evidence")]["status"] == "unknown"


def test_candidate_sha_mismatch_and_missing_usage_are_inconsistent(tmp_path):
    log = matrix_log(tmp_path / "matrix", manifest_sha="b" * 40)
    directory = entries_dir(tmp_path / "entries", candidate_sha="a" * 40)
    usage_path = directory / "usage.jsonl"
    usage_rows = [json.loads(line) for line in usage_path.read_text(encoding="utf-8").splitlines()]
    usage_rows.pop()
    write_jsonl(usage_path, usage_rows)
    report = ev.check_consistency(log, directory)
    assert report["status"] == "inconsistent"
    checks = {(item["suite"], item["id"]): item for item in report["checks"]}
    assert checks[("both", "candidate_sha_match")]["status"] == "fail"
    rows = {row["task_id"]: row for row in report["rows"]["four_entry"]}
    missing = [row for row in rows.values() if "usage_missing" in row["metadata_warnings"]]
    assert len(missing) == 1
    assert missing[0]["usage"]["calls"] is None
    assert missing[0]["usage"]["known"] is False
    assert report["suites"]["four_entry"]["summary"]["usage"]["known"] is False


def test_open_matrix_unfinished_and_unknown_fields_are_preserved(tmp_path):
    directory = tmp_path / "matrix"
    directory.mkdir()
    log = directory / "generic.jsonl"
    write_jsonl(log, [
        {"index": 3, "event": "start"},
        {"index": 4, "event": "finished", "status": "failed", "error": "InvalidVisualOutput",
         "reason": "contract", "detail": 503, "usage": {"calls": 3}},
    ])
    report = ev.normalize_open_matrix(log)
    rows = {row["task_id"]: row for row in report["rows"]}
    assert rows["open-case-3"]["final_status"] == "unfinished"
    assert "finished_missing" in rows["open-case-3"]["metadata_warnings"]
    assert rows["open-case-3"]["usage"]["calls"] is None
    assert rows["open-case-4"]["usage"]["tokens"] is None
    assert rows["open-case-4"]["usage"]["known"] is False
    assert rows["open-case-4"]["failure_class"] == "InvalidVisualOutput"
    assert report["summary"]["usage"]["known"] is False


def test_manifest_sha_env_override_and_no_overwrite(tmp_path, monkeypatch):
    monkeypatch.setenv("VISUAL_CANDIDATE_SHA", "c" * 40)
    log = tmp_path / "generic.jsonl"
    manifest = ev.write_open_matrix_manifest(log, [9, 6, 9])
    assert manifest["candidate_sha"] == "c" * 40
    assert manifest["indices"] == [6, 9]
    assert ev.write_open_matrix_manifest(log, [1]) is None
    saved = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert saved["indices"] == [6, 9]
