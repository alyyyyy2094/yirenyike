"""W10-C 独立复算冲突离线报告工具。

只读取单份脱敏 JSON 记录并比较 case.expected 与 reference outputs，不执行任何
program/HTML/JS/命令，不联网、不访问数据库、不读取样本目录。输出仅含位置、
分类与归一化类型，不回显字段名、值、路径、提示词、指纹或可逆编码。
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_DIFFERENCES = 100
MAX_DEPTH = 256

SCHEMA = "visual_conflict.v1"
CATEGORIES = (
    "execution",
    "count",
    "input_mismatch",
    "missing_field",
    "extra_field",
    "type",
    "enum",
    "value",
    "array_length",
)
ERROR_CODE = "invalid_input"


def _fail(message: str) -> None:
    raise ValueError(message)


class _Path:
    __slots__ = ("parent", "index")

    def __init__(self, parent: "_Path | None", index: int) -> None:
        self.parent = parent
        self.index = index


def _path_list(path: _Path | None) -> list[int]:
    values: list[int] = []
    node = path
    while node is not None:
        values.append(node.index)
        node = node.parent
    values.reverse()
    return values


class _Collector:
    def __init__(self) -> None:
        self.total = 0
        self.items: list[dict[str, Any]] = []

    def add(
        self,
        case_position: int,
        field_position: int,
        path: list[int] | _Path | None,
        category: str,
        expected_type: str,
        reference_type: str,
    ) -> None:
        if category not in CATEGORIES:
            _fail("内部差异分类非法")
        self.total += 1
        if len(self.items) < MAX_DIFFERENCES:
            if isinstance(path, _Path):
                path_list = _path_list(path)
            elif path is None:
                path_list = []
            else:
                path_list = list(path)
            self.items.append(
                {
                    "case_position": case_position,
                    "field_position": field_position,
                    "path": path_list,
                    "category": category,
                    "expected_type": expected_type,
                    "reference_type": reference_type,
                }
            )

    def ordered(self) -> list[dict[str, Any]]:
        return sorted(
            self.items,
            key=lambda item: (
                item["case_position"],
                item["field_position"],
                item["path"],
                item["category"],
                item["expected_type"],
                item["reference_type"],
            ),
        )


def _json_type(value: Any) -> str:
    if value is None:
        return "null"
    if type(value) is bool:
        return "boolean"
    if type(value) in (int, float):
        if type(value) is float and not math.isfinite(value):
            _fail("数值必须有限")
        return "number"
    if type(value) is str:
        return "string"
    if type(value) is list:
        return "array"
    if type(value) is dict:
        return "object"
    _fail("值不是可 JSON 序列化类型")


def _validate_json_tree(value: Any, active: set[int] | None = None, depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        _fail("数据结构过深")
    if value is None or type(value) in (bool, int, str):
        return
    if type(value) is float:
        if not math.isfinite(value):
            _fail("数值必须有限")
        return
    if type(value) is list:
        if active is None:
            active = set()
        marker = id(value)
        if marker in active:
            _fail("输入包含循环引用")
        active.add(marker)
        for item in value:
            _validate_json_tree(item, active, depth + 1)
        active.remove(marker)
        return
    if type(value) is dict:
        if active is None:
            active = set()
        marker = id(value)
        if marker in active:
            _fail("输入包含循环引用")
        active.add(marker)
        for key, item in value.items():
            if type(key) is not str:
                _fail("对象键必须为字符串")
            _validate_json_tree(item, active, depth + 1)
        active.remove(marker)
        return
    _fail("值不是可 JSON 序列化类型")


def _same_structure(left: Any, right: Any) -> bool:
    stack = [(left, right)]
    while stack:
        left_item, right_item = stack.pop()
        if type(left_item) is bool or type(right_item) is bool:
            if type(left_item) is not type(right_item) or left_item != right_item:
                return False
            continue
        if type(left_item) in (int, float) and type(right_item) in (int, float):
            for number in (left_item, right_item):
                if type(number) is float and not math.isfinite(number):
                    _fail("数值必须有限")
            if left_item != right_item:
                return False
            continue
        if type(left_item) is not type(right_item):
            return False
        if type(left_item) is list:
            if len(left_item) != len(right_item):
                return False
            for index in range(len(left_item) - 1, -1, -1):
                stack.append((left_item[index], right_item[index]))
        elif type(left_item) is dict:
            if left_item.keys() != right_item.keys():
                return False
            for key in left_item.keys():
                if type(key) is not str:
                    _fail("对象键必须为字符串")
            for key in sorted(left_item.keys()):
                stack.append((left_item[key], right_item[key]))
        elif type(left_item) in (str, type(None)):
            if left_item != right_item:
                return False
        elif type(left_item) is int:
            if left_item != right_item:
                return False
        else:
            _fail("值不是可 JSON 序列化类型")
    return True


def _validate_step(step: Any) -> dict[str, Any]:
    if type(step) is not dict:
        _fail("步骤必须是对象")
    if "action" not in step or type(step["action"]) is not str:
        _fail("步骤 action 非法")
    if "selector" not in step or type(step["selector"]) is not str:
        _fail("步骤 selector 非法")
    if "value" in step and type(step["value"]) is not str:
        _fail("步骤 value 非法")
    _validate_json_tree(step)
    return step


def _validate_steps(steps: Any) -> list[dict[str, Any]]:
    if type(steps) is not list:
        _fail("steps 必须是数组")
    return [_validate_step(step) for step in steps]


def _validate_record(record: Any) -> dict[str, Any]:
    if type(record) is not dict:
        _fail("record 必须是对象")
    for key in ("inputs", "cases", "outputs"):
        if key not in record:
            _fail("record 缺少必要字段")
    inputs = record["inputs"]
    cases = record["cases"]
    outputs = record["outputs"]
    if type(inputs) is not list or type(cases) is not list:
        _fail("inputs/cases 必须是数组")
    for item in inputs:
        if type(item) is not dict:
            _fail("inputs 项必须是对象")
        if "steps" not in item or "keys" not in item:
            _fail("inputs 项缺少必要字段")
        _validate_steps(item["steps"])
        if "initial" in item:
            _validate_json_tree(item["initial"])
        keys = item["keys"]
        if type(keys) is not list or any(type(key) is not str for key in keys):
            _fail("inputs.keys 必须是字符串数组")
    for case in cases:
        if type(case) is not dict:
            _fail("cases 项必须是对象")
        if "steps" not in case or "expected" not in case:
            _fail("cases 项缺少必要字段")
        _validate_steps(case["steps"])
        expected = case["expected"]
        if type(expected) is not dict:
            _fail("case.expected 必须是对象")
        for key in expected.keys():
            if type(key) is not str:
                _fail("expected 键必须为字符串")
        _validate_json_tree(expected)
        if "name" in case and type(case["name"]) is not str:
            _fail("case.name 必须是字符串")

    if type(outputs) is dict:
        if outputs.get("failed") is not True:
            _fail("outputs 对象必须是失败记录")
        if "reason" in outputs and type(outputs["reason"]) is not str:
            _fail("outputs.reason 必须是字符串")
    elif type(outputs) is list:
        for item in outputs:
            if type(item) is not dict:
                _fail("outputs 项必须是对象")
            for key in item.keys():
                if type(key) is not str:
                    _fail("outputs 键必须为字符串")
            _validate_json_tree(item)
    else:
        _fail("outputs 必须是数组或失败对象")

    artifact = record.get("artifact")
    snapshot_fields: dict[str, Any] = {}
    if "artifact" in record:
        if type(artifact) is not dict:
            _fail("artifact 必须是对象")
        if "snapshot_fields" in artifact:
            raw_fields = artifact["snapshot_fields"]
            if type(raw_fields) is not dict:
                _fail("snapshot_fields 必须是对象")
            for key, meta in raw_fields.items():
                if type(key) is not str or type(meta) is not dict:
                    _fail("snapshot_fields 项非法")
                if "kind" in meta and type(meta["kind"]) is not str:
                    _fail("snapshot_fields.kind 必须是字符串")
                if "item_kind" in meta and type(meta["item_kind"]) is not str:
                    _fail("snapshot_fields.item_kind 必须是字符串")
                if "nullable" in meta and type(meta["nullable"]) is not bool:
                    _fail("snapshot_fields.nullable 必须是布尔值")
                labels: set[str] = set()
                if "labels" in meta:
                    raw_labels = meta["labels"]
                    if type(raw_labels) is not dict:
                        _fail("snapshot_fields.labels 必须是对象")
                    for label, meaning in raw_labels.items():
                        if type(label) is not str or type(meaning) is not str:
                            _fail("snapshot_fields.labels 必须是字符串映射")
                        labels.add(label)
                snapshot_fields[key] = {"labels": labels}
    # 额外顶层键（program/intent/slot/controls 等）不读取、不执行、不输出。
    return {
        "inputs": inputs,
        "cases": cases,
        "outputs": outputs,
        "snapshot_fields": snapshot_fields,
    }


def _compare_values(
    expected: Any,
    reference: Any,
    path: _Path | None,
    field_position: int,
    case_position: int,
    labels: set[str],
    collector: _Collector,
) -> None:
    stack: list[tuple[str, Any]] = [("value", (expected, reference, path, 0))]
    while stack:
        kind, payload = stack.pop()
        if kind == "value":
            exp, ref, current_path, depth = payload
            if depth > MAX_DEPTH:
                _fail("数据结构过深")
            exp_type = _json_type(exp)
            ref_type = _json_type(ref)
            if exp_type in ("array", "object") and exp_type == ref_type:
                if exp_type == "array":
                    if len(exp) != len(ref):
                        collector.add(
                            case_position,
                            field_position,
                            current_path,
                            "array_length",
                            "array",
                            "array",
                        )
                    if len(exp) > 0:
                        stack.append(
                            (
                                "array",
                                (exp, ref, current_path, depth, 0, min(len(exp), len(ref))),
                            )
                        )
                else:
                    for key in exp.keys():
                        if type(key) is not str:
                            _fail("对象键必须为字符串")
                    for key in ref.keys():
                        if type(key) is not str:
                            _fail("对象键必须为字符串")
                    keys = sorted(set(exp.keys()) | set(ref.keys()))
                    if keys:
                        stack.append(
                            (
                                "object",
                                (exp, ref, keys, current_path, depth, 0),
                            )
                        )
            elif exp_type != ref_type:
                collector.add(
                    case_position,
                    field_position,
                    current_path,
                    "type",
                    exp_type,
                    ref_type,
                )
            elif exp_type == "string":
                if exp != ref:
                    category = "enum" if labels else "value"
                    collector.add(
                        case_position,
                        field_position,
                        current_path,
                        category,
                        exp_type,
                        ref_type,
                    )
            elif exp_type == "number":
                if exp != ref:
                    collector.add(
                        case_position,
                        field_position,
                        current_path,
                        "value",
                        exp_type,
                        ref_type,
                    )
            elif exp_type == "boolean":
                if exp != ref:
                    collector.add(
                        case_position,
                        field_position,
                        current_path,
                        "value",
                        exp_type,
                        ref_type,
                    )
            elif exp_type == "null":
                continue
        elif kind == "array":
            exp, ref, current_path, depth, index, limit = payload
            if index >= limit:
                continue
            stack.append(
                ("array", (exp, ref, current_path, depth, index + 1, limit))
            )
            child_path = _Path(current_path, index)
            stack.append(
                ("value", (exp[index], ref[index], child_path, depth + 1))
            )
        else:
            exp, ref, keys, current_path, depth, index = payload
            if index >= len(keys):
                continue
            key = keys[index]
            stack.append(
                ("object", (exp, ref, keys, current_path, depth, index + 1))
            )
            child_path = _Path(current_path, index)
            if key not in exp:
                collector.add(
                    case_position,
                    field_position,
                    child_path,
                    "extra_field",
                    "missing",
                    _json_type(ref[key]),
                )
            elif key not in ref:
                collector.add(
                    case_position,
                    field_position,
                    child_path,
                    "missing_field",
                    _json_type(exp[key]),
                    "missing",
                )
            else:
                stack.append(
                    ("value", (exp[key], ref[key], child_path, depth + 1))
                )


def _compare_case(
    input_item: dict[str, Any],
    case: dict[str, Any],
    output: dict[str, Any],
    case_position: int,
    snapshot_fields: dict[str, dict[str, set[str]]],
    collector: _Collector,
) -> bool:
    expected = case["expected"]
    expected_key_order = sorted(expected.keys())
    if not _same_structure(input_item["steps"], case["steps"]):
        collector.add(
            case_position, 0, [], "input_mismatch", "array", "array"
        )
        return False
    if input_item["keys"] != expected_key_order:
        collector.add(
            case_position, 0, [], "input_mismatch", "array", "array"
        )
        return False
    fields = sorted(set(expected.keys()) | set(output.keys()))
    for field_index, field in enumerate(fields, 1):
        if field in expected and field not in output:
            collector.add(
                case_position,
                field_index,
                [],
                "missing_field",
                _json_type(expected[field]),
                "missing",
            )
            continue
        if field not in expected and field in output:
            collector.add(
                case_position,
                field_index,
                [],
                "extra_field",
                "missing",
                _json_type(output[field]),
            )
            continue
        labels = snapshot_fields.get(field, {}).get("labels", set())
        _compare_values(
            expected[field],
            output[field],
            None,
            field_index,
            case_position,
            labels,
            collector,
        )
    return True


def _report(
    status: str,
    case_count: int,
    collector: _Collector,
) -> dict[str, Any]:
    differences = collector.ordered()
    return {
        "schema": SCHEMA,
        "status": status,
        "case_count": case_count,
        "difference_count": collector.total,
        "truncated": collector.total > MAX_DIFFERENCES,
        "differences": differences,
    }


def _batch_difference(
    category: str,
    expected_type: str,
    reference_type: str,
) -> _Collector:
    collector = _Collector()
    collector.add(0, 0, [], category, expected_type, reference_type)
    return collector


def build_report(record: Any) -> dict[str, Any]:
    """比较单个脱敏记录，返回纯结构化差异报告，不修改输入。"""
    normalized = _validate_record(record)
    inputs = normalized["inputs"]
    cases = normalized["cases"]
    outputs = normalized["outputs"]
    case_count = len(cases)

    if type(outputs) is dict:
        collector = _batch_difference("execution", "array", "object")
        return _report("incomplete", case_count, collector)

    if len(inputs) != len(cases) or len(outputs) != len(cases):
        collector = _batch_difference("count", "array", "array")
        return _report("incomplete", case_count, collector)

    if case_count == 0:
        return _report("incomplete", 0, _Collector())

    collector = _Collector()
    incomplete = False
    for index in range(case_count):
        aligned = _compare_case(
            inputs[index],
            cases[index],
            outputs[index],
            index + 1,
            normalized["snapshot_fields"],
            collector,
        )
        if not aligned:
            incomplete = True

    if incomplete:
        status = "incomplete"
    elif collector.total > 0:
        status = "conflict"
    else:
        status = "agree"
    return _report(status, case_count, collector)


def _reject_constant(value: str) -> None:
    raise ValueError("non-finite number")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            _fail("duplicate json key")
        result[key] = value
    return result


def _load_record(path_text: str) -> Any:
    path = Path(path_text)
    try:
        if not path.exists() or not path.is_file():
            _fail("input path invalid")
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            _fail("input too large")
        raw = path.read_bytes()
        if len(raw) > MAX_FILE_BYTES:
            _fail("input too large")
        text = raw.decode("utf-8-sig")
    except (OSError, UnicodeError):
        _fail("input read failed")
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except (json.JSONDecodeError, ValueError, RecursionError, TypeError):
        _fail("json invalid")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(args) != 1:
            _fail("invalid arguments")
        record = _load_record(args[0])
        report = build_report(record)
    except (ValueError, TypeError, RecursionError, OSError):
        print(
            json.dumps(
                {"error": ERROR_CODE},
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        return 2
    print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
