"""生成式 UI 历史回归包、独立复验与固定结果汇总。所有函数不访问数据库或执行制品。

摘要：对除 digest 外的四个顶层字段按 UTF-8 编码，使用 json.dumps(sort_keys=True,
separators=(",", ":"), ensure_ascii=False, allow_nan=False) 序列化后取 SHA256 小写十六进制。
摘要只用于检测损坏，不证明来源，也不能替代授权。

限制：用例与历史最多 MAX_CASES 条，单条历史最多 MAX_FEATURES 个特征，JSON 嵌套最多
MAX_DEPTH 层，除摘要外的规范 JSON 最多 MAX_BYTES 字节；非法浮点、重复 id、未知键和
未知类型均显式拒绝，不裁剪输入。

主控接线示例（本模块不触库、不执行制品，由主控完成授权、隔离执行与多宽度汇总）：
    frozen = freeze_cases(reference, cases)
    pack = build_pack(frozen, history)
    # 主控先核对本人账号、来源权限与重新发布开关，approved_removals 必须显式提供。
    async def runner(selected_cases):
        rows = await isolated_runner(selected_cases)
        return [{"index": i, "ok": row["ok"], "matched": row["matched"]}
                for i, row in enumerate(rows)]
    result = await run_regression(before, after, pack, approved_removals, runner)

run_regression 返回固定对象，blocked 表示执行前门禁阻断，failed 表示已选取范围未全部通过
或 runner 未返回可信结果；多宽度观测由主控在 runner 内按例汇总为一行 ok/matched。结果只含
固定错误码、位置和数量，不含动作、预期、标识或异常文本。

已知边界：不检查来源撤销、账号归属或发布开关；摘要不防伪；超时只约束单次 runner 调用
（RUNNER_TIMEOUT_SECONDS），不替代隔离环境的资源限制；不含真实浏览器接线。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
from typing import Any

from app.services.visual_archive import plan_regression
from app.services.visual_oracle import FrozenCases, OracleConflict, freeze_cases

SCHEMA = "visual.regression.v1"
PACK_KEYS = ("schema", "cases", "history", "reference_count", "digest")
DIGEST_FIELDS = ("schema", "cases", "history", "reference_count")
HISTORY_KEYS = ("id", "features", "core")
MAX_CASES = 128
MAX_FEATURES = 64
MAX_DEPTH = 32
MAX_BYTES = 262144
RUNNER_TIMEOUT_SECONDS = 120.0
DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}", re.ASCII)
PLAN_REASONS = frozenset(
    {
        "missing_archive",
        "incomplete_archive",
        "missing_test_evidence",
        "unapproved_removals",
        "goal_changed",
        "convention_changed",
        "schema_changed",
        "functional_change",
        "core_cases_only",
        "no_core_cases",
    }
)
FIXED_REASONS = PLAN_REASONS | frozenset(
    {
        "invalid_pack",
        "pack_digest_mismatch",
        "invalid_plan_input",
        "invalid_plan_result",
        "review_required",
        "runner_timeout",
        "runner_error",
        "runner_malformed",
        "runner_duplicate_rows",
        "runner_index_out_of_range",
        "runner_missing_rows",
        "regression_failed",
    }
)


def _fail(message: str) -> None:
    raise ValueError(message)


def _clone_json(value: Any, depth: int) -> Any:
    if depth > MAX_DEPTH:
        _fail("输入嵌套超过上限")
    if value is None or type(value) is bool or type(value) is int or type(value) is str:
        return value
    if type(value) is float:
        if not math.isfinite(value):
            _fail("输入包含非有限数值")
        return value
    if type(value) is list:
        return [_clone_json(item, depth + 1) for item in value]
    if type(value) is dict:
        result: dict[str, Any] = {}
        for key, item in value.items():
            if type(key) is not str:
                _fail("对象键必须是字符串")
            result[key] = _clone_json(item, depth + 1)
        return result
    _fail("输入不是可安全序列化的 JSON 数据")


def _canonical_bytes(value: Any) -> bytes:
    safe = _clone_json(value, 1)
    try:
        text = json.dumps(
            safe,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        raw = text.encode("utf-8")
    except (TypeError, ValueError, RecursionError, UnicodeEncodeError) as exc:
        raise ValueError("历史包不能安全序列化") from exc
    if len(raw) > MAX_BYTES:
        _fail("历史包超过字节上限")
    return raw


def _validate_history(history: Any) -> list[dict[str, Any]]:
    if type(history) is not list:
        _fail("history 必须是数组")
    if len(history) > MAX_CASES:
        _fail("历史用例数量超过上限")
    parsed: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in history:
        if type(entry) is not dict:
            _fail("历史用例必须是对象")
        if set(entry.keys()) != set(HISTORY_KEYS):
            _fail("历史用例字段无效")
        case_id = entry["id"]
        if type(case_id) is not str or not case_id.strip():
            _fail("历史用例 id 必须是非空字符串")
        if case_id in seen:
            _fail("历史用例 id 重复")
        seen.add(case_id)
        features = entry["features"]
        if type(features) is not list:
            _fail("历史用例 features 必须是字符串数组")
        if len(features) > MAX_FEATURES:
            _fail("历史用例 features 超过上限")
        parsed_features: list[str] = []
        for feature in features:
            if type(feature) is not str:
                _fail("历史用例 features 只能包含字符串")
            parsed_features.append(feature)
        core = entry["core"]
        if type(core) is not bool:
            _fail("历史用例 core 必须是布尔值")
        parsed.append({"id": case_id, "features": parsed_features, "core": core})
    return parsed


def _validate_cases(cases: Any) -> list[Any]:
    if type(cases) is not list or not cases:
        _fail("验证用例必须是非空数组")
    if len(cases) > MAX_CASES:
        _fail("验证用例数量超过上限")
    safe = _clone_json(cases, 1)
    # 冻结器核对动作语义，归档层另行拒绝动作和用例夹带的非协议字段。
    for case in safe:
        if type(case) is not dict or set(case) - {"name", "steps", "expected", "restoreAfter", "resumeOnly"}:
            _fail("验证用例结构无效")
        steps = case.get("steps")
        if type(steps) is not list:
            _fail("验证动作结构无效")
        for step in steps:
            if (type(step) is not dict or set(step) - {"action", "selector", "value", "expected"}
                    or type(step.get("value", "")) is not str):
                _fail("验证动作结构无效")
        if "restoreAfter" in case:
            position = case["restoreAfter"]
            if (type(position) is not int or not 1 <= position <= len(steps)
                    or (not steps[position-1].get("expected") and case.get("resumeOnly") is not True)):
                _fail("恢复检查点无效")
    try:
        freeze_cases([], safe)
    except OracleConflict:
        raise ValueError("验证用例动作或预期无效") from None
    except (TypeError, ValueError, RecursionError):
        raise ValueError("验证用例动作或预期无效") from None
    return safe


def build_pack(frozen: FrozenCases, metadata: Any) -> dict[str, Any]:
    """把冻结用例与历史元数据封装为可序列化回归包，不改写冻结结果。"""
    if not isinstance(frozen, FrozenCases):
        _fail("frozen 必须是 FrozenCases")
    try:
        cases = frozen.cases
        evidence = frozen.evidence
    except Exception:
        raise ValueError("冻结用例不可用") from None
    if type(evidence) is not dict:
        _fail("冻结证据无效")
    reference_count = evidence.get("reference_count")
    case_count = evidence.get("case_count")
    basis = evidence.get("basis")
    sha256 = evidence.get("sha256")
    if type(reference_count) is not int or reference_count < 0:
        _fail("冻结参考数量无效")
    if type(case_count) is not int or case_count < 0:
        _fail("冻结用例数量无效")
    if basis not in ("independent_reference", "observations_only"):
        _fail("冻结依据无效")
    if (reference_count > 0) != (basis == "independent_reference"):
        _fail("冻结依据与参考数量不一致")
    if type(sha256) is not str or DIGEST_PATTERN.fullmatch(sha256) is None:
        _fail("冻结摘要无效")
    parsed_cases = _validate_cases(cases)
    if case_count != len(parsed_cases):
        _fail("冻结用例数量不一致")
    if reference_count > len(parsed_cases):
        _fail("冻结参考数量无效")
    parsed_history = _validate_history(metadata)
    if len(parsed_history) != len(parsed_cases):
        _fail("历史元数据与冻结用例数量不一致")
    body = {
        "schema": SCHEMA,
        "cases": parsed_cases,
        "history": parsed_history,
        "reference_count": reference_count,
    }
    digest = hashlib.sha256(_canonical_bytes(body)).hexdigest()
    return {
        "schema": SCHEMA,
        "cases": parsed_cases,
        "history": parsed_history,
        "reference_count": reference_count,
        "digest": digest,
    }


class _PackError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _string_list(value: Any) -> list[str] | None:
    if type(value) is not list:
        return None
    result: list[str] = []
    for item in value:
        if type(item) is not str:
            return None
        result.append(item)
    return result


def _load_pack(pack: Any) -> tuple[list[Any], list[dict[str, Any]]]:
    if type(pack) is not dict or set(pack.keys()) != set(PACK_KEYS):
        raise _PackError("invalid_pack")
    if pack["schema"] != SCHEMA:
        raise _PackError("invalid_pack")
    digest = pack["digest"]
    if type(digest) is not str or DIGEST_PATTERN.fullmatch(digest) is None:
        raise _PackError("invalid_pack")
    reference_count = pack["reference_count"]
    if type(reference_count) is not int or reference_count < 0:
        raise _PackError("invalid_pack")
    body = {key: pack[key] for key in DIGEST_FIELDS}
    try:
        raw = _canonical_bytes(body)
    except (TypeError, ValueError, RecursionError):
        raise _PackError("invalid_pack") from None
    if hashlib.sha256(raw).hexdigest() != digest:
        raise _PackError("pack_digest_mismatch")
    try:
        parsed_cases = _validate_cases(pack["cases"])
        history = _validate_history(pack["history"])
    except ValueError:
        raise _PackError("invalid_pack") from None
    if len(parsed_cases) != len(history) or reference_count > len(parsed_cases):
        raise _PackError("invalid_pack")
    return parsed_cases, history


def _make_result(
    status: str,
    mode: str,
    selected_count: int,
    failed_positions: list[int],
    reasons: list[str],
) -> dict[str, Any]:
    unique: list[str] = []
    seen: set[str] = set()
    for reason in reasons:
        if reason not in seen:
            seen.add(reason)
            unique.append(reason)
    return {
        "status": status,
        "mode": mode,
        "selected_count": selected_count,
        "failed_positions": list(failed_positions),
        "reasons": unique,
    }


def _validate_runner_rows(
    raw: Any, count: int
) -> tuple[dict[int, dict[str, Any]] | None, list[str]]:
    if type(raw) is not list:
        return None, ["runner_malformed"]
    indices: list[int] = []
    expected_keys = {"index", "ok", "matched"}
    for row in raw:
        if type(row) is not dict or set(row.keys()) != expected_keys:
            return None, ["runner_malformed"]
        index, ok, matched = row["index"], row["ok"], row["matched"]
        if type(index) is not int or type(ok) is not bool or type(matched) is not bool:
            return None, ["runner_malformed"]
        if index < 0 or index >= count:
            return None, ["runner_index_out_of_range"]
        indices.append(index)
    reasons: list[str] = []
    if len(set(indices)) != len(indices):
        reasons.append("runner_duplicate_rows")
    if set(indices) != set(range(count)):
        reasons.append("runner_missing_rows")
    if reasons:
        return None, reasons
    return {row["index"]: row for row in raw}, []


async def run_regression(
    before: Any,
    after: Any,
    pack: Any,
    approved_removals: Any,
    runner: Any,
) -> dict[str, Any]:
    """校验历史包，复用 plan_regression 选择，调用 runner 一次并返回固定汇总。"""
    try:
        parsed_cases, history = _load_pack(pack)
    except _PackError as exc:
        return _make_result("blocked", "blocked", 0, [], [exc.code])

    try:
        plan = plan_regression(before, after, history, approved_removals)
    except (ValueError, TypeError):
        return _make_result("blocked", "blocked", 0, [], ["invalid_plan_input"])
    if type(plan) is not dict:
        return _make_result("blocked", "blocked", 0, [], ["invalid_plan_result"])
    mode = plan.get("mode")
    plan_reasons = _string_list(plan.get("reasons"))
    if (
        mode not in ("blocked", "full", "targeted")
        or plan_reasons is None
        or any(reason not in PLAN_REASONS for reason in plan_reasons)
    ):
        return _make_result("blocked", "blocked", 0, [], ["invalid_plan_result"])
    if mode == "blocked":
        return _make_result(
            "blocked", "blocked", 0, [], plan_reasons or ["invalid_plan_result"]
        )
    case_ids = _string_list(plan.get("case_ids"))
    review_ids = _string_list(plan.get("review_ids"))
    unapproved = _string_list(plan.get("unapproved"))
    if case_ids is None or review_ids is None or unapproved is None:
        return _make_result("blocked", "blocked", 0, [], ["invalid_plan_result"])
    if unapproved:
        return _make_result("blocked", "blocked", 0, [], ["unapproved_removals"])
    if review_ids:
        return _make_result("blocked", "blocked", 0, [], ["review_required"])

    index_by_id = {entry["id"]: position for position, entry in enumerate(history)}
    selected: list[Any] = []
    seen_ids: set[str] = set()
    for case_id in case_ids:
        if case_id not in index_by_id or case_id in seen_ids:
            return _make_result("blocked", "blocked", 0, [], ["invalid_plan_result"])
        seen_ids.add(case_id)
        selected.append(_clone_json(parsed_cases[index_by_id[case_id]], 1))
    if not selected:
        return _make_result("blocked", "blocked", 0, [], ["invalid_plan_result"])
    selected_count = len(selected)

    if not callable(runner):
        return _make_result("failed", mode, selected_count, [], ["runner_error"])
    try:
        raw = await asyncio.wait_for(
            runner(selected), timeout=RUNNER_TIMEOUT_SECONDS
        )
    except asyncio.CancelledError:
        raise
    except TimeoutError:
        return _make_result("failed", mode, selected_count, [], ["runner_timeout"])
    except Exception:
        return _make_result("failed", mode, selected_count, [], ["runner_error"])

    rows, invalid_reasons = _validate_runner_rows(raw, selected_count)
    if invalid_reasons:
        return _make_result(
            "failed", mode, selected_count, [], invalid_reasons
        )
    failed_positions = [
        position + 1
        for position in range(selected_count)
        if not (rows[position]["ok"] and rows[position]["matched"])
    ]
    if failed_positions:
        return _make_result(
            "failed",
            mode,
            selected_count,
            failed_positions,
            ["regression_failed"],
        )
    return _make_result("passed", mode, selected_count, [], [])
