"""W13-A 独立参考覆盖审计的行为测试。

所有夹具均为本机合成数据，不读真实学生、数据库、模型或正式题集，不执行生成代码。
"""

import asyncio
import copy
import json

import pytest

from app.services.visual_reference_coverage import (
    DIAGNOSTIC_CODES,
    MAX_CASES,
    MAX_CONFLICTS,
    REASONS,
    audit_reference_coverage,
    audit_reference_coverage_report,
)


def queue_fields(**overrides):
    fields = {
        "items": {
            "kind": "array",
            "item_kind": "number",
            "meaning": "当前队列元素，从队首到队尾",
        },
        "result": {
            "kind": "mixed",
            "nullable": True,
            "meaning": "最近一次操作的返回值",
            "result_scope": "last_operation",
        },
        "ok": {"kind": "boolean", "meaning": "本次操作是否成功"},
        "size": {"kind": "number", "meaning": "当前元素个数"},
    }
    fields.update(overrides)
    return fields


def stack_fields(item_kind="string", result=None, **overrides):
    default_result = {
        "kind": "mixed",
        "nullable": True,
        "meaning": "最近一次操作的返回值",
        "result_scope": "last_operation",
    }
    if item_kind == "string":
        default_result["text_data"] = True
    fields = {
        "items": {
            "kind": "array",
            "item_kind": item_kind,
            "meaning": "当前栈元素，从栈底到栈顶",
        },
        "result": result if result is not None else default_result,
        "ok": {"kind": "boolean", "meaning": "本次操作是否成功"},
        "size": {"kind": "number", "meaning": "当前元素个数"},
    }
    fields.update(overrides)
    return fields


def queue_initial():
    return {"items": [], "result": None, "ok": True, "size": 0}


def discovery_controls(
    *,
    push_id="enq",
    pop_id="deq",
    reset_id="reset",
    input_id="val",
    push_label="入队",
    pop_label="出队",
    reset_label="复位",
    input_label="输入元素",
    input_value="1",
    omit_input_value=False,
):
    input_control = {
        "tag": "INPUT",
        "id": input_id,
        "disabled": False,
        "label": input_label,
    }
    if not omit_input_value:
        input_control["value"] = input_value
    return [
        input_control,
        {
            "tag": "BUTTON",
            "id": push_id,
            "disabled": False,
            "label": push_label,
            "value": "",
        },
        {
            "tag": "BUTTON",
            "id": pop_id,
            "disabled": False,
            "label": pop_label,
            "value": "",
        },
        {
            "tag": "BUTTON",
            "id": reset_id,
            "disabled": False,
            "label": reset_label,
            "value": "",
        },
    ]


def run_audit(fields, initial, controls, cases, instruction="队列实验", slot=None):
    if slot is None:
        slot = {"state_schema": "custom.v1", "form": "交互实验"}
    return audit_reference_coverage(
        instruction=instruction,
        slot=slot,
        initial=initial,
        controls=controls,
        cases=cases,
        snapshot_fields=fields,
    )


def test_real_discovery_queue_fifo_continuous_operations_and_assertions():
    controls = discovery_controls(
        push_id="addBtn",
        pop_id="popBtn",
        reset_id="resetBtn",
        input_id="valueInput",
        push_label="入队",
        pop_label="出队",
        reset_label="复位实验",
        input_value="0",
    )
    # 与 frontend/tools/visual-check.mjs 发现结构一致的字段集合
    assert [control["tag"] for control in controls] == [
        "INPUT",
        "BUTTON",
        "BUTTON",
        "BUTTON",
    ]
    assert set(controls[0]) == {"tag", "id", "disabled", "label", "value"}
    case = {
        "name": "队列连续操作",
        "steps": [
            {"action": "fill", "selector": "#valueInput", "value": "5"},
            {
                "action": "click",
                "selector": "#addBtn",
                "expected": {
                    "items": [5],
                    "result": None,
                    "ok": True,
                    "size": 1,
                },
            },
            {"action": "fill", "selector": "#valueInput", "value": "7"},
            {
                "action": "click",
                "selector": "#addBtn",
                "expected": {
                    "items": [5, 7],
                    "result": None,
                    "ok": True,
                    "size": 2,
                },
            },
            {
                "action": "click",
                "selector": "#popBtn",
                "expected": {
                    "items": [7],
                    "result": 5,
                    "ok": True,
                    "size": 1,
                },
            },
            {
                "action": "click",
                "selector": "#popBtn",
                "expected": {
                    "items": [],
                    "result": 7,
                    "ok": True,
                    "size": 0,
                },
            },
            {
                "action": "click",
                "selector": "#popBtn",
                "expected": {
                    "items": [],
                    "result": None,
                    "ok": False,
                    "size": 0,
                },
            },
        ],
        "expected": {
            "items": [],
            "result": None,
            "ok": False,
            "size": 0,
        },
    }
    snapshot = copy.deepcopy((controls, case))
    result = run_audit(queue_fields(), queue_initial(), controls, [case])
    assert result == {"status": "verified", "checked_count": 1, "conflicts": []}
    assert (controls, case) == snapshot


def test_stack_lifo_empty_reset_restore_and_nonempty_initial():
    fields = stack_fields(
        isEmpty={"kind": "boolean", "meaning": "当前是否为空"},
    )
    controls = discovery_controls(
        push_id="pushBtn",
        pop_id="popBtn",
        reset_id="resetBtn",
        input_id="itemInput",
        push_label="入栈",
        pop_label="出栈",
        reset_label="复位实验",
        input_label="输入元素",
        input_value="顶",
    )
    initial = {
        "items": ["底", "中"],
        "result": None,
        "ok": True,
        "size": 2,
        "isEmpty": False,
    }
    case = {
        "name": "栈初态、空取、复位与恢复",
        "restoreAfter": 1,
        "steps": [
            {
                "action": "click",
                "selector": "#popBtn",
                "expected": {
                    "items": ["底"],
                    "result": "中",
                    "ok": True,
                    "size": 1,
                    "isEmpty": False,
                },
            },
            {
                "action": "click",
                "selector": "#popBtn",
                "expected": {
                    "items": [],
                    "result": "底",
                    "ok": True,
                    "size": 0,
                    "isEmpty": True,
                },
            },
            {
                "action": "click",
                "selector": "#pushBtn",
                "expected": {
                    "items": ["顶"],
                    "result": None,
                    "ok": True,
                    "size": 1,
                    "isEmpty": False,
                },
            },
            {
                "action": "click",
                "selector": "#resetBtn",
                "expected": {
                    "items": ["底", "中"],
                    "result": None,
                    "ok": True,
                    "size": 2,
                    "isEmpty": False,
                },
            },
            {
                "action": "click",
                "selector": "#popBtn",
                "expected": {
                    "items": ["底"],
                    "result": "中",
                    "ok": True,
                    "size": 1,
                    "isEmpty": False,
                },
            },
        ],
        "expected": {
            "items": ["底"],
            "result": "中",
            "ok": True,
            "size": 1,
            "isEmpty": False,
        },
    }
    result = run_audit(fields, initial, controls, [case], instruction="栈实验")
    assert result == {"status": "verified", "checked_count": 1, "conflicts": []}


def test_projected_snapshot_fields_and_control_label_aliases():
    fields = {
        "contents": {"kind": "array", "item_kind": "number"},
        "lastOut": {
            "kind": "mixed",
            "nullable": True,
            "result_scope": "last_operation",
        },
        "succeeded": {"kind": "boolean"},
        "length": {"kind": "number"},
    }
    controls = [
        {
            "tag": "INPUT",
            "id": "inbox",
            "disabled": False,
            "label": "待入队元素",
            "value": "3",
        },
        {
            "tag": "BUTTON",
            "id": "b1",
            "disabled": False,
            "label": "元素入队",
            "value": "",
        },
        {
            "tag": "BUTTON",
            "id": "b2",
            "disabled": False,
            "label": "取出队首",
            "value": "",
        },
        {
            "tag": "BUTTON",
            "id": "b3",
            "disabled": False,
            "label": "初始化实验",
            "value": "",
        },
    ]
    initial = {"contents": [], "lastOut": None, "succeeded": True, "length": 0}
    case = {
        "name": "投影字段与别名",
        "steps": [
            {"action": "fill", "selector": "#inbox", "value": "3"},
            {
                "action": "click",
                "selector": "#b1",
                "expected": {
                    "contents": [3],
                    "lastOut": None,
                    "succeeded": True,
                    "length": 1,
                },
            },
            {
                "action": "click",
                "selector": "#b2",
                "expected": {
                    "contents": [],
                    "lastOut": 3,
                    "succeeded": True,
                    "length": 0,
                },
            },
            {
                "action": "click",
                "selector": "#b3",
                "expected": {
                    "contents": [],
                    "lastOut": None,
                    "succeeded": True,
                    "length": 0,
                },
            },
        ],
        "expected": {
            "contents": [],
            "lastOut": None,
            "succeeded": True,
            "length": 0,
        },
    }
    result = run_audit(fields, initial, controls, [case], instruction="交互实验")
    assert result == {"status": "verified", "checked_count": 1, "conflicts": []}


def test_empty_result_enum_alias_and_wrong_null_expectation():
    fields = stack_fields(
        result={
            "kind": "mixed",
            "nullable": False,
            "meaning": "最近一次操作返回值",
            "result_scope": "last_operation",
            "labels": {"empty": "空栈，无元素"},
        }
    )
    controls = discovery_controls(push_label="入栈", pop_label="出栈")
    initial = {"items": [], "result": "empty", "ok": True, "size": 0}
    good = {
        "name": "空取映射枚举",
        "steps": [
            {
                "action": "click",
                "selector": "#deq",
                "expected": {
                    "items": [],
                    "result": "empty",
                    "ok": False,
                    "size": 0,
                },
            }
        ],
        "expected": {
            "items": [],
            "result": "empty",
            "ok": False,
            "size": 0,
        },
    }
    bad = {
        "name": "误把空值当 null",
        "steps": [
            {
                "action": "click",
                "selector": "#deq",
                "expected": {"result": None},
            }
        ],
        "expected": {"result": None},
    }
    result = run_audit(fields, initial, controls, [good, bad], instruction="栈实验")
    assert result == {
        "status": "conflict",
        "checked_count": 2,
        "conflicts": [
            {"case_index": 2, "step_index": 1, "reason": "type_mismatch"},
            {"case_index": 2, "step_index": None, "reason": "type_mismatch"},
        ],
    }


def test_same_operations_different_expected_flags_only_wrong_expectation():
    fields = queue_fields()
    controls = discovery_controls()
    initial = {"items": [1, 2], "result": None, "ok": True, "size": 2}
    cases = [
        {
            "name": "FIFO 正确",
            "steps": [{"action": "click", "selector": "#deq"}],
            "expected": {"items": [2], "result": 1, "ok": True, "size": 1},
        },
        {
            "name": "按后进先出误写",
            "steps": [{"action": "click", "selector": "#deq"}],
            "expected": {"items": [1], "result": 2, "ok": True, "size": 1},
        },
    ]
    snapshot = copy.deepcopy(cases)
    result = run_audit(fields, initial, controls, cases)
    assert result == {
        "status": "conflict",
        "checked_count": 2,
        "conflicts": [
            {"case_index": 2, "step_index": None, "reason": "value_mismatch"}
        ],
    }
    assert cases == snapshot


def test_artifact_observations_are_never_used_as_truth():
    fields = queue_fields()
    controls = discovery_controls()
    initial = queue_initial()
    steps = [
        {"action": "fill", "selector": "#val", "value": "4"},
        {"action": "click", "selector": "#enq"},
    ]
    # 预期错误而制品可能正确：制品观测不参与裁决，仍按独立语义标冲突。
    expected_wrong = {
        "name": "预期错误",
        "steps": copy.deepcopy(steps),
        "observed": {"items": [5], "result": None},
        "expected": {"items": [5], "result": None, "ok": True, "size": 1},
    }
    # 制品错误而预期正确：本模块只核验断言一致性，不推断制品已正确。
    expected_right_artifact_wrong = {
        "name": "预期正确",
        "steps": copy.deepcopy(steps),
        "observed": {"items": [9]},
        "after": {"items": [9]},
        "expected": {"items": [4], "result": None, "ok": True, "size": 1},
    }
    # 两边均错：仍以独立参考判断预期冲突。
    both_wrong = {
        "name": "两边均错",
        "steps": copy.deepcopy(steps),
        "observed": {"items": [8]},
        "expected": {"items": [9], "result": None, "ok": True, "size": 1},
    }
    wrong = run_audit(fields, initial, controls, [expected_wrong, both_wrong])
    assert wrong == {
        "status": "conflict",
        "checked_count": 2,
        "conflicts": [
            {"case_index": 1, "step_index": None, "reason": "value_mismatch"},
            {"case_index": 2, "step_index": None, "reason": "value_mismatch"},
        ],
    }
    right = run_audit(fields, initial, controls, [expected_right_artifact_wrong])
    assert right == {"status": "verified", "checked_count": 1, "conflicts": []}


def test_type_mixing_numeric_equality_and_empty_null_conflicts():
    fields = queue_fields()
    controls = discovery_controls()
    initial = queue_initial()
    steps = [
        {"action": "fill", "selector": "#val", "value": "1"},
        {"action": "click", "selector": "#enq"},
        {"action": "click", "selector": "#deq"},
    ]
    typed = {
        "name": "类型混同",
        "steps": copy.deepcopy(steps),
        "expected": {"items": [], "result": "1", "ok": 1, "size": "0"},
    }
    assert run_audit(fields, initial, controls, [typed]) == {
        "status": "conflict",
        "checked_count": 1,
        "conflicts": [
            {"case_index": 1, "step_index": None, "reason": "type_mismatch"}
        ],
    }
    equivalent = {
        "name": "数值等价",
        "steps": copy.deepcopy(steps),
        "expected": {"items": [], "result": 1.0, "ok": True, "size": 0.0},
    }
    assert run_audit(fields, initial, controls, [equivalent]) == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
    }
    empty = {
        "name": "空取预期错误",
        "steps": [{"action": "click", "selector": "#deq"}],
        "expected": {"items": [], "result": 0, "ok": True, "size": 0},
    }
    assert run_audit(fields, initial, controls, [empty]) == {
        "status": "conflict",
        "checked_count": 1,
        "conflicts": [
            {"case_index": 1, "step_index": None, "reason": "type_mismatch"},
            {"case_index": 1, "step_index": None, "reason": "value_mismatch"},
        ],
    }


def test_missing_initial_result_degrades_only_reset_assertion():
    fields = queue_fields()
    controls = discovery_controls()
    initial = {"items": [], "ok": True}
    cases = [
        {
            "name": "入出队可独立推出返回值",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "2"},
                {"action": "click", "selector": "#enq"},
                {"action": "click", "selector": "#deq"},
            ],
            "expected": {"items": [], "result": 2, "ok": True, "size": 0},
        },
        {
            "name": "复位返回值依赖初态",
            "steps": [{"action": "click", "selector": "#reset"}],
            "expected": {"result": None},
        },
    ]
    assert run_audit(fields, initial, controls, cases) == {
        "status": "partial",
        "checked_count": 1,
        "conflicts": [],
    }


def test_missing_input_value_makes_push_unverifiable():
    controls = discovery_controls(omit_input_value=True)
    case = {
        "name": "无初值入队",
        "steps": [{"action": "click", "selector": "#enq"}],
        "expected": {"items": [1]},
    }
    assert run_audit(queue_fields(), queue_initial(), controls, [case]) == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }


def test_unrecognized_step_field_control_and_selector_are_partial():
    fields = queue_fields(
        phase={"kind": "string", "meaning": "当前阶段", "labels": {"ok": "成功"}}
    )
    controls = discovery_controls() + [
        {
            "tag": "BUTTON",
            "id": "go",
            "disabled": False,
            "label": "执行一次操作",
            "value": "",
        }
    ]
    initial = dict(queue_initial(), phase="ok")
    cases = [
        {
            "name": "完整",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "1"},
                {"action": "click", "selector": "#enq"},
            ],
            "expected": {"items": [1], "result": None, "ok": True, "size": 1},
        },
        {
            "name": "advance",
            "steps": [{"action": "advance", "selector": "#enq"}],
            "expected": {"items": [1]},
        },
        {
            "name": "未建模字段",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "1"},
                {"action": "click", "selector": "#enq"},
            ],
            "expected": {"items": [1], "phase": "ok"},
        },
        {
            "name": "类选择器无法对应发现项",
            "steps": [{"action": "click", "selector": ".enq"}],
            "expected": {"items": []},
        },
        {
            "name": "无法识别的控件",
            "steps": [{"action": "click", "selector": "#go"}],
            "expected": {"items": []},
        },
        {
            "name": "缺失选择器",
            "steps": [{"action": "click", "selector": "#missing"}],
            "expected": {"items": []},
        },
    ]
    assert run_audit(fields, initial, controls, cases) == {
        "status": "partial",
        "checked_count": 1,
        "conflicts": [],
    }


def test_cases_start_from_initial_state_independently():
    fields = queue_fields()
    controls = discovery_controls()
    cases = [
        {
            "name": "首例留下元素",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "9"},
                {"action": "click", "selector": "#enq"},
            ],
            "expected": {"items": [9]},
        },
        {
            "name": "次例独立空取",
            "steps": [{"action": "click", "selector": "#deq"}],
            "expected": {"items": [], "result": None, "ok": False, "size": 0},
        },
        {
            "name": "误接上例终态",
            "steps": [{"action": "click", "selector": "#deq"}],
            "expected": {"items": [], "result": 9, "ok": True, "size": 0},
        },
    ]
    result = run_audit(fields, queue_initial(), controls, cases)
    assert result["status"] == "conflict"
    assert result["checked_count"] == 3
    assert {(c["case_index"], c["step_index"], c["reason"]) for c in result["conflicts"]} == {
        (3, None, "type_mismatch"),
        (3, None, "value_mismatch"),
    }


def test_bounded_variant_requires_explicit_capacity_conditions():
    fields = queue_fields(
        capacity={"kind": "number", "meaning": "队列最大容量"},
    )
    controls = discovery_controls()
    initial = {
        "items": [],
        "result": None,
        "ok": True,
        "size": 0,
        "capacity": 2,
    }
    case = {
        "name": "有界队列",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {
                "action": "click",
                "selector": "#enq",
                "expected": {
                    "items": [1],
                    "ok": True,
                    "size": 1,
                    "result": None,
                },
            },
            {"action": "fill", "selector": "#val", "value": "2"},
            {"action": "click", "selector": "#enq"},
            {"action": "fill", "selector": "#val", "value": "3"},
            {
                "action": "click",
                "selector": "#enq",
                "expected": {
                    "items": [1, 2],
                    "ok": False,
                    "size": 2,
                    "result": None,
                },
            },
            {
                "action": "click",
                "selector": "#deq",
                "expected": {
                    "items": [2],
                    "ok": True,
                    "size": 1,
                    "result": 1,
                },
            },
        ],
        "expected": {
            "items": [2],
            "ok": True,
            "size": 1,
            "result": 1,
        },
    }
    bounded_slot = {"state_schema": "custom.v1", "form": "有界队列"}
    verified = run_audit(fields, initial, controls, [case], slot=bounded_slot)
    assert verified == {"status": "verified", "checked_count": 1, "conflicts": []}

    missing = copy.deepcopy(initial)
    missing.pop("capacity")
    assert run_audit(fields, missing, controls, [case], slot=bounded_slot) == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
    }
    assert run_audit(queue_fields(), queue_initial(), controls, [case], slot=bounded_slot) == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
    }
    too_small = dict(initial, items=[1, 2], capacity=1, size=2)
    assert run_audit(fields, too_small, controls, [case]) == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
    }
    float_capacity = dict(initial, capacity=2.0)
    assert run_audit(fields, float_capacity, controls, [case]) == {
        "status": "unsupported",
        "checked_count": 0,
        "conflicts": [],
    }


def test_variants_without_unambiguous_contract_are_unsupported():
    fields = queue_fields()
    controls = discovery_controls()
    case = {
        "name": "单步入队",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#enq"},
        ],
        "expected": {"items": [1]},
    }
    for instruction in ("循环队列实验", "双端队列实验"):
        assert run_audit(
            fields, queue_initial(), controls, [case], instruction=instruction
        ) == {"status": "unsupported", "checked_count": 0, "conflicts": []}
    assert run_audit(
        fields,
        queue_initial(),
        controls,
        [case],
        slot={"state_schema": "shared.stack.v1", "form": "共享栈"},
    ) == {"status": "unsupported", "checked_count": 0, "conflicts": []}

    two_stack_fields = {
        "front": {"kind": "array", "item_kind": "number", "meaning": "队首"},
        "back": {"kind": "array", "item_kind": "number", "meaning": "队尾"},
        "front_size": {"kind": "number", "meaning": "队首容量"},
        "back_size": {"kind": "number", "meaning": "队尾容量"},
    }
    two_stack_initial = {
        "front": [],
        "back": [],
        "front_size": 0,
        "back_size": 0,
    }
    assert run_audit(
        two_stack_fields,
        two_stack_initial,
        controls,
        [case],
        instruction="双栈实现队列",
    ) == {"status": "unsupported", "checked_count": 0, "conflicts": []}

    index_fields = stack_fields(
        top_index={"kind": "number", "meaning": "栈顶下标"},
    )
    index_initial = {
        "items": [],
        "result": None,
        "ok": True,
        "size": 0,
        "top_index": -1,
    }
    stack_controls = discovery_controls(
        push_label="入栈", pop_label="出栈", input_value="1"
    )
    stack_case = {
        "name": "入栈",
        "steps": [{"action": "click", "selector": "#enq"}],
        "expected": {"items": [1]},
    }
    assert run_audit(
        index_fields, index_initial, stack_controls, [stack_case], instruction="栈实验"
    ) == {"status": "unsupported", "checked_count": 0, "conflicts": []}

    plain_fields = {
        "items": {
            "kind": "array",
            "item_kind": "number",
            "meaning": "当前序列",
        },
        "result": {
            "kind": "mixed",
            "nullable": True,
            "result_scope": "last_operation",
        },
    }
    plain_initial = {"items": [], "result": None}
    plain_controls = [
        {
            "tag": "INPUT",
            "id": "in1",
            "disabled": False,
            "label": "输入",
            "value": "1",
        },
        {
            "tag": "BUTTON",
            "id": "b1",
            "disabled": False,
            "label": "添加",
            "value": "",
        },
        {
            "tag": "BUTTON",
            "id": "b2",
            "disabled": False,
            "label": "移除",
            "value": "",
        },
    ]
    ambiguous_case = {
        "name": "结构类型歧义",
        "steps": [
            {"action": "fill", "selector": "#in1", "value": "1"},
            {"action": "click", "selector": "#b1"},
        ],
        "expected": {"items": [1]},
    }
    assert run_audit(
        plain_fields,
        plain_initial,
        plain_controls,
        [ambiguous_case],
        instruction="栈和队列对比实验",
    ) == {"status": "unsupported", "checked_count": 0, "conflicts": []}


def test_complexity_caps_bound_conflicts_cases_and_values():
    fields = queue_fields()
    controls = discovery_controls()
    initial = queue_initial()
    wrong_cases = [
        {
            "name": f"错误{i}",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "1"},
                {"action": "click", "selector": "#enq"},
            ],
            "expected": {"items": [2]},
        }
        for i in range(40)
    ]
    result = run_audit(fields, initial, controls, wrong_cases)
    assert result["status"] == "conflict"
    assert result["checked_count"] == 40
    assert len(result["conflicts"]) == MAX_CONFLICTS == 32
    assert all(
        set(conflict) == {"case_index", "step_index", "reason"}
        for conflict in result["conflicts"]
    )

    good_cases = [
        {
            "name": f"正确{i}",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "1"},
                {"action": "click", "selector": "#enq"},
            ],
            "expected": {"items": [1]},
        }
        for i in range(MAX_CASES + 6)
    ]
    assert run_audit(fields, initial, controls, good_cases) == {
        "status": "partial",
        "checked_count": MAX_CASES,
        "conflicts": [],
    }

    huge = {
        "name": "超限断言",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#enq"},
        ],
        "expected": {"items": list(range(300))},
    }
    assert run_audit(fields, initial, controls, [huge]) == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }

    long_value = {
        "name": "超长输入",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1" * 2000},
            {"action": "click", "selector": "#enq"},
        ],
        "expected": {"items": [1]},
    }
    assert run_audit(fields, initial, controls, [long_value]) == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }


def test_output_is_redacted_and_inputs_are_not_mutated():
    sentinel = "私有哨兵-LEAK-9f3c"
    fields = queue_fields(
        extra={
            "kind": "string",
            "meaning": f"当前阶段{sentinel}",
            "labels": {"a": sentinel},
        }
    )
    controls = discovery_controls(input_label=f"输入元素{sentinel}")
    initial = {
        "items": [1],
        "result": None,
        "ok": True,
        "size": 1,
        "extra": "a",
    }
    cases = [
        {
            "name": "冲突与脱敏",
            "steps": [
                {
                    "action": "click",
                    "selector": "#deq",
                    "expected": {"items": [], "result": 2},
                }
            ],
            "expected": {"items": [], "result": 2, "ok": True, "size": 0},
            "note": sentinel,
        }
    ]
    snapshot = copy.deepcopy((fields, controls, initial, cases))
    result = run_audit(
        fields,
        initial,
        controls,
        cases,
        instruction=f"队列实验 {sentinel}",
    )
    assert (fields, controls, initial, cases) == snapshot
    assert set(result) == {"status", "checked_count", "conflicts"}
    assert result["status"] == "conflict"
    assert result["checked_count"] == 1
    assert result["conflicts"] == [
        {"case_index": 1, "step_index": 1, "reason": "value_mismatch"},
        {"case_index": 1, "step_index": None, "reason": "value_mismatch"},
    ]
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
    assert sentinel not in encoded
    for conflict in result["conflicts"]:
        assert set(conflict) == {"case_index", "step_index", "reason"}
        assert conflict["reason"] in REASONS
        assert type(conflict["case_index"]) is int and conflict["case_index"] >= 1


def test_reset_and_restore_input_ambiguity_degrades_to_partial():
    fields = queue_fields()
    controls = discovery_controls(input_value="1")
    initial = queue_initial()
    ambiguous_reset = {
        "name": "复位后未重填",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "2"},
            {"action": "click", "selector": "#enq"},
            {"action": "click", "selector": "#reset"},
            {"action": "click", "selector": "#enq", "expected": {"items": [1]}},
        ],
        "expected": {"items": [1]},
    }
    assert run_audit(fields, initial, controls, [ambiguous_reset]) == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }
    refilled = copy.deepcopy(ambiguous_reset)
    refilled["steps"].insert(3, {"action": "fill", "selector": "#val", "value": "3"})
    refilled["steps"][4]["expected"] = {"items": [3]}
    refilled["expected"] = {"items": [3]}
    assert run_audit(fields, initial, controls, [refilled]) == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
    }

    ambiguous_restore = {
        "name": "恢复后未重填",
        "restoreAfter": 2,
        "steps": [
            {"action": "fill", "selector": "#val", "value": "2"},
            {"action": "click", "selector": "#enq", "expected": {"items": [2]}},
            {"action": "click", "selector": "#enq", "expected": {"items": [2, 2]}},
        ],
        "expected": {"items": [2, 2]},
    }
    assert run_audit(fields, initial, controls, [ambiguous_restore]) == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }
    restore_same = {
        "name": "恢复后输入同初值",
        "restoreAfter": 2,
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#enq", "expected": {"items": [1]}},
            {"action": "click", "selector": "#enq", "expected": {"items": [1, 1]}},
        ],
        "expected": {"items": [1, 1]},
    }
    assert run_audit(fields, initial, controls, [restore_same]) == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
    }


def test_incomplete_contracts_return_unsupported_and_bad_cases_partial():
    fields = queue_fields()
    controls = discovery_controls()
    initial = queue_initial()
    case = {
        "name": "单步",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#enq"},
        ],
        "expected": {"items": [1]},
    }
    base = dict(
        instruction="队列实验",
        slot={"state_schema": "custom.v1"},
        initial=initial,
        controls=controls,
        cases=[case],
        snapshot_fields=fields,
    )
    unsupported = [
        dict(base, cases=[]),
        dict(base, cases="x"),
        dict(base, snapshot_fields=None),
        dict(
            base,
            snapshot_fields={
                "items": {
                    "kind": "array",
                    "item_kind": "object",
                    "meaning": "当前队列元素",
                }
            },
        ),
        dict(base, initial={}),
        dict(base, initial=dict(initial, items=[True])),
        dict(base, initial=dict(initial, items=[None])),
        dict(base, controls="bad"),
        dict(base, slot="bad"),
    ]
    for kwargs in unsupported:
        assert audit_reference_coverage(**kwargs) == {
            "status": "unsupported",
            "checked_count": 0,
            "conflicts": [],
        }
    inconsistent_case = {
        "name": "不一致初值",
        "steps": [{"action": "click", "selector": "#enq"}],
        "expected": {"items": [1], "size": 1},
    }
    assert audit_reference_coverage(
        **dict(
            base,
            initial=dict(initial, size=5),
            cases=[inconsistent_case],
        )
    ) == {"status": "partial", "checked_count": 0, "conflicts": []}

    malformed = audit_reference_coverage(
        instruction="队列实验",
        slot={"state_schema": "custom.v1"},
        initial=initial,
        controls=controls,
        cases=[None],
        snapshot_fields=fields,
    )
    assert malformed == {"status": "partial", "checked_count": 0, "conflicts": []}

    fill_only = {
        "name": "仅填写",
        "steps": [{"action": "fill", "selector": "#val", "value": "1"}],
        "expected": {"items": []},
    }
    assert run_audit(fields, initial, controls, [fill_only]) == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }


def test_ambiguous_roles_controls_duplicate_ids_and_inputs_are_not_guessed():
    fields = queue_fields(
        lastValue={
            "kind": "mixed",
            "nullable": True,
            "meaning": "最近一次操作返回值",
        }
    )
    controls = discovery_controls()
    initial = {
        "items": [],
        "result": None,
        "lastValue": None,
        "ok": True,
        "size": 0,
    }
    dual_result = {
        "name": "两个结果字段",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#enq"},
            {"action": "click", "selector": "#deq"},
        ],
        "expected": {"items": [], "result": 1, "lastValue": 2},
    }
    assert run_audit(fields, initial, controls, [dual_result]) == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }

    ambiguous_control = discovery_controls(push_label="入队或出队")
    push_case = {
        "name": "控件歧义",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#enq"},
        ],
        "expected": {"items": [1]},
    }
    assert run_audit(queue_fields(), queue_initial(), ambiguous_control, [push_case]) == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }

    duplicate_controls = discovery_controls() + [
        {
            "tag": "BUTTON",
            "id": "enq",
            "disabled": False,
            "label": "再次入队",
            "value": "",
        }
    ]
    assert run_audit(queue_fields(), queue_initial(), duplicate_controls, [push_case]) == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }

    two_inputs = [
        {"tag": "INPUT", "id": "a", "disabled": False, "label": "", "value": "1"},
        {"tag": "INPUT", "id": "b", "disabled": False, "label": "", "value": "2"},
        {"tag": "BUTTON", "id": "enq", "disabled": False, "label": "入队", "value": ""},
        {"tag": "BUTTON", "id": "deq", "disabled": False, "label": "出队", "value": ""},
    ]
    pop_case = {
        "name": "仅出队",
        "steps": [{"action": "click", "selector": "#deq"}],
        "expected": {"items": [], "result": None, "ok": False, "size": 0},
    }
    assert run_audit(
        queue_fields(), queue_initial(), two_inputs, [push_case, pop_case]
    ) == {"status": "partial", "checked_count": 1, "conflicts": []}

    empty_label_fields = stack_fields(
        result={
            "kind": "mixed",
            "nullable": False,
            "meaning": "最近一次操作返回值",
            "result_scope": "last_operation",
            "labels": {"a": "空", "b": "空结构"},
        }
    )
    empty_label_initial = {"items": [], "result": "a", "ok": True, "size": 0}
    empty_label_case = {
        "name": "空值别名歧义",
        "steps": [{"action": "click", "selector": "#deq"}],
        "expected": {"items": [], "result": "a"},
    }
    stack_controls = discovery_controls(push_label="入栈", pop_label="出栈")
    assert run_audit(
        empty_label_fields,
        empty_label_initial,
        stack_controls,
        [empty_label_case],
        instruction="栈实验",
    ) == {"status": "partial", "checked_count": 0, "conflicts": []}


def test_wrong_side_controls_are_not_misclassified_and_descriptive_labels_remain_valid():
    fields = queue_fields()
    initial = queue_initial()
    input_control = {
        "tag": "INPUT",
        "id": "val",
        "disabled": False,
        "label": "输入元素",
        "value": "1",
    }
    good_controls = [
        input_control,
        {
            "tag": "BUTTON",
            "id": "enq",
            "disabled": False,
            "label": "入队并展示队首",
            "value": "",
        },
        {
            "tag": "BUTTON",
            "id": "deq",
            "disabled": False,
            "label": "出队并展示队尾",
            "value": "",
        },
    ]
    good_case = {
        "name": "描述性标签",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "6"},
            {
                "action": "click",
                "selector": "#enq",
                "expected": {
                    "items": [6],
                    "result": None,
                    "ok": True,
                    "size": 1,
                },
            },
            {
                "action": "click",
                "selector": "#deq",
                "expected": {
                    "items": [],
                    "result": 6,
                    "ok": True,
                    "size": 0,
                },
            },
        ],
        "expected": {
            "items": [],
            "result": 6,
            "ok": True,
            "size": 0,
        },
    }
    assert run_audit(fields, initial, good_controls, [good_case]) == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
    }

    bad_controls = [
        input_control,
        {
            "tag": "BUTTON",
            "id": "push_front",
            "disabled": False,
            "label": "队首入队",
            "value": "",
        },
        {
            "tag": "BUTTON",
            "id": "pop_back",
            "disabled": False,
            "label": "删除队尾",
            "value": "",
        },
    ]
    push_case = {
        "name": "反向入队",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#push_front"},
        ],
        "expected": {"items": [1]},
    }
    pop_case = {
        "name": "反向出队",
        "steps": [{"action": "click", "selector": "#pop_back"}],
        "expected": {"items": []},
    }
    assert run_audit(fields, initial, bad_controls, [push_case, pop_case]) == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }

    stack_controls = [
        {
            "tag": "INPUT",
            "id": "val",
            "disabled": False,
            "label": "输入元素",
            "value": "1",
        },
        {
            "tag": "BUTTON",
            "id": "pb",
            "disabled": False,
            "label": "从栈底弹出",
            "value": "",
        },
        {
            "tag": "BUTTON",
            "id": "ps",
            "disabled": False,
            "label": "入栈并展示栈底",
            "value": "",
        },
    ]
    stack = stack_fields(item_kind="number")
    stack_initial = {"items": [], "result": None, "ok": True, "size": 0}
    stack_good = {
        "name": "栈描述性标签",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "5"},
            {
                "action": "click",
                "selector": "#ps",
                "expected": {
                    "items": [5],
                    "result": None,
                    "ok": True,
                    "size": 1,
                },
            },
        ],
        "expected": {
            "items": [5],
            "result": None,
            "ok": True,
            "size": 1,
        },
    }
    assert run_audit(stack, stack_initial, stack_controls, [stack_good], instruction="栈实验") == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
    }
    stack_bad = {
        "name": "栈底弹出",
        "steps": [{"action": "click", "selector": "#pb"}],
        "expected": {"items": []},
    }
    assert run_audit(stack, stack_initial, stack_controls, [stack_bad], instruction="栈实验") == {
        "status": "partial",
        "checked_count": 0,
        "conflicts": [],
    }


def test_operation_aliases_and_fifo_lifo_opposite_ends():
    controls = [
        {
            "tag": "INPUT",
            "id": "in_q",
            "disabled": False,
            "label": "输入元素",
            "value": "4",
        },
        {
            "tag": "BUTTON",
            "id": "b_add",
            "disabled": False,
            "label": "追加到队尾",
            "value": "",
        },
        {
            "tag": "BUTTON",
            "id": "b_rem",
            "disabled": False,
            "label": "移除队首",
            "value": "",
        },
        {
            "tag": "BUTTON",
            "id": "b_clear",
            "disabled": False,
            "label": "重置实验",
            "value": "",
        },
    ]
    alias_case = {
        "name": "别名操作",
        "steps": [
            {"action": "fill", "selector": "#in_q", "value": "4"},
            {
                "action": "click",
                "selector": "#b_add",
                "expected": {
                    "items": [4],
                    "result": None,
                    "ok": True,
                    "size": 1,
                },
            },
            {
                "action": "click",
                "selector": "#b_rem",
                "expected": {
                    "items": [],
                    "result": 4,
                    "ok": True,
                    "size": 0,
                },
            },
            {
                "action": "click",
                "selector": "#b_clear",
                "expected": {
                    "items": [],
                    "result": None,
                    "ok": True,
                    "size": 0,
                },
            },
        ],
        "expected": {
            "items": [],
            "result": None,
            "ok": True,
            "size": 0,
        },
    }
    assert run_audit(queue_fields(), queue_initial(), controls, [alias_case]) == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
    }

    queue = queue_fields()
    stack = stack_fields(item_kind="number")
    initial = {"items": [10, 20], "result": None, "ok": True, "size": 2}
    queue_controls = discovery_controls()
    stack_controls = discovery_controls(push_label="入栈", pop_label="出栈")
    fifo_ok = {
        "name": "FIFO",
        "steps": [{"action": "click", "selector": "#deq"}],
        "expected": {"items": [20], "result": 10, "ok": True, "size": 1},
    }
    assert run_audit(
        queue, initial, queue_controls, [fifo_ok], instruction="队列实验"
    )["status"] == "verified"
    fifo_bad = copy.deepcopy(fifo_ok)
    fifo_bad["expected"] = {"items": [10], "result": 20, "ok": True, "size": 1}
    conflict = run_audit(queue, initial, queue_controls, [fifo_bad], instruction="队列实验")
    assert conflict["status"] == "conflict"
    assert conflict["conflicts"][0]["reason"] == "value_mismatch"
    lifo_ok = copy.deepcopy(fifo_bad)
    assert run_audit(
        stack, initial, stack_controls, [lifo_ok], instruction="栈实验"
    )["status"] == "verified"
    lifo_bad = copy.deepcopy(fifo_ok)
    conflict = run_audit(
        stack, initial, stack_controls, [lifo_bad], instruction="栈实验"
    )
    assert conflict["status"] == "conflict"
    assert conflict["conflicts"][0]["reason"] == "value_mismatch"


def test_low_risk_pipeline_blocks_wrong_expectation_before_repair(monkeypatch):
    from app.services import visual_pipeline as pipeline

    slot = {
        "id": "s",
        "risk": "low",
        "delivery": "canvas",
        "state_schema": "custom.v1",
        "acceptance": [{"id": "c", "check": "按队列顺序出队"}],
    }
    instruction = "队列实验"
    fields = queue_fields()
    initial = queue_initial()
    controls = discovery_controls()
    wrong_case = {
        "name": "模型错误预期",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#enq"},
            {"action": "click", "selector": "#deq"},
        ],
        "expected": {"items": [], "result": 2, "ok": True, "size": 0},
    }
    phases, repairs, review_calls, suites, audits = [], [], [], [], []
    events = []

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose":
            return {
                "slot_id": "s",
                "plan_hash": payload["plan_hash"],
                "state_schema": "custom.v1",
                "runtime_version": "2",
                "title": "队列实验",
                "html": "<div>第一版队列实验</div>",
                "snapshot_fields": fields,
            }
        if phase == "tests":
            return {"cases": [copy.deepcopy(wrong_case)]}
        if phase == "repair":
            repairs.append(payload)
            if len(repairs) == 1:
                audits.append(
                    audit_reference_coverage(
                        instruction=instruction,
                        slot=slot,
                        initial=initial,
                        controls=controls,
                        cases=payload["issues"]["cases"],
                        snapshot_fields=fields,
                    )
                )
            return {
                "slot_id": "s",
                "plan_hash": payload["plan_hash"],
                "state_schema": "custom.v1",
                "runtime_version": "2",
                "title": "队列实验",
                "html": "<div>第二版队列实验</div>",
                "snapshot_fields": fields,
            }
        if phase == "review":
            review_calls.append(payload)
            return {
                "verdict": "pass",
                "checks": [{"id": "c", "status": "pass", "reason": "证据一致"}],
            }
        raise AssertionError(phase)

    async def browser(html, cases):
        if cases is None:
            return {
                "controls": controls,
                "error": None,
                "initial": initial,
            }
        suites.append(cases)
        if len(suites) == 1:
            return [
                {
                    "name": cases[0]["name"],
                    "width": width,
                    "ok": False,
                    "matched": False,
                    "layout": {},
                    "before": "hash",
                    "after": "hash",
                    "mismatches": [
                        {
                            "index": 3,
                            "key": "result",
                            "expected": "2",
                            "actual": "1",
                        }
                    ],
                }
                for width in (960, 360, 390, 768)
            ]
        return [
            {
                "name": case["name"],
                "width": width,
                "ok": True,
                "matched": True,
                "layout": {},
                "after": "hash",
                "mismatches": [],
            }
            for width in (960, 360, 390, 768)
            for case in cases
        ]

    async def evidence(slot_id, report):
        events.append(copy.deepcopy(report))

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)

    with pytest.raises(pipeline.ReferenceConflict) as caught:
        asyncio.run(pipeline.generate(dict(
            stu_id=1, instruction=instruction, context={}, on_evidence=evidence,
        )))
    assert caught.value.category == "reference_value"
    assert caught.value.index == 1
    # 接入独立参考覆盖审计后，可证实冲突在浏览器执行与修复之前阻断，不再用错误预期驱动修复。
    assert phases == ["plan", "compose", "tests"]
    assert "reference" not in phases
    assert repairs == []
    assert review_calls == []
    assert suites == []
    assert audits == []
    conflicts = [event.get("reference_coverage") for event in events if event.get("reference_coverage")]
    assert conflicts == [{
        "status": "conflict",
        "checked_count": 1,
        "conflicts": [
            {"case_index": 1, "step_index": None, "reason": "value_mismatch"}
        ],
    }]
    assert events[-1]["mismatch_audit"]["reference"]["status"] == "not_run"
    assert events[-1]["summary"]["stop_reason"] == "requires_independent_arbitration"


def test_report_models_unique_status_enum_conservatively():
    fields = {
        "queue": {
            "kind": "array",
            "item_kind": "number",
            "meaning": "当前队列元素，从队首到队尾",
        },
        "result": {
            "kind": "mixed",
            "nullable": True,
            "meaning": "最近一次操作的返回值",
            "result_scope": "last_operation",
        },
        "status": {
            "kind": "string",
            "meaning": "本次操作状态",
            "labels": {"ok": "操作成功", "fail": "操作失败"},
        },
        "size": {"kind": "number", "meaning": "当前元素个数"},
    }
    initial = {"queue": [], "result": None, "status": "ok", "size": 0}
    controls = discovery_controls(
        push_id="enqueue", pop_id="dequeue", reset_id="reset",
        input_id="value", input_value="", push_label="入队", pop_label="出队",
    )
    case = {
        "name": "队尾入队后队首出队",
        "steps": [
            {"action": "fill", "selector": "#value", "value": "2"},
            {
                "action": "click",
                "selector": "#enqueue",
                "expected": {"queue": [2], "result": None, "status": "ok", "size": 1},
            },
            {
                "action": "click",
                "selector": "#dequeue",
                "expected": {"queue": [], "result": 2, "status": "ok", "size": 0},
            },
            {
                "action": "click",
                "selector": "#dequeue",
                "expected": {"queue": [], "result": None, "status": "fail", "size": 0},
            },
        ],
        "expected": {"queue": [], "result": None, "status": "fail", "size": 0},
    }
    report = audit_reference_coverage_report(
        instruction="只做一个先进先出队列", slot={"state_schema": "queue.v1", "form": "队列实验"},
        initial=initial, controls=controls, cases=[case], snapshot_fields=fields,
    )
    assert report == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
        "diagnostics": ["verified"],
    }
    assert audit_reference_coverage(
        instruction="只做一个先进先出队列", slot={"state_schema": "queue.v1", "form": "队列实验"},
        initial=initial, controls=controls, cases=[case], snapshot_fields=fields,
    ) == {"status": "verified", "checked_count": 1, "conflicts": []}

    ambiguous = copy.deepcopy(fields)
    ambiguous["status"]["labels"] = {"ok": "操作成功", "fail": "操作失败", "ready": "就绪"}
    report = audit_reference_coverage_report(
        instruction="只做一个先进先出队列", slot={"state_schema": "queue.v1", "form": "队列实验"},
        initial=initial, controls=controls, cases=[case], snapshot_fields=ambiguous,
    )
    assert report["status"] == "partial"
    assert report["checked_count"] == 0
    assert report["conflicts"] == []
    assert "assertion_incomplete" in report["diagnostics"]


def test_report_diagnostics_explain_limits_and_auxiliary_arrays():
    controls = discovery_controls()
    case = {
        "name": "单步入队",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#enq"},
        ],
        "expected": {"items": [1]},
    }
    multiple = queue_fields(queue={"kind": "array", "item_kind": "number", "meaning": "队列顺序"})
    report = audit_reference_coverage_report(
        instruction="队列实验", slot={"state_schema": "custom.v1"},
        initial=dict(queue_initial(), queue=[]), controls=controls,
        cases=[case], snapshot_fields=multiple,
    )
    assert report["status"] == "unsupported"
    assert report["diagnostics"] == ["multiple_sequence_fields"]

    indexed = queue_fields(extra_index={"kind": "number", "meaning": "队首位置索引"})
    report = audit_reference_coverage_report(
        instruction="队列实验", slot={"state_schema": "custom.v1"},
        initial=dict(queue_initial(), extra_index=-1), controls=controls,
        cases=[case], snapshot_fields=indexed,
    )
    assert report["status"] == "unsupported"
    assert report["diagnostics"] == ["index_pointer_unsupported"]

    auxiliary = queue_fields(
        ops={"kind": "array", "item_kind": "number", "meaning": "最近操作列表"},
    )
    report = audit_reference_coverage_report(
        instruction="队列实验", slot={"state_schema": "custom.v1"},
        initial=queue_initial(), controls=controls,
        cases=[case], snapshot_fields=auxiliary,
    )
    assert report == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
        "diagnostics": ["verified"],
    }

    unmapped = copy.deepcopy(case)
    unmapped["expected"] = {"items": [1], "phase": "ok"}
    report = audit_reference_coverage_report(
        instruction="队列实验", slot={"state_schema": "custom.v1"},
        initial=queue_initial(), controls=controls,
        cases=[unmapped], snapshot_fields=queue_fields(),
    )
    assert report["status"] == "partial"
    assert report["checked_count"] == 0
    assert report["conflicts"] == []
    assert set(report["diagnostics"]) & {"assertion_incomplete", "case_incomplete"}
    assert all(code in DIAGNOSTIC_CODES for code in report["diagnostics"])


def test_report_resolves_result_field_by_explicit_scope():
    fields = queue_fields(
        removed={"kind": "number", "nullable": True, "meaning": "本次弹出元素"},
    )
    controls = discovery_controls(input_value="")
    case = {
        "name": "入队后出队只看结果字段",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "2"},
            {"action": "click", "selector": "#enq"},
            {"action": "click", "selector": "#deq"},
        ],
        "expected": {"items": [], "result": 2, "ok": True, "size": 0},
    }
    report = audit_reference_coverage_report(
        instruction="队列实验", slot={"state_schema": "custom.v1"},
        initial=dict(queue_initial(), removed=None), controls=controls,
        cases=[case], snapshot_fields=fields,
    )
    assert report == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
        "diagnostics": ["verified"],
    }


def test_report_derives_front_back_fields_from_sequence():
    fields = queue_fields(
        front={"kind": "number", "nullable": True, "meaning": "队首元素"},
        back={"kind": "number", "nullable": True, "meaning": "队尾元素"},
    )
    initial = dict(queue_initial(), front=None, back=None)
    controls = discovery_controls(input_value="")
    case = {
        "name": "队首队尾随结构变化",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "5"},
            {
                "action": "click",
                "selector": "#enq",
                "expected": {
                    "items": [5], "front": 5, "back": 5, "result": None, "ok": True, "size": 1,
                },
            },
            {"action": "fill", "selector": "#val", "value": "7"},
            {"action": "click", "selector": "#enq"},
            {
                "action": "click",
                "selector": "#deq",
                "expected": {
                    "items": [7], "front": 7, "back": 7, "result": 5, "ok": True, "size": 1,
                },
            },
            {
                "action": "click",
                "selector": "#deq",
                "expected": {
                    "items": [], "front": None, "back": None, "result": 7, "ok": True, "size": 0,
                },
            },
            {
                "action": "click",
                "selector": "#deq",
                "expected": {
                    "items": [], "front": None, "back": None, "result": None, "ok": False, "size": 0,
                },
            },
        ],
        "expected": {
            "items": [], "front": None, "back": None, "result": None, "ok": False, "size": 0,
        },
    }
    report = audit_reference_coverage_report(
        instruction="只做一个先进先出队列", slot={"state_schema": "queue.v1", "form": "队列实验"},
        initial=initial, controls=controls, cases=[case], snapshot_fields=fields,
    )
    assert report == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
        "diagnostics": ["verified"],
    }


def test_report_supports_read_only_peek_and_keeps_remove_as_pop():
    controls = discovery_controls(input_value="") + [
        {"tag": "BUTTON", "id": "peek", "disabled": False, "label": "查看队首", "value": ""},
        {"tag": "BUTTON", "id": "removeFront", "disabled": False,
         "label": "移除队首元素", "value": ""},
    ]
    cases = [
        {
            "name": "查看队首不改变结构",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "2"},
                {"action": "click", "selector": "#enq"},
                {"action": "click", "selector": "#peek"},
            ],
            "expected": {"items": [2], "result": 2, "ok": True, "size": 1},
        },
        {
            "name": "空队列查看返回空",
            "steps": [{"action": "click", "selector": "#peek"}],
            "expected": {"items": [], "result": None, "ok": False, "size": 0},
        },
        {
            "name": "移除队首仍按出队处理",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "1"},
                {
                    "action": "click",
                    "selector": "#enq",
                    "expected": {"items": [1], "result": None, "ok": True, "size": 1},
                },
                {
                    "action": "click",
                    "selector": "#removeFront",
                    "expected": {"items": [], "result": 1, "ok": True, "size": 0},
                },
            ],
            "expected": {"items": [], "result": 1, "ok": True, "size": 0},
        },
    ]
    report = audit_reference_coverage_report(
        instruction="队列实验", slot={"state_schema": "custom.v1"},
        initial=queue_initial(), controls=controls,
        cases=cases, snapshot_fields=queue_fields(),
    )
    assert report == {
        "status": "verified",
        "checked_count": 3,
        "conflicts": [],
        "diagnostics": ["verified"],
    }


def test_report_hides_pointer_like_front_field_from_derived_values():
    fields = queue_fields(
        front={"kind": "number", "meaning": "队首元素个数"},
    )
    initial = dict(queue_initial(), front=0)
    controls = discovery_controls(input_value="")
    case = {
        "name": "个数字段不推导为首元素",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#enq"},
        ],
        "expected": {"items": [1], "front": 1},
    }
    report = audit_reference_coverage_report(
        instruction="队列实验", slot={"state_schema": "custom.v1"},
        initial=initial, controls=controls, cases=[case], snapshot_fields=fields,
    )
    assert report["status"] == "partial"
    assert report["checked_count"] == 0
    assert report["conflicts"] == []
    assert "assertion_incomplete" in report["diagnostics"]


def test_report_ignores_saved_queue_auxiliary_and_last_action_from_result_choice():
    fields = queue_fields(
        savedQueue={"kind": "array", "item_kind": "number", "meaning": "保存的队列"},
        lastAction={
            "kind": "string",
            "meaning": "最近一次操作名称",
            "labels": {"enqueue": "入队", "dequeue": "出队"},
        },
    )
    initial = dict(queue_initial(), savedQueue=[], lastAction="enqueue")
    controls = discovery_controls(input_value="")
    case = {
        "name": "入队后出队",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {"action": "click", "selector": "#enq"},
            {"action": "click", "selector": "#deq"},
        ],
        "expected": {"items": [], "result": 1, "ok": True, "size": 0},
    }
    report = audit_reference_coverage_report(
        instruction="队列实验", slot={"state_schema": "custom.v1"},
        initial=initial, controls=controls, cases=[case], snapshot_fields=fields,
    )
    assert report == {
        "status": "verified",
        "checked_count": 1,
        "conflicts": [],
        "diagnostics": ["verified"],
    }


def test_incomplete_case_conflicts_do_not_block_or_count():
    controls = discovery_controls(input_value="")
    case = {
        "name": "部分断言冲突但证据不完整",
        "steps": [
            {"action": "fill", "selector": "#val", "value": "1"},
            {
                "action": "click",
                "selector": "#enq",
                "expected": {"items": [9]},
            },
        ],
        "expected": {"items": [1], "phase": "ok"},
    }
    report = audit_reference_coverage_report(
        instruction="队列实验", slot={"state_schema": "custom.v1"},
        initial=queue_initial(), controls=controls,
        cases=[case], snapshot_fields=queue_fields(),
    )
    assert report["status"] == "partial"
    assert report["checked_count"] == 0
    assert report["conflicts"] == []
    assert set(report["diagnostics"]) & {"assertion_incomplete", "case_incomplete"}
    plain = audit_reference_coverage(
        instruction="队列实验", slot={"state_schema": "custom.v1"},
        initial=queue_initial(), controls=controls,
        cases=[case], snapshot_fields=queue_fields(),
    )
    assert plain == {"status": "partial", "checked_count": 0, "conflicts": []}
