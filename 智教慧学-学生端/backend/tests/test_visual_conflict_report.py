import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools.visual_conflict_report import (
    CATEGORIES,
    MAX_FILE_BYTES,
    build_report,
    main,
)

BACKEND = Path(__file__).resolve().parents[1]


def make_record(
    expected=None,
    output=None,
    *,
    steps=None,
    input_steps=None,
    keys=None,
    snapshot_fields=None,
    outputs_override=None,
    cases_override=None,
    inputs_override=None,
):
    steps = [{"action": "click", "selector": "#go"}] if steps is None else steps
    if input_steps is None:
        input_steps = copy.deepcopy(steps)
    if expected is None:
        expected = {"x": 1}
    if output is None:
        output = {"x": 1}
    if keys is None:
        keys = sorted(expected.keys())
    record = {
        "inputs": [
            {
                "initial": {"x": 0},
                "steps": input_steps,
                "keys": keys,
            }
        ],
        "cases": [
            {
                "name": "合成示例",
                "steps": steps,
                "expected": expected,
            }
        ],
        "outputs": [output],
    }
    if snapshot_fields is not None:
        record["artifact"] = {"snapshot_fields": snapshot_fields}
    if outputs_override is not None:
        record["outputs"] = outputs_override
    if cases_override is not None:
        record["cases"] = cases_override
    if inputs_override is not None:
        record["inputs"] = inputs_override
    return record


def assert_report_shape(report):
    assert set(report) == {
        "schema",
        "status",
        "case_count",
        "difference_count",
        "truncated",
        "differences",
    }
    assert report["schema"] == "visual_conflict.v1"
    assert report["status"] in ("agree", "conflict", "incomplete")
    assert type(report["case_count"]) is int and report["case_count"] >= 0
    assert type(report["difference_count"]) is int and report["difference_count"] >= 0
    assert type(report["truncated"]) is bool
    assert type(report["differences"]) is list
    assert len(report["differences"]) <= 100
    assert report["difference_count"] >= len(report["differences"])
    if report["difference_count"] <= 100:
        assert len(report["differences"]) == report["difference_count"]
        assert report["truncated"] is False
    else:
        assert len(report["differences"]) == 100
        assert report["truncated"] is True
    for item in report["differences"]:
        assert set(item) == {
            "case_position",
            "field_position",
            "path",
            "category",
            "expected_type",
            "reference_type",
        }
        assert type(item["case_position"]) is int and item["case_position"] >= 0
        assert type(item["field_position"]) is int and item["field_position"] >= 0
        assert type(item["path"]) is list
        assert all(type(part) is int and part >= 0 for part in item["path"])
        assert item["category"] in CATEGORIES
        assert type(item["expected_type"]) is str and item["expected_type"]
        assert type(item["reference_type"]) is str and item["reference_type"]
    keys = [
        (
            item["case_position"],
            item["field_position"],
            item["path"],
            item["category"],
            item["expected_type"],
            item["reference_type"],
        )
        for item in report["differences"]
    ]
    assert keys == sorted(keys)


def test_agree_and_numeric_equivalence_and_object_order():
    record = make_record({"x": 1, "y": {"a": 1, "b": [1, 2]}}, {"y": {"b": [1.0, 2.0], "a": 1.0}, "x": 1.0})
    report = build_report(record)
    assert_report_shape(report)
    assert report == {
        "schema": "visual_conflict.v1",
        "status": "agree",
        "case_count": 1,
        "difference_count": 0,
        "truncated": False,
        "differences": [],
    }


def test_numeric_string_differs_from_number_like_task_example():
    record = make_record(
        {"x": 1},
        {"x": "1"},
        snapshot_fields={"x": {"kind": "number", "meaning": "数量", "labels": {}}},
    )
    report = build_report(record)
    assert_report_shape(report)
    assert report["status"] == "conflict"
    assert report["difference_count"] == 1
    assert report["differences"] == [
        {
            "case_position": 1,
            "field_position": 1,
            "path": [],
            "category": "type",
            "expected_type": "number",
            "reference_type": "string",
        }
    ]


@pytest.mark.parametrize(
    "expected,output,category,expected_type,reference_type",
    [
        (1, 2, "value", "number", "number"),
        (True, False, "value", "boolean", "boolean"),
        (True, 1, "type", "boolean", "number"),
        (1, True, "type", "number", "boolean"),
        ("1", 1, "type", "string", "number"),
        (1, "1", "type", "number", "string"),
        (None, 0, "type", "null", "number"),
        (0, None, "type", "number", "null"),
        (None, False, "type", "null", "boolean"),
        ("a", "b", "value", "string", "string"),
    ],
)
def test_scalar_type_and_value_conflicts(
    expected, output, category, expected_type, reference_type
):
    report = build_report(make_record({"x": expected}, {"x": output}))
    assert_report_shape(report)
    assert report["status"] == "conflict"
    assert report["difference_count"] == 1
    assert report["differences"] == [
        {
            "case_position": 1,
            "field_position": 1,
            "path": [],
            "category": category,
            "expected_type": expected_type,
            "reference_type": reference_type,
        }
    ]


def test_null_equal_and_declared_kind_does_not_force_type():
    equal_null = build_report(
        make_record(
            {"x": None},
            {"x": None},
            snapshot_fields={"x": {"kind": "number", "nullable": True}},
        )
    )
    assert equal_null["status"] == "agree"

    declared = build_report(
        make_record(
            {"x": "1"},
            {"x": 1},
            snapshot_fields={"x": {"kind": "number", "labels": {}}},
        )
    )
    assert declared["status"] == "conflict"
    assert declared["differences"][0]["category"] == "type"
    assert declared["differences"][0]["expected_type"] == "string"
    assert declared["differences"][0]["reference_type"] == "number"


def test_enum_and_private_labels_and_missing_declaration():
    sensitive = "私有标签秘密"
    labels = {sensitive + "-a": "同一数学值", sensitive + "-b": "同一数学值"}
    record = make_record(
        {"x": sensitive + "-a"},
        {"x": sensitive + "-b"},
        snapshot_fields={
            "x": {"kind": "string", "labels": labels}
        },
    )
    report = build_report(record)
    assert_report_shape(report)
    assert report["status"] == "conflict"
    assert report["differences"][0]["category"] == "enum"
    assert report["differences"][0]["expected_type"] == "string"
    assert report["differences"][0]["reference_type"] == "string"
    encoded = json.dumps(report, ensure_ascii=False)
    for token in (sensitive, "同一数学值"):
        assert token not in encoded

    no_labels = build_report(
        make_record(
            {"x": "left"},
            {"x": "right"},
            snapshot_fields={"x": {"kind": "string", "labels": {}}},
        )
    )
    assert no_labels["differences"][0]["category"] == "value"

    no_artifact = build_report(make_record({"x": "left"}, {"x": "right"}))
    assert no_artifact["differences"][0]["category"] == "value"

    no_meta = build_report(
        make_record(
            {"x": "left"},
            {"x": "right"},
            snapshot_fields={},
        )
    )
    assert no_meta["differences"][0]["category"] == "value"


def test_missing_and_extra_fields():
    missing = build_report(make_record({"a": 1, "b": 2}, {"a": 1}))
    assert missing["status"] == "conflict"
    assert missing["differences"] == [
        {
            "case_position": 1,
            "field_position": 2,
            "path": [],
            "category": "missing_field",
            "expected_type": "number",
            "reference_type": "missing",
        }
    ]

    extra = build_report(make_record({"a": 1}, {"a": 1, "b": "x"}))
    assert extra["differences"] == [
        {
            "case_position": 1,
            "field_position": 2,
            "path": [],
            "category": "extra_field",
            "expected_type": "missing",
            "reference_type": "string",
        }
    ]

    both = build_report(make_record({"a": 1}, {"b": "x"}))
    assert both["difference_count"] == 2
    assert both["differences"] == [
        {
            "case_position": 1,
            "field_position": 1,
            "path": [],
            "category": "missing_field",
            "expected_type": "number",
            "reference_type": "missing",
        },
        {
            "case_position": 1,
            "field_position": 2,
            "path": [],
            "category": "extra_field",
            "expected_type": "missing",
            "reference_type": "string",
        },
    ]


def test_nested_objects_arrays_and_path_encoding():
    nested_value = build_report(
        make_record({"x": {"a": 1, "b": 2}}, {"x": {"b": "2", "a": 1}})
    )
    assert nested_value["differences"] == [
        {
            "case_position": 1,
            "field_position": 1,
            "path": [1],
            "category": "type",
            "expected_type": "number",
            "reference_type": "string",
        }
    ]

    nested_missing_extra = build_report(
        make_record({"x": {"a": 1}}, {"x": {"b": 2}})
    )
    assert nested_missing_extra["differences"] == [
        {
            "case_position": 1,
            "field_position": 1,
            "path": [0],
            "category": "missing_field",
            "expected_type": "number",
            "reference_type": "missing",
        },
        {
            "case_position": 1,
            "field_position": 1,
            "path": [1],
            "category": "extra_field",
            "expected_type": "missing",
            "reference_type": "number",
        },
    ]

    nested_array = build_report(
        make_record(
            {"x": {"k": [1, 2]}},
            {"x": {"k": [1, 3]}},
        )
    )
    assert nested_array["differences"] == [
        {
            "case_position": 1,
            "field_position": 1,
            "path": [0, 1],
            "category": "value",
            "expected_type": "number",
            "reference_type": "number",
        }
    ]


def test_array_length_reported_once_and_common_prefix_compared():
    report = build_report(
        make_record({"arr": [1, 2, 3, 4]}, {"arr": [1, 9]})
    )
    assert report["status"] == "conflict"
    assert report["difference_count"] == 2
    assert report["differences"] == [
        {
            "case_position": 1,
            "field_position": 1,
            "path": [],
            "category": "array_length",
            "expected_type": "array",
            "reference_type": "array",
        },
        {
            "case_position": 1,
            "field_position": 1,
            "path": [1],
            "category": "value",
            "expected_type": "number",
            "reference_type": "number",
        },
    ]

    nested = build_report(
        make_record({"x": {"arr": [1, 2]}}, {"x": {"arr": [1]}})
    )
    assert nested["difference_count"] == 1
    assert nested["differences"][0]["path"] == [0]
    assert nested["differences"][0]["category"] == "array_length"

    equal_prefix = build_report(
        make_record({"arr": [1, 2]}, {"arr": [1, 2, 3]})
    )
    assert equal_prefix["difference_count"] == 1
    assert equal_prefix["differences"][0]["category"] == "array_length"


def test_multiple_conflicts_sorted_by_case_field_path():
    expected = {"z": 1, "a": {"k": 1}, "m": [1, 2]}
    output = {"z": "1", "a": {"k": 2}, "m": [1, 3], "b": True}
    report = build_report(make_record(expected, output))
    assert_report_shape(report)
    assert report["status"] == "conflict"
    assert report["difference_count"] == 4
    assert report["differences"] == [
        {
            "case_position": 1,
            "field_position": 1,
            "path": [0],
            "category": "value",
            "expected_type": "number",
            "reference_type": "number",
        },
        {
            "case_position": 1,
            "field_position": 2,
            "path": [],
            "category": "extra_field",
            "expected_type": "missing",
            "reference_type": "boolean",
        },
        {
            "case_position": 1,
            "field_position": 3,
            "path": [1],
            "category": "value",
            "expected_type": "number",
            "reference_type": "number",
        },
        {
            "case_position": 1,
            "field_position": 4,
            "path": [],
            "category": "type",
            "expected_type": "number",
            "reference_type": "string",
        },
    ]


def test_count_mismatch_and_execution_failure_mark_incomplete():
    two_inputs = [
        {"initial": {"x": 0}, "steps": [], "keys": ["x"]},
        {"initial": {"x": 0}, "steps": [], "keys": ["x"]},
    ]
    record = make_record({"x": 1}, {"x": 2}, inputs_override=two_inputs)
    report = build_report(record)
    assert_report_shape(report)
    assert report["status"] == "incomplete"
    assert report["case_count"] == 1
    assert report["difference_count"] == 1
    assert report["differences"] == [
        {
            "case_position": 0,
            "field_position": 0,
            "path": [],
            "category": "count",
            "expected_type": "array",
            "reference_type": "array",
        }
    ]

    outputs_more = make_record(
        {"x": 1},
        {"x": 2},
        outputs_override=[{"x": 1}, {"x": 2}],
    )
    report = build_report(outputs_more)
    assert report["status"] == "incomplete"
    assert report["differences"][0]["category"] == "count"

    failed_reason = "reference_invalid_SENTINEL"
    execution = build_report(
        make_record(
            {"x": 1},
            outputs_override={"failed": True, "reason": failed_reason},
        )
    )
    assert_report_shape(execution)
    assert execution["status"] == "incomplete"
    assert execution["case_count"] == 1
    assert execution["difference_count"] == 1
    assert execution["differences"] == [
        {
            "case_position": 0,
            "field_position": 0,
            "path": [],
            "category": "execution",
            "expected_type": "array",
            "reference_type": "object",
        }
    ]
    assert failed_reason not in json.dumps(execution)


def test_empty_lists_are_incomplete_not_agree():
    report = build_report({"inputs": [], "cases": [], "outputs": []})
    assert_report_shape(report)
    assert report == {
        "schema": "visual_conflict.v1",
        "status": "incomplete",
        "case_count": 0,
        "difference_count": 0,
        "truncated": False,
        "differences": [],
    }


def test_input_alignment_mismatch_skips_value_comparison():
    for record in (
        make_record(
            {"x": 1},
            {"x": 2},
            steps=[{"action": "click", "selector": "#go"}],
            input_steps=[{"action": "click", "selector": "#other"}],
        ),
        make_record(
            {"x": 1},
            {"x": 2},
            steps=[{"action": "click", "selector": "#go"}],
            input_steps=[],
        ),
        make_record({"x": 1}, {"x": 2}, keys=["y"]),
        make_record({"x": 1, "y": 2}, {"x": 1, "y": 2}, keys=["y", "x"]),
    ):
        report = build_report(record)
        assert_report_shape(report)
        assert report["status"] == "incomplete"
        assert report["difference_count"] == 1
        assert report["differences"] == [
            {
                "case_position": 1,
                "field_position": 0,
                "path": [],
                "category": "input_mismatch",
                "expected_type": "array",
                "reference_type": "array",
            }
        ]

    steps = [{"action": "click", "selector": "#go"}]
    record = {
        "inputs": [
            {"initial": {"x": 0}, "steps": steps, "keys": ["x"]},
            {"initial": {"x": 0}, "steps": steps, "keys": ["x"]},
        ],
        "cases": [
            {"name": "a", "steps": [{"action": "fill", "selector": "#go", "value": "1"}], "expected": {"x": 1}},
            {"name": "b", "steps": copy.deepcopy(steps), "expected": {"x": 1}},
        ],
        "outputs": [{"x": 9}, {"x": 2}],
    }
    report = build_report(record)
    assert_report_shape(report)
    assert report["status"] == "incomplete"
    assert report["difference_count"] == 2
    assert report["differences"][0] == {
        "case_position": 1,
        "field_position": 0,
        "path": [],
        "category": "input_mismatch",
        "expected_type": "array",
        "reference_type": "array",
    }
    assert report["differences"][1] == {
        "case_position": 2,
        "field_position": 1,
        "path": [],
        "category": "value",
        "expected_type": "number",
        "reference_type": "number",
    }


def test_truncation_large_array_and_stable_sorting():
    expected = {f"k{index:03d}": index for index in range(120)}
    output = {f"k{index:03d}": index + 1 for index in reversed(range(120))}
    record = make_record(expected, output)
    report = build_report(record)
    assert_report_shape(report)
    assert report["status"] == "conflict"
    assert report["difference_count"] == 120
    assert report["truncated"] is True
    assert len(report["differences"]) == 100
    assert [item["field_position"] for item in report["differences"]] == list(
        range(1, 101)
    )
    assert report == build_report(record)

    exact = make_record(
        {f"k{index:03d}": 0 for index in range(100)},
        {f"k{index:03d}": 1 for index in range(100)},
    )
    exact_report = build_report(exact)
    assert exact_report["difference_count"] == 100
    assert exact_report["truncated"] is False
    assert len(exact_report["differences"]) == 100

    large = build_report(
        make_record(
            {"arr": list(range(150))},
            {"arr": [value + 1 for value in range(150)]},
        )
    )
    assert_report_shape(large)
    assert large["status"] == "conflict"
    assert large["difference_count"] == 150
    assert large["truncated"] is True
    assert len(large["differences"]) == 100
    assert large["differences"][0]["path"] == [0]
    assert large["differences"][-1]["path"] == [99]


def test_input_not_mutated_and_report_is_stable():
    record = make_record(
        {"x": {"a": [1, 2], "b": "left"}, "y": 1},
        {"x": {"a": [1, 3], "b": "right"}, "y": "1"},
        snapshot_fields={
            "x": {"kind": "object"},
            "b": {"labels": {"left": "L", "right": "R"}},
        },
    )
    record["program"] = "input => input"
    record["artifact"]["html"] = "<script>secret</script>"
    snapshot = copy.deepcopy(record)
    first = build_report(record)
    second = build_report(record)
    assert record == snapshot
    assert first == second
    assert first is not second
    first["differences"].clear()
    assert build_report(record) == second


def test_sensitive_sentinels_never_echoed():
    sentinel_fields = "SENTINEL_FIELD_ALPHA"
    sentinel_value = "SENTINEL_VALUE_BETA"
    sentinel_label = "SENTINEL_LABEL_GAMMA"
    expected = {sentinel_fields: {sentinel_value: sentinel_value}}
    output = {sentinel_fields: {sentinel_value: "other"}}
    record = make_record(
        expected,
        output,
        snapshot_fields={
            sentinel_fields: {
                "kind": "object",
                "item_kind": sentinel_value,
                "labels": {sentinel_label: sentinel_value},
            }
        },
    )
    record["cases"][0]["name"] = sentinel_value
    record["inputs"][0]["initial"] = {sentinel_fields: sentinel_value}
    record["program"] = "function " + sentinel_value
    record["intent"] = {"goal": sentinel_value}
    record["slot"] = {"form": sentinel_value}
    record["controls"] = {sentinel_fields: sentinel_value}
    record["artifact"]["html"] = "<div>" + sentinel_value + "</div>"
    report = build_report(record)
    assert_report_shape(report)
    assert report["status"] == "conflict"
    encoded = json.dumps(report, ensure_ascii=False)
    for token in (
        sentinel_fields,
        sentinel_value,
        sentinel_label,
        "<div>",
        "function",
    ):
        assert token not in encoded


@pytest.mark.parametrize(
    "record",
    [
        None,
        [],
        "x",
        {},
        {"inputs": [], "cases": []},
        {"inputs": {}, "cases": [], "outputs": []},
        {"inputs": [], "cases": {}, "outputs": []},
        {"inputs": [None], "cases": [], "outputs": []},
        {"inputs": [{"steps": []}], "cases": [], "outputs": []},
        {"inputs": [{"steps": "x", "keys": []}], "cases": [], "outputs": []},
        {"inputs": [{"steps": [None], "keys": []}], "cases": [], "outputs": []},
        {"inputs": [{"steps": [{"selector": "#go"}], "keys": []}], "cases": [], "outputs": []},
        {"inputs": [{"steps": [{"action": 1, "selector": "#go"}], "keys": []}], "cases": [], "outputs": []},
        {"inputs": [{"steps": [{"action": "click"}], "keys": []}], "cases": [], "outputs": []},
        {"inputs": [{"steps": [{"action": "click", "selector": 1}], "keys": []}], "cases": [], "outputs": []},
        {"inputs": [{"steps": [{"action": "fill", "selector": "#go", "value": 1}], "keys": []}], "cases": [], "outputs": []},
        {"inputs": [{"steps": [], "keys": "x"}], "cases": [], "outputs": []},
        {"inputs": [{"steps": [], "keys": [1]}], "cases": [], "outputs": []},
        {"inputs": [], "cases": [None], "outputs": []},
        {"inputs": [], "cases": [{"steps": []}], "outputs": []},
        {"inputs": [], "cases": [{"expected": {}}], "outputs": []},
        {"inputs": [], "cases": [{"steps": "x", "expected": {}}], "outputs": []},
        {"inputs": [], "cases": [{"steps": [], "expected": []}], "outputs": []},
        {"inputs": [], "cases": [{"steps": [], "expected": {1: 2}}], "outputs": []},
        {"inputs": [], "cases": [{"steps": [], "expected": {}, "name": 1}], "outputs": []},
        {"inputs": [], "cases": [], "outputs": "x"},
        {"inputs": [], "cases": [], "outputs": {"failed": False}},
        {"inputs": [], "cases": [], "outputs": {"ok": True}},
        {"inputs": [], "cases": [], "outputs": {"failed": True, "reason": 1}},
        {"inputs": [], "cases": [], "outputs": [None]},
        {"inputs": [], "cases": [], "outputs": [{"x": float("nan")}]},
        {"inputs": [], "cases": [], "outputs": [{"x": float("inf")}]},
        {"inputs": [], "cases": [], "outputs": [{"x": (1, 2)}]},
        {"inputs": [], "cases": [], "outputs": [], "artifact": []},
        {"inputs": [], "cases": [], "outputs": [], "artifact": None},
        {"inputs": [], "cases": [], "outputs": [], "artifact": {"snapshot_fields": []}},
        {"inputs": [], "cases": [], "outputs": [], "artifact": {"snapshot_fields": {"x": []}}},
        {"inputs": [], "cases": [], "outputs": [], "artifact": {"snapshot_fields": {"x": {"kind": 1}}}},
        {"inputs": [], "cases": [], "outputs": [], "artifact": {"snapshot_fields": {"x": {"item_kind": 1}}}},
        {"inputs": [], "cases": [], "outputs": [], "artifact": {"snapshot_fields": {"x": {"nullable": 1}}}},
        {"inputs": [], "cases": [], "outputs": [], "artifact": {"snapshot_fields": {"x": {"labels": []}}}},
        {"inputs": [], "cases": [], "outputs": [], "artifact": {"snapshot_fields": {"x": {"labels": {"a": 1}}}}},
        {"inputs": [], "cases": [], "outputs": [], "artifact": {"snapshot_fields": {1: {}}}},
    ],
)
def test_build_report_rejects_invalid_structure(record):
    with pytest.raises(ValueError):
        build_report(record)


def test_cyclic_and_deep_structures_rejected_without_leak():
    secret = "CYCLE_SECRET"
    cyclic = {"inputs": [], "cases": [], "outputs": []}
    cyclic["inputs"] = [{"steps": [], "keys": []}]
    cyclic["cases"] = [{"name": secret, "steps": [], "expected": {}}]
    cyclic["outputs"] = [{}]
    cyclic["cases"][0]["expected"]["x"] = cyclic["cases"][0]["expected"]
    with pytest.raises(ValueError) as caught:
        build_report(cyclic)
    assert secret not in str(caught.value)

    deep = {"x": 1}
    for _ in range(300):
        deep = {"x": deep}
    with pytest.raises(ValueError):
        build_report(make_record(deep, deep))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "tools.visual_conflict_report", *args],
        cwd=BACKEND,
        capture_output=True,
        text=True,
    )


def test_cli_valid_agree_and_conflict(tmp_path):
    agree_path = tmp_path / "agree.json"
    write_json(agree_path, make_record({"x": 1}, {"x": 1.0}))
    completed = run_cli(str(agree_path))
    assert completed.returncode == 0, completed.stderr
    assert completed.stderr == ""
    report = json.loads(completed.stdout)
    assert_report_shape(report)
    assert report["status"] == "agree"

    conflict_path = tmp_path / "conflict.json"
    write_json(
        conflict_path,
        make_record({"x": 1, "y": "a"}, {"x": "1", "y": "b"}),
    )
    completed = run_cli(str(conflict_path))
    assert completed.returncode == 0
    report = json.loads(completed.stdout)
    assert_report_shape(report)
    assert report["status"] == "conflict"
    assert report["difference_count"] == 2
    assert str(tmp_path) not in completed.stdout


def test_cli_invalid_inputs_only_return_stable_code(tmp_path):
    sentinel = "CLI_SECRET_SENTINEL"
    bad_json_path = tmp_path / "bad.json"
    bad_json_path.write_text('{"inputs": [' + sentinel, encoding="utf-8")
    duplicate_path = tmp_path / "duplicate.json"
    duplicate_path.write_text(
        '{"inputs":[],"inputs":[],"cases":[],"outputs":[]}',
        encoding="utf-8",
    )
    nonfinite_path = tmp_path / "nan.json"
    nonfinite_path.write_text(
        '{"inputs":[],"cases":[],"outputs":[{"x":NaN}]}',
        encoding="utf-8",
    )
    invalid_structure_path = tmp_path / "structure.json"
    invalid_structure_path.write_text(
        '{"inputs":{},"cases":[],"outputs":[]}',
        encoding="utf-8",
    )
    oversized_path = tmp_path / "oversized.json"
    oversized_path.write_bytes(b" " * (MAX_FILE_BYTES + 1))

    for args in (
        (str(bad_json_path),),
        (str(duplicate_path),),
        (str(nonfinite_path),),
        (str(invalid_structure_path),),
        (str(tmp_path / "missing.json"),),
        (str(tmp_path),),
        (str(oversized_path),),
        (),
        (str(bad_json_path), str(duplicate_path)),
    ):
        completed = run_cli(*args)
        assert completed.returncode == 2
        assert completed.stderr == ""
        output = completed.stdout.strip()
        assert output
        assert sentinel not in completed.stdout + completed.stderr
        assert str(tmp_path) not in completed.stdout + completed.stderr
        assert "Traceback" not in completed.stdout + completed.stderr
        assert json.loads(output) == {"error": "invalid_input"}


def test_main_function_invalid_arguments_and_stdout(capsys):
    code = main([])
    captured = capsys.readouterr()
    assert code == 2
    assert json.loads(captured.out) == {"error": "invalid_input"}
    assert captured.err == ""
