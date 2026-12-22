"""W13-D 生成式 UI 单批验收证据汇总工具。

只读取调用方指定的单一合成证据目录（由 tools.visual_entries_probe 及后续宿主探针写入的
JSONL），不联网、不访问数据库、不调用模型、不执行输入中的任何内容，也不改写证据文件。
输出仅含固定字段、受控枚举、计数、时间、失败阶段与有界问题列表，不回显模型原文、DOM 内文、
私人资料、密钥、身份令牌、任务号或原始错误消息。本工具只汇总给定单批证据，不重新执行浏览器
与模型，不判断教学正确性，也不构成正式评分或发布结论；缺失证据一律标未知，不从其他批次拼凑。

读取的文件（前五项为单批核心证据，缺失时记录 missing_file 并把相关字段标为未知）：
- discovery.jsonl: 控件发现结果
- checks.jsonl: 每次浏览器检查与审查摘要（可含独立参考覆盖审计 reference_coverage）
- failures.jsonl: 流水线异常类别与栈位置（仅保留异常类名与位置；成功批次可缺失，表示未记录失败）
- usage.jsonl: 任务账本、槽位与发布状态
- versions.jsonl: 版本发布记录与数据库回执匹配标记
- steps.jsonl: 浏览器步骤与鼠标链路、回执、刷新、复问记录

可选文件（缺失不视为错误，旧批次沿用）：
- budget.jsonl: 预算停止事件，仅固定阶段、限制原因与有界数值，保留终止轮
- manifest.json: 脱敏批次清单，含候选提交 SHA、四入口层级、版本与运行参数白名单

输出 schema 为 visual_batch_summary.v1：
- entries: 四入口（workspace/wrong/diagnosis/material）各自的 create/modify 任务摘要，
  区分新建、修改、审查、发布、点击、回执、刷新、复问与缺失证据。
- totals: 完成数、首版完成入口数、完整闭环入口数、调用/令牌/修复/补测合计与墙钟时间。
  任一任务账本缺失或歧义时，账本合计为 null（未知），不给部分合计。
- issues: 有界问题列表（最多 100 条），issue_count 保留总数，truncated 标明截断。
- limitations: 固定边界说明。

退出码：0=全部入口完整闭环且无问题；1=已输出汇总但存在失败、未闭环或完整性问题；
2=参数、目录或输入文件非法。
命令行示例（在 backend 目录下）：
  python -B -m tools.visual_batch_summary <证据目录>
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = "visual_batch_summary.v1"
ENTRIES = ("workspace", "wrong", "diagnosis", "material")
MODES = ("create", "modify")
MODE_BY_EDIT = {False: "create", True: "modify"}
MODE_BY_LEDGER = {"explicit": "create", "edit": "modify"}
EVIDENCE_FILES = (
    "discovery.jsonl",
    "checks.jsonl",
    "failures.jsonl",
    "usage.jsonl",
    "versions.jsonl",
    "steps.jsonl",
)
OPTIONAL_FILES = ("budget.jsonl", "manifest.json")
COVERAGE_STATUSES = ("verified", "partial", "conflict", "unsupported")
COVERAGE_REASONS = frozenset({
    "type_mismatch", "length_mismatch", "field_set_mismatch", "value_mismatch",
})
ENTRY_LEVELS = ("route", "component")
BUDGET_PHASES = frozenset({
    "plan", "plan_check", "compose", "tests", "reference", "recount",
    "browser", "review", "repair",
})
BUDGET_REASONS = frozenset({
    "calls_exhausted", "tokens_insufficient", "deadline_insufficient",
    "usage_exceeded", "repairs_insufficient", "supplements_insufficient",
    "budget_insufficient",
})
BUDGET_NUMBERS = (
    "calls_used", "tokens_used", "uncertain_tokens", "reserved_tokens",
    "estimate_tokens", "reserve_tokens", "calls_left", "tokens_left", "seconds_left",
)
MANIFEST_SCHEMA = "visual_batch_manifest.v1"
MANIFEST_PARAM_KEYS = frozenset({
    "browser", "width", "height", "viewport", "isolation", "chromium",
    "models", "agent_mode", "duration", "notes",
})
SENSITIVE_KEY_PARTS = (
    "secret", "token", "password", "passwd", "credential", "auth",
    "cookie", "apikey", "api_key", "path", "url", "file",
)
SHA_RE = re.compile(r"^[0-9a-f]{7,64}$")
MANIFEST_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,39}$")
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_ROWS = 10000
MAX_ISSUES = 100
MAX_SLOTS = 8
MAX_CHECKS = 64
MAX_LIST = 32
MAX_CAUSES = 6
MAX_FRAMES = 3
MAX_CAUSE_CHAIN = 12
GENERATION_STAGES = ("accepted", "任务已受理", "planning", "composing", "validating", "repairing", "ready")
TERMINAL_STAGES = ("failed", "中断")
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,63}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
PATH_RE = re.compile(r"^/[A-Za-z0-9_/-]{0,80}$")
FILE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
# 仅临时探针环境无真实 AGE 图谱或未挂载图谱路由时的固定只读依赖降级。
ENVIRONMENT_OPTIONAL_ENDPOINTS = {
    "/api/learning/courses/status": frozenset({503}),
    "/api/learning/learning-spine": frozenset({503}),
    "/api/learning/evidence/snapshot": frozenset({503}),
    "/api/kg/graph/data": frozenset({404}),
}
LIMITATIONS = (
    "仅汇总给定目录内脱敏证据，不重新执行浏览器、模型或数据库，也不判定教学正确性。",
    "独立参考状态按记录原样汇总，未运行不视为通过。",
    "缺失证据标记为未知，不从其他批次补齐；账本合计在缺证时为 null。",
)


class ValidationError(ValueError):
    """输入目录或证据文件无法按约定解析时使用的内部异常，消息不含文件内容。"""


def _reject_constant(value: str) -> None:
    raise ValueError(f"不允许非有限数值: {value}")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"JSON 对象存在重复字段: {key}")
        result[key] = value
    return result


def _load_jsonl(path: Path) -> list[tuple[int, dict[str, Any]]]:
    name = path.name
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ValidationError(f"{name} 无法读取") from exc
    if size > MAX_FILE_BYTES:
        raise ValidationError(f"{name} 超过大小上限")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ValidationError(f"{name} 无法按 UTF-8 读取") from exc
    rows: list[tuple[int, dict[str, Any]]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if len(rows) >= MAX_ROWS:
            raise ValidationError(f"{name} 超过行数上限")
        try:
            item = json.loads(
                line,
                object_pairs_hook=_no_duplicate_keys,
                parse_constant=_reject_constant,
            )
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValidationError(f"{name} 第 {lineno} 行 JSON 非法") from exc
        if not isinstance(item, dict):
            raise ValidationError(f"{name} 第 {lineno} 行不是对象")
        rows.append((lineno, item))
    return rows


def _err(name: str, lineno: int, field: str) -> ValidationError:
    return ValidationError(f"{name} 第 {lineno} 行字段 {field} 非法")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _req_int(name: str, lineno: int, field: str, value: Any, *, minimum: int = 0) -> int:
    if not _is_int(value) or value < minimum:
        raise _err(name, lineno, field)
    return value


def _opt_int(name: str, lineno: int, field: str, value: Any, *, minimum: int = 0) -> int | None:
    if value is None:
        return None
    return _req_int(name, lineno, field, value, minimum=minimum)


def _req_bool(name: str, lineno: int, field: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise _err(name, lineno, field)
    return value


def _opt_bool(name: str, lineno: int, field: str, value: Any) -> bool | None:
    if value is None:
        return None
    return _req_bool(name, lineno, field, value)


def _req_str(name: str, lineno: int, field: str, value: Any, *, max_len: int = 128) -> str:
    if not isinstance(value, str) or not value or len(value) > max_len:
        raise _err(name, lineno, field)
    return value


def _opt_token(name: str, lineno: int, field: str, value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 48:
        raise _err(name, lineno, field)
    return value


def _token(name: str, lineno: int, field: str, value: Any, *, max_len: int = 64) -> str:
    text = _req_str(name, lineno, field, value, max_len=max_len)
    if not TOKEN_RE.match(text):
        return "unknown"
    return text


def _identifier(name: str, lineno: int, field: str, value: Any) -> str:
    if not isinstance(value, str):
        raise _err(name, lineno, field)
    return value if NAME_RE.match(value) else "UnknownError"


def _parse_time(name: str, lineno: int, field: str, value: Any) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 64:
        raise _err(name, lineno, field)
    text = value
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise _err(name, lineno, field) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_discovery(rows: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    name = "discovery.jsonl"
    out = []
    for lineno, raw in rows:
        source = _req_str(name, lineno, "source", raw.get("source"), max_len=32)
        if source not in ENTRIES:
            raise _err(name, lineno, "source")
        edit = _req_bool(name, lineno, "edit", raw.get("edit"))
        status = _token(name, lineno, "status", raw.get("status"), max_len=48)
        out.append({"source": source, "edit": edit, "status": status})
    return out


def _parse_summary(name: str, lineno: int, raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _err(name, lineno, "summary")
    categories = raw.get("categories", [])
    if not isinstance(categories, list) or len(categories) > MAX_LIST:
        raise _err(name, lineno, "summary.categories")
    clean_categories = []
    for item in categories:
        if not isinstance(item, str) or len(item) > 48:
            raise _err(name, lineno, "summary.categories")
        clean_categories.append(item)
    failures_raw = raw.get("failures", [])
    if not isinstance(failures_raw, list):
        raise _err(name, lineno, "summary.failures")
    failures = []
    for item in failures_raw[:MAX_LIST]:
        if not isinstance(item, dict):
            raise _err(name, lineno, "summary.failures")
        failures.append({
            "category": _opt_token(name, lineno, "summary.failures.category", item.get("category")),
            "width": _opt_int(name, lineno, "summary.failures.width", item.get("width")),
            "case_index": _opt_int(name, lineno, "summary.failures.case_index", item.get("case_index")),
        })
    truncated = raw.get("truncated", False)
    if not isinstance(truncated, bool):
        raise _err(name, lineno, "summary.truncated")
    return {
        "category": _opt_token(name, lineno, "summary.category", raw.get("category")),
        "categories": clean_categories,
        "width": _opt_int(name, lineno, "summary.width", raw.get("width")),
        "case_index": _opt_int(name, lineno, "summary.case_index", raw.get("case_index")),
        "stop_reason": _opt_token(name, lineno, "summary.stop_reason", raw.get("stop_reason")),
        "failed": _opt_int(name, lineno, "summary.failed", raw.get("failed")),
        "runs": _opt_int(name, lineno, "summary.runs", raw.get("runs")),
        "failures": failures,
        "failures_truncated": len(failures_raw) > MAX_LIST,
        "truncated": truncated,
    }


def _parse_audit(name: str, lineno: int, raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _err(name, lineno, "mismatch_audit")
    categories = raw.get("categories", [])
    if not isinstance(categories, list) or len(categories) > MAX_LIST:
        raise _err(name, lineno, "mismatch_audit.categories")
    clean_categories = []
    for item in categories:
        if not isinstance(item, str) or len(item) > 48:
            raise _err(name, lineno, "mismatch_audit.categories")
        clean_categories.append(item)
    sources_raw = raw.get("sources", {})
    if not isinstance(sources_raw, dict):
        raise _err(name, lineno, "mismatch_audit.sources")
    sources = {}
    for key in ("reference", "model_tests", "historical_regression", "supplement", "unknown"):
        value = sources_raw.get(key)
        sources[key] = _opt_int(name, lineno, f"mismatch_audit.sources.{key}", value)
    reference_raw = raw.get("reference")
    reference = None
    if reference_raw is not None:
        if not isinstance(reference_raw, dict):
            raise _err(name, lineno, "mismatch_audit.reference")
        reference = {
            "status": _opt_token(name, lineno, "mismatch_audit.reference.status", reference_raw.get("status")),
            "basis": _opt_token(name, lineno, "mismatch_audit.reference.basis", reference_raw.get("basis")),
            "verified_case_count": _opt_int(
                name, lineno, "mismatch_audit.reference.verified_case_count",
                reference_raw.get("verified_case_count"),
            ),
        }
    first_raw = raw.get("first_failure")
    first_failure = None
    if first_raw is not None:
        if not isinstance(first_raw, dict):
            raise _err(name, lineno, "mismatch_audit.first_failure")
        first_failure = {
            "case_index": _opt_int(name, lineno, "first_failure.case_index", first_raw.get("case_index")),
            "width": _opt_int(name, lineno, "first_failure.width", first_raw.get("width")),
            "source": _opt_token(name, lineno, "first_failure.source", first_raw.get("source")),
            "category": _opt_token(name, lineno, "first_failure.category", first_raw.get("category")),
            "count": _opt_int(name, lineno, "first_failure.count", first_raw.get("count")),
            "matched": _opt_bool(name, lineno, "first_failure.matched", first_raw.get("matched")),
            "restore": _opt_bool(name, lineno, "first_failure.restore", first_raw.get("restore")),
        }
    truncated = raw.get("truncated", False)
    if not isinstance(truncated, bool):
        raise _err(name, lineno, "mismatch_audit.truncated")
    return {
        "round": _opt_int(name, lineno, "mismatch_audit.round", raw.get("round"), minimum=1),
        "phase": _opt_token(name, lineno, "mismatch_audit.phase", raw.get("phase")),
        "case_count": _opt_int(name, lineno, "mismatch_audit.case_count", raw.get("case_count")),
        "run_count": _opt_int(name, lineno, "mismatch_audit.run_count", raw.get("run_count")),
        "failed_runs": _opt_int(name, lineno, "mismatch_audit.failed_runs", raw.get("failed_runs")),
        "difference_count": _opt_int(name, lineno, "mismatch_audit.difference_count", raw.get("difference_count")),
        "failure_count": _opt_int(name, lineno, "mismatch_audit.failure_count", raw.get("failure_count")),
        "truncated": truncated,
        "categories": clean_categories,
        "sources": sources,
        "reference": reference,
        "first_failure": first_failure,
    }


def _parse_coverage(name: str, lineno: int, raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _err(name, lineno, "reference_coverage")
    status = raw.get("status")
    if status not in COVERAGE_STATUSES:
        raise _err(name, lineno, "reference_coverage.status")
    checked = _req_int(name, lineno, "reference_coverage.checked_count", raw.get("checked_count"))
    conflicts_raw = raw.get("conflicts", [])
    if not isinstance(conflicts_raw, list) or len(conflicts_raw) > MAX_LIST:
        raise _err(name, lineno, "reference_coverage.conflicts")
    conflicts = []
    for item in conflicts_raw:
        if not isinstance(item, dict):
            raise _err(name, lineno, "reference_coverage.conflicts")
        reason = item.get("reason")
        if reason not in COVERAGE_REASONS:
            raise _err(name, lineno, "reference_coverage.conflicts.reason")
        step_index = item.get("step_index")
        if step_index is not None:
            step_index = _req_int(name, lineno, "reference_coverage.conflicts.step_index",
                                  step_index, minimum=1)
        conflicts.append({
            "case_index": _req_int(name, lineno, "reference_coverage.conflicts.case_index",
                                   item.get("case_index"), minimum=1),
            "step_index": step_index,
            "reason": reason,
        })
    return {"status": status, "checked_count": checked, "conflicts": conflicts}


def _parse_checks(rows: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    name = "checks.jsonl"
    out = []
    for lineno, raw in rows:
        source = _req_str(name, lineno, "source", raw.get("source"), max_len=32)
        if source not in ENTRIES:
            raise _err(name, lineno, "source")
        edit = _req_bool(name, lineno, "edit", raw.get("edit"))
        checks_raw = raw.get("checks", [])
        if not isinstance(checks_raw, list) or len(checks_raw) > MAX_CHECKS:
            raise _err(name, lineno, "checks")
        checks = []
        for item in checks_raw:
            if not isinstance(item, str) or len(item) > 32:
                raise _err(name, lineno, "checks")
            checks.append(item)
        verdict = raw.get("verdict")
        if verdict is not None and (not isinstance(verdict, str) or len(verdict) > 32):
            raise _err(name, lineno, "verdict")
        out.append({
            "source": source,
            "edit": edit,
            "restore_cases": _req_int(name, lineno, "restore_cases", raw.get("restore_cases", 0)),
            "runs": _req_int(name, lineno, "runs", raw.get("runs", 0)),
            "matched": _req_int(name, lineno, "matched", raw.get("matched", 0)),
            "passed": _req_int(name, lineno, "passed", raw.get("passed", 0)),
            "checks": checks,
            "verdict": verdict,
            "summary": _parse_summary(name, lineno, raw.get("summary")),
            "mismatch_audit": _parse_audit(name, lineno, raw.get("mismatch_audit")),
            "reference_coverage": _parse_coverage(name, lineno, raw.get("reference_coverage")),
        })
    return out


def _parse_budget(rows: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    name = "budget.jsonl"
    out = []
    for lineno, raw in rows:
        source = _req_str(name, lineno, "source", raw.get("source"), max_len=32)
        if source not in ENTRIES:
            raise _err(name, lineno, "source")
        edit = _req_bool(name, lineno, "edit", raw.get("edit"))
        item: dict[str, Any] = {"source": source, "edit": edit}
        phase = raw.get("phase")
        reason = raw.get("reason")
        if phase is not None:
            if phase not in BUDGET_PHASES:
                raise _err(name, lineno, "phase")
            item["phase"] = phase
        if reason is not None:
            if reason not in BUDGET_REASONS:
                raise _err(name, lineno, "reason")
            item["reason"] = reason
        for key in BUDGET_NUMBERS:
            value = raw.get(key)
            if value is not None:
                item[key] = _req_int(name, lineno, key, value)
        out.append(item)
    return out


def _safe_manifest_value(name: str, lineno: int, value: Any, *, depth: int = 0) -> Any:
    if type(value) is bool:
        return value
    if type(value) is int:
        return value if 0 <= value <= 10_000_000 else _raise(_err(name, lineno, "manifest"))
    if type(value) is float:
        if value != value or value in (float("inf"), float("-inf")):
            raise _err(name, lineno, "manifest")
        return value
    if type(value) is str:
        if not value or len(value) > 80 or any(ch in value for ch in "\r\n\t"):
            raise _err(name, lineno, "manifest")
        return value
    if type(value) is list:
        if depth >= 2 or len(value) > 8:
            raise _err(name, lineno, "manifest")
        return [_safe_manifest_value(name, lineno, item, depth=depth + 1) for item in value]
    if type(value) is dict:
        if depth >= 2 or len(value) > 12:
            raise _err(name, lineno, "manifest")
        clean = {}
        for key, item in value.items():
            if not isinstance(key, str) or not MANIFEST_KEY_RE.match(key):
                raise _err(name, lineno, "manifest")
            lowered = key.lower()
            if any(part in lowered for part in SENSITIVE_KEY_PARTS):
                raise _err(name, lineno, "manifest")
            clean[key] = _safe_manifest_value(name, lineno, item, depth=depth + 1)
        return clean
    raise _err(name, lineno, "manifest")


def _raise(exc: Exception) -> Any:
    raise exc


def _parse_manifest(path: Path) -> dict[str, Any]:
    name = "manifest.json"
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ValidationError(f"{name} 无法读取") from exc
    if size > MAX_FILE_BYTES:
        raise ValidationError(f"{name} 超过大小上限")
    try:
        text = path.read_text(encoding="utf-8-sig")
        raw = json.loads(
            text, object_pairs_hook=_no_duplicate_keys, parse_constant=_reject_constant,
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValidationError(f"{name} JSON 非法") from exc
    if not isinstance(raw, dict):
        raise ValidationError(f"{name} 不是对象")
    unknown = set(raw) - {"schema", "candidate_sha", "entries", "versions", "params"}
    if unknown or raw.get("schema") != MANIFEST_SCHEMA:
        raise ValidationError(f"{name} 字段或 schema 非法")
    sha = raw.get("candidate_sha")
    if not isinstance(sha, str) or not SHA_RE.match(sha.lower()):
        raise ValidationError(f"{name} 字段 candidate_sha 非法")
    entries_raw = raw.get("entries", [])
    if not isinstance(entries_raw, list) or len(entries_raw) > len(ENTRIES):
        raise ValidationError(f"{name} 字段 entries 非法")
    levels: dict[str, str] = {}
    for item in entries_raw:
        if not isinstance(item, dict) or set(item) != {"kind", "level"}:
            raise ValidationError(f"{name} 字段 entries 非法")
        kind, level = item.get("kind"), item.get("level")
        if kind not in ENTRIES or level not in ENTRY_LEVELS or kind in levels:
            raise ValidationError(f"{name} 字段 entries 非法")
        levels[kind] = level
    versions = _safe_manifest_value(name, 1, raw.get("versions", {}))
    params_raw = raw.get("params", {})
    if not isinstance(params_raw, dict):
        raise ValidationError(f"{name} 字段 params 非法")
    bad_params = set(params_raw) - MANIFEST_PARAM_KEYS
    if bad_params:
        raise ValidationError(f"{name} 字段 params 非法")
    params = _safe_manifest_value(name, 1, params_raw)
    return {
        "schema": MANIFEST_SCHEMA,
        "candidate_sha": sha.lower(),
        "entries": [
            {"kind": kind, "level": levels[kind]}
            for kind in ENTRIES if kind in levels
        ],
        "versions": versions,
        "params": params,
    }


def _parse_failures(rows: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    name = "failures.jsonl"
    out = []
    for lineno, raw in rows:
        source = _req_str(name, lineno, "source", raw.get("source"), max_len=32)
        if source not in ENTRIES:
            raise _err(name, lineno, "source")
        causes_raw = raw.get("causes", [])
        if not isinstance(causes_raw, list):
            raise _err(name, lineno, "causes")
        causes = []
        for item in causes_raw[:MAX_CAUSES]:
            if not isinstance(item, list) or len(item) != 2:
                raise _err(name, lineno, "causes")
            error_name, frames_raw = item
            clean_name = _identifier(name, lineno, "causes.error", error_name)
            if not isinstance(frames_raw, list):
                raise _err(name, lineno, "causes.frames")
            frames = []
            for frame in frames_raw[:MAX_FRAMES]:
                if not isinstance(frame, list) or len(frame) != 2:
                    raise _err(name, lineno, "causes.frames")
                file_name, line = frame
                if not isinstance(file_name, str) or len(file_name) > 256:
                    raise _err(name, lineno, "causes.frames")
                base = Path(file_name).name
                if not FILE_RE.match(base):
                    base = "unknown"
                frames.append([base, _req_int(name, lineno, "causes.frames.line", line)])
            causes.append({"error": clean_name, "frames": frames})
        out.append({"source": source, "causes": causes})
    return out


def _parse_usage(rows: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    name = "usage.jsonl"
    out = []
    for lineno, raw in rows:
        kind = _req_str(name, lineno, "kind", raw.get("kind"), max_len=32)
        if kind not in ENTRIES:
            raise _err(name, lineno, "kind")
        mode = _req_str(name, lineno, "mode", raw.get("mode"), max_len=32)
        if mode not in MODE_BY_LEDGER:
            raise _err(name, lineno, "mode")
        status = _token(name, lineno, "status", raw.get("status"), max_len=48)
        pending = _req_int(name, lineno, "pending", raw.get("pending", 0))
        usage_raw = raw.get("usage")
        if not isinstance(usage_raw, dict):
            raise _err(name, lineno, "usage")
        usage = {}
        for key in ("calls", "tokens", "repairs"):
            usage[key] = _req_int(name, lineno, f"usage.{key}", usage_raw.get(key))
        for key in ("supplements", "prompt_tokens", "completion_tokens", "unknown_calls"):
            usage[key] = _opt_int(name, lineno, f"usage.{key}", usage_raw.get(key))
        job = _req_str(name, lineno, "job", raw.get("job"), max_len=128)
        slots_raw = raw.get("slots", [])
        if not isinstance(slots_raw, list) or len(slots_raw) > MAX_SLOTS:
            raise _err(name, lineno, "slots")
        slots = []
        for slot in slots_raw:
            if not isinstance(slot, dict):
                raise _err(name, lineno, "slots")
            slots.append({
                "slot_id": _token(name, lineno, "slots.slot_id", slot.get("slot_id")),
                "status": _token(name, lineno, "slots.status", slot.get("status")),
                "app_id": _token(name, lineno, "slots.app_id", slot.get("app_id")),
                "version": _req_int(name, lineno, "slots.version", slot.get("version"), minimum=1),
            })
        out.append({
            "kind": kind,
            "mode": mode,
            "status": status,
            "pending": pending,
            "usage": usage,
            "job": job,
            "slots": slots,
        })
    return out


def _parse_versions(rows: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    name = "versions.jsonl"
    out = []
    for lineno, raw in rows:
        app = _token(name, lineno, "app", raw.get("app"), max_len=64)
        version = _req_int(name, lineno, "version", raw.get("version"), minimum=1)
        state_revision = _opt_int(name, lineno, "state_revision", raw.get("state_revision"))
        receipt_match = _opt_bool(name, lineno, "receipt_match", raw.get("receipt_match"))
        out.append({
            "app": app,
            "version": version,
            "state_revision": state_revision,
            "receipt_match": receipt_match,
        })
    return out


def _parse_steps(rows: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    name = "steps.jsonl"
    out = []
    for lineno, raw in rows:
        kind = _req_str(name, lineno, "kind", raw.get("kind"), max_len=32)
        if kind not in ENTRIES:
            raise _err(name, lineno, "kind")
        stage = _req_str(name, lineno, "stage", raw.get("stage"), max_len=32)
        at = _parse_time(name, lineno, "at", raw.get("at"))
        item: dict[str, Any] = {"kind": kind, "stage": stage, "at": at}
        if stage == "任务已受理":
            item["version"] = _req_int(name, lineno, "version", raw.get("version"), minimum=1)
            item["job"] = _req_str(name, lineno, "job", raw.get("job"), max_len=128)
        elif stage == "保存回执":
            item["app"] = _token(name, lineno, "app", raw.get("app"))
            item["version"] = _req_int(name, lineno, "version", raw.get("version"), minimum=1)
            item["revision"] = _req_int(name, lineno, "revision", raw.get("revision"), minimum=1)
            item["seq"] = _req_int(name, lineno, "seq", raw.get("seq"), minimum=1)
        elif stage == "鼠标链路":
            item["version"] = _req_int(name, lineno, "version", raw.get("version"), minimum=1)
            buttons_raw = raw.get("buttons")
            hit_raw = raw.get("hit")
            if not isinstance(buttons_raw, dict) or not isinstance(hit_raw, dict):
                raise _err(name, lineno, "buttons")
            buttons = {
                key: _req_int(name, lineno, f"buttons.{key}", buttons_raw.get(key))
                for key in ("down", "up", "click")
            }
            hit = {
                "down": _req_int(name, lineno, "hit.down", hit_raw.get("down")),
                "up": _req_int(name, lineno, "hit.up", hit_raw.get("up")),
                "click": _req_int(name, lineno, "hit.click", hit_raw.get("click")),
                "inside": _req_bool(name, lineno, "hit.inside", hit_raw.get("inside")),
                "connected": _req_bool(name, lineno, "hit.connected", hit_raw.get("connected")),
            }
            item["buttons"] = buttons
            item["hit"] = hit
            item["messages"] = _req_int(name, lineno, "messages", raw.get("messages"))
            item["puts"] = _req_int(name, lineno, "puts", raw.get("puts"))
        elif stage == "入队已保存":
            item["version"] = _req_int(name, lineno, "version", raw.get("version"), minimum=1)
            queue = raw.get("queue")
            if not isinstance(queue, list):
                raise _err(name, lineno, "queue")
            item["queue_length"] = len(queue)
        elif stage == "快照响应":
            item["status"] = _req_int(name, lineno, "status", raw.get("status"))
            version_raw = raw.get("version")
            if not isinstance(version_raw, str) or len(version_raw) > 16:
                raise _err(name, lineno, "version")
            item["version"] = version_raw
            item["length"] = _opt_int(name, lineno, "length", raw.get("length"))
        elif stage == "接口错误":
            path = raw.get("path")
            if not isinstance(path, str) or len(path) > 128:
                raise _err(name, lineno, "path")
            item["path"] = path if PATH_RE.match(path) else "unknown"
            item["status"] = _req_int(name, lineno, "status", raw.get("status"))
            allowed = ENVIRONMENT_OPTIONAL_ENDPOINTS.get(item["path"], ())
            if raw.get("environment") is True and item["status"] in allowed:
                item["environment"] = True
        elif stage == "failed":
            item["code"] = _token(name, lineno, "code", raw.get("code", "unknown"), max_len=48)
        elif stage in ("中断", "页面异常"):
            # 仅保留出现事实与时间，绝不回显错误消息或页面文本。
            item["detail_present"] = bool(raw.get("error"))
        out.append(item)
    return out


def _segments(rows: list[dict[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]], list[dict[str, Any]]]:
    """按「任务已受理」把单个入口步骤划为 create/modify 两段，保留无法归属的步骤。"""
    segments: dict[str, list[dict[str, Any]]] = {"create": [], "modify": []}
    pre: list[dict[str, Any]] = []
    extra: list[dict[str, Any]] = []
    submissions: list[dict[str, Any]] = []
    current: str | None = None
    for row in rows:
        if row["stage"] == "任务已受理":
            index = len(submissions)
            submissions.append(row)
            current = "create" if index == 0 else ("modify" if index == 1 else "extra")
            if current == "create":
                segments["create"].extend(pre)
                pre = []
            if current == "extra":
                extra.append(row)
            else:
                segments[current].append(row)
            continue
        if current is None:
            pre.append(row)
        elif current == "extra":
            extra.append(row)
        else:
            segments[current].append(row)
    if current is None:
        return segments, pre, submissions
    return segments, extra, submissions


def _timing(seg: list[dict[str, Any]]) -> dict[str, Any] | None:
    points = [row["at"] for row in seg if row.get("at") is not None]
    if not points:
        return None
    start, end = min(points), max(points)
    return {
        "start": start.isoformat().replace("+00:00", "Z"),
        "end": end.isoformat().replace("+00:00", "Z"),
        "elapsed_ms": int(round((end - start).total_seconds() * 1000)),
    }


def _click_ok(click: dict[str, Any]) -> bool:
    buttons = click["buttons"]
    hit = click["hit"]
    return (
        buttons == {"down": 1, "up": 1, "click": 1}
        and hit["down"] == 1
        and hit["up"] == 1
        and hit["click"] == 1
        and hit["inside"] is True
        and hit["connected"] is True
        and click["messages"] >= 1
        and click["puts"] == 1
    )


def _modify_required(mode: str) -> tuple[str, ...]:
    return ("favorite", "refresh", "reask") if mode == "modify" else ()


class _Collector:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self._seen: set[str] = set()

    def add(self, code: str, **fields: Any) -> None:
        item = {"code": code}
        for key, value in fields.items():
            if value is not None:
                item[key] = value
        signature = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if signature in self._seen:
            return
        self._seen.add(signature)
        self.items.append(item)


def _build_checks(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not rows:
        return None
    review_row = None
    coverage_row = None
    for row in rows:
        if row["verdict"] is not None:
            review_row = row
        if row.get("reference_coverage") is not None:
            coverage_row = row
    last = rows[-1]
    audit = last["mismatch_audit"]
    return {
        "rows": len(rows),
        "reference_coverage": None if coverage_row is None else coverage_row["reference_coverage"],
        "review": None if review_row is None else {
            "round": None if review_row["mismatch_audit"] is None else review_row["mismatch_audit"]["round"],
            "verdict": review_row["verdict"],
            "checks": list(review_row["checks"]),
        },
        "browser": {
            "round": None if audit is None else audit["round"],
            "phase": None if audit is None else audit["phase"],
            "runs": last["runs"],
            "matched": last["matched"],
            "passed": last["passed"],
            "restore_cases": last["restore_cases"],
            "summary": last["summary"],
            "mismatch_audit": None if audit is None else {
                key: audit[key]
                for key in (
                    "case_count", "run_count", "failed_runs", "difference_count", "failure_count",
                    "truncated", "categories", "sources", "reference", "first_failure",
                )
            },
        },
    }


def _review_passed(checks: dict[str, Any] | None) -> bool:
    if not checks or not checks["review"]:
        return False
    review = checks["review"]
    return (
        review["verdict"] == "pass"
        and bool(review["checks"])
        and all(status == "pass" for status in review["checks"])
    )


def _browser_passed(checks: dict[str, Any] | None) -> bool:
    if not checks:
        return False
    browser = checks["browser"]
    return (
        browser["runs"] > 0
        and browser["passed"] == browser["runs"]
        and browser["matched"] == browser["runs"]
    )


def _failure_of(
    seg: list[dict[str, Any]],
    checks: dict[str, Any] | None,
) -> dict[str, Any] | None:
    last_progress = None
    terminal = None
    for row in seg:
        stage = row["stage"]
        if stage in GENERATION_STAGES:
            last_progress = stage
        if stage in TERMINAL_STAGES and terminal is None:
            terminal = (row, last_progress)
    if terminal is None:
        return None
    row, progress = terminal
    summary = checks["browser"]["summary"] if checks else None
    audit = checks["browser"]["mismatch_audit"] if checks else None
    at = row.get("at")
    return {
        "step_stage": row["stage"],
        "code": row.get("code") if row["stage"] == "failed" else None,
        "frontend_last_stage": progress,
        "at": None if at is None else at.isoformat().replace("+00:00", "Z"),
        "checks_phase": None if audit is None else checks["browser"]["phase"],
        "stop_reason": None if summary is None else summary["stop_reason"],
        "category": None if summary is None else summary["category"],
        "error_chain": [],
    }


def summarize_batch(directory: Path) -> dict[str, Any]:
    if not isinstance(directory, Path):
        directory = Path(directory)
    if not directory.exists() or not directory.is_dir():
        raise ValidationError("证据目录不存在或不是目录")

    issues = _Collector()
    present: list[str] = []
    raw_rows: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for name in EVIDENCE_FILES:
        path = directory / name
        if path.is_file():
            present.append(name)
            raw_rows[name] = _load_jsonl(path)
        elif name != "failures.jsonl":
            issues.add("missing_file", file=name)
    if not present:
        raise ValidationError("目录内没有可读取的证据文件")

    budget_raw: list[tuple[int, dict[str, Any]]] | None = None
    manifest = None
    for optional in OPTIONAL_FILES:
        path = directory / optional
        if not path.is_file():
            continue
        present.append(optional)
        if optional == "budget.jsonl":
            budget_raw = _load_jsonl(path)
        else:
            manifest = _parse_manifest(path)

    discovery = _parse_discovery(raw_rows.get("discovery.jsonl", []))
    checks_rows = _parse_checks(raw_rows.get("checks.jsonl", []))
    failure_rows = _parse_failures(raw_rows.get("failures.jsonl", []))
    usage_rows = _parse_usage(raw_rows.get("usage.jsonl", []))
    version_rows = _parse_versions(raw_rows.get("versions.jsonl", []))
    step_rows = _parse_steps(raw_rows.get("steps.jsonl", []))
    budget_rows = _parse_budget(budget_raw or [])
    budget_by: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in budget_rows:
        budget_by[(row["source"], MODE_BY_EDIT[row["edit"]])].append(row)

    discovery_by: dict[tuple[str, str], dict[str, Any]] = {}
    for row in discovery:
        key = (row["source"], MODE_BY_EDIT[row["edit"]])
        if key in discovery_by:
            issues.add("duplicate_record", file="discovery.jsonl", entry=key[0], mode=key[1], field="discovery")
            continue
        discovery_by[key] = row

    checks_by: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    seen_rounds: set[tuple[str, str, int]] = set()
    for row in checks_rows:
        key = (row["source"], MODE_BY_EDIT[row["edit"]])
        checks_by[key].append(row)
        audit = row["mismatch_audit"]
        round_no = None if audit is None else audit["round"]
        if round_no is not None:
            round_key = (key[0], key[1], round_no)
            if round_key in seen_rounds:
                issues.add(
                    "duplicate_record", file="checks.jsonl",
                    entry=key[0], mode=key[1], field="round", round=round_no,
                )
            seen_rounds.add(round_key)

    failures_by_entry: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in failure_rows:
        failures_by_entry[row["source"]].append(row)

    usage_by: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in usage_rows:
        usage_by[(row["kind"], MODE_BY_LEDGER[row["mode"]])].append(row)

    ledger_by: dict[tuple[str, str], dict[str, Any] | None] = {}
    for key, rows in usage_by.items():
        unique: dict[str, dict[str, Any]] = {}
        for row in rows:
            signature = json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)
            if signature in unique:
                issues.add(
                    "duplicate_record", file="usage.jsonl",
                    entry=key[0], mode=key[1], field="usage",
                )
                continue
            unique[signature] = row
        if len(unique) == 1:
            ledger_by[key] = next(iter(unique.values()))
        else:
            issues.add("multiple_ledger_rows", entry=key[0], mode=key[1], count=len(unique))
            ledger_by[key] = None

    version_by: dict[tuple[str, int], dict[str, Any]] = {}
    for row in version_rows:
        key = (row["app"], row["version"])
        if key in version_by:
            previous = version_by[key]
            if (
                previous["state_revision"] != row["state_revision"]
                or previous["receipt_match"] != row["receipt_match"]
            ):
                issues.add("version_conflict", app=key[0], version=key[1])
            issues.add("duplicate_record", file="versions.jsonl", field="version", version=key[1])
            continue
        version_by[key] = row

    steps_by_entry: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in step_rows:
        steps_by_entry[row["kind"]].append(row)

    tasks: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in ENTRIES:
        segments, extra, submissions = _segments(steps_by_entry.get(entry, []))
        versions_seen = [row["version"] for row in submissions]
        if len(versions_seen) > 2:
            issues.add("unexpected_task", entry=entry, count=len(versions_seen) - 2)
        if len(set(versions_seen)) != len(versions_seen):
            issues.add("duplicate_record", file="steps.jsonl", entry=entry, field="任务已受理")
        for mode in MODES:
            key = (entry, mode)
            seg = segments[mode]
            task = _summarize_task(
                entry, mode, seg, extra if mode == "modify" else [],
                discovery_by.get(key), checks_by.get(key, []), ledger_by.get(key),
                bool(present and "steps.jsonl" in present), issues,
                None if budget_raw is None else [
                    {key: value for key, value in row.items() if key not in ("source", "edit")}
                    for row in budget_by.get(key, [])
                ],
            )
            tasks[key] = task

    # 版本核对与跨版本校验在任务骨架完成后进行。
    for entry in ENTRIES:
        for mode in MODES:
            task = tasks[(entry, mode)]
            ledger = task["ledger"]
            if ledger is None:
                continue
            slots = task["slots"] or []
            if ledger["status"] == "ready":
                if not task["published"]:
                    issues.add("unpublished", entry=entry, mode=mode)
                    task["reasons"].append("unpublished")
            elif slots:
                issues.add("unexpected_slots", entry=entry, mode=mode)
            receipts = []
            for slot in slots:
                version_row = version_by.get((slot["app_id"], slot["version"]))
                if version_row is None:
                    issues.add(
                        "version_missing", entry=entry, mode=mode,
                        app=slot["app_id"], version=slot["version"],
                    )
                    task["reasons"].append("version_missing")
                    receipts.append({
                        "app": slot["app_id"], "version": slot["version"],
                        "state_revision": None, "receipt_match": None, "found": False,
                    })
                    continue
                matched = version_row["receipt_match"]
                if matched is False:
                    issues.add(
                        "receipt_mismatch", entry=entry, mode=mode,
                        app=slot["app_id"], version=slot["version"],
                    )
                    task["reasons"].append("receipt_mismatch")
                elif matched is None:
                    issues.add(
                        "receipt_missing", entry=entry, mode=mode,
                        app=slot["app_id"], version=slot["version"],
                    )
                    task["reasons"].append("receipt_unknown")
                receipts.append({
                    "app": slot["app_id"], "version": slot["version"],
                    "state_revision": version_row["state_revision"],
                    "receipt_match": matched, "found": True,
                })
            task["versions"] = receipts

    published_keys = {
        (slot["app"], slot["version"])
        for task in tasks.values()
        for slot in (task.get("versions") or [])
        if slot["found"]
    }
    for (app, version) in version_by:
        if (app, version) not in published_keys:
            issues.add("orphan_version", app=app, version=version)

    for entry in ENTRIES:
        create = tasks[(entry, "create")]
        modify = tasks[(entry, "modify")]
        if create["published"] and modify["published"]:
            create_slots = create["slots"] or []
            modify_slots = modify["slots"] or []
            if len(create_slots) == 1 and len(modify_slots) == 1:
                old, new = create_slots[0], modify_slots[0]
                if old["app_id"] != new["app_id"] or new["version"] <= old["version"]:
                    issues.add("cross_version", entry=entry, mode="modify", field="slot_chain")
                    modify["reasons"].append("cross_version")

    # 同一任务号出现在不同任务中说明证据可能混批，拒绝据此判通过。
    seen_jobs: dict[str, tuple[str, str]] = {}
    for key in [(entry, mode) for entry in ENTRIES for mode in MODES]:
        task = tasks[key]
        jobs = {task["_ledger_job"], task["_submission_job"]} - {None}
        for job in jobs:
            owner = seen_jobs.get(job)
            if owner is not None and owner != key:
                issues.add("duplicate_job", entry=key[0], mode=key[1])
                if "job_mismatch" not in task["reasons"]:
                    task["reasons"].append("job_mismatch")
                task["job_linked"] = False
            else:
                seen_jobs[job] = key

    for task in tasks.values():
        _finish(task)
    for (entry, mode), task in tasks.items():
        if task["outcome"] == "complete" and task.get("budget"):
            issues.add("unexpected_budget_event", entry=entry, mode=mode)

    for entry in ENTRIES:
        failed_modes = [mode for mode in MODES if tasks[(entry, mode)]["outcome"] == "failed"]
        rows = failures_by_entry.get(entry, [])
        if not rows:
            continue
        if len(failed_modes) == 1:
            chain: list[dict[str, Any]] = []
            for row in rows:
                chain.extend(row["causes"])
            tasks[(entry, failed_modes[0])]["failure"]["error_chain"] = chain[:MAX_CAUSE_CHAIN]
        elif not failed_modes:
            issues.add("failure_record_unmatched", entry=entry)
        else:
            issues.add("failure_record_ambiguous", entry=entry, count=len(failed_modes))

    for task in tasks.values():
        task.pop("_has_evidence", None)
        task.pop("_submission_job", None)
        task.pop("_ledger_job", None)

    totals = _totals(tasks, step_rows)
    sorted_issues = sorted(
        issues.items, key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True),
    )
    issue_count = len(sorted_issues)
    return {
        "schema": SCHEMA,
        "files_present": present,
        "manifest": manifest,
        "entries": {
            entry: {mode: _public_task(tasks[(entry, mode)]) for mode in MODES}
            for entry in ENTRIES
        },
        "totals": totals,
        "issues": sorted_issues[:MAX_ISSUES],
        "issue_count": issue_count,
        "truncated": issue_count > MAX_ISSUES,
        "limitations": list(LIMITATIONS),
    }


def _summarize_task(
    entry: str,
    mode: str,
    seg: list[dict[str, Any]],
    extra: list[dict[str, Any]],
    discovery: dict[str, Any] | None,
    checks_raw: list[dict[str, Any]],
    ledger: dict[str, Any] | None,
    steps_file_present: bool,
    issues: _Collector,
    budget_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    reasons: list[str] = []
    checks = _build_checks(checks_raw)
    reference = None
    if checks_raw:
        audit = checks_raw[-1]["mismatch_audit"]
        reference = None if audit is None else audit["reference"]
    reference_coverage = None if checks is None else checks["reference_coverage"]

    ledger_out = None
    if ledger is not None:
        ledger_out = {
            "status": ledger["status"],
            "calls": ledger["usage"]["calls"],
            "tokens": ledger["usage"]["tokens"],
            "repairs": ledger["usage"]["repairs"],
            "supplements": ledger["usage"]["supplements"],
            "prompt_tokens": ledger["usage"]["prompt_tokens"],
            "completion_tokens": ledger["usage"]["completion_tokens"],
            "unknown_calls": ledger["usage"]["unknown_calls"],
            "pending": ledger["pending"],
        }

    submission = next((row for row in seg if row["stage"] == "任务已受理"), None)
    submission_job = None if submission is None else submission.get("job")
    submission_version = None if submission is None else submission.get("version")

    # 鼠标链路、回执与入队保存步骤。
    clicks = [row for row in seg if row["stage"] == "鼠标链路"]
    if len(clicks) > 1:
        issues.add("duplicate_record", file="steps.jsonl", entry=entry, mode=mode, field="鼠标链路")
    click = None
    if clicks:
        row = clicks[-1]
        click = {
            "version": row["version"],
            "buttons": row["buttons"],
            "hit": row["hit"],
            "messages": row["messages"],
            "puts": row["puts"],
            "ok": _click_ok(row),
        }
    receipts = [row for row in seg if row["stage"] == "保存回执"]
    if len(receipts) > 1:
        issues.add("duplicate_record", file="steps.jsonl", entry=entry, mode=mode, field="保存回执")
    receipt = None
    if receipts:
        row = receipts[-1]
        receipt = {
            "present": True,
            "app": row["app"],
            "version": row["version"],
            "revision": row["revision"],
            "seq": row["seq"],
            "slot_match": None,
            "saved_step": any(step["stage"] == "入队已保存" for step in seg),
        }
    favorites = any(row["stage"] == "收藏" for row in seg)
    refreshes = any(row["stage"] == "刷新恢复" for row in seg)
    reasks = any(row["stage"] == "复问正确" for row in seg)

    interface_errors = []
    page_errors = 0
    for row in seg + extra:
        if row["stage"] == "接口错误":
            interface_entry = {"path": row["path"], "status": row["status"],
                               "at": _iso(row.get("at"))}
            if row.get("environment") is True:
                interface_entry["environment"] = True
            interface_errors.append(interface_entry)
            if row.get("environment") is not True:
                non_environment = sum(
                    1 for item in interface_errors if item.get("environment") is not True)
                if non_environment <= 20:
                    issues.add("interface_error", entry=entry, mode=mode,
                               path=row["path"], status=row["status"])
        elif row["stage"] == "页面异常":
            page_errors += 1
    if page_errors:
        issues.add("page_error", entry=entry, mode=mode, count=page_errors)

    failure = _failure_of(seg, checks)
    has_steps = bool(seg)
    has_any = ledger is not None or checks is not None or discovery is not None or has_steps
    if ledger is None:
        published = None
        slots_out = None
    else:
        slots_out = list(ledger["slots"])
        if ledger["status"] == "ready":
            published = bool(slots_out) and all(slot["status"] == "ready" for slot in slots_out)
        else:
            published = False
    task: dict[str, Any] = {
        "entry": entry,
        "mode": mode,
        "edit": mode == "modify",
        "outcome": "unknown",
        "reasons": reasons,
        "discovery": None if discovery is None else {"status": discovery["status"]},
        "checks": checks,
        "reference": reference,
        "reference_coverage": reference_coverage,
        "budget": None if budget_events is None else list(budget_events),
        "ledger": ledger_out,
        "published": published,
        "slots": slots_out,
        "versions": None,
        "click": click,
        "receipt": receipt,
        "favorite": favorites if has_steps else None,
        "refresh": refreshes if has_steps else None,
        "reask": reasks if has_steps else None,
        "interface_errors": interface_errors,
        "timing": _timing(seg),
        "steps_count": len(seg),
        "last_stage": seg[-1]["stage"] if seg else None,
        "job_linked": None,
        "failure": failure,
        "_has_evidence": has_any,
        "_submission_job": submission_job,
        "_ledger_job": None if ledger is None else ledger["job"],
    }

    if ledger is None:
        issues.add("ledger_missing", entry=entry, mode=mode)
        reasons.append("ledger_missing")
        if failure is not None:
            reasons.append("task_failed")
        elif checks is not None or has_steps:
            pass
        return _finish(task)

    status = ledger["status"]
    if submission_job is not None and submission_job != ledger["job"]:
        issues.add("job_mismatch", entry=entry, mode=mode)
        reasons.append("job_mismatch")
        task["job_linked"] = False
    elif submission_job is not None:
        task["job_linked"] = True

    if status != "ready":
        issues.add("task_failed", entry=entry, mode=mode, status=status)
        reasons.append("ledger_not_ready")
        reasons.append("task_failed")
        if failure is None:
            progress = None
            for row in seg:
                if row["stage"] in GENERATION_STAGES:
                    progress = row["stage"]
            summary = None if checks is None else checks["browser"]["summary"]
            audit = None if checks is None else checks["browser"]["mismatch_audit"]
            task["failure"] = {
                "step_stage": None,
                "code": None,
                "frontend_last_stage": progress,
                "at": None if task["timing"] is None else task["timing"]["end"],
                "checks_phase": None if audit is None else checks["browser"]["phase"],
                "stop_reason": None if summary is None else summary["stop_reason"],
                "category": None if summary is None else summary["category"],
                "error_chain": [],
            }
        return _finish(task)

    # 以下只对账本完成（ready）任务核对证据闭合。
    if discovery is None:
        issues.add("missing_evidence", entry=entry, mode=mode, field="discovery")
        reasons.append("discovery_missing")
    elif discovery["status"] != "ready":
        reasons.append("discovery_not_ready")

    if checks is None:
        issues.add("missing_evidence", entry=entry, mode=mode, field="checks")
        reasons.append("checks_missing")
    else:
        if not _review_passed(checks):
            issues.add("review_not_pass", entry=entry, mode=mode)
            reasons.append("review_not_pass")
        if not _browser_passed(checks):
            reasons.append("browser_incomplete")
        if checks["reference_coverage"] is not None and checks["reference_coverage"]["status"] == "conflict":
            issues.add("reference_coverage_conflict", entry=entry, mode=mode)
            reasons.append("reference_coverage_conflict")

    if not has_steps and steps_file_present:
        issues.add("missing_evidence", entry=entry, mode=mode, field="steps")
    if seg and submission is None:
        reasons.append("submission_missing")

    if task["published"]:
        slot = (task["slots"] or [None])[0]
        if slot is not None:
            if click is None:
                issues.add("click_missing", entry=entry, mode=mode)
                reasons.append("click_missing")
            else:
                if not click["ok"]:
                    issues.add("click_mismatch", entry=entry, mode=mode)
                    reasons.append("click_mismatch")
                if click["version"] != slot["version"]:
                    issues.add("version_mismatch", entry=entry, mode=mode, field="click")
                    reasons.append("version_mismatch")
            if receipt is None:
                issues.add("receipt_missing", entry=entry, mode=mode, field="保存回执")
                reasons.append("receipt_missing")
            else:
                matched = receipt["app"] == slot["app_id"] and receipt["version"] == slot["version"]
                receipt["slot_match"] = matched
                if not matched:
                    issues.add("version_mismatch", entry=entry, mode=mode, field="receipt")
                    reasons.append("version_mismatch")
                if not receipt["saved_step"]:
                    issues.add("receipt_missing", entry=entry, mode=mode, field="入队已保存")
                    reasons.append("receipt_missing")
        if mode == "modify":
            for name, present in (("favorite", favorites), ("refresh", refreshes), ("reask", reasks)):
                if not present:
                    reasons.append(f"{name}_missing")
    return _finish(task)


def _finish(task: dict[str, Any]) -> dict[str, Any]:
    ledger = task["ledger"]
    status = None if ledger is None else ledger["status"]
    reasons = task["reasons"]
    failure_detected = task["failure"] is not None
    if status is not None and status != "ready":
        task["outcome"] = "failed"
    elif failure_detected:
        task["outcome"] = "failed"
    elif reasons:
        task["outcome"] = "incomplete" if task["_has_evidence"] else "unknown"
    else:
        task["outcome"] = "complete"
    return task


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z")


def _public_task(task: dict[str, Any]) -> dict[str, Any]:
    return {
        key: task[key]
        for key in (
            "entry", "mode", "edit", "outcome", "reasons", "discovery", "checks",
            "reference", "reference_coverage", "budget", "ledger", "published",
            "slots", "versions", "click", "receipt", "favorite", "refresh",
            "reask", "interface_errors", "timing", "steps_count", "last_stage",
            "job_linked", "failure",
        )
    }


def _totals(
    tasks: dict[tuple[str, str], dict[str, Any]],
    step_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    outcomes = {"complete": 0, "failed": 0, "incomplete": 0, "unknown": 0}
    for task in tasks.values():
        outcomes[task["outcome"]] += 1
    first_version_complete = sum(
        1 for entry in ENTRIES if tasks[(entry, "create")]["outcome"] == "complete"
    )
    closed_loop_complete = sum(
        1
        for entry in ENTRIES
        if tasks[(entry, "create")]["outcome"] == "complete"
        and tasks[(entry, "modify")]["outcome"] == "complete"
    )
    ledgers = [task["ledger"] for task in tasks.values()]
    ledger_known = all(item is not None for item in ledgers)
    ledger_tasks = sum(1 for item in ledgers if item is not None)

    def _sum(key: str, *, allow_missing: bool = False) -> int | None:
        if not ledger_known:
            return None
        if allow_missing:
            values = [item[key] for item in ledgers]
            if any(value is None for value in values):
                return None
            return sum(values)
        return sum(item[key] for item in ledgers)  # type: ignore[arg-type]

    points = [row["at"] for row in step_rows if row.get("at") is not None]
    elapsed = None
    if points:
        elapsed = int(round((max(points) - min(points)).total_seconds() * 1000))
    reference_counts: dict[str, int] = {}
    coverage_counts: dict[str, int] = {}
    budget_count = 0
    for task in tasks.values():
        reference = task["reference"]
        if reference is not None and reference["status"] is not None:
            reference_counts[reference["status"]] = reference_counts.get(reference["status"], 0) + 1
        coverage = task.get("reference_coverage")
        if coverage is not None:
            coverage_counts[coverage["status"]] = coverage_counts.get(coverage["status"], 0) + 1
        budget_count += len(task.get("budget") or [])
    return {
        "tasks": len(tasks),
        "complete": outcomes["complete"],
        "failed": outcomes["failed"],
        "incomplete": outcomes["incomplete"],
        "unknown": outcomes["unknown"],
        "first_version_complete": first_version_complete,
        "closed_loop_complete": closed_loop_complete,
        "ledger_tasks": ledger_tasks,
        "calls": _sum("calls"),
        "tokens": _sum("tokens"),
        "repairs": _sum("repairs"),
        "supplements": _sum("supplements", allow_missing=True),
        "prompt_tokens": _sum("prompt_tokens", allow_missing=True),
        "completion_tokens": _sum("completion_tokens", allow_missing=True),
        "unknown_calls": _sum("unknown_calls", allow_missing=True),
        "pending": None if not ledger_known else sum(item["pending"] for item in ledgers),  # type: ignore[index]
        "elapsed_ms": elapsed,
        "reference_status": reference_counts,
        "coverage_status": coverage_counts,
        "budget_events": budget_count,
    }


def exit_code(report: dict[str, Any]) -> int:
    clean = (
        report.get("issue_count") == 0
        and report.get("totals", {}).get("closed_loop_complete") == len(ENTRIES)
    )
    return 0 if clean else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="只读汇总单批生成式 UI 脱敏证据目录（不联网、不执行输入）",
    )
    parser.add_argument("directory", help="单一隔离证据目录")
    args = parser.parse_args(argv)
    try:
        report = summarize_batch(Path(args.directory))
    except ValidationError as exc:
        print(json.dumps({"schema": SCHEMA, "error": "invalid_input", "message": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
