"""W14 multi_stack 语义族测试：共享栈 shared 与双栈队列 queue_adapter 冻结接口。

零模型、零网络、零数据库、零文件写入；只读冻结夹具与共享契约校验函数，仅通过
evaluate_teaching_spec / independent_property_checks / validate_teaching_spec 等公开入口
验证语义：shared 模式的双栈共享物理槽位布局、queue_adapter 模式的双栈队列内部状态与
transfer_count、满/空拒绝保持完整状态、reset 恢复初态，以及扩展夹具与 10×7 场景矩阵。
"""
import copy
import json
import re

import pytest

from app.services import visual_teaching_spec as spec_mod
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_extension as extension

MULTI_STACK_FAMILY = "multi_stack"
SHARED_MODE = "shared"
QUEUE_MODE = "queue_adapter"

SHARED_OBSERVABLES = (
    "slots", "stack_a", "stack_b", "size_a", "size_b", "count",
    "top_a", "top_b", "last_result",
)
SHARED_PUSH_OBSERVABLES = [
    "slots", "stack_a", "stack_b", "size_a", "size_b", "count", "top_a", "top_b",
]
SHARED_QUERY_OBSERVABLES = SHARED_PUSH_OBSERVABLES + ["last_result"]
SHARED_REJECTION_OBSERVABLES = SHARED_QUERY_OBSERVABLES + ["slots_on_rejection"]
SHARED_STEP_OBSERVABLES = frozenset(SHARED_PUSH_OBSERVABLES)
SHARED_FROZEN_CODES = frozenset({
    "multi_stack_slots_consistent",
    "multi_stack_capacity_respected",
    "multi_stack_reset_restores_initial",
})

QUEUE_OBSERVABLES = (
    "in_stack", "out_stack", "items", "size", "in_size", "out_size",
    "transfer_count", "last_result",
)
QUEUE_PUSH_OBSERVABLES = [
    "in_stack", "out_stack", "items", "size", "in_size", "out_size", "transfer_count",
]
QUEUE_QUERY_OBSERVABLES = QUEUE_PUSH_OBSERVABLES + ["last_result"]
QUEUE_REJECTION_OBSERVABLES = QUEUE_QUERY_OBSERVABLES + [
    "items_on_rejection", "in_stack_on_rejection", "out_stack_on_rejection",
]
QUEUE_STEP_OBSERVABLES = frozenset(QUEUE_PUSH_OBSERVABLES)
QUEUE_FROZEN_CODES = frozenset({
    "queue_adapter_stacks_consistent",
    "queue_adapter_capacity_respected",
    "queue_adapter_transfer_count_monotonic",
    "multi_stack_reset_restores_initial",
})

# 与具体语义族无关的通用结构检查码：篡改后不得只剩这些通用检查失败。
GENERIC_CHECK_CODES = frozenset({
    "step_state_matches_expected",
    "step_observables_match_state",
    "step_accepted_matches_expected",
    "step_violation_matches",
    "accepted_count_matches_expected",
    "spec_trace_digest_matches",
    "initial_state_matches_expected",
    "terminal_state_matches_expected",
    "trace_step_structure_valid",
    "trace_action_declared",
    "trace_action_valid",
    "trace_violations_valid",
    "rejection_preserves_state",
    "rejection_side_effects_absent",
})


# ---------------------------------------------------------------------------
# shared 模式规格与期望值
# ---------------------------------------------------------------------------

def _shared_initial_state(stack_a, stack_b, capacity):
    """按冻结物理布局推导初态：A 占 [0:size_a]，B 占 [capacity-size_b:capacity]。"""
    size_a = len(stack_a)
    size_b = len(stack_b)
    assert size_a + size_b <= capacity
    slots = (list(stack_a) + [None] * (capacity - size_a - size_b)
             + list(reversed(stack_b)))
    return {
        "slots": list(slots),
        "stack_a": list(stack_a),
        "stack_b": list(stack_b),
        "size_a": size_a,
        "size_b": size_b,
        "count": size_a + size_b,
        "top_a": size_a - 1,
        "top_b": capacity - size_b,
        "last_result": None,
        "initial_slots": list(slots),
        "initial_stack_a": list(stack_a),
        "initial_stack_b": list(stack_b),
        "slots_on_rejection": list(slots),
    }


def _shared_observables():
    return {
        "slots": {
            "kind": "array", "item_kind": "mixed", "compare": "exact",
            "timing": "after_action",
            "meaning": "固定容量物理槽位数组，由栈 A 区、空位 null 与栈 B 区共享",
        },
        "stack_a": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "after_action", "meaning": "栈 A 自栈底到栈顶的元素序列",
        },
        "stack_b": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "after_action", "meaning": "栈 B 自栈底到栈顶的元素序列",
        },
        "size_a": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "size_b": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "count": {
            "kind": "number", "compare": "exact", "timing": "after_action",
            "meaning": "两栈当前元素总数",
        },
        "top_a": {
            "kind": "number", "compare": "exact", "timing": "after_action",
            "meaning": "栈 A 栈顶槽位下标，空栈为 -1",
        },
        "top_b": {
            "kind": "number", "compare": "exact", "timing": "after_action",
            "meaning": "栈 B 栈顶槽位下标，空栈为容量",
        },
        "last_result": {
            "kind": "string", "nullable": True, "compare": "exact",
            "timing": "after_action", "meaning": "最近一次出栈或查看栈顶的结果",
        },
        "initial_slots": {
            "kind": "array", "item_kind": "mixed", "compare": "exact",
            "timing": "initial", "meaning": "冻结初态物理槽位",
        },
        "initial_stack_a": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "initial", "meaning": "冻结初态栈 A",
        },
        "initial_stack_b": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "initial", "meaning": "冻结初态栈 B",
        },
        "slots_on_rejection": {
            "kind": "array", "item_kind": "mixed", "compare": "exact",
            "timing": "on_rejection", "meaning": "拒绝时保持不变的物理槽位",
        },
    }


def _shared_push_action(name, capacity):
    return {
        "name": name,
        "kind": "mutation",
        "params": [{"name": "value", "kind": "string", "required": True}],
        "preconditions": [f"物理槽位未满（size_a + size_b 小于 {capacity}）"],
        "completion": {
            "timing": "after_action", "observables": list(SHARED_PUSH_OBSERVABLES),
        },
        "rejection": {
            "preserves_state": True,
            "feedback_required": True,
            "observables": list(SHARED_REJECTION_OBSERVABLES),
        },
    }


def _shared_query_action(name, preconditions):
    return {
        "name": name,
        "kind": "query",
        "params": [],
        "preconditions": list(preconditions),
        "completion": {
            "timing": "after_action", "observables": list(SHARED_QUERY_OBSERVABLES),
        },
        "rejection": {
            "preserves_state": True,
            "feedback_required": True,
            "observables": list(SHARED_REJECTION_OBSERVABLES),
        },
    }


def shared_spec(capacity=4, stack_a=("A",), stack_b=("B",)):
    """按冻结接口构造 multi_stack shared 模式规格（默认 A/B、容量 4）。"""
    stack_a = list(stack_a)
    stack_b = list(stack_b)
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": "two_stacks_shared",
        "source": {
            "origin": "clarified_default",
            "references": ["W14 共享栈 multi_stack shared 模式合成教学规格"],
        },
        "semantics": {
            "family": MULTI_STACK_FAMILY,
            "mode": SHARED_MODE,
            "capacity": capacity,
            "elements": ["string"],
        },
        "initial_state": _shared_initial_state(stack_a, stack_b, capacity),
        "actions": [
            _shared_push_action("push_a", capacity),
            _shared_push_action("push_b", capacity),
            _shared_query_action("pop_a", ["栈 A 非空（size_a 大于 0）"]),
            _shared_query_action("pop_b", ["栈 B 非空（size_b 大于 0）"]),
            _shared_query_action("peek_a", ["栈 A 非空（size_a 大于 0）"]),
            _shared_query_action("peek_b", ["栈 B 非空（size_b 大于 0）"]),
            {
                "name": "reset",
                "kind": "reset",
                "params": [],
                "preconditions": [],
                "completion": {
                    "timing": "restore",
                    "observables": list(SHARED_QUERY_OBSERVABLES),
                },
            },
        ],
        "observables": _shared_observables(),
        "invariants": [
            {"id": "multi_stack_slots_follow_stacks",
             "check": "stack_a 等于 slots[:size_a]，stack_b 等于 slots[capacity-size_b:] 的反序",
             "observables": ["slots", "stack_a", "stack_b", "size_a", "size_b"]},
            {"id": "multi_stack_count_within_capacity",
             "check": "count 等于 size_a + size_b 且不超过容量",
             "observables": ["size_a", "size_b", "count"]},
            {"id": "multi_stack_rejection_preserves_state",
             "check": "满容量入栈或空栈出栈查看被拒绝且完整状态保持",
             "observables": ["slots", "stack_a", "stack_b", "last_result"]},
            {"id": "multi_stack_reset_restores_initial",
             "check": "复位恢复初始槽位、两栈内容并清空最近结果",
             "observables": ["slots", "stack_a", "stack_b", "last_result"]},
        ],
        "acceptance": [
            {"id": "two_stacks_shared_c1",
             "check": "共享槽位入栈、出栈、查看、满容量拒绝、空栈拒绝与复位均符合 shared 约定",
             "observables": list(SHARED_OBSERVABLES)},
        ],
        "presentation": {
            "inner_structure": "固定容量槽位数组，A 从左端增长、B 从右端增长",
            "show_feedback": True,
        },
        "compatibility": {"state_schema": "two_stacks_shared.v1"},
    }


def _shared_view():
    return {
        "slots": ["A", None, None, "B"],
        "stack_a": ["A"],
        "stack_b": ["B"],
        "size_a": 1,
        "size_b": 1,
        "count": 2,
        "top_a": 0,
        "top_b": 3,
        "last_result": None,
    }


def _shared_verification_actions():
    """冻结验算例：push_a C → push_b D → push_a E（满拒绝）→ peek_a → reset。"""
    return [
        {"action": "push_a", "args": {"value": "C"}},
        {"action": "push_b", "args": {"value": "D"}},
        {"action": "push_a", "args": {"value": "E"}},
        {"action": "peek_a", "args": {}},
        {"action": "reset", "args": {}},
    ]


def _shared_verification_views():
    return [
        # push_a C：写入 slots[1]=C，size_a=2，top_a=1。
        {"slots": ["A", "C", None, "B"], "stack_a": ["A", "C"], "stack_b": ["B"],
         "size_a": 2, "size_b": 1, "count": 3, "top_a": 1, "top_b": 3,
         "last_result": None},
        # push_b D：写入 slots[capacity-size_b-1]=slots[2]=D，size_b=2，top_b=2。
        {"slots": ["A", "C", "D", "B"], "stack_a": ["A", "C"], "stack_b": ["B", "D"],
         "size_a": 2, "size_b": 2, "count": 4, "top_a": 1, "top_b": 2,
         "last_result": None},
        # push_a E：满容量拒绝，完整状态不变。
        {"slots": ["A", "C", "D", "B"], "stack_a": ["A", "C"], "stack_b": ["B", "D"],
         "size_a": 2, "size_b": 2, "count": 4, "top_a": 1, "top_b": 2,
         "last_result": None},
        # peek_a：仅 last_result 变为 C。
        {"slots": ["A", "C", "D", "B"], "stack_a": ["A", "C"], "stack_b": ["B", "D"],
         "size_a": 2, "size_b": 2, "count": 4, "top_a": 1, "top_b": 2,
         "last_result": "C"},
        # reset：恢复初态与 last_result。
        {"slots": ["A", None, None, "B"], "stack_a": ["A"], "stack_b": ["B"],
         "size_a": 1, "size_b": 1, "count": 2, "top_a": 0, "top_b": 3,
         "last_result": None},
    ]


# ---------------------------------------------------------------------------
# queue_adapter 模式规格与期望值
# ---------------------------------------------------------------------------

def _queue_initial_state(in_stack, out_stack):
    """按冻结规则推导初态：逻辑 items = reversed(out_stack) + in_stack。"""
    in_stack = list(in_stack)
    out_stack = list(out_stack)
    items = list(reversed(out_stack)) + list(in_stack)
    return {
        "in_stack": list(in_stack),
        "out_stack": list(out_stack),
        "items": items,
        "size": len(in_stack) + len(out_stack),
        "in_size": len(in_stack),
        "out_size": len(out_stack),
        "transfer_count": 0,
        "last_result": None,
        "initial_in_stack": list(in_stack),
        "initial_out_stack": list(out_stack),
        "items_on_rejection": list(items),
        "in_stack_on_rejection": list(in_stack),
        "out_stack_on_rejection": list(out_stack),
    }


def _queue_observables():
    return {
        "in_stack": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "after_action", "meaning": "入队栈，自栈底到栈顶",
        },
        "out_stack": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "after_action", "meaning": "出队栈，自栈底到栈顶，队首在其末尾",
        },
        "items": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "after_action",
            "meaning": "逻辑队列顺序：out_stack 反序在前、in_stack 顺序在后",
        },
        "size": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "in_size": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "out_size": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "transfer_count": {
            "kind": "number", "compare": "exact", "timing": "after_action",
            "meaning": "元素从 in_stack 转移到 out_stack 的累计次数",
        },
        "last_result": {
            "kind": "string", "nullable": True, "compare": "exact",
            "timing": "after_action", "meaning": "最近一次出队或查看队首的结果",
        },
        "initial_in_stack": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "initial", "meaning": "冻结初态入队栈",
        },
        "initial_out_stack": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "initial", "meaning": "冻结初态出队栈",
        },
        "items_on_rejection": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "on_rejection", "meaning": "拒绝时保持不变的元素序列",
        },
        "in_stack_on_rejection": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "on_rejection", "meaning": "拒绝时保持不变的入队栈",
        },
        "out_stack_on_rejection": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "on_rejection", "meaning": "拒绝时保持不变的出队栈",
        },
    }


def queue_spec(capacity=4, in_stack=("A", "B"), out_stack=()):
    """按冻结接口构造 multi_stack queue_adapter 模式规格（默认 in=[A,B], out=[]）。"""
    in_stack = list(in_stack)
    out_stack = list(out_stack)
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": "two_stack_queue_adapter",
        "source": {
            "origin": "clarified_default",
            "references": ["W14 双栈队列 multi_stack queue_adapter 模式合成教学规格"],
        },
        "semantics": {
            "family": MULTI_STACK_FAMILY,
            "mode": QUEUE_MODE,
            "capacity": capacity,
            "elements": ["string"],
        },
        "initial_state": _queue_initial_state(in_stack, out_stack),
        "actions": [
            {
                "name": "enqueue",
                "kind": "mutation",
                "params": [{"name": "value", "kind": "string", "required": True}],
                "preconditions": [f"队列未满（len(in_stack) + len(out_stack) 小于 {capacity}）"],
                "completion": {
                    "timing": "after_action", "observables": list(QUEUE_PUSH_OBSERVABLES),
                },
                "rejection": {
                    "preserves_state": True,
                    "feedback_required": True,
                    "observables": list(QUEUE_REJECTION_OBSERVABLES),
                },
            },
            {
                "name": "dequeue",
                "kind": "query",
                "params": [],
                "preconditions": ["两栈不同时为空"],
                "completion": {
                    "timing": "after_action", "observables": list(QUEUE_QUERY_OBSERVABLES),
                },
                "rejection": {
                    "preserves_state": True,
                    "feedback_required": True,
                    "observables": list(QUEUE_REJECTION_OBSERVABLES),
                },
            },
            {
                "name": "peek_front",
                "kind": "query",
                "params": [],
                "preconditions": ["两栈不同时为空"],
                "completion": {
                    "timing": "after_action", "observables": list(QUEUE_QUERY_OBSERVABLES),
                },
                "rejection": {
                    "preserves_state": True,
                    "feedback_required": True,
                    "observables": list(QUEUE_REJECTION_OBSERVABLES),
                },
            },
            {
                "name": "reset",
                "kind": "reset",
                "params": [],
                "preconditions": [],
                "completion": {
                    "timing": "restore",
                    "observables": list(QUEUE_QUERY_OBSERVABLES),
                },
            },
        ],
        "observables": _queue_observables(),
        "invariants": [
            {"id": "queue_adapter_items_follow_stacks",
             "check": "items 等于 out_stack 反序后接 in_stack，size 等于两栈长度之和",
             "observables": ["items", "in_stack", "out_stack", "size"]},
            {"id": "queue_adapter_capacity_bound",
             "check": "队列总长不超过容量 4",
             "observables": ["size", "in_size", "out_size"]},
            {"id": "queue_adapter_transfer_monotonic",
             "check": "transfer_count 只在迁移时递增，复位归零",
             "observables": ["transfer_count", "in_stack", "out_stack"]},
            {"id": "queue_adapter_rejection_preserves_state",
             "check": "满容量入队或两栈皆空出队查看被拒绝且完整状态保持",
             "observables": ["items", "in_stack", "out_stack", "last_result"]},
        ],
        "acceptance": [
            {"id": "two_stack_queue_adapter_c1",
             "check": "双栈队列入队、迁移、出队、查看、满拒绝、空拒绝与复位均符合 queue_adapter 约定",
             "observables": list(QUEUE_OBSERVABLES)},
        ],
        "presentation": {
            "inner_structure": "入队栈与出队栈，队首在出队栈末尾",
            "show_feedback": True,
        },
        "compatibility": {"state_schema": "two_stack_queue_adapter.v1"},
    }


def _queue_view():
    return {
        "in_stack": ["A", "B"],
        "out_stack": [],
        "items": ["A", "B"],
        "size": 2,
        "in_size": 2,
        "out_size": 0,
        "transfer_count": 0,
        "last_result": None,
    }


def _queue_verification_actions():
    """冻结验算例：enqueue C → enqueue D → dequeue → dequeue → peek_front。"""
    return [
        {"action": "enqueue", "args": {"value": "C"}},
        {"action": "enqueue", "args": {"value": "D"}},
        {"action": "dequeue", "args": {}},
        {"action": "dequeue", "args": {}},
        {"action": "peek_front", "args": {}},
    ]


def _queue_verification_views():
    return [
        # enqueue C：只进 in_stack。
        {"in_stack": ["A", "B", "C"], "out_stack": [], "items": ["A", "B", "C"],
         "size": 3, "in_size": 3, "out_size": 0, "transfer_count": 0,
         "last_result": None},
        # enqueue D：队列满。
        {"in_stack": ["A", "B", "C", "D"], "out_stack": [], "items": ["A", "B", "C", "D"],
         "size": 4, "in_size": 4, "out_size": 0, "transfer_count": 0,
         "last_result": None},
        # dequeue：out 空 → 迁移 4 次，弹出 A。
        {"in_stack": [], "out_stack": ["D", "C", "B"], "items": ["B", "C", "D"],
         "size": 3, "in_size": 0, "out_size": 3, "transfer_count": 4,
         "last_result": "A"},
        # dequeue：out 非空 → 不迁移，弹出 B。
        {"in_stack": [], "out_stack": ["D", "C"], "items": ["C", "D"],
         "size": 2, "in_size": 0, "out_size": 2, "transfer_count": 4,
         "last_result": "B"},
        # peek_front：out 非空 → 不迁移不弹出，仅更新 last_result。
        {"in_stack": [], "out_stack": ["D", "C"], "items": ["C", "D"],
         "size": 2, "in_size": 0, "out_size": 2, "transfer_count": 4,
         "last_result": "C"},
    ]


# ---------------------------------------------------------------------------
# 通用求值辅助
# ---------------------------------------------------------------------------

def _trace(spec, actions):
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    contracts.validate_semantic_trace(trace, spec)
    return trace


def _view(state, fields):
    return {name: state[name] for name in fields}


def _shared_states(trace):
    return [_view(step["state"], SHARED_OBSERVABLES) for step in trace["steps"]]


def _queue_states(trace):
    return [_view(step["state"], QUEUE_OBSERVABLES) for step in trace["steps"]]


def _checks(spec, trace):
    checks = spec_mod.independent_property_checks(spec, trace)
    assert checks
    for item in checks:
        assert set(item) == {"code", "holds", "step"}
        assert isinstance(item["holds"], bool)
        assert item["step"] is None or type(item["step"]) is int
        assert re.fullmatch(r"[a-z][a-z0-9_]{0,63}", item["code"])
    return checks


def _all_hold(spec, trace):
    checks = _checks(spec, trace)
    failed = [item for item in checks if item["holds"] is not True]
    assert failed == [], failed
    return checks


def _codes(spec, trace):
    return {item["code"] for item in _checks(spec, trace)}


def _failed_codes(spec, trace):
    return {item["code"] for item in _checks(spec, trace) if not item["holds"]}


# ---------------------------------------------------------------------------
# 一、shared 模式
# ---------------------------------------------------------------------------

def test_shared_stack_spec_is_valid_serializable_and_immutable():
    spec = shared_spec()
    contracts.validate_teaching_spec(spec)
    spec_mod.evaluate_teaching_spec(spec, [])
    assert len(contracts.teaching_spec_digest(spec)) == 64
    assert json.loads(json.dumps(spec, ensure_ascii=False, sort_keys=True)) == spec

    semantics = spec["semantics"]
    assert semantics["family"] == "multi_stack"
    assert semantics["mode"] == "shared"
    assert semantics["capacity"] == 4
    assert semantics["elements"] == ["string"]
    assert set(semantics) == {"family", "mode", "capacity", "elements"}

    for name in SHARED_OBSERVABLES:
        assert name in spec["observables"], name
    for name in ("initial_slots", "initial_stack_a", "initial_stack_b"):
        assert name in spec["observables"], name
        assert name in spec["initial_state"], name
    assert "slots_on_rejection" in spec["observables"]
    for action in spec["actions"]:
        for block in ("completion", "rejection"):
            if block in action:
                assert set(action[block]["observables"]) <= set(spec["observables"])

    # 求值不得改写规格与动作序列。
    before = copy.deepcopy(spec)
    actions = _shared_verification_actions()
    before_actions = copy.deepcopy(actions)
    spec_mod.evaluate_teaching_spec(spec, actions)
    assert spec == before
    assert actions == before_actions


def test_shared_stack_preflight_trace_exposes_frozen_observables_and_passes_checks():
    spec = shared_spec()
    actions = [
        {"action": "push_a", "args": {"value": "C"}},
        {"action": "push_b", "args": {"value": "D"}},
        {"action": "peek_a", "args": {}},
    ]
    trace = _trace(spec, actions)
    assert trace["schema"] == contracts.SEMANTIC_TRACE_SCHEMA
    assert trace["spec_digest"] == contracts.teaching_spec_digest(spec)
    assert trace["violations"] == []
    assert _view(trace["initial_state"], SHARED_OBSERVABLES) == _shared_view()
    assert trace["initial_state"]["initial_slots"] == ["A", None, None, "B"]
    assert trace["initial_state"]["initial_stack_a"] == ["A"]
    assert trace["initial_state"]["initial_stack_b"] == ["B"]

    assert all(step["accepted"] for step in trace["steps"])
    for step in trace["steps"]:
        assert SHARED_STEP_OBSERVABLES <= set(step["observables"]), step["index"]
        assert step["state"]["slots_on_rejection"] == step["state"]["slots"]

    checks = _all_hold(spec, trace)
    codes = {item["code"] for item in checks}
    assert "initial_state_matches_expected" in codes
    assert "terminal_state_matches_expected" in codes
    # 冻结的新增独立一致性检查码必须出现。
    assert "multi_stack_slots_consistent" in codes
    assert "multi_stack_capacity_respected" in codes
    # shared 模式必须有超出通用结构检查之外的独立检查。
    assert codes - GENERIC_CHECK_CODES >= {
        "multi_stack_slots_consistent", "multi_stack_capacity_respected",
    }


def test_shared_stack_verification_example_stepwise_states_and_violation_codes():
    spec = shared_spec()
    trace = _trace(spec, _shared_verification_actions())
    assert _view(trace["initial_state"], SHARED_OBSERVABLES) == _shared_view()
    assert _shared_states(trace) == _shared_verification_views()
    assert [step["accepted"] for step in trace["steps"]] == [True, True, False, True, True]
    assert trace["violations"] == [{"code": "capacity_full", "step": 3}]
    # 满容量拒绝保持上一状态的全部字段（含 last_result）。
    assert trace["steps"][2]["state"] == trace["steps"][1]["state"]
    assert trace["steps"][2]["state"]["last_result"] is None
    # reset 恢复初态与 last_result。
    assert trace["terminal_state"] == trace["initial_state"]
    assert _view(trace["terminal_state"], SHARED_OBSERVABLES) == _shared_view()
    checks = _all_hold(spec, trace)
    codes = {item["code"] for item in checks}
    assert SHARED_FROZEN_CODES <= codes
    reset_rows = [item for item in checks
                  if item["code"] == "multi_stack_reset_restores_initial"]
    assert reset_rows and all(item["holds"] is True for item in reset_rows)
    assert {item["step"] for item in reset_rows} >= {5}


def test_shared_stack_derived_fields_follow_frozen_physical_layout():
    spec = shared_spec()
    trace = _trace(spec, _shared_verification_actions() + [
        {"action": "pop_a", "args": {}},
        {"action": "push_b", "args": {"value": "F"}},
    ])
    capacity = 4
    for state in [trace["initial_state"], *[step["state"] for step in trace["steps"]],
                  trace["terminal_state"]]:
        slots = state["slots"]
        size_a = state["size_a"]
        size_b = state["size_b"]
        assert len(slots) == capacity
        assert size_a + size_b == state["count"]
        assert state["count"] <= capacity
        assert state["count"] == sum(1 for value in slots if value is not None)
        assert state["stack_a"] == slots[:size_a]
        assert state["stack_b"] == list(reversed(slots[capacity - size_b:]))
        assert state["top_a"] == size_a - 1
        assert state["top_b"] == capacity - size_b
        assert state["slots_on_rejection"] == slots


def test_shared_stack_peek_only_updates_last_result_and_empty_peek_rejects():
    spec = shared_spec()
    actions = [
        {"action": "peek_a", "args": {}},
        {"action": "peek_b", "args": {}},
        {"action": "pop_a", "args": {}},
        {"action": "peek_a", "args": {}},
        {"action": "pop_b", "args": {}},
        {"action": "peek_b", "args": {}},
        {"action": "pop_b", "args": {}},
        {"action": "reset", "args": {}},
    ]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [
        True, True, True, False, True, False, False, True,
    ]
    assert trace["violations"] == [
        {"code": "empty_removal_rejected", "step": 4},
        {"code": "empty_removal_rejected", "step": 6},
        {"code": "empty_removal_rejected", "step": 7},
    ]
    expected = [
        # peek_a：只有 last_result 变为 A。
        {"slots": ["A", None, None, "B"], "stack_a": ["A"], "stack_b": ["B"],
         "size_a": 1, "size_b": 1, "count": 2, "top_a": 0, "top_b": 3,
         "last_result": "A"},
        # peek_b：只有 last_result 变为 B。
        {"slots": ["A", None, None, "B"], "stack_a": ["A"], "stack_b": ["B"],
         "size_a": 1, "size_b": 1, "count": 2, "top_a": 0, "top_b": 3,
         "last_result": "B"},
        # pop_a：弹出并清空 slots[0]，size_a=0、top_a=-1，last_result=A。
        {"slots": [None, None, None, "B"], "stack_a": [], "stack_b": ["B"],
         "size_a": 0, "size_b": 1, "count": 1, "top_a": -1, "top_b": 3,
         "last_result": "A"},
        # peek_a：空栈拒绝，完整状态不变，last_result 保持 A。
        {"slots": [None, None, None, "B"], "stack_a": [], "stack_b": ["B"],
         "size_a": 0, "size_b": 1, "count": 1, "top_a": -1, "top_b": 3,
         "last_result": "A"},
        # pop_b：弹出并清空 slots[3]，size_b=0、top_b=4，last_result=B。
        {"slots": [None, None, None, None], "stack_a": [], "stack_b": [],
         "size_a": 0, "size_b": 0, "count": 0, "top_a": -1, "top_b": 4,
         "last_result": "B"},
        # peek_b：空栈拒绝，完整状态不变，last_result 保持 B。
        {"slots": [None, None, None, None], "stack_a": [], "stack_b": [],
         "size_a": 0, "size_b": 0, "count": 0, "top_a": -1, "top_b": 4,
         "last_result": "B"},
        # pop_b：空栈拒绝，完整状态不变。
        {"slots": [None, None, None, None], "stack_a": [], "stack_b": [],
         "size_a": 0, "size_b": 0, "count": 0, "top_a": -1, "top_b": 4,
         "last_result": "B"},
        # reset：恢复初态与 last_result。
        _shared_view(),
    ]
    assert _shared_states(trace) == expected

    def without_result(state):
        return {name: value for name, value in state.items() if name != "last_result"}

    for position in (0, 1):
        previous = (trace["initial_state"] if position == 0
                    else trace["steps"][position - 1]["state"])
        assert without_result(_view(trace["steps"][position]["state"], SHARED_OBSERVABLES)) == \
            without_result(_view(previous, SHARED_OBSERVABLES))
    # 空栈拒绝的完整状态逐字段等于被拒绝前的状态（含 last_result 不清空）。
    assert trace["steps"][3]["state"] == trace["steps"][2]["state"]
    assert trace["steps"][5]["state"] == trace["steps"][4]["state"]
    assert trace["steps"][6]["state"] == trace["steps"][4]["state"]
    for index in (3, 5, 6):
        step = trace["steps"][index]
        assert "slots_on_rejection" in step["observables"]
        assert step["observables"]["slots_on_rejection"] == step["state"]["slots"]
    assert trace["terminal_state"] == trace["initial_state"]
    _all_hold(spec, trace)


def test_shared_stack_capacity_and_empty_rejections_preserve_full_state():
    spec = shared_spec()
    actions = [
        {"action": "push_a", "args": {"value": "C"}},   # 1 状态 3
        {"action": "push_b", "args": {"value": "D"}},   # 2 状态 4，满
        {"action": "push_a", "args": {"value": "E"}},   # 3 满拒绝
        {"action": "push_b", "args": {"value": "E"}},   # 4 满拒绝
        {"action": "pop_a", "args": {}},                # 5 弹出 C，释放 slots[1]
        {"action": "push_b", "args": {"value": "E"}},   # 6 B 复用 slots[1]
        {"action": "push_a", "args": {"value": "F"}},   # 7 满拒绝，保留 last_result C
        {"action": "reset", "args": {}},                # 8 回初态
    ]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [
        True, True, False, False, True, True, False, True,
    ]
    assert trace["violations"] == [
        {"code": "capacity_full", "step": 3},
        {"code": "capacity_full", "step": 4},
        {"code": "capacity_full", "step": 7},
    ]
    expected = [
        {"slots": ["A", "C", None, "B"], "stack_a": ["A", "C"], "stack_b": ["B"],
         "size_a": 2, "size_b": 1, "count": 3, "top_a": 1, "top_b": 3,
         "last_result": None},
        {"slots": ["A", "C", "D", "B"], "stack_a": ["A", "C"], "stack_b": ["B", "D"],
         "size_a": 2, "size_b": 2, "count": 4, "top_a": 1, "top_b": 2,
         "last_result": None},
        {"slots": ["A", "C", "D", "B"], "stack_a": ["A", "C"], "stack_b": ["B", "D"],
         "size_a": 2, "size_b": 2, "count": 4, "top_a": 1, "top_b": 2,
         "last_result": None},
        {"slots": ["A", "C", "D", "B"], "stack_a": ["A", "C"], "stack_b": ["B", "D"],
         "size_a": 2, "size_b": 2, "count": 4, "top_a": 1, "top_b": 2,
         "last_result": None},
        {"slots": ["A", None, "D", "B"], "stack_a": ["A"], "stack_b": ["B", "D"],
         "size_a": 1, "size_b": 2, "count": 3, "top_a": 0, "top_b": 2,
         "last_result": "C"},
        {"slots": ["A", "E", "D", "B"], "stack_a": ["A"], "stack_b": ["B", "D", "E"],
         "size_a": 1, "size_b": 3, "count": 4, "top_a": 0, "top_b": 1,
         "last_result": "C"},
        {"slots": ["A", "E", "D", "B"], "stack_a": ["A"], "stack_b": ["B", "D", "E"],
         "size_a": 1, "size_b": 3, "count": 4, "top_a": 0, "top_b": 1,
         "last_result": "C"},
        _shared_view(),
    ]
    assert _shared_states(trace) == expected
    # 拒绝步骤逐字段等于上一状态（含 last_result）。
    assert trace["steps"][2]["state"] == trace["steps"][1]["state"]
    assert trace["steps"][3]["state"] == trace["steps"][1]["state"]
    assert trace["steps"][6]["state"] == trace["steps"][5]["state"]
    assert trace["steps"][6]["state"]["last_result"] == "C"
    assert trace["terminal_state"] == trace["initial_state"]
    _all_hold(spec, trace)


def test_shared_stack_layout_when_stack_b_starts_empty():
    spec = shared_spec(capacity=4, stack_a=("A", "B"), stack_b=())
    actions = [
        {"action": "push_b", "args": {"value": "C"}},
        {"action": "push_b", "args": {"value": "D"}},
        {"action": "push_a", "args": {"value": "E"}},
        {"action": "pop_b", "args": {}},
        {"action": "peek_b", "args": {}},
        {"action": "pop_b", "args": {}},
        {"action": "peek_a", "args": {}},
        {"action": "reset", "args": {}},
    ]
    trace = _trace(spec, actions)
    assert _view(trace["initial_state"], SHARED_OBSERVABLES) == {
        "slots": ["A", "B", None, None], "stack_a": ["A", "B"], "stack_b": [],
        "size_a": 2, "size_b": 0, "count": 2, "top_a": 1, "top_b": 4,
        "last_result": None,
    }
    assert [step["accepted"] for step in trace["steps"]] == [
        True, True, False, True, True, True, True, True,
    ]
    assert trace["violations"] == [{"code": "capacity_full", "step": 3}]
    assert _shared_states(trace) == [
        # push_b C：B 栈底落在 capacity-1=3，top_b=3。
        {"slots": ["A", "B", None, "C"], "stack_a": ["A", "B"], "stack_b": ["C"],
         "size_a": 2, "size_b": 1, "count": 3, "top_a": 1, "top_b": 3,
         "last_result": None},
        # push_b D：写入 slots[2]，top_b=2，栈 B 自底向顶为 C、D。
        {"slots": ["A", "B", "D", "C"], "stack_a": ["A", "B"], "stack_b": ["C", "D"],
         "size_a": 2, "size_b": 2, "count": 4, "top_a": 1, "top_b": 2,
         "last_result": None},
        # push_a E：满容量拒绝，状态不变。
        {"slots": ["A", "B", "D", "C"], "stack_a": ["A", "B"], "stack_b": ["C", "D"],
         "size_a": 2, "size_b": 2, "count": 4, "top_a": 1, "top_b": 2,
         "last_result": None},
        # pop_b：弹出栈顶 D（slots[2]），top_b 回到 3。
        {"slots": ["A", "B", None, "C"], "stack_a": ["A", "B"], "stack_b": ["C"],
         "size_a": 2, "size_b": 1, "count": 3, "top_a": 1, "top_b": 3,
         "last_result": "D"},
        # peek_b：仅 last_result 变为 C。
        {"slots": ["A", "B", None, "C"], "stack_a": ["A", "B"], "stack_b": ["C"],
         "size_a": 2, "size_b": 1, "count": 3, "top_a": 1, "top_b": 3,
         "last_result": "C"},
        # pop_b：弹出 C，栈 B 变空且 top_b=capacity=4。
        {"slots": ["A", "B", None, None], "stack_a": ["A", "B"], "stack_b": [],
         "size_a": 2, "size_b": 0, "count": 2, "top_a": 1, "top_b": 4,
         "last_result": "C"},
        # peek_a：仅 last_result 变为 B。
        {"slots": ["A", "B", None, None], "stack_a": ["A", "B"], "stack_b": [],
         "size_a": 2, "size_b": 0, "count": 2, "top_a": 1, "top_b": 4,
         "last_result": "B"},
        # reset：恢复初态。
        {"slots": ["A", "B", None, None], "stack_a": ["A", "B"], "stack_b": [],
         "size_a": 2, "size_b": 0, "count": 2, "top_a": 1, "top_b": 4,
         "last_result": None},
    ]
    assert trace["terminal_state"] == trace["initial_state"]
    _all_hold(spec, trace)


def test_shared_stack_reset_restores_initial_state_from_mid_state():
    spec = shared_spec()
    actions = [
        {"action": "push_a", "args": {"value": "C"}},
        {"action": "push_b", "args": {"value": "D"}},
        {"action": "pop_b", "args": {}},
        {"action": "peek_a", "args": {}},
        {"action": "reset", "args": {}},
        {"action": "push_b", "args": {"value": "Z"}},
        {"action": "reset", "args": {}},
    ]
    trace = _trace(spec, actions)
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []
    assert trace["terminal_state"] == trace["initial_state"]
    assert _view(trace["terminal_state"], SHARED_OBSERVABLES) == _shared_view()
    assert trace["terminal_state"]["last_result"] is None
    assert trace["terminal_state"]["slots"] == ["A", None, None, "B"]
    assert trace["terminal_state"]["stack_a"] == ["A"]
    assert trace["terminal_state"]["stack_b"] == ["B"]
    checks = _all_hold(spec, trace)
    reset_rows = [item for item in checks
                  if item["code"] == "multi_stack_reset_restores_initial"]
    assert reset_rows and all(item["holds"] is True for item in reset_rows)
    assert {item["step"] for item in reset_rows} >= {5, 7}


def _shared_tamper_cases():
    def mutate_slots_value(trace):
        trace["steps"][1]["state"]["slots"][1] = "Z"

    def mutate_slots_length(trace):
        trace["steps"][1]["state"]["slots"] = list(trace["steps"][1]["state"]["slots"]) + [None]

    def mutate_size_a(trace):
        trace["steps"][1]["state"]["size_a"] = 3

    def mutate_top_a(trace):
        trace["steps"][1]["state"]["top_a"] = 0

    def mutate_top_b(trace):
        trace["steps"][1]["state"]["top_b"] = 3

    def mutate_stack_a_content(trace):
        trace["steps"][1]["state"]["stack_a"] = ["A", "Z"]

    def mutate_stack_b_content(trace):
        trace["steps"][1]["state"]["stack_b"] = ["B", "Z"]

    return {
        "slots_value": mutate_slots_value,
        "slots_length": mutate_slots_length,
        "size_a": mutate_size_a,
        "top_a": mutate_top_a,
        "top_b": mutate_top_b,
        "stack_a_content": mutate_stack_a_content,
        "stack_b_content": mutate_stack_b_content,
    }


def test_tampered_shared_stack_state_is_flagged_beyond_step_state_check():
    spec = shared_spec()
    trace = _trace(spec, [
        {"action": "push_a", "args": {"value": "C"}},
        {"action": "push_b", "args": {"value": "D"}},
    ])
    assert _failed_codes(spec, trace) == set()
    assert _view(trace["steps"][1]["state"], SHARED_OBSERVABLES) == {
        "slots": ["A", "C", "D", "B"], "stack_a": ["A", "C"], "stack_b": ["B", "D"],
        "size_a": 2, "size_b": 2, "count": 4, "top_a": 1, "top_b": 2,
        "last_result": None,
    }
    for name, mutate in _shared_tamper_cases().items():
        tampered = copy.deepcopy(trace)
        mutate(tampered)
        failed = _failed_codes(spec, tampered)
        assert "step_state_matches_expected" in failed, (name, failed)
        # 不能只依赖 step_state_matches_expected，必须出现其它独立检查失败。
        assert failed - {"step_state_matches_expected"}, (name, failed)
        assert failed - GENERIC_CHECK_CODES, (name, failed)
        multi_stack = {code for code in failed if code.startswith("multi_stack_")}
        assert multi_stack, (name, failed)


# ---------------------------------------------------------------------------
# 二、queue_adapter 模式
# ---------------------------------------------------------------------------

def test_queue_adapter_spec_is_valid_serializable_and_immutable():
    spec = queue_spec()
    contracts.validate_teaching_spec(spec)
    spec_mod.evaluate_teaching_spec(spec, [])
    assert len(contracts.teaching_spec_digest(spec)) == 64
    assert json.loads(json.dumps(spec, ensure_ascii=False, sort_keys=True)) == spec

    semantics = spec["semantics"]
    assert semantics["family"] == "multi_stack"
    assert semantics["mode"] == "queue_adapter"
    assert semantics["capacity"] == 4
    assert semantics["elements"] == ["string"]
    assert set(semantics) == {"family", "mode", "capacity", "elements"}

    for name in QUEUE_OBSERVABLES:
        assert name in spec["observables"], name
    for name in ("initial_in_stack", "initial_out_stack"):
        assert name in spec["observables"], name
        assert name in spec["initial_state"], name
    for name in ("items_on_rejection", "in_stack_on_rejection", "out_stack_on_rejection"):
        assert name in spec["observables"], name
    for action in spec["actions"]:
        for block in ("completion", "rejection"):
            if block in action:
                assert set(action[block]["observables"]) <= set(spec["observables"])

    before = copy.deepcopy(spec)
    actions = _queue_verification_actions()
    before_actions = copy.deepcopy(actions)
    spec_mod.evaluate_teaching_spec(spec, actions)
    assert spec == before
    assert actions == before_actions


def test_queue_adapter_verification_example_stepwise_states_and_transfer_count():
    spec = queue_spec()
    trace = _trace(spec, _queue_verification_actions())
    assert _view(trace["initial_state"], QUEUE_OBSERVABLES) == _queue_view()
    assert trace["initial_state"]["initial_in_stack"] == ["A", "B"]
    assert trace["initial_state"]["initial_out_stack"] == []
    assert trace["initial_state"]["transfer_count"] == 0
    assert _queue_states(trace) == _queue_verification_views()
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []
    # 冻结终态。
    assert _view(trace["terminal_state"], QUEUE_OBSERVABLES) == {
        "in_stack": [], "out_stack": ["D", "C"], "items": ["C", "D"],
        "size": 2, "in_size": 0, "out_size": 2, "transfer_count": 4,
        "last_result": "C",
    }
    for step in trace["steps"]:
        assert QUEUE_STEP_OBSERVABLES <= set(step["observables"]), step["index"]
        state = step["state"]
        assert state["items"] == list(reversed(state["out_stack"])) + state["in_stack"]
        assert state["size"] == state["in_size"] + state["out_size"]
        assert state["in_size"] == len(state["in_stack"])
        assert state["out_size"] == len(state["out_stack"])
        assert state["items_on_rejection"] == state["items"]
        assert state["in_stack_on_rejection"] == state["in_stack"]
        assert state["out_stack_on_rejection"] == state["out_stack"]

    checks = _all_hold(spec, trace)
    codes = {item["code"] for item in checks}
    assert "initial_state_matches_expected" in codes
    assert "terminal_state_matches_expected" in codes
    for code in ("queue_adapter_stacks_consistent", "queue_adapter_capacity_respected",
                 "queue_adapter_transfer_count_monotonic"):
        assert code in codes, code
    monotonic_rows = [item for item in checks
                      if item["code"] == "queue_adapter_transfer_count_monotonic"]
    assert monotonic_rows and all(item["holds"] is True for item in monotonic_rows)


def test_queue_adapter_capacity_full_rejection_preserves_full_state():
    spec = queue_spec()
    actions = [
        {"action": "enqueue", "args": {"value": "C"}},   # 1 队列 3
        {"action": "enqueue", "args": {"value": "D"}},   # 2 队列 4，满
        {"action": "enqueue", "args": {"value": "E"}},   # 3 满拒绝
        {"action": "dequeue", "args": {}},               # 4 迁移 4 次并弹出 A
        {"action": "enqueue", "args": {"value": "E"}},   # 5 重新入队
        {"action": "enqueue", "args": {"value": "F"}},   # 6 满拒绝，保留 last_result A
        {"action": "reset", "args": {}},                 # 7 回初态
    ]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [
        True, True, False, True, True, False, True,
    ]
    assert trace["violations"] == [
        {"code": "capacity_full", "step": 3},
        {"code": "capacity_full", "step": 6},
    ]
    full_state = trace["steps"][1]["state"]
    assert _queue_states(trace) == [
        # enqueue C。
        {"in_stack": ["A", "B", "C"], "out_stack": [], "items": ["A", "B", "C"],
         "size": 3, "in_size": 3, "out_size": 0, "transfer_count": 0,
         "last_result": None},
        # enqueue D：队列满。
        {"in_stack": ["A", "B", "C", "D"], "out_stack": [], "items": ["A", "B", "C", "D"],
         "size": 4, "in_size": 4, "out_size": 0, "transfer_count": 0,
         "last_result": None},
        # enqueue E：满拒绝，完整状态不变。
        {"in_stack": ["A", "B", "C", "D"], "out_stack": [], "items": ["A", "B", "C", "D"],
         "size": 4, "in_size": 4, "out_size": 0, "transfer_count": 0,
         "last_result": None},
        # dequeue：迁移 4 次并弹出 A。
        {"in_stack": [], "out_stack": ["D", "C", "B"], "items": ["B", "C", "D"],
         "size": 3, "in_size": 0, "out_size": 3, "transfer_count": 4,
         "last_result": "A"},
        # enqueue E：迁出后队列仍有空位，E 只进 in_stack。
        {"in_stack": ["E"], "out_stack": ["D", "C", "B"], "items": ["B", "C", "D", "E"],
         "size": 4, "in_size": 1, "out_size": 3, "transfer_count": 4,
         "last_result": "A"},
        # enqueue F：满拒绝，完整状态不变（含 last_result A）。
        {"in_stack": ["E"], "out_stack": ["D", "C", "B"], "items": ["B", "C", "D", "E"],
         "size": 4, "in_size": 1, "out_size": 3, "transfer_count": 4,
         "last_result": "A"},
        # reset：恢复初态与 transfer_count=0。
        _queue_view(),
    ]
    # 满容量拒绝逐字段保持完整状态（含 items/*_on_rejection）。
    assert trace["steps"][2]["state"] == full_state
    assert trace["steps"][2]["observables"]["items_on_rejection"] == ["A", "B", "C", "D"]
    assert trace["steps"][2]["observables"]["in_stack_on_rejection"] == ["A", "B", "C", "D"]
    assert trace["steps"][2]["observables"]["out_stack_on_rejection"] == []
    # 迁移后重新入队，B 栈元素不会被打乱。
    assert _view(trace["steps"][4]["state"], QUEUE_OBSERVABLES) == {
        "in_stack": ["E"], "out_stack": ["D", "C", "B"], "items": ["B", "C", "D", "E"],
        "size": 4, "in_size": 1, "out_size": 3, "transfer_count": 4,
        "last_result": "A",
    }
    # 第二次满拒绝保持完整状态，last_result 仍是 A。
    assert trace["steps"][5]["state"] == trace["steps"][4]["state"]
    assert trace["steps"][5]["state"]["last_result"] == "A"
    assert trace["terminal_state"] == trace["initial_state"]
    assert _view(trace["terminal_state"], QUEUE_OBSERVABLES) == _queue_view()
    _all_hold(spec, trace)


def test_queue_adapter_empty_rejections_do_not_transfer_or_clear_last_result():
    spec = queue_spec()
    actions = [
        {"action": "dequeue", "args": {}},        # 1 迁移 2 次并弹出 A
        {"action": "dequeue", "args": {}},        # 2 弹出 B，队列清空
        {"action": "dequeue", "args": {}},        # 3 两栈皆空 → 拒绝，不迁移
        {"action": "peek_front", "args": {}},     # 4 两栈皆空 → 拒绝，不迁移
        {"action": "enqueue", "args": {"value": "C"}},  # 5 入队
        {"action": "reset", "args": {}},          # 6 回初态
    ]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [
        True, True, False, False, True, True,
    ]
    assert trace["violations"] == [
        {"code": "empty_removal_rejected", "step": 3},
        {"code": "empty_removal_rejected", "step": 4},
    ]
    assert _queue_states(trace) == [
        {"in_stack": [], "out_stack": ["B"], "items": ["B"], "size": 1,
         "in_size": 0, "out_size": 1, "transfer_count": 2, "last_result": "A"},
        {"in_stack": [], "out_stack": [], "items": [], "size": 0,
         "in_size": 0, "out_size": 0, "transfer_count": 2, "last_result": "B"},
        {"in_stack": [], "out_stack": [], "items": [], "size": 0,
         "in_size": 0, "out_size": 0, "transfer_count": 2, "last_result": "B"},
        {"in_stack": [], "out_stack": [], "items": [], "size": 0,
         "in_size": 0, "out_size": 0, "transfer_count": 2, "last_result": "B"},
        {"in_stack": ["C"], "out_stack": [], "items": ["C"], "size": 1,
         "in_size": 1, "out_size": 0, "transfer_count": 2, "last_result": "B"},
        _queue_view(),
    ]
    # 空队列拒绝不迁移、不递增 transfer_count、不清空 last_result。
    assert trace["steps"][2]["state"] == trace["steps"][1]["state"]
    assert trace["steps"][3]["state"] == trace["steps"][1]["state"]
    for index in (2, 3):
        step = trace["steps"][index]
        assert step["state"]["transfer_count"] == 2
        assert step["state"]["last_result"] == "B"
        assert step["observables"]["items_on_rejection"] == []
        assert step["observables"]["in_stack_on_rejection"] == []
        assert step["observables"]["out_stack_on_rejection"] == []
    assert trace["terminal_state"] == trace["initial_state"]
    _all_hold(spec, trace)


def test_queue_adapter_peek_front_transfers_without_popping():
    spec = queue_spec()
    actions = [
        {"action": "peek_front", "args": {}},   # 1 out 空 → 先迁移 2 次，不弹出
        {"action": "peek_front", "args": {}},   # 2 out 非空 → 不迁移
        {"action": "dequeue", "args": {}},      # 3 弹出队首 A
        {"action": "peek_front", "args": {}},   # 4 out 非空 → 不迁移
        {"action": "reset", "args": {}},        # 5 transfer_count 归零
    ]
    trace = _trace(spec, actions)
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []
    assert _queue_states(trace) == [
        {"in_stack": [], "out_stack": ["B", "A"], "items": ["A", "B"], "size": 2,
         "in_size": 0, "out_size": 2, "transfer_count": 2, "last_result": "A"},
        {"in_stack": [], "out_stack": ["B", "A"], "items": ["A", "B"], "size": 2,
         "in_size": 0, "out_size": 2, "transfer_count": 2, "last_result": "A"},
        {"in_stack": [], "out_stack": ["B"], "items": ["B"], "size": 1,
         "in_size": 0, "out_size": 1, "transfer_count": 2, "last_result": "A"},
        {"in_stack": [], "out_stack": ["B"], "items": ["B"], "size": 1,
         "in_size": 0, "out_size": 1, "transfer_count": 2, "last_result": "B"},
        _queue_view(),
    ]
    # peek_front 触发迁移时：内部栈与 transfer_count 变化，但逻辑 items/size 不变。
    assert trace["steps"][0]["state"]["out_stack"] == ["B", "A"]
    assert trace["steps"][0]["state"]["transfer_count"] == 2
    assert trace["steps"][0]["state"]["items"] == ["A", "B"]
    assert trace["steps"][0]["state"]["size"] == 2
    # 第二次 peek_front 不产生额外迁移，仅刷新 last_result。
    assert trace["steps"][1]["state"]["transfer_count"] == 2
    assert trace["steps"][1]["state"]["out_stack"] == trace["steps"][0]["state"]["out_stack"]
    assert trace["steps"][1]["state"]["in_stack"] == []
    _all_hold(spec, trace)


def test_queue_adapter_transfer_count_monotonic_and_zeroed_only_by_reset():
    spec = queue_spec()
    actions = [
        {"action": "enqueue", "args": {"value": "C"}},   # 1
        {"action": "dequeue", "args": {}},              # 2 迁移 3 次，弹出 A
        {"action": "enqueue", "args": {"value": "D"}},   # 3
        {"action": "dequeue", "args": {}},              # 4 弹出 B
        {"action": "dequeue", "args": {}},              # 5 弹出 C
        {"action": "dequeue", "args": {}},              # 6 只剩 in_stack=[D] → 迁移 1 次，弹出 D
        {"action": "dequeue", "args": {}},              # 7 空 → 拒绝，不迁移
        {"action": "reset", "args": {}},                # 8 归零
        {"action": "dequeue", "args": {}},              # 9 迁移 2 次，弹出 A
    ]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [
        True, True, True, True, True, True, False, True, True,
    ]
    assert trace["violations"] == [{"code": "empty_removal_rejected", "step": 7}]
    assert [step["state"]["transfer_count"] for step in trace["steps"]] == [
        0, 3, 3, 3, 3, 4, 4, 0, 2,
    ]
    assert _queue_states(trace) == [
        {"in_stack": ["A", "B", "C"], "out_stack": [], "items": ["A", "B", "C"],
         "size": 3, "in_size": 3, "out_size": 0, "transfer_count": 0,
         "last_result": None},
        {"in_stack": [], "out_stack": ["C", "B"], "items": ["B", "C"], "size": 2,
         "in_size": 0, "out_size": 2, "transfer_count": 3, "last_result": "A"},
        {"in_stack": ["D"], "out_stack": ["C", "B"], "items": ["B", "C", "D"],
         "size": 3, "in_size": 1, "out_size": 2, "transfer_count": 3,
         "last_result": "A"},
        {"in_stack": ["D"], "out_stack": ["C"], "items": ["C", "D"], "size": 2,
         "in_size": 1, "out_size": 1, "transfer_count": 3, "last_result": "B"},
        {"in_stack": ["D"], "out_stack": [], "items": ["D"], "size": 1,
         "in_size": 1, "out_size": 0, "transfer_count": 3, "last_result": "C"},
        {"in_stack": [], "out_stack": [], "items": [], "size": 0,
         "in_size": 0, "out_size": 0, "transfer_count": 4, "last_result": "D"},
        {"in_stack": [], "out_stack": [], "items": [], "size": 0,
         "in_size": 0, "out_size": 0, "transfer_count": 4, "last_result": "D"},
        _queue_view(),
        {"in_stack": [], "out_stack": ["B"], "items": ["B"], "size": 1,
         "in_size": 0, "out_size": 1, "transfer_count": 2, "last_result": "A"},
    ]
    # 非 reset 步骤 transfer_count 单调不减；只有 reset 允许归零。
    counts = [trace["initial_state"]["transfer_count"],
              *[step["state"]["transfer_count"] for step in trace["steps"]]]
    for position, step in enumerate(trace["steps"], 0):
        if step["action"] == "reset":
            assert step["state"]["transfer_count"] == 0
        else:
            assert step["state"]["transfer_count"] >= counts[position]
    checks = _all_hold(spec, trace)
    reset_rows = [item for item in checks
                  if item["code"] == "multi_stack_reset_restores_initial"]
    assert reset_rows and all(item["holds"] is True for item in reset_rows)
    assert {item["step"] for item in reset_rows} >= {8}
    monotonic_rows = [item for item in checks
                      if item["code"] == "queue_adapter_transfer_count_monotonic"]
    assert monotonic_rows and all(item["holds"] is True for item in monotonic_rows)


def test_queue_adapter_initial_out_stack_orders_items_and_transfer_counts_moves():
    spec = queue_spec(capacity=4, in_stack=("C",), out_stack=("B", "A"))
    actions = [
        {"action": "dequeue", "args": {}},       # 1 out 非空，不迁移，弹出 A
        {"action": "peek_front", "args": {}},    # 2 仅刷新 last_result 为 B
        {"action": "enqueue", "args": {"value": "D"}},   # 3
        {"action": "dequeue", "args": {}},       # 4 弹出 B，out 清空
        {"action": "dequeue", "args": {}},       # 5 out 空 → 迁移 2 次，弹出 C
        {"action": "reset", "args": {}},         # 6 回初态
    ]
    trace = _trace(spec, actions)
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []
    assert _view(trace["initial_state"], QUEUE_OBSERVABLES) == {
        "in_stack": ["C"], "out_stack": ["B", "A"], "items": ["A", "B", "C"],
        "size": 3, "in_size": 1, "out_size": 2, "transfer_count": 0,
        "last_result": None,
    }
    assert _queue_states(trace) == [
        {"in_stack": ["C"], "out_stack": ["B"], "items": ["B", "C"], "size": 2,
         "in_size": 1, "out_size": 1, "transfer_count": 0, "last_result": "A"},
        {"in_stack": ["C"], "out_stack": ["B"], "items": ["B", "C"], "size": 2,
         "in_size": 1, "out_size": 1, "transfer_count": 0, "last_result": "B"},
        {"in_stack": ["C", "D"], "out_stack": ["B"], "items": ["B", "C", "D"],
         "size": 3, "in_size": 2, "out_size": 1, "transfer_count": 0,
         "last_result": "B"},
        {"in_stack": ["C", "D"], "out_stack": [], "items": ["C", "D"], "size": 2,
         "in_size": 2, "out_size": 0, "transfer_count": 0, "last_result": "B"},
        {"in_stack": [], "out_stack": ["D"], "items": ["D"], "size": 1,
         "in_size": 0, "out_size": 1, "transfer_count": 2, "last_result": "C"},
        {"in_stack": ["C"], "out_stack": ["B", "A"], "items": ["A", "B", "C"],
         "size": 3, "in_size": 1, "out_size": 2, "transfer_count": 0,
         "last_result": None},
    ]
    assert trace["terminal_state"] == trace["initial_state"]
    _all_hold(spec, trace)


def _queue_tamper_cases():
    def mutate_out_stack_value(trace):
        trace["steps"][3]["state"]["out_stack"][0] = "Z"

    def mutate_out_stack_length(trace):
        state = trace["steps"][3]["state"]
        state["out_stack"] = list(state["out_stack"]) + ["X"]

    def mutate_in_stack_value(trace):
        trace["steps"][3]["state"]["in_stack"] = ["X"]

    def mutate_items_value(trace):
        trace["steps"][3]["state"]["items"] = ["Z", "D"]

    def mutate_items_length(trace):
        trace["steps"][3]["state"]["items"] = ["C"]
        trace["steps"][3]["state"]["size"] = 1

    def mutate_transfer_count(trace):
        trace["steps"][3]["state"]["transfer_count"] = 3

    return {
        "out_stack_value": mutate_out_stack_value,
        "out_stack_length": mutate_out_stack_length,
        "in_stack_value": mutate_in_stack_value,
        "items_value": mutate_items_value,
        "items_length": mutate_items_length,
        "transfer_count": mutate_transfer_count,
    }


def test_tampered_queue_adapter_state_is_flagged_beyond_step_state_check():
    spec = queue_spec()
    trace = _trace(spec, [
        {"action": "enqueue", "args": {"value": "C"}},
        {"action": "enqueue", "args": {"value": "D"}},
        {"action": "dequeue", "args": {}},
        {"action": "dequeue", "args": {}},
    ])
    assert _failed_codes(spec, trace) == set()
    assert _view(trace["steps"][2]["state"], QUEUE_OBSERVABLES) == {
        "in_stack": [], "out_stack": ["D", "C", "B"], "items": ["B", "C", "D"],
        "size": 3, "in_size": 0, "out_size": 3, "transfer_count": 4,
        "last_result": "A",
    }
    assert _view(trace["steps"][3]["state"], QUEUE_OBSERVABLES) == {
        "in_stack": [], "out_stack": ["D", "C"], "items": ["C", "D"],
        "size": 2, "in_size": 0, "out_size": 2, "transfer_count": 4,
        "last_result": "B",
    }
    for name, mutate in _queue_tamper_cases().items():
        tampered = copy.deepcopy(trace)
        mutate(tampered)
        failed = _failed_codes(spec, tampered)
        assert "step_state_matches_expected" in failed, (name, failed)
        # 不能只依赖 step_state_matches_expected，必须出现其它独立检查失败。
        assert failed - {"step_state_matches_expected"}, (name, failed)
        assert failed - GENERIC_CHECK_CODES, (name, failed)
        family_specific = {code for code in failed
                           if code.startswith("queue_adapter_")
                           or code.startswith("multi_stack_")}
        assert family_specific, (name, failed)
    # transfer_count 篡改的回退值会破坏单调性检查。
    tampered = copy.deepcopy(trace)
    _queue_tamper_cases()["transfer_count"](tampered)
    assert "queue_adapter_transfer_count_monotonic" in _failed_codes(spec, tampered)


# ---------------------------------------------------------------------------
# 三、扩展夹具与 10×7 场景矩阵
# ---------------------------------------------------------------------------

def _fixture_topics():
    payload = json.loads(extension.EXTENSION_FIXTURE_PATH.read_text(encoding="utf-8"))
    assert payload["schema"] == "visual_w14_extension_topics.v1"
    return {topic["id"]: topic for topic in payload["topics"]}


def test_extension_fixture_moves_two_stack_queue_and_adds_shared_stack_to_multi_stack():
    topics = _fixture_topics()
    assert len(topics) == 10
    assert {"two_stack_queue", "shared_stack"} <= set(topics)

    queue_topic = topics["two_stack_queue"]
    queue_semantics = queue_topic["spec"]["semantics"]
    assert queue_semantics["family"] == "multi_stack"
    assert queue_semantics["mode"] == "queue_adapter"
    for name in ("in_stack", "out_stack", "transfer_count", "items"):
        assert name in queue_topic["spec"]["observables"], name

    shared_topic = topics["shared_stack"]
    shared_semantics = shared_topic["spec"]["semantics"]
    assert shared_semantics["family"] == "multi_stack"
    assert shared_semantics["mode"] == "shared"
    for name in ("slots", "stack_a", "stack_b", "top_a", "top_b"):
        assert name in shared_topic["spec"]["observables"], name

    expected = {
        "two_stack_queue": ("in_stack", "out_stack", "items", "transfer_count"),
        "shared_stack": ("slots", "stack_a", "stack_b", "top_a", "top_b"),
    }
    for topic_id, names in expected.items():
        topic = topics[topic_id]
        spec = topic["spec"]
        contracts.validate_teaching_spec(spec)
        assert spec["semantics"]["family"] == "multi_stack"
        preflight = spec_mod.evaluate_teaching_spec(
            spec, copy.deepcopy(topic["preflight_actions"]),
        )
        contracts.validate_semantic_trace(preflight, spec)
        assert all(item["holds"] is True
                   for item in spec_mod.independent_property_checks(spec, preflight)), topic_id
        assert topic["semantic_cases"], topic_id
        for case in topic["semantic_cases"]:
            case_trace = spec_mod.evaluate_teaching_spec(
                spec, copy.deepcopy(case["actions"]),
            )
            contracts.validate_semantic_trace(case_trace, spec)
            assert all(item["holds"] is True
                       for item in spec_mod.independent_property_checks(spec, case_trace)), (
                topic_id, case["name"],
            )
            assert case_trace.get("violations", []) == case.get("violations", []), (
                topic_id, case["name"],
            )
            for name in names:
                assert name in case_trace["initial_state"], (topic_id, case["name"], name)
                assert name in case_trace["terminal_state"], (topic_id, case["name"], name)
            for step in case_trace["steps"]:
                for name in names:
                    assert name in step["state"], (topic_id, case["name"], name)
        for name in names:
            assert name in preflight["initial_state"], (topic_id, name)
            assert name in preflight["terminal_state"], (topic_id, name)


def test_extension_validation_reports_fourteen_topics_and_ninety_eight_zero_paid_scenarios():
    assert len(extension.EXPECTED_EXTENSION_IDS) == 10
    assert "shared_stack" in extension.EXPECTED_EXTENSION_IDS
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

    rows = report["topics"]
    assert len(rows) == 14
    by_id = {row["id"]: row for row in rows}
    assert len(by_id) == 14
    assert {row["source"] for row in rows} == {"frozen", "extension"}
    assert len([row for row in rows if row["source"] == "extension"]) == 10
    for row in rows:
        assert row["ok"] is True, row["id"]
        assert row["semantic_ok"] is True, row["id"]
        assert row["controls_ok"] is True, row["id"]
        assert row["compose_protocol_ok"] is True, row["id"]
        assert row["passed"] == row["total"] == 7, row["id"]
    for topic_id in ("shared_stack", "two_stack_queue"):
        row = by_id[topic_id]
        assert row["ok"] is True, topic_id
        assert row["semantic_ok"] is True, topic_id
        assert row["passed"] == row["total"] == 7, topic_id


# ---------------------------------------------------------------------------
# 四、旧默认语义与非法语义族/模式
# ---------------------------------------------------------------------------

def legacy_linear_list_spec():
    """不声明 storage 的默认 linear 规格：行为必须与 multi_stack 之前完全一致。"""
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": "stack_lifo_legacy_list",
        "source": {
            "origin": "clarified_default",
            "references": ["W14 默认线性 list 语义回归规格"],
        },
        "semantics": {
            "family": "linear_sequence",
            "front": "left",
            "rear": "right",
            "capacity": 4,
            "empty_removal": "reject",
            "elements": ["string"],
        },
        "initial_state": {
            "items": ["A", "B"],
            "size": 2,
            "last_result": None,
            "items_on_rejection": ["A", "B"],
            "initial_items": ["A", "B"],
        },
        "actions": [
            {
                "name": "push_rear",
                "kind": "mutation",
                "params": [{"name": "value", "kind": "string", "required": True}],
                "preconditions": ["当前容量未满（长度小于 4）"],
                "completion": {"timing": "after_action", "observables": ["items", "size"]},
                "rejection": {
                    "preserves_state": True,
                    "feedback_required": True,
                    "observables": ["items", "size", "items_on_rejection"],
                },
            },
            {
                "name": "peek_rear",
                "kind": "query",
                "params": [],
                "preconditions": ["当前序列非空"],
                "completion": {
                    "timing": "after_action", "observables": ["items", "size", "last_result"],
                },
                "rejection": {
                    "preserves_state": True,
                    "feedback_required": True,
                    "observables": ["items", "size", "last_result", "items_on_rejection"],
                },
            },
            {
                "name": "pop_rear",
                "kind": "query",
                "params": [],
                "preconditions": ["当前序列非空"],
                "completion": {
                    "timing": "after_action", "observables": ["items", "size", "last_result"],
                },
                "rejection": {
                    "preserves_state": True,
                    "feedback_required": True,
                    "observables": ["items", "size", "last_result", "items_on_rejection"],
                },
            },
            {
                "name": "reset",
                "kind": "reset",
                "params": [],
                "preconditions": [],
                "completion": {
                    "timing": "restore", "observables": ["items", "size", "last_result"],
                },
            },
        ],
        "observables": {
            "items": {"kind": "array", "item_kind": "string", "compare": "exact",
                      "timing": "after_action"},
            "size": {"kind": "number", "compare": "exact", "timing": "after_action"},
            "last_result": {"kind": "string", "nullable": True, "compare": "exact",
                            "timing": "after_action"},
            "items_on_rejection": {"kind": "array", "item_kind": "string", "compare": "exact",
                                   "timing": "on_rejection"},
            "initial_items": {"kind": "array", "item_kind": "string", "compare": "exact",
                              "timing": "initial"},
        },
        "acceptance": [
            {"id": "legacy_list_c1",
             "check": "默认线性 list 语义的入栈、查看、出栈、满拒绝与复位保持不变",
             "observables": ["items", "size", "last_result"]},
        ],
    }


def test_default_linear_list_semantics_are_unchanged():
    spec = legacy_linear_list_spec()
    assert "storage" not in spec["semantics"]
    assert "mode" not in spec["semantics"]
    contracts.validate_teaching_spec(spec)
    actions = [
        {"action": "push_rear", "args": {"value": "C"}},   # 1
        {"action": "peek_rear", "args": {}},               # 2
        {"action": "pop_rear", "args": {}},                # 3
        {"action": "push_rear", "args": {"value": "D"}},   # 4
        {"action": "push_rear", "args": {"value": "E"}},   # 5 满
        {"action": "push_rear", "args": {"value": "F"}},   # 6 满拒绝
        {"action": "reset", "args": {}},                   # 7 回初态
    ]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [
        True, True, True, True, True, False, True,
    ]
    assert trace["violations"] == [{"code": "capacity_full", "step": 6}]
    views = [
        {"items": ["A", "B", "C"], "size": 3, "last_result": None},
        {"items": ["A", "B", "C"], "size": 3, "last_result": "C"},
        {"items": ["A", "B"], "size": 2, "last_result": "C"},
        {"items": ["A", "B", "D"], "size": 3, "last_result": "C"},
        {"items": ["A", "B", "D", "E"], "size": 4, "last_result": "C"},
        {"items": ["A", "B", "D", "E"], "size": 4, "last_result": "C"},
        {"items": ["A", "B"], "size": 2, "last_result": None},
    ]
    assert [_view(step["state"], ("items", "size", "last_result"))
            for step in trace["steps"]] == views
    assert trace["terminal_state"] == trace["initial_state"]
    # 默认 linear 规格的状态里不得混入 multi_stack 族字段。
    for state in [trace["initial_state"], trace["terminal_state"],
                  *[step["state"] for step in trace["steps"]]]:
        assert set(state) == set(spec["observables"])
        for name in ("slots", "stack_a", "stack_b", "in_stack", "out_stack",
                     "transfer_count", "top_a", "top_b"):
            assert name not in state
    checks = _all_hold(spec, trace)
    codes = {item["code"] for item in checks}
    assert not any(code.startswith("multi_stack_") for code in codes)
    assert not any(code.startswith("queue_adapter_") for code in codes)


def test_unknown_multi_stack_mode_and_unknown_family_raise_value_error():
    shared = shared_spec()
    bad_shared_mode = copy.deepcopy(shared)
    bad_shared_mode["semantics"]["mode"] = "ring"
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad_shared_mode, [])

    queue = queue_spec()
    bad_queue_mode = copy.deepcopy(queue)
    bad_queue_mode["semantics"]["mode"] = "double_ended"
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad_queue_mode, [])

    bad_family = copy.deepcopy(shared)
    bad_family["semantics"]["family"] = "graph_traversal"
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad_family, [])

    with pytest.raises(ValueError):
        spec_mod._engine_for(shared, "unknown_family")
