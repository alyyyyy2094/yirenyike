"""生成式 UI 快照差异与独立参考归因审计。

只消费脱敏后的证据摘要，不执行代码，不访问网络、数据库、模型或文件。
输出固定分类与有界数值，不包含字段名、原始值、选择器、程序、标识符、摘要或学生文本。
证据不足时统一标记 unknown，不强行归因。

固定结构：
- 顶层：schema、round、phase、case_count、run_count、failed_runs、
  difference_count、failure_count、truncated、first_failure、categories、
  sources、reference、failures。
- 来源：reference / model_tests / historical_regression / supplement / unknown。
- 分类：missing_field / type_mismatch / value_mismatch / restore_mismatch /
  snapshot_protocol / non_snapshot_failure / unknown。
- 参考状态：verified / not_run / failed / unavailable / unknown；
  依据：dedicated_reference / dynamic_crosscheck / historical_regression /
  none / unknown。
- 单条失败仅含用例序号、宽度、来源、分类、有界计数、匹配标记与恢复标记。
"""
from __future__ import annotations

import json
import math

SCHEMA = "visual_mismatch_audit.v1"
SOURCES = ("reference", "model_tests", "historical_regression", "supplement", "unknown")
CATEGORIES = (
    "missing_field",
    "type_mismatch",
    "value_mismatch",
    "restore_mismatch",
    "snapshot_protocol",
    "non_snapshot_failure",
    "unknown",
)
PHASES = ("browser", "review", "other")
REFERENCE_STATUSES = ("verified", "not_run", "failed", "unavailable", "unknown")
REFERENCE_BASES = (
    "dedicated_reference",
    "dynamic_crosscheck",
    "historical_regression",
    "none",
    "unknown",
)
WIDTHS = (960, 360, 390, 768)
MAX_ROUND = 64
MAX_CASES = 128
MAX_RUNS = 512
MAX_DIFFERENCES = 64
MAX_FAILURES = 64
MAX_ENTRIES = 16
MAX_WIDTH = 4096
MAX_DEPTH = 32
MAX_TEXT = 512
MISSING_SENTINEL = "未上报该字段"


def _exact_int(value, *, minimum=0, maximum=None):
    if type(value) is not int or value < minimum:
        return None
    if maximum is not None and value > maximum:
        return None
    return value


def _bounded(value, limit):
    raw = _exact_int(value, minimum=0)
    if raw is None:
        return 0, False
    if raw > limit:
        return limit, True
    return raw, False


def operation_path(case):
    """按操作语义归一化用例路径；恢复检查点作为独立动作标记。"""
    if type(case) is not dict:
        return None
    steps = case.get("steps")
    if type(steps) is not list or len(steps) > 128:
        return None
    restore_after = case.get("restoreAfter")
    restore_valid = False
    if "restoreAfter" in case:
        if (type(restore_after) is not int or not 1 <= restore_after <= len(steps)
                or type(steps[restore_after - 1]) is not dict
                or type(steps[restore_after - 1].get("expected")) is not dict):
            return None
        restore_valid = True
    path = []
    for index, step in enumerate(steps, 1):
        if type(step) is not dict:
            return None
        action = step.get("action")
        selector = step.get("selector")
        if action not in ("click", "advance", "select", "fill") or type(selector) is not str:
            return None
        value = step.get("value", "") if action in ("select", "fill") else ""
        if type(value) is not str:
            return None
        path.append((action, selector, value))
        if restore_valid and index == restore_after and "expected" in step:
            path.append(("restore",))
    return tuple(path)


def _signature_set(items):
    if type(items) is not list:
        return None
    result = set()
    for case in items:
        signature = operation_path(case)
        if signature is not None:
            result.add(signature)
    return result


def attribute_case_sources(cases, *, reference=None, model=None, historical=None,
                           supplement=None, origins=None):
    """按显式来源或操作路径归因冻结用例，无法确认时返回 unknown。"""
    if type(cases) is not list:
        return []
    available = {
        "reference": _signature_set(reference),
        "model_tests": _signature_set(model),
        "historical_regression": _signature_set(historical),
        "supplement": _signature_set(supplement),
    }
    explicit = type(origins) is list and len(origins) == len(cases)
    result = []
    for position, case in enumerate(cases):
        signature = operation_path(case)
        claim = origins[position] if explicit else None
        if explicit:
            if type(claim) is not str or claim not in SOURCES or claim == "unknown":
                result.append("unknown")
                continue
            known = available.get(claim)
            if signature is None or known is None or signature not in known:
                result.append("unknown")
            else:
                result.append(claim)
            continue
        if signature is None:
            result.append("unknown")
            continue
        reference_signatures = available["reference"]
        if reference_signatures is not None and signature in reference_signatures:
            result.append("reference")
            continue
        candidates = [
            source for source in ("historical_regression", "model_tests", "supplement")
            if available[source] is not None and signature in available[source]
        ]
        result.append(candidates[0] if len(candidates) == 1 else "unknown")
    return result


def align_rows(rows, cases, widths=WIDTHS):
    """按四宽外层、用例内层契约对齐运行行；无法确认返回 None。"""
    if type(rows) is not list:
        return []
    if type(cases) is not list or not cases:
        return [None] * len(rows)
    case_count = len(cases)
    case_names = []
    unique = {}
    duplicates = set()
    for position, case in enumerate(cases, 1):
        name = case.get("name") if type(case) is dict else None
        case_names.append(name if type(name) is str else None)
        if type(name) is str:
            if name in unique:
                duplicates.add(name)
            unique.setdefault(name, position)
    if type(widths) is not tuple:
        widths = WIDTHS
    if len(rows) == len(widths) * case_count:
        aligned = True
        for position, row in enumerate(rows):
            if type(row) is not dict:
                aligned = False
                break
            expected_index = position % case_count
            expected_width = widths[position // case_count]
            row_width = row.get("width")
            if type(row_width) is int and row_width != expected_width:
                aligned = False
                break
            row_name = row.get("name")
            case_name = case_names[expected_index]
            if type(row_name) is str and case_name is not None and row_name != case_name:
                aligned = False
                break
        if aligned:
            return [(position % case_count) + 1 for position in range(len(rows))]
    result = []
    for row in rows:
        if type(row) is not dict:
            result.append(None)
            continue
        if case_count == 1:
            result.append(1)
            continue
        name = row.get("name")
        if type(name) is str and name in unique and name not in duplicates:
            result.append(unique[name])
        else:
            result.append(None)
    return result


def _reject_constant(value):
    raise ValueError("非法数值")


def _parse_json(text):
    if type(text) is not str or len(text) > MAX_TEXT or not text:
        return None, None
    try:
        value = json.loads(text, parse_constant=_reject_constant)
    except (ValueError, TypeError, RecursionError):
        return None, None
    kind = _value_type(value, 0)
    if kind is None:
        return None, None
    return kind, value


def _scalar_type(value):
    if value is None:
        return "null"
    if type(value) is bool:
        return "boolean"
    if type(value) in (int, float):
        if type(value) is float and not math.isfinite(value):
            return None
        return "number"
    if type(value) is str:
        return "string"
    if type(value) is list:
        return "array"
    if type(value) is dict:
        return "object"
    return None


def _value_type(value, depth):
    if depth > MAX_DEPTH:
        return None
    kind = _scalar_type(value)
    if kind is None:
        return None
    if kind == "array":
        for item in value:
            if _value_type(item, depth + 1) is None:
                return None
    elif kind == "object":
        for key, item in value.items():
            if type(key) is not str or _value_type(item, depth + 1) is None:
                return None
    return kind


def _compare_values(left, right, depth=0):
    """递归区分嵌套缺失、类型与值差异，不保留字段名和值。"""
    if depth > MAX_DEPTH:
        return {"unknown"}
    left_type = _scalar_type(left)
    right_type = _scalar_type(right)
    if left_type is None or right_type is None:
        return {"unknown"}
    if left_type != right_type:
        return {"type_mismatch"}
    if left_type == "object":
        found = set()
        left_keys = set(left.keys())
        right_keys = set(right.keys())
        if left_keys - right_keys:
            found.add("missing_field")
        if right_keys - left_keys:
            found.add("value_mismatch")
        for key in sorted(left_keys & right_keys):
            found |= _compare_values(left[key], right[key], depth + 1)
        return found or {"unknown"}
    if left_type == "array":
        found = set()
        if len(left) != len(right):
            found.add("value_mismatch")
        for index in range(min(len(left), len(right))):
            found |= _compare_values(left[index], right[index], depth + 1)
        return found or {"unknown"}
    if left_type == "number":
        return set() if left == right else {"value_mismatch"}
    return set() if left == right else {"value_mismatch"}


def _priority_category(found):
    for category in ("missing_field", "type_mismatch", "value_mismatch", "unknown"):
        if category in found:
            return category
    return "unknown"


def _restore_scope(case):
    if type(case) is not dict:
        return None
    steps = case.get("steps")
    position = case.get("restoreAfter")
    if (type(position) is not int or type(steps) is not list
            or not 1 <= position <= len(steps)):
        return None
    step = steps[position - 1]
    if type(step) is not dict or type(step.get("expected")) is not dict:
        return None
    return position, len(steps)


def _is_restore_mismatch(case, mismatch):
    if type(mismatch) is not dict:
        return False
    scope = _restore_scope(case)
    if scope is None:
        return False
    position, total = scope
    index = mismatch.get("index")
    if type(index) is not int:
        return False
    # 末步恢复前后的比较共享序号，不能据此断言恢复失败。
    return position < index <= total


def classify_mismatch(case, mismatch):
    """返回固定分类与是否恢复检查点，证据不足时返回 unknown。"""
    if type(mismatch) is not dict:
        return "unknown", False
    error = mismatch.get("error")
    if type(error) is str and error:
        if error == "快照缺失或不符合宿主协议":
            return "snapshot_protocol", False
        return "non_snapshot_failure", False
    if "expected" not in mismatch or "actual" not in mismatch:
        return "unknown", False
    if _is_restore_mismatch(case, mismatch):
        return "restore_mismatch", True
    expected_text = mismatch.get("expected")
    actual_text = mismatch.get("actual")
    if actual_text is None or actual_text == MISSING_SENTINEL:
        return "missing_field", False
    expected_kind, expected_value = _parse_json(expected_text)
    actual_kind, actual_value = _parse_json(actual_text)
    if expected_kind is None or actual_kind is None:
        return "unknown", False
    found = _compare_values(expected_value, actual_value)
    return _priority_category(found), False


def _concrete_non_snapshot(row):
    layout = row.get("layout")
    if type(layout) is dict:
        if layout.get("overflow") is True:
            return True
        obscured = layout.get("obscured")
        if type(obscured) is list and obscured:
            return True
    if row.get("unchanged_viewport") is True:
        return True
    error = row.get("error")
    return type(error) is str and bool(error.strip())


def build_round_audit(report, *, cases=None, origins=None, reference=None, model=None,
                      historical=None, supplement=None, reference_status="unknown",
                      reference_basis="unknown", reference_checked=0,
                      round_number=1):
    """构造单轮固定分类、有界数值的可审计记录，不修改输入。"""
    report = report if type(report) is dict else {}
    if type(cases) is not list:
        cases = report.get("cases") if type(report.get("cases")) is list else []
    raw_rows = report.get("runs")
    rows = raw_rows if type(raw_rows) is list else []
    truncated = False

    round_value, capped = _bounded(round_number, MAX_ROUND)
    if round_value < 1:
        round_value = 1
    if round_number != round_value:
        truncated = True
    truncated = truncated or capped

    if type(report.get("review")) is dict:
        phase = "review"
    elif "runs" in report or "error" in report:
        phase = "browser"
    else:
        phase = "other"

    case_count, capped = _bounded(len(cases), MAX_CASES)
    truncated = truncated or capped
    run_count, capped = _bounded(len(rows), MAX_RUNS)
    truncated = truncated or capped

    status = reference_status if reference_status in REFERENCE_STATUSES else "unknown"
    basis = reference_basis if reference_basis in REFERENCE_BASES else "unknown"
    if status != "verified" and reference_basis == "unknown":
        basis = "unknown"
    checked, capped = _bounded(reference_checked, MAX_RUNS)
    truncated = truncated or capped

    sources_list = attribute_case_sources(
        cases, reference=reference, model=model, historical=historical,
        supplement=supplement, origins=origins)
    source_totals = {source: 0 for source in SOURCES}
    for source in sources_list:
        if source in source_totals:
            source_totals[source] += 1
        else:
            source_totals["unknown"] += 1
    sources = {}
    for source in SOURCES:
        value, capped = _bounded(source_totals[source], MAX_CASES)
        sources[source] = value
        truncated = truncated or capped

    alignments = align_rows(rows, cases)
    entry_order = []
    entry_map = {}
    categories_seen = set()
    failed_raw = 0
    difference_raw = 0
    failure_raw = 0

    def add_entry(case_index, width, source, category, matched, restore, count=1):
        nonlocal failure_raw, truncated
        if category not in CATEGORIES:
            category = "unknown"
        safe_index = None
        if type(case_index) is int and case_index >= 1:
            if case_index > MAX_CASES:
                truncated = True
                safe_index = MAX_CASES
            else:
                safe_index = case_index
        if type(width) is int and 1 <= width <= MAX_WIDTH:
            safe_width = width
        else:
            safe_width = None
        if source not in SOURCES:
            source = "unknown"
        if type(matched) is not bool:
            matched = None
        restore_flag = restore is True
        key = (safe_index, safe_width, source, category, matched, restore_flag)
        failure_raw += count
        categories_seen.add(category)
        if key not in entry_map:
            entry_order.append(key)
            entry_map[key] = 0
        entry_map[key] += count

    if rows:
        for position, row in enumerate(rows):
            if type(row) is not dict:
                failed_raw += 1
                add_entry(None, None, "unknown", "unknown", None, False)
                continue
            if row.get("ok") is True:
                continue
            failed_raw += 1
            case_index = alignments[position] if position < len(alignments) else None
            source = sources_list[case_index - 1] if case_index and case_index <= len(sources_list) else "unknown"
            width = row.get("width")
            width = width if type(width) is int and 1 <= width <= MAX_WIDTH else None
            matched = row.get("matched")
            matched = matched if type(matched) is bool else None
            has_mismatches = "mismatches" in row
            raw_mismatches = row.get("mismatches")
            if has_mismatches and type(raw_mismatches) is not list:
                add_entry(case_index, width, source, "unknown", matched, False)
                raw_mismatches = []
                invalid_mismatches = True
            else:
                raw_mismatches = raw_mismatches if type(raw_mismatches) is list else []
                invalid_mismatches = False
            case = cases[case_index - 1] if case_index and case_index <= len(cases) else None
            if len(raw_mismatches) > MAX_DIFFERENCES:
                truncated = True
            difference_raw += len(raw_mismatches)
            for mismatch in raw_mismatches[:MAX_DIFFERENCES]:
                category, restore = classify_mismatch(case, mismatch)
                add_entry(case_index, width, source, category, matched, restore)
            concrete = _concrete_non_snapshot(row)
            if raw_mismatches and concrete:
                add_entry(case_index, width, source, "non_snapshot_failure", matched, False)
            if not raw_mismatches and not invalid_mismatches:
                if matched is True or concrete:
                    add_entry(case_index, width, source, "non_snapshot_failure", matched, False)
                else:
                    add_entry(case_index, width, source, "unknown", matched, False)
    elif type(report.get("error")) is str and report.get("error"):
        add_entry(None, None, "unknown", "non_snapshot_failure", None, False)

    failed_runs, capped = _bounded(failed_raw, MAX_RUNS)
    truncated = truncated or capped
    difference_count, capped = _bounded(difference_raw, MAX_DIFFERENCES)
    truncated = truncated or capped
    failure_count, capped = _bounded(failure_raw, MAX_FAILURES)
    truncated = truncated or capped

    failures = []
    for key in entry_order[:MAX_ENTRIES]:
        safe_index, safe_width, source, category, matched, restore_flag = key
        count, capped = _bounded(entry_map[key], MAX_FAILURES)
        truncated = truncated or capped
        failures.append({
            "case_index": safe_index,
            "width": safe_width,
            "source": source,
            "category": category,
            "count": count,
            "matched": matched,
            "restore": restore_flag,
        })
    if len(entry_order) > MAX_ENTRIES:
        truncated = True

    first_failure = dict(failures[0]) if failures else None
    categories = [category for category in CATEGORIES if category in categories_seen]
    return {
        "schema": SCHEMA,
        "round": round_value,
        "phase": phase,
        "case_count": case_count,
        "run_count": run_count,
        "failed_runs": failed_runs,
        "difference_count": difference_count,
        "failure_count": failure_count,
        "truncated": truncated,
        "first_failure": first_failure,
        "categories": categories,
        "sources": sources,
        "reference": {
            "status": status,
            "basis": basis,
            "verified_case_count": checked,
        },
        "failures": failures,
    }
