"""W14-AG 任务 B：开放自然语言需求泛化评测集与教学规格覆盖分析。

纯离线合成评测集：不含真实学生信息，不调用真实模型、外网、数据库或浏览器。
本文件只承载人工标注的评测集与能力边界验证，不实现生产级自然语言解析器；
所有“可表达”判定都来自人工标注，再由测试用现有接口构造并验证教学规格，
不得把人工标注结果当作自动生成成功率。
"""
from __future__ import annotations

import copy

import pytest

from app.services import visual_teaching_spec as spec_mod
from app.services import visual_w14_contracts as contracts

F_LINEAR = spec_mod.FAMILY_LINEAR
F_TREE = spec_mod.FAMILY_TREE
F_RECURSION = spec_mod.FAMILY_RECURSION
F_TOURNAMENT = spec_mod.FAMILY_TOURNAMENT
F_MULTI_STACK = spec_mod.FAMILY_MULTI_STACK
F_SORTING = spec_mod.FAMILY_SORTING
F_HASH = spec_mod.FAMILY_HASH_TABLE
F_GRAPH = spec_mod.FAMILY_GRAPH

COVERAGE_TAGS = (
    "口语表达",
    "同义改写",
    "指定数据",
    "指定容量",
    "教学约定",
    "交互要求",
    "边界条件",
    "复合需求",
)

CLASSIFICATION_LABELS = {
    "existing_direct": "已有规格可直接表达",
    "existing_parameterized": "已有规格可通过参数化表达",
    "needs_semantic_extension": "需要扩展语义能力",
    "needs_clarification": "需要澄清",
    "needs_open_generation": "需要开放生成回退",
}

EXPRESSIBLE_CLASSES = ("existing_direct", "existing_parameterized")
EXTENDABLE_CLASSES = EXPRESSIBLE_CLASSES + ("needs_semantic_extension",)

GROUPS = (
    "顺序表",
    "链式结构",
    "栈",
    "队列",
    "循环队列",
    "递归",
    "二叉树",
    "锦标赛树",
    "排序",
    "哈希表",
    "图遍历",
)

ANNOTATION_SUMMARY = {
    "annotation_source": "manual",
    "automatic_generation_success_rate": None,
    "model_calls": 0,
    "network_calls": 0,
    "database_calls": 0,
    "browser_calls": 0,
}


def act(name: str, **args) -> dict:
    return {"action": name, "args": args}


def _entry(
    entry_id: str,
    group: str,
    prompt: str,
    *,
    tags,
    expected_family: str,
    classification: str,
    required_conditions,
    derivable_fields,
    required_actions,
    teaching_effect: str,
    needs_clarification: bool = False,
    reuse_existing_spec: bool = False,
    unsupported=(),
    build: dict | None = None,
) -> dict:
    return {
        "id": entry_id,
        "group": group,
        "prompt": prompt,
        "tags": tuple(tags),
        "expected_family": expected_family,
        "required_conditions": tuple(required_conditions),
        "derivable_fields": tuple(derivable_fields),
        "required_actions": tuple(required_actions),
        "expected_teaching_effect": teaching_effect,
        "needs_clarification": needs_clarification,
        "reuse_existing_spec": reuse_existing_spec,
        "unsupported_capabilities": tuple(unsupported),
        "classification": classification,
        "build": build,
    }


# ---------------------------------------------------------------------------
# 规格构造器：只消费人工标注的结构化参数，不读取 prompt 文本、不做关键词匹配。
# ---------------------------------------------------------------------------

def _obs(kind: str, timing: str = "after_action", *, item_kind=None,
         nullable: bool = False, meaning: str | None = None) -> dict:
    decl = {"kind": kind, "compare": "exact", "timing": timing}
    if item_kind is not None:
        decl["item_kind"] = item_kind
    if nullable:
        decl["nullable"] = True
    if meaning:
        decl["meaning"] = meaning
    return decl


def _action(name: str, kind: str, observables, *, params=(),
            preconditions=(), rejection_observables=None) -> dict:
    action = {
        "name": name,
        "kind": kind,
        "params": list(params),
        "preconditions": list(preconditions),
        "completion": {
            "timing": "restore" if kind == "reset" else "after_action",
            "observables": list(observables),
        },
    }
    if rejection_observables is not None:
        action["rejection"] = {
            "preserves_state": True,
            "feedback_required": True,
            "observables": list(rejection_observables),
        }
    return action


def _make_spec(entry_id: str, semantics: dict, initial_partial: dict,
               actions: list, observables: dict, acceptance_fields: list) -> dict:
    topic = "w14_open_" + entry_id
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": topic,
        "source": {
            "origin": "clarified_default",
            "references": ["W14-AG 开放需求合成评测集人工标注规格"],
        },
        "semantics": semantics,
        "initial_state": initial_partial,
        "actions": actions,
        "observables": observables,
        "acceptance": [{
            "id": "acc_" + entry_id,
            "check": "按人工标注语义约定逐步演算并核验初态、拒绝与复位一致",
            "observables": list(acceptance_fields),
        }],
        "compatibility": {"state_schema": "open_" + entry_id + ".v1"},
    }


def _finalize(spec: dict) -> dict:
    contracts.validate_teaching_spec(spec)
    state = spec_mod.derive_initial_state(spec)
    finalized = copy.deepcopy(spec)
    finalized["initial_state"] = state
    contracts.validate_teaching_spec(finalized)
    return finalized


def _linear_verb_kind(name: str) -> tuple[str, str | None]:
    if name == "reset":
        return "reset", None
    parts = name.split("_")
    if len(parts) != 2:
        raise ValueError("线性动作名非法")
    verb, endpoint = parts
    if verb in ("push", "insert", "add"):
        return "insert", endpoint
    if verb in ("pop", "remove", "delete"):
        return "remove", endpoint
    if verb == "peek":
        return "peek", endpoint
    raise ValueError("线性动作名非法")


def _build_linear(entry_id: str, build: dict) -> dict:
    element_kind = build["element_kind"]
    item_kind = "mixed" if element_kind == "any" else element_kind
    storage = build.get("storage", "list")
    semantics = {
        "family": F_LINEAR,
        "front": build.get("front", "left"),
        "rear": build.get("rear", "right"),
        "capacity": build.get("capacity", "unbounded"),
        "empty_removal": "reject",
        "elements": [element_kind],
    }
    if storage == "ring":
        semantics["storage"] = "ring"
    observables = {
        "items": _obs("array", item_kind=item_kind, meaning="逻辑序列顺序"),
        "size": _obs("number"),
        "last_result": _obs(item_kind if element_kind in ("string", "number") else "mixed",
                            nullable=True),
        "items_on_rejection": _obs("array", "on_rejection", item_kind=item_kind),
        "initial_items": _obs("array", "initial", item_kind=item_kind),
    }
    ring_fields: tuple = ()
    if storage == "ring":
        observables.update({
            "slots": _obs("array", item_kind="mixed", meaning="固定容量物理槽数组"),
            "head": _obs("number"),
            "tail": _obs("number"),
            "count": _obs("number"),
            "wrap_count": _obs("number"),
        })
        ring_fields = ("slots", "head", "tail", "count", "wrap_count")
    base_fields = ["items", "size"]
    query_fields = ["items", "size", "last_result"]
    actions = []
    for name in build["actions"]:
        op, _endpoint = _linear_verb_kind(name)
        if op == "reset":
            actions.append(_action("reset", "reset", query_fields + list(ring_fields)))
        elif op == "insert":
            fields = base_fields + list(ring_fields)
            param_kind = element_kind if element_kind in ("string", "number") else "string"
            actions.append(_action(
                name, "mutation", fields,
                params=[{"name": "value", "kind": param_kind, "required": True}],
                preconditions=["当前容量未满"],
                rejection_observables=fields + ["items_on_rejection"],
            ))
        else:
            fields = query_fields + list(ring_fields)
            actions.append(_action(
                name, "query", fields,
                preconditions=["当前结构非空"],
                rejection_observables=fields + ["items_on_rejection"],
            ))
    spec = _make_spec(
        entry_id,
        semantics,
        {"initial_items": list(build["initial_items"])},
        actions,
        observables,
        query_fields + list(ring_fields),
    )
    return _finalize(spec)


def _shared_slots_layout(capacity: int, stack_a: list, stack_b: list) -> list:
    gap = capacity - len(stack_a) - len(stack_b)
    return list(stack_a) + [None] * gap + list(reversed(stack_b))


def _build_multistack(entry_id: str, build: dict) -> dict:
    mode = build["mode"]
    capacity = build["capacity"]
    element_kind = build.get("element_kind", "string")
    item_kind = "mixed" if element_kind == "any" else element_kind
    param_kind = element_kind if element_kind in ("string", "number") else "string"
    result_kind = item_kind if element_kind in ("string", "number") else "mixed"
    if mode == "shared":
        initial_a = list(build["initial_a"])
        initial_b = list(build["initial_b"])
        initial_slots = _shared_slots_layout(capacity, initial_a, initial_b)
        state_fields = [
            "slots", "stack_a", "stack_b", "size_a", "size_b",
            "count", "top_a", "top_b", "last_result",
        ]
        observables = {
            "slots": _obs("array", item_kind="mixed", meaning="固定容量共享槽数组，空位为 null"),
            "stack_a": _obs("array", item_kind=item_kind, meaning="左端 A 栈，按栈底到栈顶顺序"),
            "stack_b": _obs("array", item_kind=item_kind, meaning="右端 B 栈，按栈底到栈顶顺序"),
            "size_a": _obs("number"),
            "size_b": _obs("number"),
            "count": _obs("number"),
            "top_a": _obs("number"),
            "top_b": _obs("number"),
            "last_result": _obs(result_kind, nullable=True),
            "slots_on_rejection": _obs("array", "on_rejection", item_kind="mixed"),
            "stack_a_on_rejection": _obs("array", "on_rejection", item_kind=item_kind),
            "stack_b_on_rejection": _obs("array", "on_rejection", item_kind=item_kind),
            "initial_slots": _obs("array", "initial", item_kind="mixed"),
            "initial_stack_a": _obs("array", "initial", item_kind=item_kind),
            "initial_stack_b": _obs("array", "initial", item_kind=item_kind),
        }
        rejection = state_fields + [
            "slots_on_rejection", "stack_a_on_rejection", "stack_b_on_rejection",
        ]
        wanted = build.get("actions") or [
            "push_a", "push_b", "pop_a", "pop_b", "peek_a", "peek_b", "reset",
        ]
        actions = []
        for name in wanted:
            if name == "reset":
                actions.append(_action("reset", "reset", state_fields))
            elif name.startswith("push_"):
                actions.append(_action(
                    name, "mutation", state_fields,
                    params=[{"name": "value", "kind": param_kind, "required": True}],
                    preconditions=["共享槽位总数小于容量"],
                    rejection_observables=rejection,
                ))
            else:
                actions.append(_action(
                    name, "query", state_fields,
                    preconditions=["目标栈非空"],
                    rejection_observables=rejection,
                ))
        spec = _make_spec(
            entry_id,
            {"family": F_MULTI_STACK, "mode": "shared",
             "capacity": capacity, "elements": [element_kind]},
            {
                "initial_slots": initial_slots,
                "initial_stack_a": initial_a,
                "initial_stack_b": initial_b,
            },
            actions,
            observables,
            state_fields,
        )
        return _finalize(spec)
    initial_in = list(build["in_stack"])
    initial_out = list(build["out_stack"])
    state_fields = [
        "in_stack", "out_stack", "items", "size", "in_size", "out_size",
        "count", "transfer_count", "last_result",
    ]
    observables = {
        "in_stack": _obs("array", item_kind=item_kind, meaning="入队栈，按栈底到栈顶顺序"),
        "out_stack": _obs("array", item_kind=item_kind, meaning="出队栈，按栈底到栈顶顺序"),
        "items": _obs("array", item_kind=item_kind, meaning="反序(out_stack)+in_stack"),
        "size": _obs("number"),
        "in_size": _obs("number"),
        "out_size": _obs("number"),
        "count": _obs("number"),
        "transfer_count": _obs("number"),
        "last_result": _obs(result_kind, nullable=True),
        "items_on_rejection": _obs("array", "on_rejection", item_kind=item_kind),
        "in_stack_on_rejection": _obs("array", "on_rejection", item_kind=item_kind),
        "out_stack_on_rejection": _obs("array", "on_rejection", item_kind=item_kind),
        "initial_in_stack": _obs("array", "initial", item_kind=item_kind),
        "initial_out_stack": _obs("array", "initial", item_kind=item_kind),
    }
    rejection = state_fields + [
        "items_on_rejection", "in_stack_on_rejection", "out_stack_on_rejection",
    ]
    wanted = build.get("actions") or ["enqueue", "dequeue", "peek_front", "reset"]
    actions = []
    for name in wanted:
        if name == "reset":
            actions.append(_action("reset", "reset", state_fields))
        elif name == "enqueue":
            actions.append(_action(
                name, "mutation", state_fields,
                params=[{"name": "value", "kind": param_kind, "required": True}],
                preconditions=["两栈元素总数小于容量"],
                rejection_observables=rejection,
            ))
        else:
            actions.append(_action(
                name, "query", state_fields,
                preconditions=["两栈不全为空"],
                rejection_observables=rejection,
            ))
    spec = _make_spec(
        entry_id,
        {"family": F_MULTI_STACK, "mode": "queue_adapter",
         "capacity": capacity, "elements": [element_kind]},
        {
            "in_stack": initial_in,
            "out_stack": initial_out,
            "initial_in_stack": initial_in,
            "initial_out_stack": initial_out,
        },
        actions,
        observables,
        state_fields,
    )
    return _finalize(spec)


def _build_tree(entry_id: str, build: dict) -> dict:
    nodes = copy.deepcopy(build["nodes"])
    state_fields = [
        "root", "nodes", "node_count", "preorder", "inorder", "postorder",
    ]
    delete_fields = state_fields + ["last_deleted"]
    observables = {
        "root": _obs("string", nullable=True),
        "nodes": _obs("object", meaning="节点标签到左右孩子的映射"),
        "node_count": _obs("number"),
        "preorder": _obs("array", item_kind="string"),
        "inorder": _obs("array", item_kind="string"),
        "postorder": _obs("array", item_kind="string"),
        "last_deleted": _obs("string", nullable=True),
        "initial_root": _obs("string", "initial", nullable=True),
        "initial_nodes": _obs("object", "initial"),
        "initial_node_count": _obs("number", "initial"),
    }
    wanted = build.get("actions") or ["insert_child", "delete_leaf", "reset"]
    actions = []
    for name in wanted:
        if name == "insert_child":
            actions.append(_action(
                "insert_child", "mutation", state_fields,
                params=[
                    {"name": "parent", "kind": "string", "required": True},
                    {"name": "side", "kind": "enum", "values": ["left", "right"], "required": True},
                    {"name": "label", "kind": "string", "required": True},
                ],
                preconditions=["父节点存在且目标孩子位为空", "标签未使用且容量未满"],
                rejection_observables=state_fields,
            ))
        elif name == "delete_leaf":
            actions.append(_action(
                "delete_leaf", "mutation", delete_fields,
                params=[{"name": "label", "kind": "string", "required": True}],
                preconditions=["目标存在、不是根且为叶子节点"],
                rejection_observables=delete_fields,
            ))
        elif name == "reset":
            actions.append(_action("reset", "reset", delete_fields))
        else:
            raise ValueError("树动作名非法")
    spec = _make_spec(
        entry_id,
        {
            "family": F_TREE,
            "tree_kind": "binary",
            "capacity": build["capacity"],
            "children": ["left", "right"],
            "traversal_fields": ["preorder", "inorder", "postorder"],
        },
        {
            "initial_root": build["root"],
            "initial_nodes": nodes,
            "initial_node_count": len(nodes),
        },
        actions,
        observables,
        delete_fields,
    )
    return _finalize(spec)


def _build_recursion(entry_id: str, build: dict) -> dict:
    semantics = {
        "family": F_RECURSION,
        "operation": build["operation"],
        "base_case": build["base_case"],
        "step": build["step"],
        "start_value": build["start_value"],
        "max_depth": build["max_depth"],
    }
    for key in ("min_value", "max_value"):
        if key in build:
            semantics[key] = build[key]
    observables = {
        "input_value": _obs("number"),
        "call_stack": _obs("array", item_kind="number"),
        "current": _obs("number", nullable=True),
        "phase": _obs("string"),
        "last_return": _obs("number", nullable=True),
        "last_return_from": _obs("number", nullable=True),
        "finished": _obs("boolean", "terminal"),
        "restored_value": _obs("number", "restore"),
        "initial_value": _obs("number", "initial"),
        "initial_operation": _obs("string", "initial"),
    }
    wanted = build.get("actions") or ["advance", "reset"]
    actions = []
    for name in wanted:
        if name == "advance":
            actions.append(_action(
                "advance", "advance",
                ["call_stack", "current", "phase", "last_return", "last_return_from"],
                preconditions=["尚未到达终态"],
                rejection_observables=[
                    "call_stack", "current", "phase", "last_return",
                    "last_return_from", "finished",
                ],
            ))
        elif name == "reset":
            actions.append(_action(
                "reset", "reset",
                [
                    "input_value", "call_stack", "current", "phase",
                    "last_return", "last_return_from", "finished", "restored_value",
                ],
                params=[{"name": "value", "kind": "number", "required": False}],
                preconditions=["value 位于允许区间且深度不超限"],
                rejection_observables=["input_value", "call_stack", "phase", "finished"],
            ))
        else:
            raise ValueError("递归动作名非法")
    spec = _make_spec(
        entry_id,
        semantics,
        {
            "initial_value": build["start_value"],
            "initial_operation": build["operation"],
        },
        actions,
        observables,
        [
            "input_value", "call_stack", "current", "phase",
            "last_return", "last_return_from", "finished",
        ],
    )
    return _finalize(spec)


def _build_tournament(entry_id: str, build: dict) -> dict:
    leaves = list(build["leaves"])
    semantics = {
        "family": F_TOURNAMENT,
        "operation": "max",
        "tie": "leftmost",
        "leaf_count": len(leaves),
    }
    for key in ("min_value", "max_value"):
        if key in build:
            semantics[key] = build[key]
    state_fields = ["leaves", "winner_value", "winner_index"]
    observables = {
        "leaves": _obs("array", item_kind="number", meaning="按叶下标顺序保存的数值"),
        "winner_value": _obs("number", meaning="当前最大叶值"),
        "winner_index": _obs("number", meaning="最左最大叶下标"),
        "initial_leaves": _obs("array", "initial", item_kind="number"),
    }
    wanted = build.get("actions") or ["update_leaf", "reset"]
    actions = []
    for name in wanted:
        if name == "update_leaf":
            actions.append(_action(
                "update_leaf", "mutation", state_fields,
                params=[
                    {"name": "index", "kind": "number", "required": True},
                    {"name": "value", "kind": "number", "required": True},
                ],
                preconditions=["index 在叶下标范围内且 value 位于允许区间"],
                rejection_observables=state_fields,
            ))
        elif name == "reset":
            actions.append(_action("reset", "reset", state_fields))
        else:
            raise ValueError("锦标赛动作名非法")
    spec = _make_spec(
        entry_id,
        semantics,
        {"initial_leaves": leaves},
        actions,
        observables,
        state_fields,
    )
    return _finalize(spec)


def _build_sorting(entry_id: str, build: dict) -> dict:
    keys = list(build["keys"])
    labels = list(build["labels"])
    state_fields = [
        "keys", "labels", "size", "algorithm", "done", "is_sorted",
        "compare_count", "swap_count", "last_action",
        "pass_index", "cursor", "min_index",
    ]
    observables = {
        "keys": _obs("array", item_kind="number"),
        "labels": _obs("array", item_kind="string"),
        "size": _obs("number"),
        "algorithm": _obs("string"),
        "done": _obs("boolean"),
        "is_sorted": _obs("boolean"),
        "compare_count": _obs("number"),
        "swap_count": _obs("number"),
        "last_action": _obs("string"),
        "pass_index": _obs("number"),
        "cursor": _obs("number"),
        "min_index": _obs("number"),
        "keys_on_rejection": _obs("array", "on_rejection", item_kind="number"),
        "labels_on_rejection": _obs("array", "on_rejection", item_kind="string"),
        "initial_keys": _obs("array", "initial", item_kind="number"),
        "initial_labels": _obs("array", "initial", item_kind="string"),
    }
    rejection = state_fields + ["keys_on_rejection", "labels_on_rejection"]
    wanted = build.get("actions") or ["advance", "reset"]
    actions = []
    for name in wanted:
        if name == "advance":
            actions.append(_action(
                "advance", "advance", state_fields,
                preconditions=["尚未完成排序"],
                rejection_observables=rejection,
            ))
        elif name == "reset":
            actions.append(_action("reset", "reset", state_fields))
        else:
            raise ValueError("排序动作名非法")
    spec = _make_spec(
        entry_id,
        {"family": F_SORTING, "algorithm": build["algorithm"]},
        {"initial_keys": keys, "initial_labels": labels},
        actions,
        observables,
        state_fields,
    )
    return _finalize(spec)


def _build_hash(entry_id: str, build: dict) -> dict:
    capacity = build["capacity"]
    state_fields = [
        "capacity", "states", "keys", "values", "size", "tombstone_count",
        "last_result", "last_action", "probes", "probe_count",
    ]
    observables = {
        "capacity": _obs("number"),
        "states": _obs("array", item_kind="string"),
        "keys": _obs("array", item_kind="mixed"),
        "values": _obs("array", item_kind="mixed"),
        "size": _obs("number"),
        "tombstone_count": _obs("number"),
        "last_result": _obs("string", nullable=True),
        "last_action": _obs("string"),
        "probes": _obs("array", item_kind="number"),
        "probe_count": _obs("number"),
        "states_on_rejection": _obs("array", "on_rejection", item_kind="string"),
        "keys_on_rejection": _obs("array", "on_rejection", item_kind="mixed"),
        "values_on_rejection": _obs("array", "on_rejection", item_kind="mixed"),
        "initial_states": _obs("array", "initial", item_kind="string"),
        "initial_keys": _obs("array", "initial", item_kind="mixed"),
        "initial_values": _obs("array", "initial", item_kind="mixed"),
    }
    rejection = state_fields + [
        "states_on_rejection", "keys_on_rejection", "values_on_rejection",
    ]
    wanted = build.get("actions") or ["insert", "find", "delete", "reset"]
    actions = []
    for name in wanted:
        if name == "insert":
            actions.append(_action(
                "insert", "mutation", state_fields,
                params=[
                    {"name": "key", "kind": "number", "required": True},
                    {"name": "value", "kind": "string", "required": True},
                ],
                preconditions=["表未满或存在同键/删除标记可复用"],
                rejection_observables=rejection,
            ))
        elif name == "find":
            actions.append(_action(
                "find", "query", state_fields,
                params=[{"name": "key", "kind": "number", "required": True}],
                preconditions=["键存在于可探测路径上"],
                rejection_observables=rejection,
            ))
        elif name == "delete":
            actions.append(_action(
                "delete", "mutation", state_fields,
                params=[{"name": "key", "kind": "number", "required": True}],
                preconditions=["键存在"],
                rejection_observables=rejection,
            ))
        elif name == "reset":
            actions.append(_action("reset", "reset", state_fields))
        else:
            raise ValueError("哈希动作名非法")
    spec = _make_spec(
        entry_id,
        {
            "family": F_HASH,
            "capacity": capacity,
            "hash": "mod",
            "collision": "linear_probe",
            "deleted": "tombstone",
        },
        {
            "initial_states": ["empty"] * capacity,
            "initial_keys": [None] * capacity,
            "initial_values": [None] * capacity,
        },
        actions,
        observables,
        state_fields,
    )
    return _finalize(spec)


def _build_graph(entry_id: str, build: dict) -> dict:
    adjacency = copy.deepcopy(build["adjacency"])
    start = build["start"]
    traversal = build["traversal"]
    directed = build["directed"]
    state_fields = [
        "adjacency", "traversal", "start", "directed", "frontier",
        "visited", "last_visited", "step_count", "done",
    ]
    observables = {
        "adjacency": _obs("object", meaning="顶点到升序邻居列表的映射"),
        "traversal": _obs("string"),
        "start": _obs("string"),
        "directed": _obs("boolean"),
        "frontier": _obs("array", item_kind="string"),
        "visited": _obs("array", item_kind="string"),
        "last_visited": _obs("string", nullable=True),
        "step_count": _obs("number"),
        "done": _obs("boolean"),
        "frontier_on_rejection": _obs("array", "on_rejection", item_kind="string"),
        "visited_on_rejection": _obs("array", "on_rejection", item_kind="string"),
        "initial_adjacency": _obs("object", "initial"),
        "initial_frontier": _obs("array", "initial", item_kind="string"),
        "initial_visited": _obs("array", "initial", item_kind="string"),
    }
    rejection = state_fields + ["frontier_on_rejection", "visited_on_rejection"]
    wanted = build.get("actions") or ["advance", "reset"]
    actions = []
    for name in wanted:
        if name == "advance":
            actions.append(_action(
                "advance", "advance", state_fields,
                preconditions=["尚未完成遍历"],
                rejection_observables=rejection,
            ))
        elif name == "reset":
            actions.append(_action("reset", "reset", state_fields))
        else:
            raise ValueError("图动作名非法")
    spec = _make_spec(
        entry_id,
        {
            "family": F_GRAPH,
            "traversal": traversal,
            "directed": directed,
            "start": start,
            "neighbor_order": "ascending",
        },
        {
            "initial_adjacency": adjacency,
            "initial_frontier": [start],
            "initial_visited": [],
        },
        actions,
        observables,
        state_fields,
    )
    return _finalize(spec)


BUILDERS = {
    "linear": _build_linear,
    "multistack": _build_multistack,
    "tree": _build_tree,
    "recursion": _build_recursion,
    "tournament": _build_tournament,
    "sorting": _build_sorting,
    "hash": _build_hash,
    "graph": _build_graph,
}


# ---------------------------------------------------------------------------
# 人工标注评测集（91 条：仅数据结构，全部合成；分类为人工判断）
# ---------------------------------------------------------------------------

_GRAPH_CANONICAL = {
    "A": ["B", "C"],
    "B": ["A", "D"],
    "C": ["A", "D", "E"],
    "D": ["B", "C", "F"],
    "E": ["C"],
    "F": ["D"],
}

CATALOG = [
    # ---------------- 顺序表 ----------------
    _entry(
        "arr_tail_push_pop", "顺序表",
        "帮我做一个顺序表的小演示：初始是 3、5、8，容量 5，只能从表尾追加和删除，界面要显示当前序列和长度；满了再追加要提示失败并保持原样，空表删除也要拒绝，最后能复位。",
        tags=("口语表达", "指定数据", "指定容量", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="existing_parameterized",
        required_conditions=("初始序列 [3,5,8]", "容量 5", "仅表尾追加/删除", "满容量追加拒绝且保持", "空表删除拒绝", "复位恢复初始"),
        derivable_fields=("items", "size", "initial_items", "last_result"),
        required_actions=("push_rear", "pop_rear", "reset"),
        teaching_effect="理解顺序表尾部增删、长度与容量边界。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 5,
            "element_kind": "number", "initial_items": [3, 5, 8],
            "actions": ["push_rear", "pop_rear", "reset"],
            "run": [act("push_rear", value=9), act("push_rear", value=1),
                    act("push_rear", value=7), act("pop_rear"), act("reset")],
            "expected_initial": {"items": [3, 5, 8], "size": 3, "initial_items": [3, 5, 8]},
            "expected_terminal": {"items": [3, 5, 8], "size": 3, "last_result": None},
            "expected_violation_codes": ["capacity_full"],
        },
    ),
    _entry(
        "arr_head_insert_order", "顺序表",
        "用顺序表演示头部插入：初始 2、4，往头部依次插入 1 和 0，每次显示新序列，并支持删除头部；容量为 4，满了要拒绝。",
        tags=("指定数据", "指定容量", "教学约定", "交互要求", "边界条件"),
        expected_family=F_LINEAR,
        classification="existing_parameterized",
        required_conditions=("初始 [2,4]", "容量 4", "头部插入/删除", "满容量拒绝", "显示序列"),
        derivable_fields=("items", "size", "initial_items", "last_result", "items_on_rejection"),
        required_actions=("push_front", "pop_front", "reset"),
        teaching_effect="观察头部插入对逻辑顺序的影响与容量边界。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 4,
            "element_kind": "number", "initial_items": [2, 4],
            "actions": ["push_front", "pop_front", "reset"],
            "run": [act("push_front", value=1), act("push_front", value=0),
                    act("push_front", value=7), act("pop_front"), act("reset")],
            "expected_initial": {"items": [2, 4], "size": 2},
            "expected_terminal": {"items": [2, 4], "size": 2, "last_result": None},
            "expected_violation_codes": ["capacity_full"],
        },
    ),
    _entry(
        "arr_index_insert_unsupported", "顺序表",
        "顺序表初始 [10,20,30]，请在位置 1 插入 15，再删除位置 2 的元素，显示每一步数组和长度。",
        tags=("指定数据", "指定容量", "交互要求", "复合需求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("初始 [10,20,30]", "位置 1 插入 15", "删除位置 2", "显示数组与长度"),
        derivable_fields=("items", "size"),
        required_actions=("insert_at", "delete_at", "reset"),
        teaching_effect="理解顺序表按下标插入删除时的元素移动。",
        unsupported=("线性族只支持端点操作，不支持按下标/位置插入删除",),
    ),
    _entry(
        "arr_random_access_unsupported", "顺序表",
        "实现顺序表的按下标读取和修改：给定 [4,7,9]，点击下标 1 显示原值并把它改成 6。",
        tags=("口语表达", "指定数据", "交互要求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("初始 [4,7,9]", "按下标 1 读取", "下标 1 修改为 6"),
        derivable_fields=("items", "size"),
        required_actions=("read_at", "update_at", "reset"),
        teaching_effect="理解顺序表随机访问与按位置修改。",
        unsupported=("线性族缺少按下标读取/修改动作与对应可观察字段",),
    ),
    _entry(
        "arr_reverse_inplace_unsupported", "顺序表",
        "演示顺序表原地逆置：初始 1,2,3,4,5，每次交换首尾指针并显示交换过程。",
        tags=("指定数据", "教学约定", "交互要求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("初始 [1,2,3,4,5]", "原地逆置", "展示首尾交换过程"),
        derivable_fields=("items", "size"),
        required_actions=("reverse_step", "reset"),
        teaching_effect="理解双指针原地逆置的交换过程。",
        unsupported=("缺少双指针/交换步骤语义与交换过程可观察字段",),
    ),
    _entry(
        "arr_merge_sorted_unsupported", "顺序表",
        "把两个升序顺序表 [1,3,5] 和 [2,4,6] 合并成新的升序表，展示双指针比较过程。",
        tags=("指定数据", "教学约定", "交互要求", "复合需求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("左表 [1,3,5]", "右表 [2,4,6]", "双指针比较合并", "结果升序"),
        derivable_fields=("items", "size"),
        required_actions=("merge_step", "reset"),
        teaching_effect="理解有序表双指针归并。",
        unsupported=("单序列线性族无法同时表示两个有序表与双指针状态",),
    ),
    _entry(
        "arr_basic_ops_ambiguous", "顺序表",
        "帮我做一个顺序表的基本操作演示。",
        tags=("口语表达",),
        expected_family="unsupported",
        classification="needs_clarification",
        required_conditions=("待确认为哪些基本操作、容量、初始数据与展示字段",),
        derivable_fields=(),
        required_actions=("待澄清",),
        teaching_effect="需求未明确，无法确定教学目标。",
        needs_clarification=True,
        unsupported=("缺少操作集合、容量、初始数据与界面要求，不能直接落规格",),
    ),
    # ---------------- 链式结构 ----------------
    _entry(
        "list_head_insert_chain", "链式结构",
        "用单链表实现头部插入建表：依次把 A、B、C 插到表头，初始为空，显示最终元素顺序，支持删除表头，链长最多 5。",
        tags=("口语表达", "指定数据", "指定容量", "教学约定", "边界条件"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("单链表头插建表", "初始空", "依次插入 A、B、C", "显示元素顺序", "删表头", "链长上限 5"),
        derivable_fields=("items", "size"),
        required_actions=("insert_head", "delete_head", "reset"),
        teaching_effect="理解单链表头插法建表与结点连接关系。",
        unsupported=("线性族只能表示逻辑序列，无法表示 next 指针/头结点/结点地址等链式结构字段",),
    ),
    _entry(
        "list_lifo_stack_chain", "链式结构",
        "用链式栈演示后进先出：初始结点 A、B（栈底到栈顶），容量 3，只允许入栈、出栈、查看栈顶，满栈或空栈必须拒绝。",
        tags=("同义改写", "指定数据", "指定容量", "教学约定", "边界条件"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("链式栈", "初始 A、B", "容量 3", "入栈/出栈/查看栈顶", "满栈空栈拒绝"),
        derivable_fields=("items", "size"),
        required_actions=("push_rear", "pop_rear", "peek_rear", "reset"),
        teaching_effect="理解链式栈的栈顶指针与 LIFO 行为。",
        unsupported=("缺少链式结点/栈顶指针字段，不能只按线性序列冒充链式栈",),
    ),
    _entry(
        "list_queue_chain", "链式结构",
        "用链表实现队列：初始 1、2，容量 4，入队到队尾、出队从队首，显示队列序列和长度。",
        tags=("指定数据", "指定容量", "交互要求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("链表队列", "初始 [1,2]", "容量 4", "队尾入队", "队首出队", "显示序列长度"),
        derivable_fields=("items", "size"),
        required_actions=("enqueue", "dequeue", "peek_front", "reset"),
        teaching_effect="理解链式队列头尾指针与 FIFO 行为。",
        unsupported=("缺少结点指针与队头/队尾指针可观察字段",),
    ),
    _entry(
        "list_delete_value_chain", "链式结构",
        "单链表 [3,2,5,2,9] 删除所有值为 2 的结点，显示删除后的链表及过程。",
        tags=("指定数据", "交互要求", "复合需求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("初始单链表 [3,2,5,2,9]", "删除所有值为 2 的结点", "展示删除过程"),
        derivable_fields=("items", "size"),
        required_actions=("delete_value", "reset"),
        teaching_effect="理解单链表按值删除与前后指针重连。",
        unsupported=("缺少按值查找/删除与指针重连语义",),
    ),
    _entry(
        "list_reverse_pointer_chain", "链式结构",
        "单链表 [A,B,C] 原地反转指针，展示 prev/curr/next 指针移动与节点 next 变化。",
        tags=("指定数据", "教学约定", "交互要求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("初始 [A,B,C]", "原地反转指针", "展示 prev/curr/next 变化"),
        derivable_fields=("items", "size"),
        required_actions=("reverse_step", "reset"),
        teaching_effect="理解单链表三指针反转。",
        unsupported=("缺少指针字段与反转步骤语义",),
    ),
    _entry(
        "list_doubly_insert_chain", "链式结构",
        "双向链表在节点 B 后插入 C，并显示前驱和后继指针的更新过程。",
        tags=("口语表达", "指定数据", "交互要求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("双向链表", "在 B 后插入 C", "显示前驱/后继指针更新"),
        derivable_fields=("items", "size"),
        required_actions=("insert_after", "reset"),
        teaching_effect="理解双向链表插入时的前后指针维护。",
        unsupported=("缺少双向指针与按节点插入语义",),
    ),
    _entry(
        "list_circular_traversal_chain", "链式结构",
        "循环单链表 [A,B,C] 从 A 出发循环访问一圈，展示回到起点时停止。",
        tags=("指定数据", "教学约定", "边界条件"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("循环单链表 [A,B,C]", "从 A 出发访问一圈", "回到起点停止"),
        derivable_fields=("items", "size"),
        required_actions=("visit_next", "reset"),
        teaching_effect="理解循环链表的终止条件。",
        unsupported=("缺少环指针与循环访问终止语义",),
    ),
    # ---------------- 栈 ----------------
    _entry(
        "stack_classic", "栈",
        "设计一个栈：初始 A、B（栈底到栈顶），容量 4，支持入栈、出栈、查看栈顶和复位；满栈入栈、空栈出栈/查看都要拒绝并保持原样，界面显示序列、长度和最近结果。",
        tags=("指定数据", "指定容量", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="existing_direct",
        required_conditions=("初始 A、B", "容量 4", "右端为栈顶", "入栈/出栈/查看/复位", "满栈空栈拒绝保持", "显示序列长度与最近结果"),
        derivable_fields=("items", "size", "last_result", "items_on_rejection", "initial_items"),
        required_actions=("push_rear", "pop_rear", "peek_rear", "reset"),
        teaching_effect="理解栈的 LIFO、栈顶操作与满空边界。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 4,
            "element_kind": "string", "initial_items": ["A", "B"],
            "actions": ["push_rear", "pop_rear", "peek_rear", "reset"],
            "run": [act("push_rear", value="C"), act("push_rear", value="D"),
                    act("push_rear", value="E"), act("peek_rear"), act("pop_rear"),
                    act("reset")],
            "expected_initial": {"items": ["A", "B"], "size": 2, "initial_items": ["A", "B"]},
            "expected_terminal": {"items": ["A", "B"], "size": 2, "last_result": None},
            "expected_violation_codes": ["capacity_full"],
        },
    ),
    _entry(
        "stack_numeric_cap3", "栈",
        "做一个数字栈，容量 3，初始 10、20，依次压入 30 后最多还能再压一次，然后弹出栈顶两次，显示最近弹出的数；空的时候再弹出要报错。",
        tags=("同义改写", "指定数据", "指定容量", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="existing_parameterized",
        required_conditions=("数字元素", "容量 3", "初始 [10,20]", "压入 30", "压栈满拒绝", "弹出两次", "空栈弹出拒绝"),
        derivable_fields=("items", "size", "last_result", "items_on_rejection"),
        required_actions=("push_rear", "pop_rear", "reset"),
        teaching_effect="理解压栈/弹出与栈容量边界。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 3,
            "element_kind": "number", "initial_items": [10, 20],
            "actions": ["push_rear", "pop_rear", "reset"],
            "run": [act("push_rear", value=30), act("push_rear", value=40),
                    act("pop_rear"), act("pop_rear"), act("pop_rear"),
                    act("pop_rear"), act("reset")],
            "expected_initial": {"items": [10, 20], "size": 2},
            "expected_terminal": {"items": [10, 20], "size": 2, "last_result": None},
            "expected_violation_codes": ["capacity_full", "empty_removal_rejected"],
        },
    ),
    _entry(
        "stack_empty_initial", "栈",
        "空栈开始演示：容量 2，先查看栈顶应被拒绝，再入栈 x、y，再入栈 z 被拒绝，最后清空并复位。",
        tags=("指定容量", "教学约定", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="existing_parameterized",
        required_conditions=("初始空栈", "容量 2", "空栈查看拒绝", "入栈 x、y", "再入栈拒绝", "清空并复位"),
        derivable_fields=("items", "size", "last_result", "initial_items", "items_on_rejection"),
        required_actions=("push_rear", "pop_rear", "peek_rear", "reset"),
        teaching_effect="理解空栈边界与容量上限。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 2,
            "element_kind": "string", "initial_items": [],
            "actions": ["push_rear", "pop_rear", "peek_rear", "reset"],
            "run": [act("peek_rear"), act("push_rear", value="x"),
                    act("push_rear", value="y"), act("push_rear", value="z"),
                    act("pop_rear"), act("pop_rear"), act("pop_rear"),
                    act("reset")],
            "expected_initial": {"items": [], "size": 0, "initial_items": []},
            "expected_terminal": {"items": [], "size": 0, "last_result": None},
            "expected_violation_codes": [
                "empty_removal_rejected", "capacity_full", "empty_removal_rejected",
            ],
        },
    ),
    _entry(
        "stack_min_stack", "栈",
        "实现一个能 O(1) 返回当前最小值的栈：初始 4、2、7，push 1 后 getMin 应返回 1，弹出 1 后返回 2。",
        tags=("指定数据", "教学约定", "交互要求", "复合需求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("初始 [4,2,7]", "push 1", "getMin 返回 1", "弹出 1 后 getMin 返回 2"),
        derivable_fields=("items", "size", "min_value"),
        required_actions=("push_rear", "pop_rear", "get_min", "reset"),
        teaching_effect="理解最小栈辅助结构或栈内维护最小值。",
        unsupported=("现有栈族没有 get_min 动作与 min_value 可观察字段",),
    ),
    _entry(
        "stack_bracket_match", "栈",
        "输入字符串 '([])'，用栈逐字符匹配括号，显示每次入栈出栈和最终是否匹配。",
        tags=("同义改写", "指定数据", "交互要求", "复合需求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("输入 '([])'", "逐字符匹配括号", "显示入栈出栈", "输出是否匹配"),
        derivable_fields=("items", "size", "matched"),
        required_actions=("scan_next", "reset"),
        teaching_effect="理解栈在括号匹配中的应用。",
        unsupported=("缺少字符输入扫描、括号匹配状态与 matched 结果语义",),
    ),
    _entry(
        "stack_rpn_eval", "栈",
        "用栈计算后缀表达式 '3 4 + 2 *' 的值，显示每次操作数入栈和运算符弹出两个数计算的过程。",
        tags=("口语表达", "指定数据", "交互要求", "复合需求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("后缀表达式 '3 4 + 2 *'", "逐 token 求值", "显示栈变化与结果"),
        derivable_fields=("items", "size", "result"),
        required_actions=("scan_next", "reset"),
        teaching_effect="理解栈在表达式求值中的应用。",
        unsupported=("缺少 token 扫描与运算符计算语义",),
    ),
    _entry(
        "stack_basic_ambiguous", "栈",
        "帮我演示栈操作就行。",
        tags=("口语表达",),
        expected_family="unsupported",
        classification="needs_clarification",
        required_conditions=("待确认初始数据、容量、操作集合与展示字段",),
        derivable_fields=(),
        required_actions=("待澄清",),
        teaching_effect="需求过于笼统，无法确定教学目标。",
        needs_clarification=True,
        unsupported=("缺少初始数据、容量、元素类型、必要动作与界面字段",),
    ),
    # ---------------- 队列 ----------------
    _entry(
        "queue_classic", "队列",
        "设计一个普通队列教学实验：初始 1、2、3，容量 5，队首在左、队尾在右，支持入队、出队、查看队首和复位；空队出队拒绝，满队入队拒绝，显示队列序列、长度和最近结果。",
        tags=("指定数据", "指定容量", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="existing_direct",
        required_conditions=("初始 [1,2,3]", "容量 5", "队首左队尾右", "入队/出队/查看/复位", "空队满队拒绝", "显示序列长度与最近结果"),
        derivable_fields=("items", "size", "last_result", "initial_items", "items_on_rejection"),
        required_actions=("push_rear", "pop_front", "peek_front", "reset"),
        teaching_effect="理解队列 FIFO 与队首队尾边界。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 5,
            "element_kind": "number", "initial_items": [1, 2, 3],
            "actions": ["push_rear", "pop_front", "peek_front", "reset"],
            "run": [act("push_rear", value=4), act("push_rear", value=5),
                    act("push_rear", value=6), act("peek_front"),
                    act("pop_front"), act("reset")],
            "expected_initial": {"items": [1, 2, 3], "size": 3, "initial_items": [1, 2, 3]},
            "expected_terminal": {"items": [1, 2, 3], "size": 3, "last_result": None},
            "expected_violation_codes": ["capacity_full"],
        },
    ),
    _entry(
        "queue_empty_cap2", "队列",
        "队列初始为空，容量 2，元素为字符串：先入队 A、B，再入队 C 应被拒绝，然后出队两次，再查看队首也应拒绝；复位后回到空队列。",
        tags=("指定容量", "教学约定", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="existing_parameterized",
        required_conditions=("初始空队列", "容量 2", "字符串元素", "入队 A、B", "满队拒绝", "出队两次", "空队查看拒绝", "复位恢复空"),
        derivable_fields=("items", "size", "last_result", "initial_items", "items_on_rejection"),
        required_actions=("push_rear", "pop_front", "peek_front", "reset"),
        teaching_effect="理解队列空满边界与 FIFO。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 2,
            "element_kind": "string", "initial_items": [],
            "actions": ["push_rear", "pop_front", "peek_front", "reset"],
            "run": [act("push_rear", value="A"), act("push_rear", value="B"),
                    act("push_rear", value="C"), act("pop_front"), act("pop_front"),
                    act("peek_front"), act("reset")],
            "expected_initial": {"items": [], "size": 0, "initial_items": []},
            "expected_terminal": {"items": [], "size": 0, "last_result": None},
            "expected_violation_codes": ["capacity_full", "empty_removal_rejected"],
        },
    ),
    _entry(
        "queue_deque_all_ends", "队列",
        "做一个双端队列：初始 X、Y，容量 3，队首左、队尾右，支持两端插入/删除/查看，空取或满插拒绝，复位恢复 X、Y。",
        tags=("指定数据", "指定容量", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="existing_parameterized",
        required_conditions=("初始 [X,Y]", "容量 3", "两端插入/删除/查看", "空取满插拒绝", "复位恢复初始"),
        derivable_fields=("items", "size", "last_result", "initial_items", "items_on_rejection"),
        required_actions=("push_front", "push_rear", "pop_front", "pop_rear", "peek_front", "peek_rear", "reset"),
        teaching_effect="理解双端队列两端操作与方向约定。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 3,
            "element_kind": "string", "initial_items": ["X", "Y"],
            "actions": ["push_front", "push_rear", "pop_front", "pop_rear", "peek_front", "peek_rear", "reset"],
            "run": [act("push_front", value="W"), act("push_rear", value="Z"),
                    act("peek_front"), act("peek_rear"), act("pop_front"),
                    act("pop_rear"), act("reset")],
            "expected_initial": {"items": ["X", "Y"], "size": 2},
            "expected_terminal": {"items": ["X", "Y"], "size": 2, "last_result": None},
            "expected_violation_codes": ["capacity_full"],
        },
    ),
    _entry(
        "queue_priority", "队列",
        "实现优先队列：按数值从小到大出队，插入 5、1、3 后出队顺序应为 1、3、5。",
        tags=("指定数据", "教学约定", "复合需求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("按数值升序出队", "插入 5、1、3", "出队顺序 1、3、5"),
        derivable_fields=("items", "size"),
        required_actions=("enqueue", "dequeue_min", "reset"),
        teaching_effect="理解优先队列按优先级取元素。",
        unsupported=("现有队列族仅 FIFO，缺少按优先级出队语义",),
    ),
    _entry(
        "queue_reverse", "队列",
        "只用队列自身操作把 [1,2,3] 反转为 [3,2,1]，并显示每一步队列状态。",
        tags=("指定数据", "交互要求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("初始 [1,2,3]", "仅用队列自身操作", "最终 [3,2,1]", "显示每步状态"),
        derivable_fields=("items", "size"),
        required_actions=("enqueue", "dequeue", "reverse_step", "reset"),
        teaching_effect="理解利用队列操作反转序列。",
        unsupported=("缺少队列反转步骤语义",),
    ),
    _entry(
        "queue_compare_stack", "队列",
        "对比同样输入 1、2、3 进入队列和栈后的输出差异，同步显示两种结构。",
        tags=("口语表达", "同义改写", "指定数据", "交互要求", "复合需求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("相同输入 [1,2,3]", "同步展示队列与栈", "输出差异可见"),
        derivable_fields=("items", "size"),
        required_actions=("enqueue", "push", "dequeue", "pop", "reset"),
        teaching_effect="对比 FIFO 与 LIFO。",
        unsupported=("单个线性规格只描述一个结构，不能同时承载队列与栈两种状态",),
    ),
    _entry(
        "queue_basic_ambiguous", "队列",
        "帮我做个队列演示，能入队出队就行。",
        tags=("口语表达",),
        expected_family="unsupported",
        classification="needs_clarification",
        required_conditions=("待确认容量、初始数据、元素类型、空满拒绝与展示字段",),
        derivable_fields=(),
        required_actions=("待澄清",),
        teaching_effect="需求不足，无法确定队列规格。",
        needs_clarification=True,
        unsupported=("缺少容量、初始数据、元素类型、拒绝约定与界面要求",),
    ),
    # ---------------- 循环队列 ----------------
    _entry(
        "ring_classic", "循环队列",
        "设计一个循环队列教学实验：元素为数字，容量 3，初始 1、2；支持队尾入队、队首出队、查看队首和复位，显示物理槽数组、head、tail、有效元素数 count 和回绕次数 wrap_count；满队入队拒绝，空队出队拒绝。",
        tags=("指定数据", "指定容量", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="existing_direct",
        required_conditions=("数字元素", "容量 3", "初始 [1,2]", "队尾入队/队首出队/查看/复位", "显示槽位与指针", "满队空队拒绝"),
        derivable_fields=("items", "size", "last_result", "slots", "head", "tail", "count", "wrap_count", "initial_items"),
        required_actions=("push_rear", "pop_front", "peek_front", "reset"),
        teaching_effect="理解循环队列的逻辑顺序与物理回绕。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 3,
            "element_kind": "number", "storage": "ring", "initial_items": [1, 2],
            "actions": ["push_rear", "pop_front", "peek_front", "reset"],
            "run": [act("push_rear", value=3), act("pop_front"),
                    act("push_rear", value=4), act("push_rear", value=5),
                    act("peek_front"), act("pop_front"), act("reset")],
            "expected_initial": {
                "items": [1, 2], "size": 2, "slots": [1, 2, None],
                "head": 0, "tail": 2, "count": 2, "wrap_count": 0,
            },
            "expected_terminal": {
                "items": [1, 2], "size": 2, "slots": [1, 2, None],
                "head": 0, "tail": 2, "count": 2, "wrap_count": 0,
            },
            "expected_violation_codes": ["capacity_full"],
        },
    ),
    _entry(
        "ring_cap4_string", "循环队列",
        "循环队列容量 4，元素为字符串，初始为空；依次入队 A、B、C、D，再入队 E 被拒绝，出队 A 后查看队首应为 B，显示回绕指针和槽位。",
        tags=("指定容量", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="existing_parameterized",
        required_conditions=("容量 4", "字符串元素", "初始空", "入队 A/B/C/D", "入队 E 拒绝", "出队 A 后查看为 B", "显示槽位与回绕指针"),
        derivable_fields=("items", "size", "last_result", "slots", "head", "tail", "count", "wrap_count", "initial_items"),
        required_actions=("push_rear", "pop_front", "peek_front", "reset"),
        teaching_effect="观察多次入队回绕与队首出队。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 4,
            "element_kind": "string", "storage": "ring", "initial_items": [],
            "actions": ["push_rear", "pop_front", "peek_front", "reset"],
            "run": [act("push_rear", value="A"), act("push_rear", value="B"),
                    act("push_rear", value="C"), act("push_rear", value="D"),
                    act("push_rear", value="E"), act("pop_front"),
                    act("peek_front"), act("reset")],
            "expected_initial": {
                "items": [], "size": 0, "slots": [None, None, None, None],
                "head": 0, "tail": 0, "count": 0, "wrap_count": 0,
            },
            "expected_terminal": {
                "items": [], "size": 0, "slots": [None, None, None, None],
                "head": 0, "tail": 0, "count": 0, "wrap_count": 0,
            },
            "expected_violation_codes": ["capacity_full"],
        },
    ),
    _entry(
        "ring_small_cap1", "循环队列",
        "循环队列容量只有 1：初始为空，入队 7，再入队 8 应被拒绝；查看队首返回 7，出队后空队查看被拒绝。",
        tags=("指定容量", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="existing_parameterized",
        required_conditions=("容量 1", "初始空", "入队 7", "再入队拒绝", "查看队首 7", "出队后空队查看拒绝"),
        derivable_fields=("items", "size", "last_result", "slots", "head", "tail", "count", "wrap_count", "initial_items"),
        required_actions=("push_rear", "pop_front", "peek_front", "reset"),
        teaching_effect="理解容量 1 时的回绕和空满边界。",
        reuse_existing_spec=True,
        build={
            "kind": "linear", "front": "left", "rear": "right", "capacity": 1,
            "element_kind": "number", "storage": "ring", "initial_items": [],
            "actions": ["push_rear", "pop_front", "peek_front", "reset"],
            "run": [act("push_rear", value=7), act("push_rear", value=8),
                    act("peek_front"), act("pop_front"), act("peek_front"),
                    act("reset")],
            "expected_initial": {
                "items": [], "size": 0, "slots": [None],
                "head": 0, "tail": 0, "count": 0, "wrap_count": 0,
            },
            "expected_terminal": {
                "items": [], "size": 0, "slots": [None],
                "head": 0, "tail": 0, "count": 0, "wrap_count": 0,
            },
            "expected_violation_codes": ["capacity_full", "empty_removal_rejected"],
        },
    ),
    _entry(
        "ring_dual_end", "循环队列",
        "实现双端循环队列，容量 4，支持两端入队出队并回绕，显示 head/tail。",
        tags=("指定容量", "交互要求", "复合需求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("容量 4", "两端入队出队", "回绕指针可见"),
        derivable_fields=("items", "size", "slots", "head", "tail", "count", "wrap_count"),
        required_actions=("push_front", "push_rear", "pop_front", "pop_rear", "reset"),
        teaching_effect="理解双端循环队列的指针回绕。",
        unsupported=("环模式仅支持队尾插入与队首操作，不支持双端回绕操作",),
    ),
    _entry(
        "ring_overwrite_full", "循环队列",
        "循环缓冲区满时自动覆盖最旧元素：容量 3，初始 1,2,3，入队 4 后变为 2,3,4，并记录覆盖次数。",
        tags=("指定数据", "指定容量", "边界条件", "复合需求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("容量 3", "初始 [1,2,3]", "满时覆盖最旧", "入队 4 后 [2,3,4]", "记录覆盖次数"),
        derivable_fields=("items", "size", "slots", "head", "tail", "wrap_count"),
        required_actions=("push_rear", "pop_front", "reset"),
        teaching_effect="理解循环缓冲区覆盖策略。",
        unsupported=("现有环模式满容量固定拒绝，缺少覆盖写与覆盖计数语义",),
    ),
    _entry(
        "ring_index_lookup", "循环队列",
        "循环队列中按序号 k 访问元素，显示逻辑下标到物理下标的映射。",
        tags=("教学约定", "交互要求"),
        expected_family=F_LINEAR,
        classification="needs_semantic_extension",
        required_conditions=("按逻辑序号 k 访问", "展示逻辑下标到物理下标映射"),
        derivable_fields=("items", "slots", "head", "tail", "count", "wrap_count"),
        required_actions=("access_at", "reset"),
        teaching_effect="理解循环队列的下标映射。",
        unsupported=("缺少按序号查询动作与映射可观察字段",),
    ),
    _entry(
        "ring_basic_ambiguous", "循环队列",
        "做一个循环队列，展示回绕就行。",
        tags=("口语表达",),
        expected_family="unsupported",
        classification="needs_clarification",
        required_conditions=("待确认容量、初始数据、元素类型与可见字段",),
        derivable_fields=(),
        required_actions=("待澄清",),
        teaching_effect="需求不足，无法确定循环队列规格。",
        needs_clarification=True,
        unsupported=("缺少容量、初始数据、元素类型、动作与字段要求",),
    ),
    # ---------------- 递归 ----------------
    _entry(
        "rec_factorial_direct", "递归",
        "设计一个递归阶乘演示：初值 4，每次减 1，基例 1，返回阶段用乘法合并；值域 1 到 6、最大深度 8；每一步推进只展示一次调用或返回，复位可指定新初值，越界初值要拒绝并保持原状态。",
        tags=("指定数据", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_RECURSION,
        classification="existing_direct",
        required_conditions=("初值 4", "步长 -1", "基例 1", "乘法合并", "值域 1..6", "最大深度 8", "单步推进", "越界复位拒绝"),
        derivable_fields=("input_value", "call_stack", "current", "phase", "last_return", "last_return_from", "finished", "initial_value", "initial_operation"),
        required_actions=("advance", "reset"),
        teaching_effect="理解递归调用栈、基例与乘法返回传播。",
        reuse_existing_spec=True,
        build={
            "kind": "recursion", "operation": "product", "base_case": 1, "step": -1,
            "start_value": 4, "min_value": 1, "max_value": 6, "max_depth": 8,
            "actions": ["advance", "reset"],
            "run": [act("advance")] * 9 + [act("reset")],
            "expected_initial": {"input_value": 4, "phase": "idle", "finished": False},
            "expected_terminal": {"input_value": 4, "phase": "idle", "finished": False, "last_return": None},
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "rec_factorial_5", "递归",
        "递归求 5 的阶乘：从 5 每次减 1 到 1，乘法返回，允许初值 1 到 6，最大深度 8，先推进到完成再复位。",
        tags=("指定数据", "教学约定", "边界条件", "复合需求"),
        expected_family=F_RECURSION,
        classification="existing_parameterized",
        required_conditions=("初值 5", "步长 -1", "基例 1", "乘法返回", "值域 1..6", "深度上限 8", "推进并复位"),
        derivable_fields=("input_value", "call_stack", "current", "phase", "last_return", "last_return_from", "finished", "initial_value", "initial_operation"),
        required_actions=("advance", "reset"),
        teaching_effect="独立追踪 5! 的调用与返回。",
        reuse_existing_spec=True,
        build={
            "kind": "recursion", "operation": "product", "base_case": 1, "step": -1,
            "start_value": 5, "min_value": 1, "max_value": 6, "max_depth": 8,
            "actions": ["advance", "reset"],
            "run": [act("advance")] * 11 + [act("reset")],
            "expected_initial": {"input_value": 5, "phase": "idle", "finished": False},
            "expected_terminal": {"input_value": 5, "phase": "idle", "finished": False, "last_return": None},
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "rec_sum_1_to_5", "递归",
        "递归累加：初值 5，每次减 1，基例 0，返回时把当前值与子结果相加；允许 0 到 8，深度上限 8。",
        tags=("指定数据", "教学约定", "交互要求"),
        expected_family=F_RECURSION,
        classification="existing_parameterized",
        required_conditions=("初值 5", "步长 -1", "基例 0", "加法合并", "值域 0..8", "深度上限 8"),
        derivable_fields=("input_value", "call_stack", "current", "phase", "last_return", "last_return_from", "finished", "initial_value", "initial_operation"),
        required_actions=("advance", "reset"),
        teaching_effect="理解递归求和与返回累加。",
        reuse_existing_spec=True,
        build={
            "kind": "recursion", "operation": "sum", "base_case": 0, "step": -1,
            "start_value": 5, "min_value": 0, "max_value": 8, "max_depth": 8,
            "actions": ["advance", "reset"],
            "run": [act("advance")] * 13 + [act("reset")],
            "expected_initial": {"input_value": 5, "initial_operation": "sum", "phase": "idle"},
            "expected_terminal": {"input_value": 5, "phase": "idle", "finished": False, "last_return": None},
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "rec_sum_base1_reset_oor", "递归",
        "递归求 1 到 4 的和，基例 1，值域 1..6；复位时传入 7 必须拒绝并保留当前状态，再复位不传参数恢复初值 4。",
        tags=("指定数据", "边界条件", "复合需求"),
        expected_family=F_RECURSION,
        classification="existing_parameterized",
        required_conditions=("初值 4", "基例 1", "步长 -1", "值域 1..6", "复位传 7 拒绝保持状态", "不带参数复位恢复 4"),
        derivable_fields=("input_value", "call_stack", "current", "phase", "last_return", "last_return_from", "finished", "restored_value", "initial_value"),
        required_actions=("advance", "reset"),
        teaching_effect="核验参数越界拒绝与默认复位。",
        reuse_existing_spec=True,
        build={
            "kind": "recursion", "operation": "sum", "base_case": 1, "step": -1,
            "start_value": 4, "min_value": 1, "max_value": 6, "max_depth": 8,
            "actions": ["advance", "reset"],
            "run": [act("advance"), act("advance"),
                    act("reset", value=7), act("reset")],
            "expected_initial": {"input_value": 4, "initial_operation": "sum", "phase": "idle"},
            "expected_terminal": {"input_value": 4, "phase": "idle", "finished": False, "last_return": None},
            "expected_violation_codes": ["parameter_out_of_range"],
        },
    ),
    _entry(
        "rec_fibonacci", "递归",
        "用递归计算 Fibonacci(6)，展示每次两路递归调用和返回合并（F(n)=F(n-1)+F(n-2)）。",
        tags=("同义改写", "指定数据", "教学约定", "交互要求"),
        expected_family=F_RECURSION,
        classification="needs_semantic_extension",
        required_conditions=("计算 Fibonacci(6)", "两路递归调用", "返回合并"),
        derivable_fields=("call_stack", "current", "last_return"),
        required_actions=("advance", "reset"),
        teaching_effect="理解树形递归调用与重复子问题。",
        unsupported=("现有递归族只有单一调用帧链（每次固定一个步长），不支持双分支调用与调用树",),
    ),
    _entry(
        "rec_hanoi", "递归",
        "递归演示汉诺塔 3 个盘从 A 柱移到 C 柱，打印每一步移动。",
        tags=("口语表达", "指定数据", "教学约定", "交互要求"),
        expected_family=F_RECURSION,
        classification="needs_semantic_extension",
        required_conditions=("3 个盘", "从 A 移到 C", "借助 B 柱", "展示每步移动"),
        derivable_fields=("call_stack", "current", "moves"),
        required_actions=("advance", "reset"),
        teaching_effect="理解递归分解与移动序列。",
        unsupported=("缺少多状态/移动序列与递归调用树语义",),
    ),
    _entry(
        "rec_fast_power", "递归",
        "用递归快速幂计算 2^10，展示 log 深度调用栈并处理偶数/奇数分支。",
        tags=("指定数据", "教学约定", "交互要求"),
        expected_family=F_RECURSION,
        classification="needs_semantic_extension",
        required_conditions=("计算 2^10", "快速幂", "偶数/奇数分支", "展示调用栈"),
        derivable_fields=("call_stack", "current", "last_return"),
        required_actions=("advance", "reset"),
        teaching_effect="理解分治式递归与分支。",
        unsupported=("递归族只支持固定步长加减与线性帧链，不支持幂运算与奇偶分支",),
    ),
    _entry(
        "rec_basic_ambiguous", "递归",
        "帮我演示一下递归调用过程。",
        tags=("口语表达",),
        expected_family="unsupported",
        classification="needs_clarification",
        required_conditions=("待确认递归运算、初值、基例、步长与终止条件",),
        derivable_fields=(),
        required_actions=("待澄清",),
        teaching_effect="需求不足，无法确定递归规格。",
        needs_clarification=True,
        unsupported=("缺少运算、初值、基例、步长、值域与界面要求",),
    ),
    # ---------------- 二叉树 ----------------
    _entry(
        "tree_direct", "二叉树",
        "设计一个可编辑二叉树实验：初始根 A，左孩子 B、右孩子 C，容量 6；支持在指定父节点左/右孩子位插入新节点、删除非根叶子、复位；重复标签、已占用孩子位、删根或删非叶子要拒绝；实时显示前序、中序、后序遍历和节点数。",
        tags=("指定数据", "指定容量", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_TREE,
        classification="existing_direct",
        required_conditions=("初始树 A(B,C)", "容量 6", "按父节点左/右插入", "仅删非根叶子", "非法操作拒绝保持", "显示三序遍历与节点数", "复位"),
        derivable_fields=("root", "nodes", "node_count", "preorder", "inorder", "postorder", "last_deleted", "initial_nodes"),
        required_actions=("insert_child", "delete_leaf", "reset"),
        teaching_effect="理解二叉树结构编辑与三序遍历。",
        reuse_existing_spec=True,
        build={
            "kind": "tree", "root": "A",
            "nodes": {
                "A": {"left": "B", "right": "C"},
                "B": {"left": None, "right": None},
                "C": {"left": None, "right": None},
            },
            "capacity": 6,
            "actions": ["insert_child", "delete_leaf", "reset"],
            "run": [
                act("insert_child", parent="B", side="left", label="D"),
                act("insert_child", parent="B", side="left", label="E"),
                act("insert_child", parent="C", side="right", label="D"),
                act("delete_leaf", label="A"),
                act("delete_leaf", label="B"),
                act("delete_leaf", label="D"),
                act("reset"),
            ],
            "expected_initial": {
                "root": "A", "node_count": 3,
                "preorder": ["A", "B", "C"], "inorder": ["B", "A", "C"],
                "postorder": ["B", "C", "A"],
            },
            "expected_terminal": {
                "root": "A", "node_count": 3,
                "preorder": ["A", "B", "C"], "inorder": ["B", "A", "C"],
                "postorder": ["B", "C", "A"], "last_deleted": None,
            },
            "expected_violation_codes": [
                "slot_occupied", "duplicate_label", "delete_root_rejected",
                "non_leaf_delete_rejected",
            ],
        },
    ),
    _entry(
        "tree_custom_initial", "二叉树",
        "二叉树初始根 A，A 左 B 右 C，B 左 D；容量 8；在 C 左插入 E，再删除 D，显示前中后序和节点数；删 A 应拒绝。",
        tags=("指定数据", "指定容量", "交互要求", "复合需求"),
        expected_family=F_TREE,
        classification="existing_parameterized",
        required_conditions=("初始树 A(B(D),C)", "容量 8", "C 左插入 E", "删除 D", "删 A 拒绝", "显示三序遍历与节点数"),
        derivable_fields=("root", "nodes", "node_count", "preorder", "inorder", "postorder", "last_deleted", "initial_nodes"),
        required_actions=("insert_child", "delete_leaf", "reset"),
        teaching_effect="核验指定初始树结构与编辑后的遍历保真。",
        reuse_existing_spec=True,
        build={
            "kind": "tree", "root": "A",
            "nodes": {
                "A": {"left": "B", "right": "C"},
                "B": {"left": "D", "right": None},
                "C": {"left": None, "right": None},
                "D": {"left": None, "right": None},
            },
            "capacity": 8,
            "actions": ["insert_child", "delete_leaf", "reset"],
            "run": [
                act("insert_child", parent="C", side="left", label="E"),
                act("delete_leaf", label="D"),
                act("delete_leaf", label="A"),
                act("reset"),
            ],
            "expected_initial": {
                "root": "A", "node_count": 4,
                "preorder": ["A", "B", "D", "C"], "inorder": ["D", "B", "A", "C"],
                "postorder": ["D", "B", "C", "A"],
            },
            "expected_terminal": {
                "root": "A", "node_count": 4,
                "preorder": ["A", "B", "D", "C"], "inorder": ["D", "B", "A", "C"],
                "postorder": ["D", "B", "C", "A"], "last_deleted": None,
            },
            "expected_violation_codes": ["delete_root_rejected"],
        },
    ),
    _entry(
        "tree_insert_only", "二叉树",
        "从单个根节点 R 开始，容量 4，依次给 R 加左孩子 L、右孩子 RR，再给 L 加右孩子 LR；只要求展示三序遍历和节点数，重复标签或占用孩子位要拒绝。",
        tags=("指定数据", "指定容量", "教学约定", "边界条件"),
        expected_family=F_TREE,
        classification="existing_parameterized",
        required_conditions=("初始单节点 R", "容量 4", "R 加左 L 右 RR", "L 加右 LR", "仅显示三序与节点数", "非法插入拒绝"),
        derivable_fields=("root", "nodes", "node_count", "preorder", "inorder", "postorder", "initial_nodes"),
        required_actions=("insert_child", "reset"),
        teaching_effect="理解从单节点构造二叉树及遍历变化。",
        reuse_existing_spec=True,
        build={
            "kind": "tree", "root": "R",
            "nodes": {"R": {"left": None, "right": None}},
            "capacity": 4,
            "actions": ["insert_child", "reset"],
            "run": [
                act("insert_child", parent="R", side="left", label="L"),
                act("insert_child", parent="R", side="right", label="RR"),
                act("insert_child", parent="L", side="right", label="LR"),
                act("insert_child", parent="L", side="right", label="LL"),
                act("insert_child", parent="R", side="left", label="L"),
                act("reset"),
            ],
            "expected_initial": {
                "root": "R", "node_count": 1, "preorder": ["R"],
                "inorder": ["R"], "postorder": ["R"],
            },
            "expected_terminal": {
                "root": "R", "node_count": 1, "preorder": ["R"],
                "inorder": ["R"], "postorder": ["R"], "last_deleted": None,
            },
            "expected_violation_codes": ["slot_occupied", "duplicate_label"],
        },
    ),
    _entry(
        "tree_capacity1", "二叉树",
        "容量只有 1 的二叉树只有根 X，任何插入都应被拒绝；删除根也必须拒绝；复位保持 X。",
        tags=("指定数据", "指定容量", "边界条件"),
        expected_family=F_TREE,
        classification="existing_parameterized",
        required_conditions=("容量 1", "初始仅根 X", "任何插入拒绝", "删除根拒绝", "复位保持 X"),
        derivable_fields=("root", "nodes", "node_count", "preorder", "inorder", "postorder", "initial_root"),
        required_actions=("insert_child", "delete_leaf", "reset"),
        teaching_effect="理解树容量与删根边界。",
        reuse_existing_spec=True,
        build={
            "kind": "tree", "root": "X",
            "nodes": {"X": {"left": None, "right": None}},
            "capacity": 1,
            "actions": ["insert_child", "delete_leaf", "reset"],
            "run": [
                act("insert_child", parent="X", side="left", label="Y"),
                act("delete_leaf", label="X"),
                act("reset"),
            ],
            "expected_initial": {
                "root": "X", "node_count": 1, "preorder": ["X"],
                "inorder": ["X"], "postorder": ["X"],
            },
            "expected_terminal": {
                "root": "X", "node_count": 1, "preorder": ["X"],
                "inorder": ["X"], "postorder": ["X"], "last_deleted": None,
            },
            "expected_violation_codes": ["node_limit_reached", "delete_root_rejected"],
        },
    ),
    _entry(
        "tree_bst_insert", "二叉树",
        "实现二叉搜索树：按 5、3、7、2、4 的顺序自动找到插入位置，并支持查找 4；展示中序有序序列。",
        tags=("指定数据", "教学约定", "交互要求", "复合需求"),
        expected_family=F_TREE,
        classification="needs_semantic_extension",
        required_conditions=("按序插入 5、3、7、2、4", "自动定位插入位置", "查找 4", "显示中序"),
        derivable_fields=("nodes", "inorder", "preorder"),
        required_actions=("insert_key", "search_key", "reset"),
        teaching_effect="理解 BST 的比较插入与中序有序性。",
        unsupported=("树族只支持指定父节点/孩子位插入，不支持按键比较自动定位与查找动作",),
    ),
    _entry(
        "tree_avl_rotate", "二叉树",
        "AVL 树依次插入 1、2、3 时自动左旋，显示旋转前后的结构与平衡因子。",
        tags=("指定数据", "教学约定", "交互要求", "复合需求"),
        expected_family=F_TREE,
        classification="needs_semantic_extension",
        required_conditions=("依次插入 1、2、3", "自动左旋", "显示旋转前后结构", "显示平衡因子"),
        derivable_fields=("nodes", "preorder", "inorder"),
        required_actions=("insert_key", "reset"),
        teaching_effect="理解 AVL 旋转与平衡因子。",
        unsupported=("缺少平衡因子、旋转动作与 BST 自动插入语义",),
    ),
    _entry(
        "tree_level_order_step", "二叉树",
        "按层序遍历二叉树并一次高亮一个节点，展示队列中的待访问节点。",
        tags=("同义改写", "交互要求", "复合需求"),
        expected_family=F_TREE,
        classification="needs_semantic_extension",
        required_conditions=("层序遍历", "一次高亮一个节点", "展示待访问队列"),
        derivable_fields=("nodes", "preorder", "inorder", "postorder"),
        required_actions=("advance", "reset"),
        teaching_effect="理解层序遍历的队列过程。",
        unsupported=("树族只暴露静态前中后序，没有层序、逐步遍历动作与当前节点/队列字段",),
    ),
    _entry(
        "tree_traversal_ambiguous", "二叉树",
        "做一个二叉树遍历演示。",
        tags=("口语表达",),
        expected_family="unsupported",
        classification="needs_clarification",
        required_conditions=("待确认树结构与数据、遍历方式、初始状态与展示字段",),
        derivable_fields=(),
        required_actions=("待澄清",),
        teaching_effect="需求不足，无法确定树与遍历规格。",
        needs_clarification=True,
        unsupported=("缺少树结构、遍历顺序、初始数据与交互要求",),
    ),
    # ---------------- 锦标赛树 ----------------
    _entry(
        "tournament_direct", "锦标赛树",
        "设计一个最大锦标赛树：4 个叶值为 8、3、6、2，最大值冠军同值时取最左下标；支持更新任意叶值，越界或超范围要拒绝并保持原状，显示叶值、冠军值和冠军下标，能复位。",
        tags=("指定数据", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_TOURNAMENT,
        classification="existing_direct",
        required_conditions=("叶值 [8,3,6,2]", "最大值冠军", "同值取最左", "更新叶值", "越界/超范围拒绝", "显示叶值冠军值与下标", "复位"),
        derivable_fields=("leaves", "winner_value", "winner_index", "initial_leaves"),
        required_actions=("update_leaf", "reset"),
        teaching_effect="理解锦标赛树最大值冠军与左偏同值约定。",
        reuse_existing_spec=True,
        build={
            "kind": "tournament", "leaves": [8, 3, 6, 2],
            "min_value": 0, "max_value": 100,
            "actions": ["update_leaf", "reset"],
            "run": [
                act("update_leaf", index=0, value=5),
                act("update_leaf", index=4, value=1),
                act("update_leaf", index=1, value=120),
                act("reset"),
            ],
            "expected_initial": {
                "leaves": [8, 3, 6, 2], "winner_value": 8,
                "winner_index": 0, "initial_leaves": [8, 3, 6, 2],
            },
            "expected_terminal": {
                "leaves": [8, 3, 6, 2], "winner_value": 8,
                "winner_index": 0, "initial_leaves": [8, 3, 6, 2],
            },
            "expected_violation_codes": ["index_out_of_range", "value_out_of_range"],
        },
    ),
    _entry(
        "tournament_custom_leaves", "锦标赛树",
        "锦标赛树 6 个叶值 5、9、9、1、7、3，求最大值，要求同值冠军取最左；将下标 5 改为 9，再把下标 2 改为 12，最后把下标 0 改为 12；显示叶值、冠军值、冠军下标。",
        tags=("指定数据", "教学约定", "交互要求", "复合需求"),
        expected_family=F_TOURNAMENT,
        classification="existing_parameterized",
        required_conditions=("叶值 [5,9,9,1,7,3]", "最大值", "同值取最左", "更新 (5,9)、(2,12)、(0,12)", "显示叶值冠军值下标"),
        derivable_fields=("leaves", "winner_value", "winner_index", "initial_leaves"),
        required_actions=("update_leaf", "reset"),
        teaching_effect="核验多叶同值与更新后最左冠军下标。",
        reuse_existing_spec=True,
        build={
            "kind": "tournament", "leaves": [5, 9, 9, 1, 7, 3],
            "min_value": 0, "max_value": 20,
            "actions": ["update_leaf", "reset"],
            "run": [
                act("update_leaf", index=5, value=9),
                act("update_leaf", index=2, value=12),
                act("update_leaf", index=0, value=12),
            ],
            "expected_initial": {
                "leaves": [5, 9, 9, 1, 7, 3], "winner_value": 9,
                "winner_index": 1, "initial_leaves": [5, 9, 9, 1, 7, 3],
            },
            "expected_terminal": {
                "leaves": [12, 9, 12, 1, 7, 9],
                "winner_value": 12, "winner_index": 0,
            },
        },
    ),
    _entry(
        "tournament_range_reject", "锦标赛树",
        "锦标赛树初始叶值 0、0、5、5，值域 0..10，同值取最左；尝试把下标 0 改成 11 必须拒绝，把下标 4 改成 7 必须拒绝（越界下标），把下标 3 改成 8 后冠军应为 8。",
        tags=("指定数据", "教学约定", "边界条件", "复合需求"),
        expected_family=F_TOURNAMENT,
        classification="existing_parameterized",
        required_conditions=("叶值 [0,0,5,5]", "值域 0..10", "同值取最左", "值 11 拒绝", "下标 4 拒绝", "下标 3 改 8"),
        derivable_fields=("leaves", "winner_value", "winner_index", "initial_leaves"),
        required_actions=("update_leaf", "reset"),
        teaching_effect="核验值域与下标拒绝边界。",
        reuse_existing_spec=True,
        build={
            "kind": "tournament", "leaves": [0, 0, 5, 5],
            "min_value": 0, "max_value": 10,
            "actions": ["update_leaf", "reset"],
            "run": [
                act("update_leaf", index=0, value=11),
                act("update_leaf", index=4, value=7),
                act("update_leaf", index=3, value=8),
                act("reset"),
            ],
            "expected_initial": {
                "leaves": [0, 0, 5, 5], "winner_value": 5,
                "winner_index": 2, "initial_leaves": [0, 0, 5, 5],
            },
            "expected_terminal": {
                "leaves": [0, 0, 5, 5], "winner_value": 5,
                "winner_index": 2, "initial_leaves": [0, 0, 5, 5],
            },
            "expected_violation_codes": ["value_out_of_range", "index_out_of_range"],
        },
    ),
    _entry(
        "tournament_min_unsupported", "锦标赛树",
        "实现最小锦标赛树：叶值 4、2、6，冠军是 2 且同值取最左。",
        tags=("指定数据", "教学约定"),
        expected_family=F_TOURNAMENT,
        classification="needs_semantic_extension",
        required_conditions=("叶值 [4,2,6]", "最小值冠军", "同值取最左"),
        derivable_fields=("leaves", "winner_value", "winner_index"),
        required_actions=("update_leaf", "reset"),
        teaching_effect="理解最小锦标赛树。",
        unsupported=("锦标赛族只支持 operation=max，不支持 min 求最小值",),
    ),
    _entry(
        "tournament_rightmost_tie", "锦标赛树",
        "锦标赛树同值时取最右出现位置为冠军。",
        tags=("教学约定",),
        expected_family=F_TOURNAMENT,
        classification="needs_semantic_extension",
        required_conditions=("同值取最右位置"),
        derivable_fields=("leaves", "winner_value", "winner_index"),
        required_actions=("update_leaf", "reset"),
        teaching_effect="理解同值一致性约定的另一种取舍。",
        unsupported=("锦标赛族只支持 tie=leftmost，不支持 rightmost",),
    ),
    _entry(
        "tournament_bracket_progress", "锦标赛树",
        "展示 4 人淘汰赛每一轮的比赛过程和晋级路径，统计比较次数。",
        tags=("口语表达", "交互要求", "复合需求"),
        expected_family=F_TOURNAMENT,
        classification="needs_semantic_extension",
        required_conditions=("4 人淘汰赛", "展示每轮比赛", "展示晋级路径", "统计比较次数"),
        derivable_fields=("leaves", "winner_value", "winner_index"),
        required_actions=("play_round", "reset"),
        teaching_effect="理解淘汰赛逐轮晋级。",
        unsupported=("只暴露叶值/冠军值/冠军下标，没有内部节点、轮次推进与比较次数语义",),
    ),
    _entry(
        "tournament_ambiguous", "锦标赛树",
        "做一个锦标赛树演示。",
        tags=("口语表达",),
        expected_family="unsupported",
        classification="needs_clarification",
        required_conditions=("待确认叶值、求最大还是最小、同值约定与可见字段",),
        derivable_fields=(),
        required_actions=("待澄清",),
        teaching_effect="需求不足，无法确定锦标赛规格。",
        needs_clarification=True,
        unsupported=("缺少叶值数据、min/max、同值约定与界面要求",),
    ),
    # ---------------- 排序 ----------------
    _entry(
        "sorting_selection_direct", "排序",
        "设计一个选择排序稳定性实验：记录 (2,a)、(2,b)、(1,c)，固定选择排序：每轮扫描找最小键，相等不更新 min，轮末交换 min 和 pass，只支持单步推进和复位；显示 keys/labels、比较次数、交换次数、pass/cursor/min_index，结束后再推进要拒绝。",
        tags=("指定数据", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_SORTING,
        classification="existing_direct",
        required_conditions=("记录 keys=[2,2,1] labels=[a,b,c]", "选择排序", "相等不更新 min", "轮末交换", "单步推进", "显示字段", "结束后拒绝", "复位"),
        derivable_fields=("keys", "labels", "size", "done", "is_sorted", "compare_count", "swap_count", "last_action", "pass_index", "cursor", "min_index", "initial_keys", "initial_labels"),
        required_actions=("advance", "reset"),
        teaching_effect="观察选择排序不稳定反例与逐轮扫描。",
        reuse_existing_spec=True,
        build={
            "kind": "sorting", "algorithm": "selection",
            "keys": [2, 2, 1], "labels": ["a", "b", "c"],
            "actions": ["advance", "reset"],
            "run": [act("advance")] * 4 + [act("reset")],
            "expected_initial": {
                "keys": [2, 2, 1], "labels": ["a", "b", "c"],
                "done": False, "compare_count": 0, "swap_count": 0,
            },
            "expected_terminal": {
                "keys": [2, 2, 1], "labels": ["a", "b", "c"],
                "done": False, "compare_count": 0, "swap_count": 0,
            },
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "sorting_insertion_stable", "排序",
        "用插入排序处理记录 (3,x)、(1,y)、(3,z)、(2,w)，每次推进展示比较或交换，结束后拒绝继续推进；要求稳定排序，显示 keys/labels、compare_count、swap_count 与 last_action，并能复位。",
        tags=("同义改写", "指定数据", "教学约定", "交互要求", "复合需求"),
        expected_family=F_SORTING,
        classification="existing_parameterized",
        required_conditions=("记录 keys=[3,1,3,2] labels=[x,y,z,w]", "插入排序", "稳定排序", "单步推进", "结束后拒绝", "显示字段", "复位"),
        derivable_fields=("keys", "labels", "size", "done", "is_sorted", "compare_count", "swap_count", "last_action", "pass_index", "cursor", "min_index", "initial_keys", "initial_labels"),
        required_actions=("advance", "reset"),
        teaching_effect="理解插入排序稳定保持相等记录相对顺序。",
        reuse_existing_spec=True,
        build={
            "kind": "sorting", "algorithm": "insertion",
            "keys": [3, 1, 3, 2], "labels": ["x", "y", "z", "w"],
            "actions": ["advance", "reset"],
            "run": [act("advance")] * 6 + [act("reset")],
            "expected_initial": {
                "keys": [3, 1, 3, 2], "labels": ["x", "y", "z", "w"],
                "done": False, "compare_count": 0, "swap_count": 0,
            },
            "expected_terminal": {
                "keys": [3, 1, 3, 2], "labels": ["x", "y", "z", "w"],
                "done": False, "compare_count": 0, "swap_count": 0,
            },
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "sorting_selection_custom", "排序",
        "选择排序处理 5、5、2、9 四个带标签 (a,b,c,d) 的记录，单步推进直到结束；关注相同键记录次序是否被交换，并显示扫描位置、最小下标、比较与交换次数。",
        tags=("指定数据", "教学约定", "交互要求", "复合需求"),
        expected_family=F_SORTING,
        classification="existing_parameterized",
        required_conditions=("keys=[5,5,2,9] labels=[a,b,c,d]", "选择排序", "单步推进", "显示扫描/最小下标/计数"),
        derivable_fields=("keys", "labels", "size", "done", "is_sorted", "compare_count", "swap_count", "last_action", "pass_index", "cursor", "min_index", "initial_keys", "initial_labels"),
        required_actions=("advance", "reset"),
        teaching_effect="观察选择排序交换导致相等键次序变化。",
        reuse_existing_spec=True,
        build={
            "kind": "sorting", "algorithm": "selection",
            "keys": [5, 5, 2, 9], "labels": ["a", "b", "c", "d"],
            "actions": ["advance", "reset"],
            "run": [act("advance")] * 7 + [act("reset")],
            "expected_initial": {
                "keys": [5, 5, 2, 9], "labels": ["a", "b", "c", "d"],
                "done": False,
            },
            "expected_terminal": {
                "keys": [5, 5, 2, 9], "labels": ["a", "b", "c", "d"],
                "done": False, "compare_count": 0, "swap_count": 0,
            },
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "sorting_insertion_single", "排序",
        "插入排序只有一条记录 (7,z)，说明已经有序，仍提供单步推进但应拒绝 already_finished，复位保持原记录。",
        tags=("指定数据", "边界条件"),
        expected_family=F_SORTING,
        classification="existing_parameterized",
        required_conditions=("单记录 (7,z)", "初始即有序 done=true", "推进拒绝", "复位保持"),
        derivable_fields=("keys", "labels", "size", "done", "is_sorted", "compare_count", "swap_count", "initial_keys", "initial_labels"),
        required_actions=("advance", "reset"),
        teaching_effect="理解单元素边界与终态拒绝。",
        reuse_existing_spec=True,
        build={
            "kind": "sorting", "algorithm": "insertion",
            "keys": [7], "labels": ["z"],
            "actions": ["advance", "reset"],
            "run": [act("advance"), act("reset")],
            "expected_initial": {
                "keys": [7], "labels": ["z"], "done": True,
                "is_sorted": True, "size": 1,
            },
            "expected_terminal": {
                "keys": [7], "labels": ["z"], "done": True,
                "is_sorted": True, "size": 1,
            },
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "sorting_descending", "排序",
        "把 [1,3,2] 按降序排成 [3,2,1] 并展示每趟。",
        tags=("指定数据", "教学约定"),
        expected_family=F_SORTING,
        classification="needs_semantic_extension",
        required_conditions=("初始 [1,3,2]", "降序结果 [3,2,1]"),
        derivable_fields=("keys", "labels"),
        required_actions=("advance", "reset"),
        teaching_effect="理解排序方向约定。",
        unsupported=("现有排序族固定升序比较，不支持降序比较方向",),
    ),
    _entry(
        "sorting_bubble", "排序",
        "用冒泡排序处理 [5,1,4,2]，每趟比较相邻元素并把较大值冒到末尾，显示每趟状态。",
        tags=("指定数据", "教学约定", "交互要求"),
        expected_family=F_SORTING,
        classification="needs_semantic_extension",
        required_conditions=("冒泡排序", "初始 [5,1,4,2]", "相邻比较并冒泡", "显示每趟状态"),
        derivable_fields=("keys", "labels"),
        required_actions=("advance", "reset"),
        teaching_effect="理解冒泡排序的相邻交换与每趟收敛。",
        unsupported=("排序族只支持 insertion/selection，不支持 bubble",),
    ),
    _entry(
        "sorting_merge", "排序",
        "用归并排序拆分并合并 [4,1,3,2]，展示左右子数组与合并过程。",
        tags=("指定数据", "交互要求", "复合需求"),
        expected_family=F_SORTING,
        classification="needs_semantic_extension",
        required_conditions=("归并排序", "初始 [4,1,3,2]", "展示拆分/左右子数组/合并"),
        derivable_fields=("keys", "labels"),
        required_actions=("advance", "reset"),
        teaching_effect="理解归并排序的分治与合并。",
        unsupported=("排序族不支持 merge 与子数组中间状态",),
    ),
    _entry(
        "sorting_quick", "排序",
        "用快速排序处理 [6,3,8,1,5]，展示基准 pivot 与左右分区。",
        tags=("指定数据", "交互要求", "复合需求"),
        expected_family=F_SORTING,
        classification="needs_semantic_extension",
        required_conditions=("快速排序", "初始 [6,3,8,1,5]", "展示 pivot 与分区"),
        derivable_fields=("keys", "labels"),
        required_actions=("advance", "reset"),
        teaching_effect="理解快速排序基准划分。",
        unsupported=("排序族不支持 quick 及 pivot/分区字段",),
    ),
    _entry(
        "sorting_ambiguous", "排序",
        "帮我做一个排序演示。",
        tags=("口语表达",),
        expected_family="unsupported",
        classification="needs_clarification",
        required_conditions=("待确认排序算法、数据、稳定性与展示字段",),
        derivable_fields=(),
        required_actions=("待澄清",),
        teaching_effect="需求不足，无法确定排序规格。",
        needs_clarification=True,
        unsupported=("缺少排序算法、初始数据、稳定性要求与交互字段",),
    ),
    # ---------------- 哈希表 ----------------
    _entry(
        "hash_direct", "哈希表",
        "设计一个哈希表线性探测实验：容量 5，整数键取模，线性探测；插入冲突时继续探测，删除留下 tombstone 且后续查找仍可跨过它，复用 tombstone；缺失查找/删除要拒绝并保持状态；显示 states/keys/values、size、tombstone_count、last_action、probes、probe_count 并可复位。",
        tags=("指定容量", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_HASH,
        classification="existing_direct",
        required_conditions=("容量 5", "整数键取模", "线性探测", "tombstone 继续查找与复用", "缺失拒绝保持", "显示全部字段", "复位"),
        derivable_fields=("capacity", "states", "keys", "values", "size", "tombstone_count", "last_result", "last_action", "probes", "probe_count", "initial_states"),
        required_actions=("insert", "find", "delete", "reset"),
        teaching_effect="理解线性探测、删除标记与探测序列。",
        reuse_existing_spec=True,
        build={
            "kind": "hash", "capacity": 5,
            "actions": ["insert", "find", "delete", "reset"],
            "run": [
                act("insert", key=1, value="a"),
                act("insert", key=6, value="b"),
                act("find", key=6),
                act("delete", key=1),
                act("find", key=6),
                act("insert", key=11, value="c"),
                act("reset"),
            ],
            "expected_initial": {
                "capacity": 5, "states": ["empty"] * 5,
                "size": 0, "tombstone_count": 0,
                "probes": [], "probe_count": 0,
            },
            "expected_terminal": {
                "capacity": 5, "states": ["empty"] * 5,
                "size": 0, "tombstone_count": 0,
                "probes": [], "probe_count": 0,
            },
        },
    ),
    _entry(
        "hash_cap7_strings", "哈希表",
        "容量 7 的线性探测哈希表，键为非负整数、值为字符串，初始空表；插入 3->x、10->y（冲突后放到下一槽），查找 10 返回 y，删除 3 后查找 10 仍应找到并记录 probes。",
        tags=("指定容量", "指定数据", "教学约定", "交互要求", "复合需求"),
        expected_family=F_HASH,
        classification="existing_parameterized",
        required_conditions=("容量 7", "初始空表", "整数键字符串值", "插入 3->x、10->y", "查找 10 返回 y", "删 3 后查找 10 仍成功", "记录 probes"),
        derivable_fields=("capacity", "states", "keys", "values", "size", "tombstone_count", "last_result", "last_action", "probes", "probe_count", "initial_states"),
        required_actions=("insert", "find", "delete", "reset"),
        teaching_effect="核验指定容量下冲突探测与删除标记继续查找。",
        reuse_existing_spec=True,
        build={
            "kind": "hash", "capacity": 7,
            "actions": ["insert", "find", "delete", "reset"],
            "run": [
                act("insert", key=3, value="x"),
                act("insert", key=10, value="y"),
                act("find", key=10),
                act("delete", key=3),
                act("find", key=10),
                act("reset"),
            ],
            "expected_initial": {
                "capacity": 7, "states": ["empty"] * 7,
                "size": 0, "tombstone_count": 0,
            },
            "expected_terminal": {
                "capacity": 7, "states": ["empty"] * 7,
                "size": 0, "tombstone_count": 0,
            },
        },
    ),
    _entry(
        "hash_cap2_collision_update", "哈希表",
        "容量 2 的哈希表线性探测：插入 0->a、2->b 后满；插入 4->c 应拒绝 capacity_full；再插入 0->A 应更新原值；删除 0 后查找 0 拒绝；复位清空。",
        tags=("指定容量", "边界条件", "复合需求"),
        expected_family=F_HASH,
        classification="existing_parameterized",
        required_conditions=("容量 2", "插入 0->a、2->b", "插入 4->c 拒绝满表", "插入 0->A 更新", "删 0 后查找拒绝", "复位清空"),
        derivable_fields=("capacity", "states", "keys", "values", "size", "tombstone_count", "last_result", "last_action", "probes", "probe_count"),
        required_actions=("insert", "find", "delete", "reset"),
        teaching_effect="理解冲突满表、同键更新与 tombstone。",
        reuse_existing_spec=True,
        build={
            "kind": "hash", "capacity": 2,
            "actions": ["insert", "find", "delete", "reset"],
            "run": [
                act("insert", key=0, value="a"),
                act("insert", key=2, value="b"),
                act("insert", key=4, value="c"),
                act("insert", key=0, value="A"),
                act("delete", key=0),
                act("find", key=0),
                act("reset"),
            ],
            "expected_initial": {
                "capacity": 2, "states": ["empty", "empty"],
                "size": 0, "tombstone_count": 0,
            },
            "expected_terminal": {
                "capacity": 2, "states": ["empty", "empty"],
                "size": 0, "tombstone_count": 0,
            },
            "expected_violation_codes": ["capacity_full", "key_not_found"],
        },
    ),
    _entry(
        "hash_cap1_boundary", "哈希表",
        "容量只有 1 的哈希表：插入 0->v 成功，再次插入 1->w 应拒绝（满表），查找 0 返回 v，删除 0 后插入 2->z 复用 tombstone 成功。",
        tags=("指定容量", "边界条件", "复合需求"),
        expected_family=F_HASH,
        classification="existing_parameterized",
        required_conditions=("容量 1", "插入 0->v", "插入 1->w 拒绝", "查找 0 返回 v", "删 0 后插入 2->z 复用 tombstone"),
        derivable_fields=("capacity", "states", "keys", "values", "size", "tombstone_count", "last_result", "last_action", "probes", "probe_count"),
        required_actions=("insert", "find", "delete", "reset"),
        teaching_effect="理解最小容量表的拒绝与 tombstone 复用。",
        reuse_existing_spec=True,
        build={
            "kind": "hash", "capacity": 1,
            "actions": ["insert", "find", "delete", "reset"],
            "run": [
                act("insert", key=0, value="v"),
                act("insert", key=1, value="w"),
                act("find", key=0),
                act("delete", key=0),
                act("insert", key=2, value="z"),
                act("reset"),
            ],
            "expected_initial": {
                "capacity": 1, "states": ["empty"],
                "size": 0, "tombstone_count": 0,
            },
            "expected_terminal": {
                "capacity": 1, "states": ["empty"],
                "size": 0, "tombstone_count": 0,
            },
            "expected_violation_codes": ["capacity_full"],
        },
    ),
    _entry(
        "hash_chaining", "哈希表",
        "哈希表用链地址法（拉链）解决冲突，容量 4，显示每个桶的链表。",
        tags=("同义改写", "指定容量", "交互要求"),
        expected_family=F_HASH,
        classification="needs_semantic_extension",
        required_conditions=("容量 4", "链地址法", "显示每个桶链表"),
        derivable_fields=("states", "keys", "values"),
        required_actions=("insert", "find", "delete", "reset"),
        teaching_effect="理解拉链法解决冲突。",
        unsupported=("哈希族只支持 linear_probe，不支持链地址法与桶内链表结构",),
    ),
    _entry(
        "hash_quadratic_probe", "哈希表",
        "哈希表冲突时用二次探测 (h + i^2) % 容量解决，容量 7。",
        tags=("指定容量", "教学约定"),
        expected_family=F_HASH,
        classification="needs_semantic_extension",
        required_conditions=("容量 7", "二次探测解决冲突"),
        derivable_fields=("probes", "probe_count"),
        required_actions=("insert", "find", "delete", "reset"),
        teaching_effect="理解二次探测探测序列。",
        unsupported=("哈希族只支持 collision=linear_probe，不支持 quadratic 探测",),
    ),
    _entry(
        "hash_string_key", "哈希表",
        "哈希表键为字符串，用字符 ASCII 累加后取模 5，处理 'ab' 和 'ba' 的冲突。",
        tags=("指定数据", "教学约定"),
        expected_family=F_HASH,
        classification="needs_semantic_extension",
        required_conditions=("字符串键", "ASCII 累加取模 5", "'ab' 与 'ba' 冲突"),
        derivable_fields=("states", "keys", "probes"),
        required_actions=("insert", "find", "delete", "reset"),
        teaching_effect="理解字符串哈希函数与冲突。",
        unsupported=("哈希族键必须是非负整数且 hash=mod",),
    ),
    _entry(
        "hash_prefilled_initial", "哈希表",
        "哈希表初始已存入 1->a、6->b（容量 5），在此基础上删除 1 并查找 6，观察 tombstone 与探测。",
        tags=("指定数据", "指定容量", "教学约定"),
        expected_family=F_HASH,
        classification="needs_semantic_extension",
        required_conditions=("容量 5", "初始已存 1->a、6->b", "删除 1", "查找 6"),
        derivable_fields=("states", "keys", "values", "size", "probes", "probe_count"),
        required_actions=("insert", "find", "delete", "reset"),
        teaching_effect="从已有表状态观察删除标记。",
        unsupported=("哈希引擎初态固定为空表，无法指定已占用初始槽位",),
    ),
    _entry(
        "hash_ambiguous", "哈希表",
        "帮我做一个哈希表演示。",
        tags=("口语表达",),
        expected_family="unsupported",
        classification="needs_clarification",
        required_conditions=("待确认容量、键类型、哈希函数、冲突策略与删除策略",),
        derivable_fields=(),
        required_actions=("待澄清",),
        teaching_effect="需求不足，无法确定哈希表规格。",
        needs_clarification=True,
        unsupported=("缺少容量、键值类型、哈希/冲突/删除策略与界面要求",),
    ),
    # ---------------- 图遍历 ----------------
    _entry(
        "graph_bfs_direct", "图遍历",
        "设计一个无向图 BFS 教学实验：顶点与升序邻接表 A:[B,C]、B:[A,D]、C:[A,D,E]、D:[B,C,F]、E:[C]、F:[D]，起点 A，每次推进从 frontier 队首取出一个顶点加入 visited，再按升序把未发现邻居加入队尾；显示 adjacency/frontier/visited/last_visited/step_count/done，遍历完成后继续推进要拒绝，可复位。",
        tags=("指定数据", "教学约定", "交互要求", "边界条件", "复合需求"),
        expected_family=F_GRAPH,
        classification="existing_direct",
        required_conditions=("固定无向图与升序邻接表", "起点 A", "BFS 队首取出", "升序追加未发现邻居", "显示全部字段", "完成后拒绝", "复位"),
        derivable_fields=("adjacency", "traversal", "start", "directed", "frontier", "visited", "last_visited", "step_count", "done", "initial_adjacency"),
        required_actions=("advance", "reset"),
        teaching_effect="理解 BFS 队列式逐层遍历。",
        reuse_existing_spec=True,
        build={
            "kind": "graph", "adjacency": copy.deepcopy(_GRAPH_CANONICAL),
            "start": "A", "traversal": "bfs", "directed": False,
            "actions": ["advance", "reset"],
            "run": [act("advance")] * 7 + [act("reset")],
            "expected_initial": {
                "frontier": ["A"], "visited": [], "last_visited": None,
                "step_count": 0, "done": False,
                "adjacency": _GRAPH_CANONICAL,
            },
            "expected_terminal": {
                "frontier": ["A"], "visited": [], "last_visited": None,
                "step_count": 0, "done": False,
            },
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "graph_dfs_param", "图遍历",
        "用 DFS 遍历同一个无向图（邻接表 A:[B,C]、B:[A,D]、C:[A,D,E]、D:[B,C,F]、E:[C]、F:[D]），起点 A，每次从 frontier 栈顶取出，邻居升序压入；显示 frontier、visited、step_count、done，完成后拒绝并复位。",
        tags=("同义改写", "指定数据", "教学约定", "交互要求", "边界条件"),
        expected_family=F_GRAPH,
        classification="existing_parameterized",
        required_conditions=("同一固定无向图", "起点 A", "DFS 栈顶取出", "邻居升序压入", "显示字段", "完成后拒绝", "复位"),
        derivable_fields=("adjacency", "traversal", "start", "directed", "frontier", "visited", "last_visited", "step_count", "done", "initial_adjacency"),
        required_actions=("advance", "reset"),
        teaching_effect="理解 DFS 栈式深度优先遍历。",
        reuse_existing_spec=True,
        build={
            "kind": "graph", "adjacency": copy.deepcopy(_GRAPH_CANONICAL),
            "start": "A", "traversal": "dfs", "directed": False,
            "actions": ["advance", "reset"],
            "run": [act("advance")] * 7 + [act("reset")],
            "expected_initial": {
                "frontier": ["A"], "visited": [], "last_visited": None,
                "step_count": 0, "done": False,
            },
            "expected_terminal": {
                "frontier": ["A"], "visited": [], "last_visited": None,
                "step_count": 0, "done": False,
            },
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "graph_directed_bfs", "图遍历",
        "有向图 BFS：A 指向 B、C；B 指向 D；C 指向 D；D 指向 A，起点 A，邻居按字母升序；按广度优先逐次推进，显示已访问顺序与待处理队列。",
        tags=("指定数据", "教学约定", "交互要求", "复合需求"),
        expected_family=F_GRAPH,
        classification="existing_parameterized",
        required_conditions=("有向图 A->B,C B->D C->D D->A", "起点 A", "邻居升序", "BFS 推进", "显示 visited/frontier"),
        derivable_fields=("adjacency", "traversal", "start", "directed", "frontier", "visited", "last_visited", "step_count", "done", "initial_adjacency"),
        required_actions=("advance", "reset"),
        teaching_effect="理解有向图 BFS 与回边不重复访问。",
        reuse_existing_spec=True,
        build={
            "kind": "graph",
            "adjacency": {
                "A": ["B", "C"],
                "B": ["D"],
                "C": ["D"],
                "D": ["A"],
            },
            "start": "A", "traversal": "bfs", "directed": True,
            "actions": ["advance", "reset"],
            "run": [act("advance")] * 5 + [act("reset")],
            "expected_initial": {
                "frontier": ["A"], "visited": [], "directed": True, "done": False,
            },
            "expected_terminal": {
                "frontier": ["A"], "visited": [], "step_count": 0, "done": False,
            },
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "graph_start_custom_multi_component", "图遍历",
        "无向图有顶点 A、B、C 构成一条边 A-B，另有孤立顶点 X；从 B 做 BFS，只应访问 B、A，X 不会被访问，显示 step_count 与 done。",
        tags=("指定数据", "教学约定", "交互要求", "边界条件"),
        expected_family=F_GRAPH,
        classification="existing_parameterized",
        required_conditions=("边 A-B 与孤立顶点 X", "起点 B", "BFS 只访问 B、A", "X 不访问", "显示 step_count/done"),
        derivable_fields=("adjacency", "frontier", "visited", "last_visited", "step_count", "done", "initial_adjacency"),
        required_actions=("advance", "reset"),
        teaching_effect="理解单分量遍历与不可达顶点。",
        reuse_existing_spec=True,
        build={
            "kind": "graph",
            "adjacency": {"A": ["B"], "B": ["A"], "X": []},
            "start": "B", "traversal": "bfs", "directed": False,
            "actions": ["advance", "reset"],
            "run": [act("advance")] * 3 + [act("reset")],
            "expected_initial": {
                "frontier": ["B"], "visited": [], "step_count": 0, "done": False,
            },
            "expected_terminal": {
                "frontier": ["B"], "visited": [], "step_count": 0, "done": False,
            },
            "expected_violation_codes": ["already_finished"],
        },
    ),
    _entry(
        "graph_neighbor_descending", "图遍历",
        "图遍历时邻居必须按降序处理（例如从 A 的邻居 C、B 依次）而不是升序。",
        tags=("教学约定",),
        expected_family=F_GRAPH,
        classification="needs_semantic_extension",
        required_conditions=("邻居按降序处理",),
        derivable_fields=("frontier", "visited"),
        required_actions=("advance", "reset"),
        teaching_effect="理解邻居处理顺序对遍历序列的影响。",
        unsupported=("图族强制 neighbor_order=ascending 且邻接表必须升序",),
    ),
    _entry(
        "graph_weighted_dijkstra", "图遍历",
        "带权图求 A 到 D 的最短路径，边权 A-B=1、B-D=2、A-D=5，显示距离表和路径。",
        tags=("指定数据", "教学约定", "交互要求", "复合需求"),
        expected_family=F_GRAPH,
        classification="needs_semantic_extension",
        required_conditions=("边权 A-B=1、B-D=2、A-D=5", "求 A 到 D 最短路径", "显示距离表与路径"),
        derivable_fields=("visited", "frontier"),
        required_actions=("advance", "reset"),
        teaching_effect="理解带权图最短路径。",
        unsupported=("图族只支持无权 BFS/DFS，没有边权、距离与路径字段",),
    ),
    _entry(
        "graph_topological", "图遍历",
        "有向无环图做拓扑排序，显示入度为 0 的队列和输出序列。",
        tags=("口语表达", "教学约定", "交互要求"),
        expected_family=F_GRAPH,
        classification="needs_semantic_extension",
        required_conditions=("有向无环图", "拓扑排序", "显示入度 0 队列与输出序列"),
        derivable_fields=("visited",),
        required_actions=("advance", "reset"),
        teaching_effect="理解拓扑排序的入度维护。",
        unsupported=("图族只有 BFS/DFS，没有入度与拓扑序列语义",),
    ),
    _entry(
        "graph_recursive_dfs_stack", "图遍历",
        "递归 DFS 展示每个顶点的递归调用栈返回过程，与迭代栈遍历区分。",
        tags=("同义改写", "教学约定", "交互要求"),
        expected_family=F_GRAPH,
        classification="needs_semantic_extension",
        required_conditions=("递归 DFS", "展示调用栈返回过程", "区别于迭代栈"),
        derivable_fields=("visited", "frontier"),
        required_actions=("advance", "reset"),
        teaching_effect="理解递归 DFS 的调用栈。",
        unsupported=("图族只暴露 frontier/visited，没有递归调用栈字段",),
    ),
    _entry(
        "graph_ambiguous", "图遍历",
        "帮我遍历这张图就行。",
        tags=("口语表达",),
        expected_family="unsupported",
        classification="needs_clarification",
        required_conditions=("待确认图结构、是否有向、起点与 BFS/DFS 方式",),
        derivable_fields=(),
        required_actions=("待澄清",),
        teaching_effect="需求不足，无法确定遍历规格。",
        needs_clarification=True,
        unsupported=("缺少图数据、方向、起点与遍历方式",),
    ),
    # ---------------- 需要开放生成回退 ----------------
    _entry(
        "open_array_drag_visualizer", "顺序表",
        "做一个可拖拽的顺序表可视化页面，学生可以拖动方块改变顺序并实时高亮最大值和最小值。",
        tags=("口语表达", "交互要求"),
        expected_family="unsupported",
        classification="needs_open_generation",
        required_conditions=("顺序表方块可拖拽", "拖动改变顺序", "实时高亮最大最小值"),
        derivable_fields=(),
        required_actions=("待开放生成",),
        teaching_effect="通过自由拖拽直观感受顺序表排列。",
        unsupported=("无对应可执行语义族，拖拽重排与自由交互只能走开放生成回退",),
    ),
    _entry(
        "open_tree_free_canvas", "二叉树",
        "做一个自由画二叉树的黑板工具，学生自由添加、拖动节点并自动连线，不只是点击按钮插入。",
        tags=("口语表达", "交互要求"),
        expected_family="unsupported",
        classification="needs_open_generation",
        required_conditions=("自由画二叉树", "自由添加/拖动节点", "自动连线"),
        derivable_fields=(),
        required_actions=("待开放生成",),
        teaching_effect="自由构造树结构。",
        unsupported=("现有树规格只支持参数化按钮动作，无自由画布与拖拽语义",),
    ),
    _entry(
        "open_hash_load_factor_slider", "哈希表",
        "做一个动画讲解哈希冲突概率与负载因子的关系，滑块调节元素数量，画出曲线。",
        tags=("口语表达", "交互要求"),
        expected_family="unsupported",
        classification="needs_open_generation",
        required_conditions=("滑块调节元素数量", "展示冲突概率与负载因子曲线"),
        derivable_fields=(),
        required_actions=("待开放生成",),
        teaching_effect="直观看到负载因子对冲突的影响。",
        unsupported=("连续参数/曲线讲解不属于离散语义族，需开放生成回退",),
    ),
    _entry(
        "open_sort_race_game", "排序",
        "做一个小游戏，让冒泡、插入、选择三种排序同一数据同时比赛并统计运行时间柱状图。",
        tags=("口语表达", "同义改写", "交互要求", "复合需求"),
        expected_family="unsupported",
        classification="needs_open_generation",
        required_conditions=("三种排序同数据比赛", "同时动画", "统计运行时间柱状图"),
        derivable_fields=(),
        required_actions=("待开放生成",),
        teaching_effect="比较不同排序算法的过程差异。",
        unsupported=("多算法同步动画与计时图表无对应单规格语义族，且冒泡本身尚未支持",),
    ),
    _entry(
        "open_complexity_chart_compare", "顺序表",
        "用图表演示数组、链表、哈希表在查找、插入、删除上的时间复杂度对比，点击切换。",
        tags=("口语表达", "交互要求", "复合需求"),
        expected_family="unsupported",
        classification="needs_open_generation",
        required_conditions=("对比数组/链表/哈希表", "展示查找/插入/删除复杂度", "点击切换"),
        derivable_fields=(),
        required_actions=("待开放生成",),
        teaching_effect="比较不同数据结构的复杂度取舍。",
        unsupported=("跨结构复杂度对比图表不属于可执行教学规格",),
    ),
    _entry(
        "open_graph_drag_editor", "图遍历",
        "做一个拖拽式图编辑器，学生自由画边，自动判断连通性并显示最小生成树。",
        tags=("口语表达", "交互要求", "复合需求"),
        expected_family="unsupported",
        classification="needs_open_generation",
        required_conditions=("拖拽式图编辑器", "自由画边", "判断连通性", "显示最小生成树"),
        derivable_fields=(),
        required_actions=("待开放生成",),
        teaching_effect="自由构图并观察连通性与生成树。",
        unsupported=("自由图形编辑、连通性判断与最小生成树均无对应可执行规格",),
    ),
]


# ---------------------------------------------------------------------------
# 测试辅助
# ---------------------------------------------------------------------------

def _same(left, right) -> bool:
    if type(left) is not type(right):
        if type(left) in (int, float) and type(right) in (int, float):
            return left == right
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_same(left[k], right[k]) for k in left)
    return left == right


def _build_spec(entry: dict) -> dict:
    build = entry["build"]
    return BUILDERS[build["kind"]](entry["id"], build)


def _run_actions(entry: dict) -> list:
    return copy.deepcopy(entry["build"]["run"])


EXPRESSIBLE_ENTRIES = [
    entry for entry in CATALOG if entry["classification"] in EXPRESSIBLE_CLASSES
]
EXTENDABLE_ENTRIES = [
    entry for entry in CATALOG if entry["classification"] in EXTENDABLE_CLASSES
]


def _build_result(entry_id: str, build: dict) -> dict:
    return BUILDERS[build["kind"]](entry_id, build)


# ---------------------------------------------------------------------------
# 评测集结构与人工标注完整性
# ---------------------------------------------------------------------------

def test_catalog_shape_and_annotation_completeness():
    assert len(CATALOG) >= 60
    ids = [entry["id"] for entry in CATALOG]
    prompts = [entry["prompt"] for entry in CATALOG]
    assert len(set(ids)) == len(ids)
    assert len(set(prompts)) == len(prompts)
    assert all(len(prompt.strip()) >= 10 for prompt in prompts)
    assert set(entry["group"] for entry in CATALOG) == set(GROUPS)
    assert all(sum(1 for entry in CATALOG if entry["group"] == group) >= 6
               for group in GROUPS)
    assert set(entry["classification"] for entry in CATALOG) == set(CLASSIFICATION_LABELS)
    tag_counts = {tag: sum(1 for entry in CATALOG if tag in entry["tags"]) for tag in COVERAGE_TAGS}
    assert set(tag_counts) == set(COVERAGE_TAGS)
    assert all(count >= 5 for count in tag_counts.values()), tag_counts
    for entry in CATALOG:
        assert set(entry["tags"]) <= set(COVERAGE_TAGS)
        assert entry["required_conditions"]
        assert entry["required_actions"]
        assert entry["expected_teaching_effect"].strip()
        classification = entry["classification"]
        if classification in EXPRESSIBLE_CLASSES:
            assert entry["reuse_existing_spec"] is True
            assert entry["needs_clarification"] is False
            assert entry["build"] is not None
            assert entry["derivable_fields"]
            assert entry["unsupported_capabilities"] == ()
        elif classification == "needs_semantic_extension":
            assert entry["reuse_existing_spec"] is False
            assert entry["needs_clarification"] is False
            assert entry["build"] is None
            assert entry["derivable_fields"]
            assert entry["unsupported_capabilities"]
        elif classification == "needs_clarification":
            assert entry["reuse_existing_spec"] is False
            assert entry["needs_clarification"] is True
            assert entry["build"] is None
            assert entry["unsupported_capabilities"]
        else:
            assert classification == "needs_open_generation"
            assert entry["reuse_existing_spec"] is False
            assert entry["needs_clarification"] is False
            assert entry["build"] is None
            assert entry["unsupported_capabilities"]


def test_manual_catalog_statistics_and_no_auto_generation_claim():
    total = len(CATALOG)
    counts = {
        name: sum(1 for entry in CATALOG if entry["classification"] == name)
        for name in CLASSIFICATION_LABELS
    }
    expressible = counts["existing_direct"] + counts["existing_parameterized"]
    extendable = expressible + counts["needs_semantic_extension"]
    assert total == 91
    assert counts == {
        "existing_direct": 9,
        "existing_parameterized": 25,
        "needs_semantic_extension": 41,
        "needs_clarification": 10,
        "needs_open_generation": 6,
    }
    assert expressible == 34
    assert extendable == 75
    assert round(expressible / total * 100, 1) == 37.4
    assert round(extendable / total * 100, 1) == 82.4
    assert ANNOTATION_SUMMARY == {
        "annotation_source": "manual",
        "automatic_generation_success_rate": None,
        "model_calls": 0,
        "network_calls": 0,
        "database_calls": 0,
        "browser_calls": 0,
    }
    # 只有人工标注为可表达且带 build 的条目才计入；不把人工分类当成自动生成成功率。
    assert len(EXPRESSIBLE_ENTRIES) == 34
    assert len(EXTENDABLE_ENTRIES) == 75
    assert all(entry["build"] is not None for entry in EXPRESSIBLE_ENTRIES)
    assert all(entry["build"] is None for entry in CATALOG
               if entry["classification"] not in EXPRESSIBLE_CLASSES)


def test_prompt_text_is_not_used_to_construct_specs():
    for entry in EXPRESSIBLE_ENTRIES:
        build = entry["build"]
        assert "prompt" not in build and "keywords" not in build
        first = _build_result(entry["id"], copy.deepcopy(build))
        mutated = copy.deepcopy(build)
        mutated["unused_prompt_text"] = "完全不同甚至矛盾的口语描述"
        second = _build_result(entry["id"], mutated)
        assert contracts.teaching_spec_digest(first) == contracts.teaching_spec_digest(second)


# ---------------------------------------------------------------------------
# 可表达条目：构造合法规格并逐步验证
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("entry", EXPRESSIBLE_ENTRIES, ids=[entry["id"] for entry in EXPRESSIBLE_ENTRIES])
def test_expressible_entry_builds_valid_spec_and_trace(entry):
    build = entry["build"]
    spec = _build_spec(entry)
    contracts.validate_teaching_spec(spec)
    assert spec["semantics"]["family"] == entry["expected_family"]
    assert {action["name"] for action in spec["actions"]} == set(entry["required_actions"])
    assert set(entry["derivable_fields"]) <= set(spec["observables"])
    trace = spec_mod.evaluate_teaching_spec(spec, _run_actions(entry))
    contracts.validate_semantic_trace(trace, spec)
    checks = spec_mod.independent_property_checks(spec, trace)
    assert checks and all(item["holds"] is True for item in checks)
    for key, value in (build.get("expected_initial") or {}).items():
        assert key in trace["initial_state"], (entry["id"], key)
        assert _same(trace["initial_state"][key], value), (entry["id"], key, trace["initial_state"][key], value)
    for key, value in (build.get("expected_terminal") or {}).items():
        assert key in trace["terminal_state"], (entry["id"], key)
        assert _same(trace["terminal_state"][key], value), (entry["id"], key, trace["terminal_state"][key], value)
    if "expected_violation_codes" in build:
        assert [row["code"] for row in trace.get("violations", [])] == build["expected_violation_codes"]


# ---------------------------------------------------------------------------
# 关键能力边界与保真专项
# ---------------------------------------------------------------------------

def test_sorting_stability_and_variant_fidelity():
    insertion = next(entry for entry in CATALOG if entry["id"] == "sorting_insertion_stable")
    spec = _build_spec(insertion)
    trace = spec_mod.evaluate_teaching_spec(spec, [act("advance")] * 6)
    assert trace["terminal_state"]["keys"] == [1, 2, 3, 3]
    assert trace["terminal_state"]["labels"] == ["y", "w", "x", "z"]
    assert trace["terminal_state"]["done"] is True
    assert trace["terminal_state"]["compare_count"] == 5
    assert trace["terminal_state"]["swap_count"] == 3
    assert all(item["holds"] for item in spec_mod.independent_property_checks(spec, trace))

    selection = next(entry for entry in CATALOG if entry["id"] == "sorting_selection_custom")
    spec = _build_spec(selection)
    trace = spec_mod.evaluate_teaching_spec(spec, [act("advance")] * 6)
    assert trace["terminal_state"]["keys"] == [2, 5, 5, 9]
    assert trace["terminal_state"]["labels"] == ["c", "b", "a", "d"]
    assert trace["terminal_state"]["done"] is True
    assert trace["terminal_state"]["compare_count"] == 6
    assert trace["terminal_state"]["swap_count"] == 1
    assert all(item["holds"] for item in spec_mod.independent_property_checks(spec, trace))

    # 默认选择排序反例：相同键 2 的记录 a、b 在终态变成 b、a，不能被误当作稳定排序。
    direct = next(entry for entry in CATALOG if entry["id"] == "sorting_selection_direct")
    spec = _build_spec(direct)
    trace = spec_mod.evaluate_teaching_spec(spec, [act("advance")] * 3)
    assert trace["terminal_state"]["labels"] == ["c", "b", "a"]
    assert trace["terminal_state"]["done"] is True


def test_traversal_order_and_tree_structure_fidelity():
    bfs_entry = next(entry for entry in CATALOG if entry["id"] == "graph_bfs_direct")
    bfs_spec = _build_spec(bfs_entry)
    bfs_trace = spec_mod.evaluate_teaching_spec(bfs_spec, [act("advance")] * 6)
    assert bfs_trace["terminal_state"]["visited"] == ["A", "B", "C", "D", "E", "F"]
    assert bfs_trace["terminal_state"]["frontier"] == []
    assert bfs_trace["terminal_state"]["done"] is True

    dfs_entry = next(entry for entry in CATALOG if entry["id"] == "graph_dfs_param")
    dfs_spec = _build_spec(dfs_entry)
    dfs_trace = spec_mod.evaluate_teaching_spec(dfs_spec, [act("advance")] * 6)
    assert dfs_trace["terminal_state"]["visited"] == ["A", "B", "D", "F", "C", "E"]
    assert dfs_trace["terminal_state"]["done"] is True
    assert bfs_trace["terminal_state"]["visited"] != dfs_trace["terminal_state"]["visited"]

    directed_entry = next(entry for entry in CATALOG if entry["id"] == "graph_directed_bfs")
    directed_spec = _build_spec(directed_entry)
    directed_trace = spec_mod.evaluate_teaching_spec(directed_spec, [act("advance")] * 4)
    assert directed_trace["terminal_state"]["visited"] == ["A", "B", "C", "D"]

    multi_entry = next(entry for entry in CATALOG
                       if entry["id"] == "graph_start_custom_multi_component")
    multi_spec = _build_spec(multi_entry)
    multi_trace = spec_mod.evaluate_teaching_spec(multi_spec, [act("advance")] * 2)
    assert multi_trace["terminal_state"]["visited"] == ["B", "A"]
    assert "X" not in multi_trace["terminal_state"]["visited"]

    tree_entry = next(entry for entry in CATALOG if entry["id"] == "tree_custom_initial")
    tree_spec = _build_spec(tree_entry)
    assert tree_spec["initial_state"]["preorder"] == ["A", "B", "D", "C"]
    assert tree_spec["initial_state"]["inorder"] == ["D", "B", "A", "C"]
    assert tree_spec["initial_state"]["postorder"] == ["D", "B", "C", "A"]
    trace = spec_mod.evaluate_teaching_spec(tree_spec, [
        act("insert_child", parent="C", side="left", label="E"),
    ])
    assert trace["terminal_state"]["preorder"] == ["A", "B", "D", "C", "E"]
    assert trace["terminal_state"]["inorder"] == ["D", "B", "A", "E", "C"]
    assert trace["terminal_state"]["postorder"] == ["D", "B", "E", "C", "A"]
    assert trace["terminal_state"]["node_count"] == 5


def test_initial_data_and_capacity_fidelity_are_checked():
    ring_entry = next(entry for entry in CATALOG if entry["id"] == "ring_classic")
    spec = _build_spec(ring_entry)
    trace = spec_mod.evaluate_teaching_spec(spec, [
        act("push_rear", value=3),
        act("push_rear", value=4),
    ])
    assert trace["steps"][0]["accepted"] is True
    assert trace["steps"][1]["accepted"] is False
    assert trace["steps"][1]["state"]["items"] == [1, 2, 3]
    assert trace["steps"][1]["state"]["tail"] == 0
    assert trace["steps"][1]["state"]["wrap_count"] == 1

    tree_entry = next(entry for entry in CATALOG if entry["id"] == "tree_direct")
    spec = _build_spec(tree_entry)
    trace = spec_mod.evaluate_teaching_spec(spec, [
        act("insert_child", parent="C", side="right", label="B"),
        act("delete_leaf", label="D"),
    ])
    assert trace["steps"][0]["accepted"] is False  # 重复标签被拒绝
    assert trace["steps"][1]["accepted"] is False  # 未知节点删除被拒绝
    assert [row["code"] for row in trace["violations"]] == ["duplicate_label", "unknown_node"]
    assert trace["terminal_state"] == trace["initial_state"]


def test_unsupported_capability_minimal_counterexamples():
    # 排序算法变体：bubble 被语义族显式拒绝。
    with pytest.raises(ValueError):
        _build_result("bad_sort", {"kind": "sorting", "algorithm": "bubble",
                                   "keys": [2, 1], "labels": ["a", "b"]})

    # 哈希冲突策略：二次探测被显式拒绝。
    hash_base = _build_spec(next(entry for entry in CATALOG if entry["id"] == "hash_direct"))
    bad_hash = copy.deepcopy(hash_base)
    bad_hash["semantics"]["collision"] = "quadratic_probe"
    with pytest.raises(ValueError, match="冲突解决约定非法"):
        spec_mod.evaluate_teaching_spec(bad_hash, [act("find", key=1)])

    # 锦标赛：min 与 rightmost 都不被现有族接受。
    tournament_base = _build_spec(
        next(entry for entry in CATALOG if entry["id"] == "tournament_direct")
    )
    bad_min = copy.deepcopy(tournament_base)
    bad_min["semantics"]["operation"] = "min"
    with pytest.raises(ValueError, match="锦标赛运算约定非法"):
        spec_mod.evaluate_teaching_spec(bad_min, [act("update_leaf", index=0, value=1)])
    bad_tie = copy.deepcopy(tournament_base)
    bad_tie["semantics"]["tie"] = "rightmost"
    with pytest.raises(ValueError, match="锦标赛同值约定非法"):
        spec_mod.evaluate_teaching_spec(bad_tie, [act("update_leaf", index=0, value=1)])

    # 图：降序邻居约定被显式拒绝。
    graph_base = _build_spec(next(entry for entry in CATALOG if entry["id"] == "graph_bfs_direct"))
    bad_graph = copy.deepcopy(graph_base)
    bad_graph["semantics"]["neighbor_order"] = "descending"
    with pytest.raises(ValueError, match="邻居顺序约定非法"):
        spec_mod.evaluate_teaching_spec(bad_graph, [act("advance")])

    # 递归：非 sum/product 运算被显式拒绝。
    with pytest.raises(ValueError):
        _build_result("bad_recursion", {"kind": "recursion", "operation": "power",
                                        "base_case": 1, "step": -1, "start_value": 4,
                                        "max_depth": 8})

    # 环模式：队首插入动作在运行期被显式拒绝。
    ring = _build_spec(next(entry for entry in CATALOG if entry["id"] == "ring_classic"))
    bad_ring = copy.deepcopy(ring)
    bad_ring["actions"][0]["name"] = "push_front"
    with pytest.raises(ValueError, match="环模式仅支持队尾插入"):
        spec_mod.evaluate_teaching_spec(bad_ring, [act("push_front", value=4)])

    # 哈希初态：现有引擎要求空表，不能静默接受预填充初态。
    hash_spec = _build_spec(next(entry for entry in CATALOG if entry["id"] == "hash_direct"))
    prefilled = copy.deepcopy(hash_spec)
    prefilled["initial_state"]["states"] = ["occupied", "empty", "empty", "empty", "empty"]
    prefilled["initial_state"]["keys"] = [1, None, None, None, None]
    prefilled["initial_state"]["values"] = ["a", None, None, None, None]
    prefilled["initial_state"]["size"] = 1
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(prefilled, [act("find", key=1)])

    # 线性族：按下标插入无法通过现有端点动作伪装。
    linear = _build_spec(next(entry for entry in CATALOG if entry["id"] == "arr_tail_push_pop"))
    renamed = copy.deepcopy(linear)
    renamed["actions"][0]["name"] = "insert_at"
    with pytest.raises(ValueError, match="不支持的语义动作"):
        spec_mod.evaluate_teaching_spec(renamed, [act("insert_at", value=1)])


def test_catalog_boundary_examples_are_not_keyword_guessed():
    # 同为“栈”“队列”术语，但结构要求（链式/循环/双端/优先）决定不同分类，不能按关键词归入相似族。
    by_id = {entry["id"]: entry for entry in CATALOG}
    assert by_id["stack_classic"]["classification"] == "existing_direct"
    assert by_id["list_lifo_stack_chain"]["classification"] == "needs_semantic_extension"
    assert by_id["queue_classic"]["classification"] == "existing_direct"
    assert by_id["queue_priority"]["classification"] == "needs_semantic_extension"
    assert by_id["ring_classic"]["classification"] == "existing_direct"
    assert by_id["ring_dual_end"]["classification"] == "needs_semantic_extension"
    # 同为排序请求，算法不同则稳定性与分类不同。
    assert by_id["sorting_insertion_stable"]["classification"] == "existing_parameterized"
    assert by_id["sorting_bubble"]["classification"] == "needs_semantic_extension"
    # 哈希表有明确容量/策略才可参数化；无策略则必须澄清。
    assert by_id["hash_cap7_strings"]["classification"] == "existing_parameterized"
    assert by_id["hash_ambiguous"]["classification"] == "needs_clarification"
