"""W14-A 共享教学规格与可执行语义回归。零模型、零网络、零数据库、零文件写入。"""
import copy
import json
import re

import pytest

from app.services import visual_teaching_spec as spec_mod
from app.services import visual_w14_contracts as c


def example(name):
    return spec_mod.example_teaching_specs()[name]


def changed(spec, path, value):
    target = copy.deepcopy(spec)
    cursor = target
    for key in path[:-1]:
        cursor = cursor[key]
    cursor[path[-1]] = value
    return target


def check_codes(checks):
    return [(item["code"], item["holds"], item["step"]) for item in checks]


def assert_all_checks_hold(spec, trace):
    c.validate_semantic_trace(trace, spec)
    checks = spec_mod.independent_property_checks(spec, trace)
    assert checks
    assert all(item["holds"] for item in checks), [
        item for item in checks if not item["holds"]
    ]
    for item in checks:
        assert set(item) == {"code", "holds", "step"}
        assert isinstance(item["holds"], bool)
        assert item["step"] is None or type(item["step"]) is int
        assert re.fullmatch(r"[a-z][a-z0-9_]{0,63}", item["code"])
    return checks


def test_example_specs_are_valid_json_serializable_independent_and_immutable():
    specs = spec_mod.example_teaching_specs()
    assert set(specs) == {"linear_deque", "editable_tree", "recursion_sum"}
    for name, spec in specs.items():
        c.validate_teaching_spec(spec)
        digest = c.teaching_spec_digest(spec)
        assert len(digest) == 64
        payload = json.dumps(spec, ensure_ascii=False, sort_keys=True)
        assert json.loads(payload) == spec
        assert spec["semantics"]["family"] in (
            "linear_sequence", "tree", "recursion"
        )
        assert spec["initial_state"]
        assert {item["timing"] for item in spec["observables"].values()}
    # 每次返回独立对象，修改一份不影响下一次。
    specs["linear_deque"]["semantics"]["front"] = "right"
    fresh = spec_mod.example_teaching_specs()
    assert fresh["linear_deque"]["semantics"]["front"] == "left"


def test_linear_basic_trace_contract_and_property_checks():
    spec = example("linear_deque")
    actions = [
        {"action": "push_front", "args": {"value": "A"}},
        {"action": "push_rear", "args": {"value": "B"}},
        {"action": "push_front", "args": {"value": "C"}},
        {"action": "pop_front", "args": {}},
        {"action": "pop_rear", "args": {}},
        {"action": "peek_front", "args": {}},
        {"action": "reset", "args": {}},
    ]
    before_spec = copy.deepcopy(spec)
    before_actions = copy.deepcopy(actions)
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    assert spec == before_spec
    assert actions == before_actions
    assert trace["schema"] == c.SEMANTIC_TRACE_SCHEMA
    assert trace["spec_digest"] == c.teaching_spec_digest(spec)
    assert trace["initial_state"]["items"] == []
    assert trace["initial_state"]["initial_items"] == []
    assert trace["initial_state"]["size"] == 0
    states = [step["state"] for step in trace["steps"]]
    assert [s["items"] for s in states[:3]] == [["A"], ["A", "B"], ["C", "A", "B"]]
    assert states[3]["items"] == ["A", "B"]
    assert states[3]["last_result"] == "C"
    assert states[4]["items"] == ["A"]
    assert states[4]["last_result"] == "B"
    assert states[5]["items"] == ["A"]
    assert states[5]["last_result"] == "A"
    assert states[6]["items"] == []
    assert states[6]["last_result"] is None
    assert all(step["accepted"] for step in trace["steps"])
    assert "last_result" in trace["steps"][6]["observables"]
    assert trace["terminal_state"]["items"] == []
    assert trace["terminal_state"]["size"] == 0
    checks = assert_all_checks_hold(spec, trace)
    assert any(item["code"] == "linear_reset_restores_initial" for item in checks)


def test_linear_capacity_and_empty_rejection_preserve_state():
    spec = example("linear_deque")
    actions = [
        {"action": "pop_front", "args": {}},
        {"action": "push_front", "args": {"value": "A"}},
        {"action": "push_rear", "args": {"value": "B"}},
        {"action": "push_rear", "args": {"value": "C"}},
        {"action": "push_front", "args": {"value": "D"}},
        {"action": "push_rear", "args": {"value": "E"}},
        {"action": "pop_rear", "args": {}},
        {"action": "pop_front", "args": {}},
    ]
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    accepted = [step["accepted"] for step in trace["steps"]]
    assert accepted == [False, True, True, True, True, False, True, True]
    codes = [(item["code"], item["step"]) for item in trace["violations"]]
    assert ("empty_removal_rejected", 1) in codes
    assert ("capacity_full", 6) in codes
    # 拒绝步骤保留上一状态与完整可观察字段。
    assert trace["steps"][0]["state"] == trace["initial_state"]
    assert trace["steps"][5]["state"] == trace["steps"][4]["state"]
    assert trace["steps"][5]["state"]["items"] == ["D", "A", "B", "C"]
    assert "items_on_rejection" in trace["steps"][5]["observables"]
    checks = assert_all_checks_hold(spec, trace)
    rejection_checks = [item for item in checks if item["code"] == "rejection_preserves_state"]
    assert rejection_checks and all(item["holds"] for item in rejection_checks)
    assert all(item["holds"] for item in checks if item["code"] == "rejection_side_effects_absent")


def test_linear_front_rear_convention_swapped_is_distinguishable_and_consistent():
    default_spec = example("linear_deque")
    swapped = copy.deepcopy(default_spec)
    swapped["semantics"]["front"] = "right"
    swapped["semantics"]["rear"] = "left"
    c.validate_teaching_spec(swapped)
    actions = [
        {"action": "push_front", "args": {"value": "A"}},
        {"action": "push_rear", "args": {"value": "B"}},
        {"action": "peek_front", "args": {}},
        {"action": "pop_front", "args": {}},
        {"action": "push_rear", "args": {"value": "C"}},
        {"action": "peek_rear", "args": {}},
        {"action": "reset", "args": {}},
    ]
    default_trace = spec_mod.evaluate_teaching_spec(default_spec, actions)
    swapped_trace = spec_mod.evaluate_teaching_spec(swapped, actions)
    assert default_trace["terminal_state"]["items"] == []
    assert swapped_trace["terminal_state"]["items"] == []
    assert default_trace["steps"][0]["state"]["items"] == ["A"]
    assert default_trace["steps"][1]["state"]["items"] == ["A", "B"]
    assert swapped_trace["steps"][0]["state"]["items"] == ["A"]
    assert swapped_trace["steps"][1]["state"]["items"] == ["B", "A"]
    assert default_trace["steps"][2]["state"]["last_result"] == "A"
    assert swapped_trace["steps"][2]["state"]["last_result"] == "A"
    assert default_trace["steps"][3]["state"]["items"] == ["B"]
    assert swapped_trace["steps"][3]["state"]["items"] == ["B"]
    assert default_trace["steps"][4]["state"]["items"] == ["B", "C"]
    assert swapped_trace["steps"][4]["state"]["items"] == ["C", "B"]
    assert default_trace["steps"][5]["state"]["last_result"] == "C"
    assert swapped_trace["steps"][5]["state"]["last_result"] == "C"
    assert default_trace["steps"] != swapped_trace["steps"]
    assert_all_checks_hold(default_spec, default_trace)
    assert_all_checks_hold(swapped, swapped_trace)


def test_linear_reset_restores_initial_and_continues():
    spec = example("linear_deque")
    actions = [
        {"action": "push_rear", "args": {"value": "A"}},
        {"action": "push_rear", "args": {"value": "B"}},
        {"action": "pop_rear", "args": {}},
        {"action": "reset", "args": {}},
        {"action": "push_rear", "args": {"value": "C"}},
    ]
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    step = trace["steps"][3]
    assert step["action"] == "reset"
    assert step["accepted"] is True
    assert step["state"]["items"] == trace["initial_state"]["items"]
    assert step["state"]["size"] == 0
    assert step["state"]["last_result"] is None
    assert set(step["observables"]) == {"items", "size", "last_result"}
    assert trace["steps"][4]["state"]["items"] == ["C"]
    assert trace["steps"][4]["state"]["size"] == 1
    assert_all_checks_hold(spec, trace)


def test_same_semantics_different_presentation_same_trace_except_digest():
    spec = example("linear_deque")
    other = copy.deepcopy(spec)
    other["presentation"] = {"front_label": "左端", "rear_label": "右端", "theme": "light"}
    other["topic"] = "linear_deque_alt"
    c.validate_teaching_spec(other)
    actions = [
        {"action": "push_front", "args": {"value": "A"}},
        {"action": "push_rear", "args": {"value": "B"}},
        {"action": "pop_rear", "args": {}},
        {"action": "peek_front", "args": {}},
        {"action": "reset", "args": {}},
    ]
    first = spec_mod.evaluate_teaching_spec(spec, actions)
    second = spec_mod.evaluate_teaching_spec(other, actions)
    assert first["spec_digest"] != second["spec_digest"]
    first_body = {k: v for k, v in first.items() if k != "spec_digest"}
    second_body = {k: v for k, v in second.items() if k != "spec_digest"}
    assert first_body == second_body
    assert_all_checks_hold(spec, first)
    assert_all_checks_hold(other, second)


def test_tree_insert_delete_traversals_rejections_and_reset():
    spec = example("editable_tree")
    actions = [
        {"action": "insert_child", "args": {"parent": "B", "side": "right", "label": "E"}},
        {"action": "delete_leaf", "args": {"label": "E"}},
        {"action": "delete_leaf", "args": {"label": "A"}},
        {"action": "delete_leaf", "args": {"label": "B"}},
        {"action": "insert_child", "args": {"parent": "B", "side": "left", "label": "E"}},
        {"action": "insert_child", "args": {"parent": "B", "side": "right", "label": "D"}},
        {"action": "insert_child", "args": {"parent": "Z", "side": "left", "label": "F"}},
        {"action": "delete_leaf", "args": {"label": "Z"}},
        {"action": "reset", "args": {}},
        {"action": "insert_child", "args": {"parent": "C", "side": "left", "label": "F"}},
    ]
    before_spec = copy.deepcopy(spec)
    before_actions = copy.deepcopy(actions)
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    assert spec == before_spec
    assert actions == before_actions
    accepted = [step["accepted"] for step in trace["steps"]]
    assert accepted == [True, True, False, False, False, False, False, False, True, True]
    after_insert = trace["steps"][0]["state"]
    assert after_insert["nodes"]["B"]["right"] == "E"
    assert after_insert["node_count"] == 5
    assert after_insert["preorder"] == ["A", "B", "D", "E", "C"]
    assert after_insert["inorder"] == ["D", "B", "E", "A", "C"]
    assert after_insert["postorder"] == ["D", "E", "B", "C", "A"]
    after_delete = trace["steps"][1]["state"]
    assert after_delete["nodes"] == trace["initial_state"]["nodes"]
    assert after_delete["last_deleted"] == "E"
    assert after_delete["preorder"] == ["A", "B", "D", "C"]
    codes = [(item["code"], item["step"]) for item in trace["violations"]]
    assert ("delete_root_rejected", 3) in codes
    assert ("non_leaf_delete_rejected", 4) in codes
    assert ("slot_occupied", 5) in codes
    assert ("duplicate_label", 6) in codes
    assert ("missing_parent", 7) in codes
    assert ("unknown_node", 8) in codes
    # 拒绝不改变结构。
    for index in (2, 3, 4, 5, 6, 7):
        assert trace["steps"][index]["state"] == trace["steps"][index - 1]["state"]
    reset_state = trace["steps"][8]["state"]
    assert reset_state["root"] == trace["initial_state"]["root"]
    assert reset_state["nodes"] == trace["initial_state"]["nodes"]
    assert reset_state["preorder"] == ["A", "B", "D", "C"]
    assert reset_state["last_deleted"] is None
    assert trace["steps"][9]["state"]["nodes"]["C"]["left"] == "F"
    assert trace["steps"][9]["state"]["preorder"] == ["A", "B", "D", "C", "F"]
    assert_all_checks_hold(spec, trace)


def test_tree_capacity_rejection_and_semantics_driven_limits():
    spec = example("editable_tree")
    bounded = changed(spec, ("semantics", "capacity"), 4)
    c.validate_teaching_spec(bounded)
    actions = [
        {"action": "insert_child", "args": {"parent": "C", "side": "left", "label": "E"}},
        {"action": "delete_leaf", "args": {"label": "D"}},
        {"action": "insert_child", "args": {"parent": "C", "side": "left", "label": "E"}},
    ]
    trace = spec_mod.evaluate_teaching_spec(bounded, actions)
    assert [step["accepted"] for step in trace["steps"]] == [False, True, True]
    assert ("node_limit_reached", 1) in [(v["code"], v["step"]) for v in trace["violations"]]
    assert trace["steps"][0]["state"] == trace["initial_state"]
    assert trace["steps"][2]["state"]["nodes"]["C"]["left"] == "E"
    assert trace["steps"][2]["state"]["node_count"] == 4
    assert_all_checks_hold(bounded, trace)


def test_recursion_call_return_sequence_base_termination_and_rejections():
    spec = example("recursion_sum")
    actions = [{"action": "advance", "args": {}} for _ in range(9)]
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    states = [step["state"] for step in trace["steps"]]
    assert [s["call_stack"] for s in states[:8]] == [
        [3], [3, 2], [3, 2, 1], [3, 2, 1, 0],
        [3, 2, 1], [3, 2], [3], [],
    ]
    assert [s["phase"] for s in states[:8]] == [
        "descending", "descending", "descending", "base",
        "returning", "returning", "returning", "done",
    ]
    assert [s["last_return"] for s in states[:8]] == [None, None, None, None, 0, 1, 3, 6]
    assert [s["last_return_from"] for s in states[:8]] == [None, None, None, None, 0, 1, 2, 3]
    assert [s["finished"] for s in states[:8]] == [False, False, False, False, False, False, False, True]
    assert trace["steps"][-1]["accepted"] is False
    assert trace["steps"][-1]["state"] == trace["steps"][-2]["state"]
    assert ("already_finished", 9) in [(v["code"], v["step"]) for v in trace["violations"]]
    # 完成时点 terminal 字段只在末步观察字段中出现；restore 由 reset 区分。
    assert "finished" in trace["steps"][-1]["observables"]
    assert trace["terminal_state"]["finished"] is True
    assert trace["terminal_state"]["last_return"] == 6
    assert trace["terminal_state"]["phase"] == "done"
    assert trace["terminal_state"]["call_stack"] == []
    checks = assert_all_checks_hold(spec, trace)
    assert any(item["code"] == "recursion_return_propagation" and item["holds"] for item in checks)
    assert any(item["code"] == "recursion_base_terminates" and item["holds"] for item in checks)


def test_recursion_reset_and_parameter_boundaries():
    spec = example("recursion_sum")
    actions = [
        {"action": "advance", "args": {}},
        {"action": "reset", "args": {}},
        {"action": "reset", "args": {"value": 6}},
        {"action": "reset", "args": {"value": 7}},
        {"action": "reset", "args": {"value": -1}},
        {"action": "reset", "args": {}},
        {"action": "reset", "args": {"value": 0}},
    ] + [{"action": "advance", "args": {}} for _ in range(14)]
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    assert trace["steps"][0]["accepted"] is True
    assert trace["steps"][1]["accepted"] is True
    assert trace["steps"][1]["state"] == trace["initial_state"]
    assert trace["steps"][2]["accepted"] is True
    assert trace["steps"][2]["state"]["input_value"] == 6
    assert trace["steps"][3]["accepted"] is False
    assert trace["steps"][3]["state"] == trace["steps"][2]["state"]
    assert trace["steps"][4]["accepted"] is False
    assert trace["steps"][4]["state"] == trace["steps"][2]["state"]
    codes = [(v["code"], v["step"]) for v in trace["violations"]]
    assert ("parameter_out_of_range", 4) in codes
    assert ("parameter_out_of_range", 5) in codes
    # value=0 是合法边界：一次调用一次基例返回即完成。
    base_start_index = 6
    assert trace["steps"][base_start_index]["state"]["input_value"] == 0
    assert trace["terminal_state"]["input_value"] == 0
    assert trace["terminal_state"]["finished"] is True
    assert trace["terminal_state"]["last_return"] == 0
    # reset 步骤按 restore 时点纳入 restored_value。
    assert "restored_value" in trace["steps"][1]["observables"]
    assert trace["steps"][1]["observables"]["restored_value"] == 3
    assert trace["steps"][2]["observables"]["restored_value"] == 6
    assert_all_checks_hold(spec, trace)


def test_recursion_parameter_type_and_depth_semantics_reject_or_fail():
    spec = example("recursion_sum")
    with pytest.raises(ValueError) as exc:
        spec_mod.evaluate_teaching_spec(spec, [
            {"action": "reset", "args": {"value": 1.5}},
        ])
    assert "类型" in str(exc.value)
    assert "1.5" not in str(exc.value)
    with pytest.raises(ValueError) as exc:
        spec_mod.evaluate_teaching_spec(spec, [
            {"action": "reset", "args": {"value": "未知内容哨兵"}},
        ])
    assert "未知内容哨兵" not in str(exc.value)
    shallow = changed(spec, ("semantics", "max_depth"), 3)
    with pytest.raises(ValueError, match="递归语义约定非法"):
        spec_mod.evaluate_teaching_spec(shallow, [])
    bad_step = changed(spec, ("semantics", "step"), 0)
    with pytest.raises(ValueError, match="递归步长约定非法"):
        spec_mod.evaluate_teaching_spec(bad_step, [])
    unreachable = copy.deepcopy(spec)
    unreachable["semantics"]["base_case"] = 10
    unreachable["semantics"]["min_value"] = 10
    unreachable["initial_state"]["input_value"] = 10
    unreachable["initial_state"]["initial_value"] = 10
    unreachable["semantics"]["start_value"] = 10
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(unreachable, [])
    # 合法深度边界内可执行。
    depth_ok = changed(spec, ("semantics", "max_depth"), 4)
    trace = spec_mod.evaluate_teaching_spec(depth_ok, [{"action": "advance", "args": {}} for _ in range(8)])
    assert trace["terminal_state"]["finished"] is True
    assert_all_checks_hold(depth_ok, trace)


def test_invalid_specs_raise_fixed_errors_without_echoing_input():
    linear = example("linear_deque")
    cases = []
    missing_initial = copy.deepcopy(linear)
    del missing_initial["initial_state"]["initial_items"]
    cases.append((missing_initial, "缺少初始"))
    undeclared = copy.deepcopy(linear)
    undeclared["initial_state"]["mystery"] = "未知内容哨兵"
    cases.append((undeclared, "初始状态"))
    duplicate_action = copy.deepcopy(linear)
    duplicate_action["actions"][1]["name"] = "push_front"
    cases.append((duplicate_action, "动作名重复"))
    duplicate_acceptance = copy.deepcopy(linear)
    duplicate_acceptance["acceptance"].append(copy.deepcopy(linear["acceptance"][0]))
    cases.append((duplicate_acceptance, "验收编号重复"))
    bad_compare = changed(linear, ("observables", "items", "compare"), "approx")
    cases.append((bad_compare, "比较关系"))
    bad_timing = changed(linear, ("observables", "items", "timing"), "sometimes")
    cases.append((bad_timing, "观察时点"))
    bad_topic = changed(linear, ("topic",), "未知内容哨兵!")
    cases.append((bad_topic, "主题"))
    bad_enum = changed(linear, ("actions", 0, "params", 0, "kind"), "enum")
    cases.append((bad_enum, "枚举"))
    for spec, message in cases:
        with pytest.raises(ValueError) as exc:
            spec_mod.evaluate_teaching_spec(spec, [])
        assert message in str(exc.value)
        assert "未知内容哨兵" not in str(exc.value)


def test_semantics_convention_errors_are_rejected():
    linear = example("linear_deque")
    same_ends = copy.deepcopy(linear)
    same_ends["semantics"]["rear"] = "left"
    with pytest.raises(ValueError, match="线性端点约定非法"):
        spec_mod.evaluate_teaching_spec(same_ends, [])
    bad_capacity = changed(linear, ("semantics", "capacity"), 0)
    with pytest.raises(ValueError, match="线性容量约定非法"):
        spec_mod.evaluate_teaching_spec(bad_capacity, [])
    bad_empty = changed(linear, ("semantics", "empty_removal"), "ignore")
    with pytest.raises(ValueError, match="空删除语义"):
        spec_mod.evaluate_teaching_spec(bad_empty, [])
    bad_family = changed(linear, ("semantics", "family"), "unknown_family")
    with pytest.raises(ValueError, match="语义族非法"):
        spec_mod.evaluate_teaching_spec(bad_family, [])
    bad_elements = changed(linear, ("semantics", "elements"), ["string", "number"])
    with pytest.raises(ValueError, match="元素类型约定非法"):
        spec_mod.evaluate_teaching_spec(bad_elements, [])
    tree = example("editable_tree")
    bad_tree_kind = changed(tree, ("semantics", "tree_kind"), "nary")
    with pytest.raises(ValueError, match="树类型约定非法"):
        spec_mod.evaluate_teaching_spec(bad_tree_kind, [])
    bad_tree_nodes = changed(tree, ("initial_state", "nodes", "A", "left"), "MISSING")
    with pytest.raises(ValueError, match="初始化树结构非法"):
        spec_mod.evaluate_teaching_spec(bad_tree_nodes, [])
    recursion = example("recursion_sum")
    bad_op = changed(recursion, ("semantics", "operation"), "subtract")
    with pytest.raises(ValueError, match="递归运算约定非法"):
        spec_mod.evaluate_teaching_spec(bad_op, [])


def test_unknown_actions_and_bad_arguments_raise_without_echoing_input():
    linear = example("linear_deque")
    tree = example("editable_tree")
    recursion = example("recursion_sum")
    cases = [
        (linear, {"action": "未知内容哨兵", "args": {}}, "未知语义动作"),
        (linear, {"action": "push_front", "args": {"value": 123}}, "动作参数类型非法"),
        (linear, {"action": "push_front", "args": {"value": "A", "extra": 1}}, "动作参数未声明"),
        (linear, {"action": "push_front", "args": {}}, "缺少必需参数"),
        (linear, {"action": "push_front", "args": {"value": ""}}, "动作参数类型非法"),
        (linear, {"action": "pop_front", "args": {"value": "A"}}, "动作参数未声明"),
        (tree, {"action": "insert_child", "args": {"parent": "B", "side": "middle", "label": "E"}}, "动作参数取值非法"),
        (tree, {"action": "delete_leaf", "args": {}}, "缺少必需参数"),
        (recursion, {"action": "advance", "args": {"value": 1}}, "动作参数未声明"),
        (recursion, {"action": "reset", "args": {"other": 1}}, "动作参数未声明"),
        (recursion, {"action": "reset", "args": {"value": True}}, "动作参数类型非法"),
    ]
    for spec, action, message in cases:
        with pytest.raises(ValueError) as exc:
            spec_mod.evaluate_teaching_spec(spec, [action])
        assert message in str(exc.value)
        assert "未知内容哨兵" not in str(exc.value)
    with pytest.raises(ValueError, match="语义动作序列非法"):
        spec_mod.evaluate_teaching_spec(linear, "not-a-list")
    with pytest.raises(ValueError, match="语义动作序列非法"):
        spec_mod.evaluate_teaching_spec(linear, [{"action": "reset", "args": {}}] * 65)
    with pytest.raises(ValueError, match="语义动作项非法"):
        spec_mod.evaluate_teaching_spec(linear, ["bad"])
    with pytest.raises(ValueError, match="语义动作项非法"):
        spec_mod.evaluate_teaching_spec(linear, [{"args": {}}])
    with pytest.raises(ValueError, match="动作参数非法"):
        spec_mod.evaluate_teaching_spec(linear, [{"action": "reset", "args": []}])
    # 64 步上限内正常返回且通过校验。
    trace = spec_mod.evaluate_teaching_spec(linear, [{"action": "reset", "args": {}}] * 64)
    assert len(trace["steps"]) == 64
    c.validate_semantic_trace(trace, linear)
    assert_all_checks_hold(linear, trace)


def test_unknown_observable_cannot_be_computed():
    spec = copy.deepcopy(example("linear_deque"))
    spec["observables"]["mystery"] = {"kind": "string", "compare": "exact", "timing": "after_action"}
    with pytest.raises(ValueError, match="可观察字段无法计算"):
        spec_mod.evaluate_teaching_spec(spec, [])
    with pytest.raises(ValueError, match="可观察字段无法计算"):
        spec_mod.independent_property_checks(spec, {})


def test_contract_deque_sample_style_spec_is_supported():
    spec = {
        "schema": c.TEACHING_SPEC_SCHEMA,
        "spec_version": c.TEACHING_SPEC_VERSION,
        "topic": "deque_sample",
        "source": {"origin": "clarified_default", "references": ["合成教学规格示例"]},
        "semantics": {
            "front": "left",
            "rear": "right",
            "capacity": "unbounded",
            "empty_removal": "reject",
            "elements": ["string"],
        },
        "initial_state": {
            "items": [], "size": 0, "operation_accepted": True, "initial_items": [],
        },
        "actions": [
            {
                "name": "push_front", "kind": "mutation",
                "params": [{"name": "value", "kind": "string", "required": True}],
                "preconditions": ["当前动作处于允许写入阶段"],
                "completion": {"timing": "after_action",
                               "observables": ["items", "size", "operation_accepted"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["items", "size", "operation_accepted"]},
            },
            {
                "name": "pop_front", "kind": "query", "params": [],
                "preconditions": ["items 非空"],
                "completion": {"timing": "after_action",
                               "observables": ["items", "size", "removed_value"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["items", "size", "removed_value"]},
            },
            {
                "name": "reset", "kind": "reset", "params": [], "preconditions": [],
                "completion": {"timing": "after_action", "observables": ["items", "size"]},
            },
        ],
        "observables": {
            "items": {"kind": "array", "item_kind": "string", "compare": "exact",
                      "timing": "after_action"},
            "size": {"kind": "number", "compare": "exact", "timing": "after_action"},
            "removed_value": {"kind": "string", "nullable": True, "compare": "exact",
                              "timing": "after_action"},
            "operation_accepted": {"kind": "boolean", "compare": "exact",
                                   "timing": "after_action"},
            "initial_items": {"kind": "array", "item_kind": "string", "compare": "exact",
                              "timing": "initial"},
        },
    }
    c.validate_teaching_spec(spec)
    actions = [
        {"action": "push_front", "args": {"value": "A"}},
        {"action": "pop_front", "args": {}},
        {"action": "pop_front", "args": {}},
        {"action": "reset", "args": {}},
    ]
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    assert trace["steps"][1]["state"]["items"] == []
    assert trace["steps"][1]["state"]["removed_value"] == "A"
    assert trace["steps"][2]["accepted"] is False
    assert trace["steps"][2]["state"] == trace["steps"][1]["state"]
    assert trace["steps"][3]["state"]["items"] == []
    assert_all_checks_hold(spec, trace)


def test_tampered_linear_trace_is_detected_by_property_checks():
    spec = example("linear_deque")
    actions = [
        {"action": "push_front", "args": {"value": "A"}},
        {"action": "push_rear", "args": {"value": "B"}},
        {"action": "pop_front", "args": {}},
    ]
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    assert_all_checks_hold(spec, trace)

    tampered_added = copy.deepcopy(trace)
    tampered_added["steps"][1]["state"]["items"].append("X")
    tampered_added["steps"][1]["state"]["size"] += 1
    checks = spec_mod.independent_property_checks(spec, tampered_added)
    assert any(not item["holds"] for item in checks)
    assert any(not item["holds"] and item["code"] == "linear_items_match_semantics" for item in checks)
    assert any(not item["holds"] and item["code"] == "step_state_matches_expected" for item in checks)

    tampered_obs = copy.deepcopy(trace)
    tampered_obs["steps"][0]["observables"]["size"] = 99
    checks = spec_mod.independent_property_checks(spec, tampered_obs)
    assert any(not item["holds"] and item["code"] == "step_observables_match_state" for item in checks)

    tampered_terminal = copy.deepcopy(trace)
    tampered_terminal["terminal_state"]["items"].append("Y")
    checks = spec_mod.independent_property_checks(spec, tampered_terminal)
    assert any(not item["holds"] and item["code"] == "terminal_state_matches_expected" for item in checks)

    tampered_digest = copy.deepcopy(trace)
    tampered_digest["spec_digest"] = "0" * 64
    checks = spec_mod.independent_property_checks(spec, tampered_digest)
    assert any(not item["holds"] and item["code"] == "spec_trace_digest_matches" for item in checks)

    # 拒绝步骤改动状态必须被发现。
    rejection_trace = spec_mod.evaluate_teaching_spec(
        spec,
        [{"action": "push_rear", "args": {"value": "A"}},
         {"action": "push_rear", "args": {"value": "B"}},
         {"action": "push_rear", "args": {"value": "C"}},
         {"action": "push_rear", "args": {"value": "D"}},
         {"action": "push_rear", "args": {"value": "E"}}],
    )
    assert_all_checks_hold(spec, rejection_trace)
    tampered_rejection = copy.deepcopy(rejection_trace)
    tampered_rejection["steps"][4]["state"]["items"].append("BAD")
    checks = spec_mod.independent_property_checks(spec, tampered_rejection)
    assert any(not item["holds"] and item["code"] == "rejection_preserves_state"
               and item["step"] == 5 for item in checks)
    assert any(not item["holds"] and item["code"] == "rejection_side_effects_absent" for item in checks)


def test_tampered_tree_trace_is_detected_by_property_checks():
    spec = example("editable_tree")
    actions = [
        {"action": "insert_child", "args": {"parent": "B", "side": "right", "label": "E"}},
        {"action": "delete_leaf", "args": {"label": "E"}},
        {"action": "delete_leaf", "args": {"label": "A"}},
        {"action": "delete_leaf", "args": {"label": "B"}},
        {"action": "insert_child", "args": {"parent": "C", "side": "left", "label": "F"}},
    ]
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    assert_all_checks_hold(spec, trace)

    tampered_missing = copy.deepcopy(trace)
    tampered_missing["steps"][0]["state"]["preorder"].remove("E")
    checks = spec_mod.independent_property_checks(spec, tampered_missing)
    assert any(not item["holds"] and item["code"] == "tree_traversal_covers_nodes"
               and item["step"] == 1 for item in checks)
    assert any(not item["holds"] and item["code"] == "tree_traversals_match_structure"
               and item["step"] == 1 for item in checks)
    assert any(not item["holds"] and item["code"] == "step_state_matches_expected"
               and item["step"] == 1 for item in checks)

    tampered_initial = copy.deepcopy(trace)
    tampered_initial["initial_state"]["inorder"].remove("D")
    checks = spec_mod.independent_property_checks(spec, tampered_initial)
    assert any(not item["holds"] and item["code"] == "tree_traversal_covers_nodes"
               and item["step"] is None for item in checks)

    tampered_rejection = copy.deepcopy(trace)
    tampered_rejection["steps"][2]["state"]["root"] = "F"
    checks = spec_mod.independent_property_checks(spec, tampered_rejection)
    assert any(not item["holds"] and item["code"] == "rejection_preserves_state"
               and item["step"] == 3 for item in checks)

    tampered_structure = copy.deepcopy(trace)
    tampered_structure["steps"][0]["state"]["nodes"]["A"]["left"] = "A"
    checks = spec_mod.independent_property_checks(spec, tampered_structure)
    assert any(not item["holds"] and item["code"] == "tree_structure_valid" for item in checks)


def test_tampered_recursion_trace_is_detected_by_property_checks():
    spec = example("recursion_sum")
    actions = [{"action": "advance", "args": {}} for _ in range(8)]
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    assert_all_checks_hold(spec, trace)

    # 返回传播错误：第 6 步返回 1 被篡改为 99。
    tampered_return = copy.deepcopy(trace)
    assert tampered_return["steps"][5]["state"]["last_return"] == 1
    tampered_return["steps"][5]["state"]["last_return"] = 99
    checks = spec_mod.independent_property_checks(spec, tampered_return)
    assert any(not item["holds"] and item["code"] == "recursion_return_propagation"
               and item["step"] == 6 for item in checks)
    assert any(not item["holds"] and item["code"] == "recursion_state_matches_semantics"
               and item["step"] == 6 for item in checks)

    # 终态结果错误或未正确终止。
    tampered_terminal = copy.deepcopy(trace)
    tampered_terminal["terminal_state"]["last_return"] = 99
    checks = spec_mod.independent_property_checks(spec, tampered_terminal)
    assert any(not item["holds"] and item["code"] == "recursion_base_terminates" for item in checks)
    assert any(not item["holds"] and item["code"] == "terminal_state_matches_expected" for item in checks)

    tampered_finished = copy.deepcopy(trace)
    tampered_finished["steps"][-1]["state"]["finished"] = False
    tampered_finished["terminal_state"]["finished"] = False
    checks = spec_mod.independent_property_checks(spec, tampered_finished)
    assert any(not item["holds"] and item["code"] == "step_state_matches_expected" for item in checks)
    assert any(not item["holds"] and item["code"] == "recursion_base_terminates" for item in checks)

    # 接受标志与拒绝计数篡改。
    tampered_accept = copy.deepcopy(trace)
    tampered_accept["steps"][0]["accepted"] = False
    checks = spec_mod.independent_property_checks(spec, tampered_accept)
    assert any(not item["holds"] and item["code"] == "step_accepted_matches_expected"
               and item["step"] == 1 for item in checks)
    assert any(not item["holds"] and item["code"] == "accepted_count_matches_expected" for item in checks)


def test_property_checks_handle_malformed_trace_without_echoing():
    spec = example("linear_deque")
    for bad in (None, {}, {"schema": c.SEMANTIC_TRACE_SCHEMA}):
        checks = spec_mod.independent_property_checks(spec, bad)
        assert checks and all(item["holds"] is False for item in checks)
        assert set(checks[0]) == {"code", "holds", "step"}
    trace = spec_mod.evaluate_teaching_spec(spec, [{"action": "reset", "args": {}}])
    tampered = copy.deepcopy(trace)
    tampered["steps"][0]["index"] = 2
    checks = spec_mod.independent_property_checks(spec, tampered)
    assert any(not item["holds"] and item["code"] == "trace_step_structure_valid" for item in checks)
    with pytest.raises(ValueError):
        spec_mod.independent_property_checks({"bad": "spec"}, trace)


def test_many_rejections_keep_trace_valid_with_violation_cap():
    spec = example("linear_deque")
    actions = (
        [{"action": "push_rear", "args": {"value": f"V{i}"}} for i in range(4)]
        + [{"action": "push_rear", "args": {"value": "X"}} for _ in range(60)]
    )
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    assert len(trace["steps"]) == 64
    assert len(trace["violations"]) <= 32
    assert trace["violations"][0] == {"code": "violations_truncated", "step": None}
    c.validate_semantic_trace(trace, spec)
    checks = spec_mod.independent_property_checks(spec, trace)
    assert any(item["code"] == "violations_truncated" for item in trace["violations"])
    assert any(not item["holds"] for item in checks) is False


def test_function_surface_and_examples_helper_names():
    specs = spec_mod.example_teaching_specs()
    assert sorted(specs) == ["editable_tree", "linear_deque", "recursion_sum"]
    for name in sorted(specs):
        trace = spec_mod.evaluate_teaching_spec(specs[name], [])
        assert trace["schema"] == c.SEMANTIC_TRACE_SCHEMA
        c.validate_semantic_trace(trace, specs[name])
        assert_all_checks_hold(specs[name], trace)
