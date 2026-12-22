"""W14 开放主题与四入口证据规范化及一致性核对。

纯离线标准库工具：不调用模型、不访问网络/数据库、不执行制品、不读取保留题。
只输出白名单字段、固定枚举和有界数值；不输出指令原文、HTML、DOM、快照值、密钥或标识列表。
两类证据分别统计，禁止合并分母。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from app.services.visual_w14_contracts import (
    EVIDENCE_BATCH_SCHEMA,
    EVIDENCE_CONSISTENCY_SCHEMA,
)

_SAFE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]{0,63}$", re.ASCII)
_SHA = re.compile(r"^[0-9a-f]{7,64}$", re.ASCII)
_MAX_JSON = 16 * 1024 * 1024
_FINAL_STATUSES = frozenset({"ready", "failed", "degraded", "cancelled", "needs_input", "unfinished"})
_DISCOVERY_STATUSES = frozenset({
    "ready", "missing_initial", "verification_unavailable", "browser_error",
})
_REFERENCE_STATUSES = frozenset({"verified", "partial", "conflict", "unsupported", "unknown", "not_recorded"})
_METADATA_KEYS = ("schema", "candidate_sha", "suite", "entries", "versions", "params", "indices")


class EvidenceInputError(ValueError):
    """证据文件缺失或结构非法；只携带固定说明，不含原始文件内容。"""


def _load_json(path: Path) -> Any:
    if not path.is_file() or path.stat().st_size > _MAX_JSON:
        raise EvidenceInputError("证据文件不可用")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise EvidenceInputError("证据 JSON 非法") from exc


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file() or path.stat().st_size > _MAX_JSON:
        raise EvidenceInputError("证据 JSONL 不可用")
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise EvidenceInputError("证据 JSONL 不可读") from exc
    for line in lines:
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except (json.JSONDecodeError, RecursionError) as exc:
            raise EvidenceInputError("证据 JSONL 行非法") from exc
        if type(value) is not dict:
            raise EvidenceInputError("证据 JSONL 行必须为对象")
        rows.append(value)
    return rows


def _safe_token(value: Any, *, statuses: frozenset[str] | None = None) -> str | None:
    if type(value) is not str or not _SAFE.fullmatch(value):
        return None
    if statuses is not None and value not in statuses:
        return None
    return value


def _nonnegative(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def project_usage(raw: Any) -> dict[str, Any]:
    """只投影已知的整数用量；未知保持 None，不能填零。"""
    source = raw if type(raw) is dict else {}
    calls = _nonnegative(source.get("calls"))
    tokens = _nonnegative(source.get("tokens"))
    repairs = _nonnegative(source.get("repairs"))
    unknown_calls = _nonnegative(source.get("unknown_calls"))
    reference_calls = _nonnegative(source.get("reference_calls"))
    return {
        "calls": calls,
        "tokens": tokens,
        "repairs": repairs,
        "unknown_calls": unknown_calls,
        "reference_calls": reference_calls,
        "known": all(value is not None for value in (calls, tokens, repairs)),
    }


def _manifest_for(path: Path, *, required: bool) -> tuple[dict[str, Any] | None, list[str]]:
    manifest_path = path / "manifest.json" if path.is_dir() else path.parent / "manifest.json"
    warnings: list[str] = []
    if not manifest_path.is_file():
        warnings.append("manifest_missing")
        if required:
            warnings.append("manifest_required_missing")
        return None, warnings
    raw = _load_json(manifest_path)
    if type(raw) is not dict:
        raise EvidenceInputError("manifest 必须为对象")
    if set(raw) - set(_METADATA_KEYS):
        raise EvidenceInputError("manifest 包含未知字段")
    manifest: dict[str, Any] = {}
    for key in _METADATA_KEYS:
        if key in raw:
            manifest[key] = raw[key]
    sha = manifest.get("candidate_sha")
    if type(sha) is not str or not _SHA.fullmatch(sha):
        warnings.append("candidate_sha_missing")
        manifest.pop("candidate_sha", None)
    else:
        manifest["candidate_sha"] = sha.lower()
    return manifest, warnings


def _base_row(
    *, suite: str, task_id: str, source: str, edit: bool | None,
    final_status: str, failure_class: str | None, discovery_status: str | None,
    usage: dict[str, Any], independent: dict[str, Any], dynamic_reference_called: bool | None,
    metadata_warnings: list[str],
) -> dict[str, Any]:
    return {
        "schema": EVIDENCE_BATCH_SCHEMA,
        "suite": suite,
        "task_id": _safe_token(task_id) or "unknown_task",
        "source": _safe_token(source) or "unknown_source",
        "edit": edit,
        "final_status": final_status,
        "failure_class": failure_class,
        "discovery_status": discovery_status,
        "usage": usage,
        "independent_evidence": independent,
        "dynamic_reference_called": dynamic_reference_called,
        "metadata_warnings": sorted(set(metadata_warnings)),
    }


def validate_evidence_row(row: Any) -> None:
    if type(row) is not dict:
        raise EvidenceInputError("证据行必须为对象")
    expected = {
        "schema", "suite", "task_id", "source", "edit", "final_status",
        "failure_class", "discovery_status", "usage", "independent_evidence",
        "dynamic_reference_called", "metadata_warnings",
    }
    if set(row) != expected or row["schema"] != EVIDENCE_BATCH_SCHEMA:
        raise EvidenceInputError("证据行字段非法")
    if row["suite"] not in ("open_matrix", "four_entry"):
        raise EvidenceInputError("证据套件非法")
    if row["final_status"] not in _FINAL_STATUSES:
        raise EvidenceInputError("终态取值非法")
    if row["discovery_status"] is not None and row["discovery_status"] not in _DISCOVERY_STATUSES:
        raise EvidenceInputError("发现状态非法")
    if type(row["edit"]) not in (bool, type(None)):
        raise EvidenceInputError("edit 字段非法")
    if type(row["metadata_warnings"]) is not list or any(type(item) is not str for item in row["metadata_warnings"]):
        raise EvidenceInputError("证据告警非法")
    evidence = row["independent_evidence"]
    if (type(evidence) is not dict or set(evidence) != {"status", "checked_count", "conflicts"}
            or evidence["status"] not in _REFERENCE_STATUSES):
        raise EvidenceInputError("独立证据状态非法")
    if evidence["checked_count"] is not None and _nonnegative(evidence["checked_count"]) is None:
        raise EvidenceInputError("独立证据计数非法")
    if evidence["conflicts"] is not None and _nonnegative(evidence["conflicts"]) is None:
        raise EvidenceInputError("独立证据冲突计数非法")
    usage = row["usage"]
    if type(usage) is not dict or set(usage) != {
        "calls", "tokens", "repairs", "unknown_calls", "reference_calls", "known",
    }:
        raise EvidenceInputError("用量字段非法")
    for key in ("calls", "tokens", "repairs", "unknown_calls", "reference_calls"):
        if usage[key] is not None and _nonnegative(usage[key]) is None:
            raise EvidenceInputError("用量数值非法")
    if type(usage["known"]) is not bool:
        raise EvidenceInputError("用量已知标记非法")


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ready = sum(row["final_status"] == "ready" for row in rows)
    failed = sum(row["final_status"] == "failed" for row in rows)
    unknown_status = sum(row["final_status"] in ("unfinished", "needs_input", "cancelled", "degraded") for row in rows)
    calls = sum(row["usage"]["calls"] for row in rows if row["usage"]["calls"] is not None)
    tokens = sum(row["usage"]["tokens"] for row in rows if row["usage"]["tokens"] is not None)
    repairs = sum(row["usage"]["repairs"] for row in rows if row["usage"]["repairs"] is not None)
    unknown_calls = sum(row["usage"]["unknown_calls"] for row in rows if row["usage"]["unknown_calls"] is not None)
    return {
        "row_count": len(rows),
        "ready_count": ready,
        "failed_count": failed,
        "other_status_count": unknown_status,
        "usage": {
            "calls_known_sum": calls,
            "tokens_known_sum": tokens,
            "repairs_known_sum": repairs,
            "unknown_calls_known_sum": unknown_calls,
            "rows_with_all_usage_known": sum(row["usage"]["known"] for row in rows),
            "rows_with_unknown_usage": sum(not row["usage"]["known"] for row in rows),
            "known": all(row["usage"]["known"] for row in rows) if rows else False,
        },
    }


def normalize_open_matrix(log_path: Path) -> dict[str, Any]:
    """按 index 分组，以最终 finished 行确认状态与累计账本，不累加中间事件。"""
    rows = _load_jsonl(log_path)
    manifest, warnings = _manifest_for(log_path, required=False)
    grouped: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        index = row.get("index")
        if type(index) is not int or not 0 <= index <= 10_000:
            raise EvidenceInputError("开放矩阵 index 非法")
        grouped.setdefault(index, []).append(row)
    records: list[dict[str, Any]] = []
    for index in sorted(grouped):
        events = grouped[index]
        final = next((item for item in reversed(events) if item.get("event") == "finished"), None)
        discovery = next((item for item in reversed(events) if item.get("event") == "discovery"), None)
        discovery_status = _safe_token(
            discovery.get("status") if isinstance(discovery, dict) else None,
            statuses=_DISCOVERY_STATUSES,
        )
        if final is None:
            status = "unfinished"
            failure_class = None
            usage = project_usage({})
            warnings_row = ["finished_missing"]
        else:
            raw_status = final.get("status")
            status = raw_status if raw_status in _FINAL_STATUSES else "unfinished"
            if status not in ("ready", "failed"):
                warnings_row = ["status_unknown"]
            else:
                warnings_row = []
            failure_class = None
            if status != "ready":
                error = _safe_token(final.get("error"))
                reason = _safe_token(final.get("reason"))
                detail = _safe_token(final.get("detail"))
                if error:
                    failure_class = error
                elif reason:
                    failure_class = reason
                elif detail:
                    failure_class = detail
            usage = project_usage(final.get("usage"))
        reference_calls = usage["reference_calls"]
        dynamic_reference = None if reference_calls is None else reference_calls > 0
        warnings_row.extend(warnings)
        warnings_row.append("independent_reference_not_recorded")
        if dynamic_reference is True:
            warnings_row.append("dynamic_reference_is_not_coverage")
        record = _base_row(
            suite="open_matrix",
            task_id=f"open-case-{index}",
            source="open_topic",
            edit=None,
            final_status=status,
            failure_class=failure_class,
            discovery_status=discovery_status,
            usage=usage,
            independent={"status": "not_recorded", "checked_count": None, "conflicts": None},
            dynamic_reference_called=dynamic_reference,
            metadata_warnings=warnings_row,
        )
        validate_evidence_row(record)
        records.append(record)
    if not records:
        raise EvidenceInputError("开放矩阵证据为空")
    return {
        "schema": EVIDENCE_BATCH_SCHEMA,
        "suite": "open_matrix",
        "candidate_sha": (manifest or {}).get("candidate_sha"),
        "manifest_present": manifest is not None,
        "rows": records,
        "summary": _summarize_rows(records),
        "metadata_warnings": sorted(set(warnings + ["independent_reference_not_recorded"])),
    }


def _four_entry_usage_key(row: dict[str, Any]) -> tuple[str, bool] | None:
    kind = _safe_token(row.get("kind"))
    mode = row.get("mode")
    if kind is None or type(mode) is not str:
        return None
    return kind, mode == "edit"


def normalize_four_entry(directory: Path) -> dict[str, Any]:
    if not directory.is_dir():
        raise EvidenceInputError("四入口证据目录不存在")
    manifest, warnings = _manifest_for(directory, required=True)
    checks_rows = _load_jsonl(directory / "checks.jsonl")
    usage_rows = _load_jsonl(directory / "usage.jsonl")
    discovery_rows = _load_jsonl(directory / "discovery.jsonl") if (directory / "discovery.jsonl").exists() else []
    versions_rows = _load_jsonl(directory / "versions.jsonl") if (directory / "versions.jsonl").exists() else []

    usage_by_key: dict[tuple[str, bool], dict[str, Any]] = {}
    for row in usage_rows:
        key = _four_entry_usage_key(row)
        if key is None or key in usage_by_key:
            warnings.append("usage_key_ambiguous")
            continue
        usage_by_key[key] = row
    discovery_by_key: dict[tuple[str, bool], str | None] = {}
    for row in discovery_rows:
        kind = _safe_token(row.get("source"))
        edit = row.get("edit")
        if kind is None or type(edit) is not bool or (kind, edit) in discovery_by_key:
            warnings.append("discovery_key_ambiguous")
            continue
        discovery_by_key[(kind, edit)] = _safe_token(row.get("status"), statuses=_DISCOVERY_STATUSES)

    seen_keys: set[tuple[str, bool]] = set()
    records: list[dict[str, Any]] = []
    for checks in checks_rows:
        source = _safe_token(checks.get("source"))
        edit = checks.get("edit")
        if source is None or type(edit) is not bool:
            raise EvidenceInputError("checks 行来源或 edit 非法")
        key = (source, edit)
        warnings_row: list[str] = []
        if key in seen_keys:
            warnings_row.append("duplicate_task_key")
        seen_keys.add(key)
        usage_row = usage_by_key.get(key)
        if usage_row is None:
            warnings_row.append("usage_missing")
            usage_projection = project_usage({})
            status = "unknown"
            if checks.get("verdict") == "pass":
                status = "ready"
        else:
            raw_usage = usage_row.get("usage")
            merged = dict(raw_usage) if type(raw_usage) is dict else {}
            raw_status = usage_row.get("status")
            status = raw_status if raw_status in _FINAL_STATUSES else "unknown"
            if status == "unknown":
                warnings_row.append("status_unknown")
            usage_projection = project_usage(merged)
        coverage = checks.get("reference_coverage")
        if type(coverage) is dict:
            cov_status = coverage.get("status")
            if cov_status not in _REFERENCE_STATUSES:
                cov_status = "unknown"
            conflicts = coverage.get("conflicts")
            checked = coverage.get("checked_count")
            independent = {
                "status": cov_status,
                "checked_count": _nonnegative(checked),
                "conflicts": len(conflicts) if type(conflicts) is list else None,
            }
        else:
            independent = {"status": "unknown", "checked_count": None, "conflicts": None}
        if independent["status"] in ("partial", "unsupported", "unknown", "not_recorded"):
            warnings_row.append("independent_reference_not_complete")
        record = _base_row(
            suite="four_entry",
            task_id=f"{source}-{'edit' if edit else 'create'}",
            source=source,
            edit=edit,
            final_status=status,
            failure_class=None,
            discovery_status=discovery_by_key.get(key),
            usage=usage_projection,
            independent=independent,
            dynamic_reference_called=None,
            metadata_warnings=warnings + warnings_row,
        )
        validate_evidence_row(record)
        records.append(record)
    extra_usage = sorted(set(usage_by_key) - seen_keys)
    if extra_usage:
        warnings.append("unmatched_usage_rows")
    if not records:
        raise EvidenceInputError("四入口证据为空")
    receipts = [row.get("receipt_match") for row in versions_rows]
    receipt_matches = sum(item is True for item in receipts)
    receipt_total = len(receipts)
    return {
        "schema": EVIDENCE_BATCH_SCHEMA,
        "suite": "four_entry",
        "candidate_sha": (manifest or {}).get("candidate_sha"),
        "manifest_present": manifest is not None,
        "rows": records,
        "summary": {
            **_summarize_rows(records),
            "version_receipts": {"matched": receipt_matches, "total": receipt_total},
        },
        "metadata_warnings": sorted(set(warnings)),
    }


def check_consistency(open_matrix_log: Path, entries_directory: Path) -> dict[str, Any]:
    """独立核对两类证据；禁止合并三个分母，未知/partial 不得算通过。"""
    matrix = normalize_open_matrix(open_matrix_log)
    entries = normalize_four_entry(entries_directory)
    checks: list[dict[str, Any]] = []

    def add(suite: str, check_id: str, status: str, code: str) -> None:
        checks.append({"suite": suite, "id": check_id, "status": status, "code": code})

    for suite, report in (("open_matrix", matrix), ("four_entry", entries)):
        manifest_ok = report["candidate_sha"] is not None
        add(suite, "candidate_sha", "pass" if manifest_ok else "unknown",
            "candidate_sha_present" if manifest_ok else "candidate_sha_missing")
        rows = report["rows"]
        task_ids = [row["task_id"] for row in rows]
        if len(task_ids) != len(set(task_ids)):
            add(suite, "task_uniqueness", "fail", "duplicate_task_id")
        else:
            add(suite, "task_uniqueness", "pass", "unique_task_ids")
        if rows:
            add(suite, "row_count", "pass", "rows_present")
        else:
            add(suite, "row_count", "fail", "rows_missing")
        unknown_status = [row for row in rows if row["final_status"] == "unfinished"]
        add(suite, "final_status", "fail" if unknown_status else "pass",
            "unfinished_rows" if unknown_status else "final_status_recorded")
        incomplete_ref = [
            row for row in rows
            if row["independent_evidence"]["status"] in ("partial", "unsupported", "unknown", "not_recorded")
        ]
        if incomplete_ref:
            add(suite, "independent_evidence", "unknown", "independent_reference_incomplete")
        else:
            add(suite, "independent_evidence", "pass", "independent_reference_recorded")
    if matrix["candidate_sha"] and entries["candidate_sha"]:
        if matrix["candidate_sha"] == entries["candidate_sha"]:
            add("both", "candidate_sha_match", "pass", "candidate_sha_equal")
        else:
            add("both", "candidate_sha_match", "fail", "candidate_sha_mismatch")
    else:
        add("both", "candidate_sha_match", "unknown", "candidate_sha_unverified")

    statuses = {item["status"] for item in checks}
    status = "inconsistent" if "fail" in statuses else "partial" if "unknown" in statuses else "consistent"
    return {
        "schema": EVIDENCE_CONSISTENCY_SCHEMA,
        "status": status,
        "denominators_separate": True,
        "combined": None,
        "suites": {
            "open_matrix": {
                "candidate_sha": matrix["candidate_sha"],
                "manifest_present": matrix["manifest_present"],
                "summary": matrix["summary"],
                "metadata_warnings": matrix["metadata_warnings"],
            },
            "four_entry": {
                "candidate_sha": entries["candidate_sha"],
                "manifest_present": entries["manifest_present"],
                "summary": entries["summary"],
                "metadata_warnings": entries["metadata_warnings"],
            },
        },
        "checks": checks,
        "rows": {"open_matrix": matrix["rows"], "four_entry": entries["rows"]},
    }


def candidate_sha() -> str | None:
    """只读取候选提交号；环境变量可显式覆盖，不读分支名或工作区内容。"""
    env = os.environ.get("VISUAL_CANDIDATE_SHA", "").strip().lower()
    if _SHA.fullmatch(env):
        return env
    try:
        root = Path(__file__).resolve().parents[3]
        value = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL, text=True, timeout=10,
        ).strip().lower()
    except (OSError, subprocess.SubprocessError):
        return None
    return value if _SHA.fullmatch(value) else None


def write_open_matrix_manifest(log_path: Path, indices: list[int]) -> dict[str, Any] | None:
    """为开放矩阵写脱敏批次清单；已有清单不覆盖，候选 SHA 缺失时不伪造。"""
    if not isinstance(log_path, Path):
        raise EvidenceInputError("日志路径非法")
    target = log_path.parent / "manifest.json"
    if target.exists():
        return None
    sha = candidate_sha()
    manifest = {
        "schema": "visual_batch_manifest.v1",
        "candidate_sha": sha,
        "suite": "open_matrix",
        "indices": sorted(set(int(item) for item in indices)),
        "versions": {"runtime_version": "2"},
        "params": {"model_mode": "real", "evidence": "generic.jsonl"},
    }
    if not sha:
        manifest.pop("candidate_sha")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("用法：python -B -m tools.visual_w14_evidence <开放矩阵日志> <四入口证据目录>", file=sys.stderr)
        return 2
    try:
        report = check_consistency(Path(args[0]), Path(args[1]))
    except EvidenceInputError as exc:
        print(json.dumps({"status": "invalid", "code": "invalid_evidence", "detail": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["status"] == "inconsistent" else 0


if __name__ == "__main__":
    raise SystemExit(main())
