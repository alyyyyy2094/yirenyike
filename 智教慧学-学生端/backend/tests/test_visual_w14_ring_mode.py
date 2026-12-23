"""W14 线性语义族 ring 模式（循环队列）测试。零模型、零网络、零数据库、零文件写入。

覆盖冻结接口：semantics.storage="ring" 的 linear_sequence 规格，slot 数组与 head/tail/count/
wrap_count 回绕指针、逻辑序列 items 一致性、满/空拒绝保持完整状态、reset 恢复初态与
wrap_count 归零，以及 extension_topics.json 的 circular_queue 主题切换为 ring 模式。
"""
import copy
import json
import re

from app.services import visual_teaching_spec as spec_mod
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_extension as extension

RING_OBSERVABLES = ("slots", "head", "tail", "count", "wrap_count")
RING_STATE_FIELDS = ("items", "size", "last_result") + RING_OBSERVABLES
LEGACY_LINEAR_CHECK_CODES = frozenset({"linear_size_matches_items", "linear_capacity_respected"})
KNOWN_NON_RING_CHECK_CODES = frozenset({
    "step_state_matches_expected",
    "step_observables_match_state",
    "step_accepted_matches_expected",
    "step_violation_matches",
    "accepted_count_matches_expected",
    "spec_trace_digest_matches",
    "initial_state_matches_expected",
    "terminal_state_matches_expected",
    "trace_step_structure_valid",
    "rejection_preserves_state",
    "rejection_side_effects_absent",
    "linear_items_match_semantics",
    "linear_reset_restores_initial",
    "linear_size_matches_items",
    "linear_capacity_respected",
})


def ring_spec():
    """按冻结接口构造 capacity=3、初值 [1, 2] 的 ring 模式循环队列规格。"""
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": "circular_queue_ring",
        "source": {
            "origin": "clarified_default",
            "references": ["W14 循环队列 ring 模式合成教学规格"],
        },
        "semantics": {
            "family": "linear_sequence",
            "front": "left",
            "rear": "right",
            "capacity": 3,
            "empty_removal": "reject",
            "elements": ["number"],
            "storage": "ring",
        },
        "initial_state": {
            "items": [1, 2],
            "size": 2,
            "last_result": None,
            "slots": [1, 2, None],
            "head": 0,
            "tail": 2,
            "count": 2,
            "wrap_count": 0,
            "items_on_rejection": [1, 2],
            "initial_items": [1, 2],
        },
        "actions": [
            {
                "name": "push_rear",
                "kind": "mutation",
                "params": [{"name": "value", "kind": "number", "required": True}],
                "preconditions": ["当前容量未满（count 小于 3）"],
                "completion": {
                    "timing": "after_action",
                    "observables": [
                        "items", "size", "slots", "head", "tail", "count", "wrap_count",
                    ],
                },
                "rejection": {
                    "preserves_state": True,
                    "feedback_required": True,
                    "observables": [
                        "items", "size", "slots", "head", "tail", "count", "wrap_count",
                        "items_on_rejection",
                    ],
                },
            },
            {
                "name": "pop_front",
                "kind": "query",
                "params": [],
                "preconditions": ["当前队列非空"],
                "completion": {
                    "timing": "after_action",
                    "observables": [
                        "items", "size", "last_result", "slots", "head", "tail", "count",
                        "wrap_count",
                    ],
                },
                "rejection": {
                    "preserves_state": True,
                    "feedback_required": True,
                    "observables": [
                        "items", "size", "last_result", "slots", "head", "tail", "count",
                        "wrap_count", "items_on_rejection",
                    ],
                },
            },
            {
                "name": "peek_front",
                "kind": "query",
                "params": [],
                "preconditions": ["当前队列非空"],
                "completion": {
                    "timing": "after_action",
                    "observables": [
                        "items", "size", "last_result", "slots", "head", "tail", "count",
                        "wrap_count",
                    ],
                },
                "rejection": {
                    "preserves_state": True,
                    "feedback_required": True,
                    "observables": [
                        "items", "size", "last_result", "slots", "head", "tail", "count",
                        "wrap_count", "items_on_rejection",
                    ],
                },
            },
            {
                "name": "reset",
                "kind": "reset",
                "params": [],
                "preconditions": [],
                "completion": {
                    "timing": "restore",
                    "observables": [
                        "items", "size", "last_result", "slots", "head", "tail", "count",
                        "wrap_count",
                    ],
                },
            },
        ],
        "observables": {
            "items": {
                "kind": "array", "item_kind": "number", "compare": "exact",
                "timing": "after_action",
                "meaning": "逻辑队列顺序：左端为队首（front），右端为队尾（rear），与回绕位置无关",
            },
            "size": {"kind": "number", "compare": "exact", "timing": "after_action"},
            "last_result": {
                "kind": "number", "nullable": True, "compare": "exact",
                "timing": "after_action", "meaning": "最近一次出队或查看队首的结果",
            },
            "slots": {
                "kind": "array", "item_kind": "number", "compare": "exact",
                "timing": "after_action", "meaning": "固定容量槽位数组，空槽位为 null",
            },
            "head": {
                "kind": "number", "compare": "exact", "timing": "after_action",
                "meaning": "队首所在物理槽位下标",
            },
            "tail": {
                "kind": "number", "compare": "exact", "timing": "after_action",
                "meaning": "下一个入队写入的物理槽位下标",
            },
            "count": {
                "kind": "number", "compare": "exact", "timing": "after_action",
                "meaning": "当前元素个数",
            },
            "wrap_count": {
                "kind": "number", "compare": "exact", "timing": "after_action",
                "meaning": "head 或 tail 越过容量末端回绕的次数",
            },
            "items_on_rejection": {
                "kind": "array", "item_kind": "number", "compare": "exact",
                "timing": "on_rejection", "meaning": "拒绝时保持不变的元素序列",
            },
            "initial_items": {
                "kind": "array", "item_kind": "number", "compare": "exact",
                "timing": "initial", "meaning": "冻结初态元素序列",
            },
        },
        "invariants": [
            {"id": "size_equals_items_length", "check": "size 始终等于 items 长度",
             "observables": ["size", "items"]},
            {"id": "capacity_not_exceeded", "check": "items 长度不超过容量 3",
             "observables": ["items"]},
            {"id": "ring_items_follow_head_slots",
             "check": "items 等于从 head 起按 count 读取并解回绕的槽位序列",
             "observables": ["items", "slots", "head", "count"]},
            {"id": "ring_tail_matches_head_count",
             "check": "tail 始终等于 (head + count) 对容量 3 取模",
             "observables": ["tail", "head", "count"]},
            {"id": "empty_removal_preserves_state", "check": "空队出队或查看被拒绝且状态保持",
             "observables": ["items", "size"]},
        ],
        "acceptance": [
            {"id": "circular_queue_ring_c1",
             "check": "逻辑入队回绕、出队、查看、满容量拒绝、空队拒绝与复位均符合 ring 约定",
             "observables": ["items", "size", "last_result", "slots", "head", "tail",
                             "count", "wrap_count"]},
        ],
        "presentation": {
            "front_label": "队首", "rear_label": "队尾",
            "inner_structure": "固定容量数组加回绕指针", "show_feedback": True,
        },
        "compatibility": {"state_schema": "circular_queue_ring.v1"},
    }


def _full_actions():
    """容量 3、初值 [1, 2] 的冻结逐步算例：含回绕、满拒绝、空拒绝与复位。"""
    return [
        {"action": "push_rear", "args": {"value": 3}},
        {"action": "pop_front", "args": {}},
        {"action": "push_rear", "args": {"value": 4}},
        {"action": "push_rear", "args": {"value": 5}},
        {"action": "pop_front", "args": {}},
        {"action": "pop_front", "args": {}},
        {"action": "pop_front", "args": {}},
        {"action": "peek_front", "args": {}},
        {"action": "pop_front", "args": {}},
        {"action": "reset", "args": {}},
    ]


def _initial_view():
    return {
        "items": [1, 2], "size": 2, "last_result": None,
        "slots": [1, 2, None], "head": 0, "tail": 2, "count": 2, "wrap_count": 0,
    }


def _expected_full_views():
    return [
        # 1 push_rear 3：写入 slots[2]，tail 由 2 回绕到 0，wrap_count +1。
        {"items": [1, 2, 3], "size": 3, "last_result": None,
         "slots": [1, 2, 3], "head": 0, "tail": 0, "count": 3, "wrap_count": 1},
        # 2 pop_front：读出并清空 slots[0]=1，head 推进到 1。
        {"items": [2, 3], "size": 2, "last_result": 1,
         "slots": [None, 2, 3], "head": 1, "tail": 0, "count": 2, "wrap_count": 1},
        # 3 push_rear 4：写入 slots[0]，tail 推进到 1，未越界不回绕。
        {"items": [2, 3, 4], "size": 3, "last_result": 1,
         "slots": [4, 2, 3], "head": 1, "tail": 1, "count": 3, "wrap_count": 1},
        # 4 push_rear 5：满容量拒绝，状态与第 3 步完全一致。
        {"items": [2, 3, 4], "size": 3, "last_result": 1,
         "slots": [4, 2, 3], "head": 1, "tail": 1, "count": 3, "wrap_count": 1},
        # 5 pop_front：读出 slots[1]=2，head 推进到 2，逻辑序列解回绕为 [3, 4]。
        {"items": [3, 4], "size": 2, "last_result": 2,
         "slots": [4, None, 3], "head": 2, "tail": 1, "count": 2, "wrap_count": 1},
        # 6 pop_front：读出 slots[2]=3，旧 head==capacity-1 使 wrap_count +1，head 回绕到 0。
        {"items": [4], "size": 1, "last_result": 3,
         "slots": [4, None, None], "head": 0, "tail": 1, "count": 1, "wrap_count": 2},
        # 7 pop_front：读出 slots[0]=4，head 推进到 1，队列清空。
        {"items": [], "size": 0, "last_result": 4,
         "slots": [None, None, None], "head": 1, "tail": 1, "count": 0, "wrap_count": 2},
        # 8 peek_front：空队拒绝，状态与第 7 步一致（含 last_result）。
        {"items": [], "size": 0, "last_result": 4,
         "slots": [None, None, None], "head": 1, "tail": 1, "count": 0, "wrap_count": 2},
        # 9 pop_front：空队拒绝，状态与第 7 步一致。
        {"items": [], "size": 0, "last_result": 4,
         "slots": [None, None, None], "head": 1, "tail": 1, "count": 0, "wrap_count": 2},
        # 10 reset：恢复初态且 wrap_count 归零。
        {"items": [1, 2], "size": 2, "last_result": None,
         "slots": [1, 2, None], "head": 0, "tail": 2, "count": 2, "wrap_count": 0},
    ]


def _view(state):
    return {name: state[name] for name in RING_STATE_FIELDS}


def _trace(spec, actions):
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    contracts.validate_semantic_trace(trace, spec)
    return trace


def _check_rows(spec, trace):
    checks = spec_mod.independent_property_checks(spec, trace)
    assert checks
    for item in checks:
        assert set(item) == {"code", "holds", "step"}
        assert item["holds"] is True, item
        assert isinstance(item["holds"], bool)
        assert item["step"] is None or type(item["step"]) is int
        assert re.fullmatch(r"[a-z][a-z0-9_]{0,63}", item["code"])
    return checks


def _ring_engine(spec):
    return spec_mod._engine_for(spec, spec_mod.FAMILY_LINEAR)


def _ring_state_check_failures(spec, state):
    results = spec_mod._linear_state_checks(state, 1, _ring_engine(spec))
    return [code for code, holds, _ in results if not holds]


def _extension_topics():
    fixture = json.loads(extension.EXTENSION_FIXTURE_PATH.read_text(encoding="utf-8"))
    return {topic["id"]: topic for topic in fixture["topics"]}


def test_ring_spec_is_valid_json_serializable_and_immutable():
    spec = ring_spec()
    contracts.validate_teaching_spec(spec)
    spec_mod.evaluate_teaching_spec(spec, [])
    digest = contracts.teaching_spec_digest(spec)
    assert len(digest) == 64
    payload = json.dumps(spec, ensure_ascii=False, sort_keys=True)
    assert json.loads(payload) == spec

    semantics = spec["semantics"]
    assert semantics["family"] == "linear_sequence"
    assert semantics["front"] == "left"
    assert semantics["rear"] == "right"
    assert semantics["capacity"] == 3
    assert semantics["empty_removal"] == "reject"
    assert semantics["elements"] == ["number"]
    assert semantics["storage"] == "ring"

    initial = spec["initial_state"]
    assert initial == {
        "items": [1, 2],
        "size": 2,
        "last_result": None,
        "slots": [1, 2, None],
        "head": 0,
        "tail": 2,
        "count": 2,
        "wrap_count": 0,
        "items_on_rejection": [1, 2],
        "initial_items": [1, 2],
    }
    for name in ("items", "size", "last_result", "items_on_rejection", "initial_items"):
        assert name in spec["observables"]
    for name in RING_OBSERVABLES:
        assert name in spec["observables"], name

    # 规格与动作序列不得被求值过程改写。
    before = copy.deepcopy(spec)
    actions = _full_actions()
    before_actions = copy.deepcopy(actions)
    spec_mod.evaluate_teaching_spec(spec, actions)
    assert spec == before
    assert actions == before_actions


def test_ring_preflight_trace_passes_all_property_checks():
    spec = ring_spec()
    actions = [
        {"action": "push_rear", "args": {"value": 3}},
        {"action": "pop_front", "args": {}},
        {"action": "peek_front", "args": {}},
    ]
    trace = _trace(spec, actions)
    assert trace["schema"] == contracts.SEMANTIC_TRACE_SCHEMA
    assert trace["spec_digest"] == contracts.teaching_spec_digest(spec)
    assert trace["violations"] == []
    assert _view(trace["initial_state"]) == _initial_view()
    assert trace["initial_state"]["items_on_rejection"] == [1, 2]
    assert trace["initial_state"]["initial_items"] == [1, 2]

    states = [_view(step["state"]) for step in trace["steps"]]
    assert states == [
        {"items": [1, 2, 3], "size": 3, "last_result": None,
         "slots": [1, 2, 3], "head": 0, "tail": 0, "count": 3, "wrap_count": 1},
        {"items": [2, 3], "size": 2, "last_result": 1,
         "slots": [None, 2, 3], "head": 1, "tail": 0, "count": 2, "wrap_count": 1},
        {"items": [2, 3], "size": 2, "last_result": 2,
         "slots": [None, 2, 3], "head": 1, "tail": 0, "count": 2, "wrap_count": 1},
    ]
    assert all(step["accepted"] for step in trace["steps"])
    # 每步都暴露 ring 可观察字段。
    for step in trace["steps"]:
        for name in RING_OBSERVABLES:
            assert name in step["observables"], (step["index"], name)
        assert step["state"]["items_on_rejection"] == step["state"]["items"]
        assert step["state"]["size"] == step["state"]["count"] == len(step["state"]["items"])

    checks = _check_rows(spec, trace)
    codes = {item["code"] for item in checks}
    assert "initial_state_matches_expected" in codes
    assert "terminal_state_matches_expected" in codes
    # ring 模式必须有超出旧有长度/容量检查之外的独立一致性检查。
    assert codes - KNOWN_NON_RING_CHECK_CODES, codes


def test_ring_wraparound_stepwise_states_and_exact_violations():
    spec = ring_spec()
    trace = _trace(spec, _full_actions())
    assert _view(trace["initial_state"]) == _initial_view()
    assert [_view(step["state"]) for step in trace["steps"]] == _expected_full_views()
    assert [step["accepted"] for step in trace["steps"]] == [
        True, True, True, False, True, True, True, False, False, True,
    ]
    assert trace["violations"] == [
        {"code": "capacity_full", "step": 4},
        {"code": "empty_removal_rejected", "step": 8},
        {"code": "empty_removal_rejected", "step": 9},
    ]
    # 拒绝步骤保持上一状态（逐字段全等，含 slots/head/tail/count/wrap_count/last_result）。
    assert trace["steps"][3]["state"] == trace["steps"][2]["state"]
    assert trace["steps"][7]["state"] == trace["steps"][6]["state"]
    assert trace["steps"][8]["state"] == trace["steps"][6]["state"]
    # reset 恢复初态并清空最近结果，wrap_count 归零。
    assert trace["terminal_state"] == trace["initial_state"]
    assert trace["terminal_state"]["wrap_count"] == 0
    assert trace["terminal_state"]["last_result"] is None
    # 逻辑序列始终按 head 起算，且长度一致、tail 与 head+count 同步。
    for step in trace["steps"]:
        state = step["state"]
        assert state["size"] == state["count"] == len(state["items"])
        assert len(state["slots"]) == 3
        assert state["tail"] == (state["head"] + state["count"]) % 3
        expected_items = [state["slots"][(state["head"] + offset) % 3]
                          for offset in range(state["count"])]
        assert state["items"] == expected_items
        assert state["items_on_rejection"] == state["items"]
    _check_rows(spec, trace)


def test_ring_rejections_preserve_full_state_and_report_exact_codes():
    spec = ring_spec()
    actions = [
        {"action": "push_rear", "args": {"value": 3}},
        {"action": "push_rear", "args": {"value": 4}},
        {"action": "pop_front", "args": {}},
        {"action": "pop_front", "args": {}},
        {"action": "pop_front", "args": {}},
        {"action": "peek_front", "args": {}},
        {"action": "pop_front", "args": {}},
    ]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [
        True, False, True, True, True, False, False,
    ]
    assert trace["violations"] == [
        {"code": "capacity_full", "step": 2},
        {"code": "empty_removal_rejected", "step": 6},
        {"code": "empty_removal_rejected", "step": 7},
    ]
    # 满容量拒绝：保持满队列的完整 ring 状态。
    full = trace["steps"][0]["state"]
    rejected_full = trace["steps"][1]["state"]
    assert rejected_full == full
    assert _view(rejected_full) == {
        "items": [1, 2, 3], "size": 3, "last_result": None,
        "slots": [1, 2, 3], "head": 0, "tail": 0, "count": 3, "wrap_count": 1,
    }
    # 空队拒绝：保持空队列的完整 ring 状态（含 last_result 不清空）。
    empty = trace["steps"][4]["state"]
    assert _view(empty) == {
        "items": [], "size": 0, "last_result": 3,
        "slots": [None, None, None], "head": 0, "tail": 0, "count": 0, "wrap_count": 2,
    }
    for index in (5, 6):
        rejected = trace["steps"][index]["state"]
        assert rejected == empty
        assert "items_on_rejection" in trace["steps"][index]["observables"]
        assert trace["steps"][index]["observables"]["items_on_rejection"] == []
        for name in RING_OBSERVABLES:
            assert rejected[name] == empty[name]
            assert name in trace["steps"][index]["observables"]

    checks = _check_rows(spec, trace)
    rejection_checks = [item for item in checks if item["code"] == "rejection_preserves_state"]
    assert rejection_checks
    assert all(item["holds"] is True for item in rejection_checks)
    assert {item["step"] for item in rejection_checks} >= {2, 6, 7}
    side_effects = [item for item in checks if item["code"] == "rejection_side_effects_absent"]
    assert side_effects and all(item["holds"] is True for item in side_effects)


def test_ring_peek_front_only_updates_last_result():
    spec = ring_spec()
    actions = [
        {"action": "peek_front", "args": {}},
        {"action": "push_rear", "args": {"value": 3}},
        {"action": "peek_front", "args": {}},
        {"action": "pop_front", "args": {}},
        {"action": "peek_front", "args": {}},
        {"action": "reset", "args": {}},
        {"action": "peek_front", "args": {}},
    ]
    trace = _trace(spec, actions)
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []

    def without_result(state):
        return {name: value for name, value in _view(state).items() if name != "last_result"}

    def state_before(index):
        return trace["initial_state"] if index == 0 else trace["steps"][index - 1]["state"]

    for position in (0, 2, 4, 6):
        state = trace["steps"][position]["state"]
        assert without_result(state) == without_result(state_before(position))
    assert [trace["steps"][i]["state"]["last_result"] for i in (0, 2, 4, 6)] == [1, 1, 2, 1]
    assert trace["steps"][0]["state"]["wrap_count"] == 0
    assert _view(trace["terminal_state"]) == {
        "items": [1, 2], "size": 2, "last_result": 1,
        "slots": [1, 2, None], "head": 0, "tail": 2, "count": 2, "wrap_count": 0,
    }
    _check_rows(spec, trace)


def test_ring_reset_restores_initial_state_and_clears_wrap_count():
    spec = ring_spec()
    actions = _full_actions()[:-1] + [{"action": "reset", "args": {}}]
    trace = _trace(spec, actions)
    before_reset = trace["steps"][-2]["state"]
    assert before_reset["wrap_count"] == 2
    after_reset = trace["steps"][-1]["state"]
    assert after_reset == trace["initial_state"]
    assert _view(after_reset) == _initial_view()
    assert after_reset["slots"] == [1, 2, None]
    assert after_reset["wrap_count"] == 0
    assert after_reset["last_result"] is None
    assert after_reset["items"] == [1, 2]
    assert after_reset["size"] == after_reset["count"] == 2
    assert trace["steps"][-1]["accepted"] is True
    _check_rows(spec, trace)


def _ring_tamper_cases():
    def mutate_slots_value(state):
        state["slots"][1] = 9

    def mutate_slots_length(state):
        state["slots"] = list(state["slots"]) + [None]

    def mutate_head(state):
        state["head"] = 2

    def mutate_items_value(state):
        state["items"] = [9, 3]

    def mutate_items_length(state):
        state["items"] = [2]
        state["size"] = 1

    return {
        "slots_value": mutate_slots_value,
        "slots_length": mutate_slots_length,
        "head": mutate_head,
        "items_value": mutate_items_value,
        "items_length": mutate_items_length,
    }


def test_tampered_ring_slots_head_or_items_are_flagged():
    spec = ring_spec()
    actions = [
        {"action": "push_rear", "args": {"value": 3}},
        {"action": "pop_front", "args": {}},
    ]
    trace = _trace(spec, actions)
    _check_rows(spec, trace)
    base_state = trace["steps"][1]["state"]
    assert _view(base_state) == {
        "items": [2, 3], "size": 2, "last_result": 1,
        "slots": [None, 2, 3], "head": 1, "tail": 0, "count": 2, "wrap_count": 1,
    }
    # 未篡改状态不得被 ring 一致性检查误报。
    assert _ring_state_check_failures(spec, base_state) == []

    for name, mutate in _ring_tamper_cases().items():
        tampered = copy.deepcopy(trace)
        mutate(tampered["steps"][1]["state"])
        checks = spec_mod.independent_property_checks(spec, tampered)
        failed_codes = [item["code"] for item in checks if not item["holds"]]
        assert "step_state_matches_expected" in failed_codes, (name, failed_codes)
        # 不能只依赖 step_state_matches_expected，必须出现其它独立检查失败。
        assert any(code != "step_state_matches_expected" for code in failed_codes), (
            name, failed_codes,
        )
        ring_specific = [code for code in failed_codes
                         if code not in KNOWN_NON_RING_CHECK_CODES]
        assert ring_specific, (name, failed_codes)
        # 直接针对 ring 状态一致性检查：篡改后必须出现非旧有长度/容量检查的失败项。
        ring_failures = _ring_state_check_failures(spec, tampered["steps"][1]["state"])
        assert ring_failures, name
        assert set(ring_failures) - LEGACY_LINEAR_CHECK_CODES, (name, ring_failures)


def _list_mode_spec(spec):
    """去掉 storage 与 ring 字段，回到默认 list 行为的同源规格。"""
    result = copy.deepcopy(spec)
    result["topic"] = "circular_queue_list_mode"
    result["semantics"].pop("storage", None)
    for name in RING_OBSERVABLES:
        result["observables"].pop(name, None)
        result["initial_state"].pop(name, None)
    for action in result["actions"]:
        for block in ("completion", "rejection"):
            if block in action:
                action[block]["observables"] = [
                    name for name in action[block]["observables"]
                    if name not in RING_OBSERVABLES
                ]
    result["invariants"] = [
        item for item in result["invariants"]
        if not set(item["observables"]) & set(RING_OBSERVABLES)
    ]
    for item in result["acceptance"]:
        item["observables"] = [
            name for name in item["observables"] if name not in RING_OBSERVABLES
        ]
    return result


def test_default_list_storage_behavior_is_unchanged_and_logically_equivalent():
    ring = ring_spec()
    list_spec = _list_mode_spec(ring)
    assert "storage" not in list_spec["semantics"]
    contracts.validate_teaching_spec(list_spec)
    for name in RING_OBSERVABLES:
        assert name not in list_spec["observables"]
        assert name not in list_spec["initial_state"]

    actions = _full_actions()
    list_trace = _trace(list_spec, actions)
    ring_trace = _trace(ring, actions)
    for step in list_trace["steps"]:
        for name in RING_OBSERVABLES:
            assert name not in step["state"]
            assert name not in step["observables"]

    def logical(step):
        state = step["state"]
        return (step["accepted"], state["items"], state["size"], state["last_result"])

    assert [logical(step) for step in list_trace["steps"]] == [
        logical(step) for step in ring_trace["steps"]
    ]
    assert list_trace["violations"] == ring_trace["violations"]
    assert list_trace["initial_state"]["items"] == [1, 2]
    assert list_trace["initial_state"]["size"] == 2
    assert list_trace["initial_state"]["last_result"] is None
    _check_rows(list_spec, list_trace)


def test_extension_circular_queue_topic_uses_ring_storage_and_ring_observables():
    topics = _extension_topics()
    assert "circular_queue" in topics
    topic = topics["circular_queue"]
    spec = topic["spec"]
    contracts.validate_teaching_spec(spec)
    assert spec["semantics"]["family"] == "linear_sequence"
    assert spec["semantics"]["capacity"] == 3
    assert spec["semantics"]["storage"] == "ring"
    for name in RING_OBSERVABLES:
        assert name in spec["observables"], name

    preflight = spec_mod.evaluate_teaching_spec(spec, copy.deepcopy(topic["preflight_actions"]))
    contracts.validate_semantic_trace(preflight, spec)
    assert all(item["holds"] is True
               for item in spec_mod.independent_property_checks(spec, preflight))
    initial = preflight["initial_state"]
    assert initial["items"] == [1, 2]
    assert initial["slots"] == [1, 2, None]
    assert initial["head"] == 0
    assert initial["tail"] == 2
    assert initial["count"] == 2
    assert initial["wrap_count"] == 0

    assert topic["semantic_cases"]
    for case in topic["semantic_cases"]:
        case_trace = spec_mod.evaluate_teaching_spec(spec, copy.deepcopy(case["actions"]))
        contracts.validate_semantic_trace(case_trace, spec)
        checks = spec_mod.independent_property_checks(spec, case_trace)
        assert all(item["holds"] is True for item in checks), case["name"]
        assert case_trace.get("violations", []) == case.get("violations", []), case["name"]
        for name in RING_OBSERVABLES:
            assert name in case_trace["terminal_state"], (case["name"], name)


def test_extension_validation_still_reports_fourteen_topics_and_all_scenarios():
    report = extension.run_extension_validation()
    summary = report["summary"]
    assert summary["all_ok"] is True
    assert summary["topic_count"] == 14
    assert summary["frozen_topic_count"] == 4
    assert summary["extension_topic_count"] == 10
    assert summary["scenario_count"] == 98
    assert summary["scenarios_passed"] == 98
    assert summary["real_model_calls"] == 0
    assert summary["network_calls"] == 0
    assert summary["browser_containers"] == 0
    assert summary["tokens"] == 0
    assert summary["unknown_tokens"] == 0
    assert report["paid_models_called"] is False
    assert report["schema"] == extension.SCHEMA
    ids = {row["id"] for row in report["topics"]}
    assert "circular_queue" in ids
    assert len(ids) == 14
    for row in report["topics"]:
        assert row["ok"] is True
        assert row["semantic_ok"] is True
        assert row["controls_ok"] is True
        assert row["compose_protocol_ok"] is True
        assert row["passed"] == row["total"] == 7
