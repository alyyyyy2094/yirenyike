"""通用主题生成离线回归：栈、共享栈、图/树遍历、排序与编辑继承。

只使用合成夹具和测试替身替换模型/浏览器边界，不调用真实模型、浏览器或数据库。
"""
import asyncio
import copy

import pytest

from app.services import visual_pipeline as pipeline
from app.services import visual_regression_gate as gate
from app.services.visual_archive import archive_from_detail
from app.services.visual_oracle import freeze_cases

WIDTHS = (960, 360, 390, 768)


def cost():
    return {"prompt_tokens": 100, "completion_tokens": 20}


class FakeModel:
    """记录阶段与请求，返回测试构造的固定协议响应。"""

    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def install(self, monkeypatch):
        async def post(client, path, payload, *, student, timeout, max_bytes, label):
            phase = path.rsplit("/", 1)[-1]
            self.calls.append({"phase": phase, "payload": copy.deepcopy(payload)})
            return self.handler(phase, payload)

        monkeypatch.setattr(pipeline.PlanningClient, "_post", post)
        return self


class FakeBrowser:
    """发现阶段返回合成快照，执行阶段按冻结用例生成四宽通过记录。"""

    def __init__(self, discover):
        self.discover = discover
        self.discover_calls = 0
        self.suites = []

    def install(self, monkeypatch):
        async def inspect(html, cases):
            if cases is None:
                self.discover_calls += 1
                return copy.deepcopy(self.discover)
            self.suites.append(copy.deepcopy(cases))
            return [
                {
                    "name": case["name"],
                    "width": width,
                    "ok": True,
                    "matched": True,
                    "before": "a" * 64,
                    "after": "b" * 64,
                    "intermediate": None,
                    "layout": {"overflow": False, "obscured": [], "clipped": []},
                    "mismatches": [],
                    "domChanged": True,
                    "stateChanged": True,
                    "trace": [],
                }
                for width in WIDTHS
                for case in cases
            ]

        monkeypatch.setattr(pipeline, "inspect_browser", inspect)
        return self


def plan_reply(slot, intent):
    return {
        "intent": copy.deepcopy(intent),
        "plan": {"needed": True, "slots": [copy.deepcopy(slot)]},
        "usage": cost(),
    }


def product_reply(payload, *, title, html, snapshot_fields=None, shared_stack=None):
    result = {
        "slot_id": payload["slot"]["id"],
        "title": title,
        "plan_hash": payload["plan_hash"],
        "state_schema": payload["slot"]["state_schema"],
        "runtime_version": "2",
        "html": html,
        "usage": cost(),
    }
    if snapshot_fields is not None:
        result["snapshot_fields"] = copy.deepcopy(snapshot_fields)
    if shared_stack is not None:
        result["shared_stack"] = copy.deepcopy(shared_stack)
    return result


def review_reply(acceptance):
    return {
        "verdict": "pass",
        "checks": [
            {"id": item["id"], "status": "pass", "reason": "合成证据一致"}
            for item in acceptance
        ],
        "usage": cost(),
    }


def run_generate(monkeypatch, *, slot, intent, product_for, cases_for, discover,
                 instruction, extra_payload=None):
    plan_slot = copy.deepcopy(slot)

    def handler(phase, payload):
        if phase == "plan":
            return plan_reply(plan_slot, intent)
        if phase == "compose":
            return product_reply(payload, **product_for(payload))
        if phase == "tests":
            return {"cases": copy.deepcopy(cases_for(payload)), "usage": cost()}
        if phase == "review":
            return review_reply(payload["slot"]["acceptance"])
        raise AssertionError("未知协议阶段：" + phase)

    model = FakeModel(handler).install(monkeypatch)
    browser = FakeBrowser(discover).install(monkeypatch)

    async def isolated_forbidden(*args, **kwargs):
        raise AssertionError("离线回归不得调用真实隔离执行器")

    monkeypatch.setattr(pipeline, "isolated_report", isolated_forbidden)
    payload = {"stu_id": 1, "instruction": instruction, "context": {}}
    if extra_payload:
        payload.update(extra_payload)
    result = asyncio.run(pipeline.generate(payload))
    return result, model, browser


def assert_generated_contract(result, model, *, slot_id, state_schema, expected_cases,
                              reference_count, oracle_basis, coverage_status,
                              coverage_checked, coverage_diagnostics,
                              expect_tests=True, expect_regression=True):
    assert isinstance(result, list) and len(result) == 1
    output = result[0]
    # 生成的输出默认按 ready 进入发布；只有部分槽失败才标 degraded。
    assert output.get("status", "ready") == "ready"
    assert output["slot_id"] == slot_id
    artifact = output["artifact"]
    assert artifact["slot_id"] == slot_id
    assert artifact["runtime_version"] == "2"
    assert artifact["state_schema"] == state_schema
    verification = output["verification"]
    assert verification["scope"] == "limited"
    assert verification["validator"] == "browser-v3"
    assert verification["slot"]["id"] == slot_id
    assert verification["slot"]["state_schema"] == state_schema
    assert verification["data_policy"] == "exact"

    phases = [call["phase"] for call in model.calls]
    if expect_tests:
        assert phases == ["plan", "compose", "tests", "review"]
    else:
        assert phases == ["plan", "compose", "review"]
    compose_call = model.calls[1]
    assert compose_call["payload"]["slot"]["id"] == slot_id
    assert compose_call["payload"]["slot"]["state_schema"] == state_schema
    plan_hash = compose_call["payload"]["plan_hash"]
    assert isinstance(plan_hash, str) and len(plan_hash) == 64
    assert artifact["plan_hash"] == plan_hash
    assert verification["plan_hash"] == plan_hash
    review_call = next(call for call in model.calls if call["phase"] == "review")
    assert review_call["payload"]["plan_hash"] == plan_hash
    assert review_call["payload"]["artifact"]["slot_id"] == slot_id
    assert review_call["payload"]["artifact"]["state_schema"] == state_schema
    review_cases = review_call["payload"]["observations"]["cases"]
    assert len(review_cases) == expected_cases
    assert len(review_call["payload"]["observations"]["runs"]) == len(WIDTHS) * expected_cases

    coverage = verification["reference_coverage"]
    assert set(coverage) == {"status", "checked_count", "conflicts"}
    assert coverage["status"] == coverage_status
    assert coverage["checked_count"] == coverage_checked
    assert coverage["conflicts"] == []
    assert verification["reference_coverage_diagnostics"] == coverage_diagnostics

    oracle = verification["oracle"]
    assert oracle["scope"] == "limited"
    assert oracle["case_count"] == expected_cases
    assert oracle["reference_count"] == reference_count
    assert oracle["basis"] == oracle_basis
    assert isinstance(oracle["sha256"], str) and len(oracle["sha256"]) == 64
    assert len(verification["screenshots"]) == len(WIDTHS) * expected_cases
    assert len(verification["checks"]) == len(verification["slot"]["acceptance"])
    assert all(check["status"] == "pass" for check in verification["checks"])

    usage = verification["usage"]
    assert usage["calls"] == len(phases)
    assert usage["tokens"] == 120 * len(phases)
    assert usage["repairs"] == 0
    assert usage["plan_calls"] == 1
    assert usage["compose_calls"] == 1
    assert usage["review_calls"] == 1
    if expect_tests:
        assert usage["tests_calls"] == 1
    else:
        assert "tests_calls" not in usage

    if expect_regression:
        pack = output["_regression"]
        assert isinstance(pack, dict) and pack
        assert pack["schema"] == "visual.regression.v1"
        assert len(pack["cases"]) == expected_cases
        assert len(pack["history"]) == expected_cases
        assert pack["reference_count"] == reference_count
    else:
        assert output["_regression"] is None


def lifo_fields():
    return {
        "items": {
            "kind": "array",
            "item_kind": "number",
            "meaning": "当前栈内元素，按栈底到栈顶排列",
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


def lifo_controls():
    return [
        {"tag": "INPUT", "id": "val", "disabled": False, "label": "输入元素", "value": "1"},
        {"tag": "BUTTON", "id": "push", "disabled": False, "label": "入栈", "value": ""},
        {"tag": "BUTTON", "id": "pop", "disabled": False, "label": "出栈", "value": ""},
        {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
    ]


def lifo_cases():
    return [
        {
            "name": "入栈出栈后空栈再取出",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "1"},
                {
                    "action": "click",
                    "selector": "#push",
                    "expected": {"items": [1], "result": None, "ok": True, "size": 1},
                },
                {
                    "action": "click",
                    "selector": "#pop",
                    "expected": {"items": [], "result": 1, "ok": True, "size": 0},
                },
                {
                    "action": "click",
                    "selector": "#pop",
                    "expected": {"items": [], "result": None, "ok": False, "size": 0},
                },
            ],
            "expected": {"items": [], "result": None, "ok": False, "size": 0},
        },
        {
            "name": "空栈直接出栈",
            "steps": [
                {
                    "action": "click",
                    "selector": "#pop",
                    "expected": {"items": [], "result": None, "ok": False, "size": 0},
                },
            ],
            "expected": {"items": [], "result": None, "ok": False, "size": 0},
        },
        {
            "name": "入栈后复位恢复初态",
            "steps": [
                {"action": "fill", "selector": "#val", "value": "2"},
                {
                    "action": "click",
                    "selector": "#push",
                    "expected": {"items": [2], "result": None, "ok": True, "size": 1},
                },
                {
                    "action": "click",
                    "selector": "#reset",
                    "expected": {"items": [], "result": None, "ok": True, "size": 0},
                },
            ],
            "expected": {"items": [], "result": None, "ok": True, "size": 0},
        },
    ]


def test_lifo_stack_custom_schema_generate_contract(monkeypatch):
    slot = {
        "id": "lifo",
        "section_id": "main",
        "delivery": "canvas",
        "form": "普通栈实验",
        "required_actions": [],
        "acceptance": [{"id": "c1", "check": "后进先出与空栈出栈状态一致"}],
        "evidence_refs": [],
        "state_schema": "custom.lifo.v1",
        "risk": "low",
    }
    fields = lifo_fields()
    controls = lifo_controls()
    initial = {"items": [], "result": None, "ok": True, "size": 0}
    cases = lifo_cases()
    result, model, browser = run_generate(
        monkeypatch,
        slot=slot,
        intent={"data_policy": "exact"},
        product_for=lambda payload: {
            "title": "普通栈实验",
            "html": "<div>普通栈后进先出实验</div>",
            "snapshot_fields": fields,
        },
        cases_for=lambda payload: cases,
        discover={"controls": controls, "initial": initial, "error": None},
        instruction="普通栈后进先出演示",
    )
    assert_generated_contract(
        result,
        model,
        slot_id="lifo",
        state_schema="custom.lifo.v1",
        expected_cases=3,
        reference_count=0,
        oracle_basis="observations_only",
        coverage_status="verified",
        coverage_checked=3,
        coverage_diagnostics=["verified"],
    )
    assert browser.discover_calls == 1
    assert len(browser.suites) == 1
    assert len(browser.suites[0]) == 3
    selectors = {
        step["selector"] for case in browser.suites[0] for step in case["steps"]
    }
    assert {"#val", "#push", "#pop", "#reset"} <= selectors
    tests_call = next(call for call in model.calls if call["phase"] == "tests")
    assert tests_call["payload"]["observations"]["initial"] == initial
    assert tests_call["payload"]["observations"]["controls"] == controls


SHARED_SPEC = {
    "capacity": 3,
    "cells": "cells",
    "left": "left",
    "right": "right",
    "accepted": "accepted",
    "removed": "removed",
    "input": "#input",
    "push_left": "#pl",
    "push_right": "#pr",
    "pop_left": "#ol",
    "pop_right": "#or",
    "reset": "#reset",
}

SHARED_FIELDS = {
    "cells": {"kind": "array", "item_kind": "number", "meaning": "共享数组单元"},
    "left": {"kind": "number", "meaning": "左端栈顶位置"},
    "right": {"kind": "number", "meaning": "右端栈顶位置"},
    "accepted": {"kind": "boolean", "meaning": "本次操作是否成功"},
    "removed": {
        "kind": "mixed",
        "nullable": True,
        "meaning": "最近一次出栈元素",
        "result_scope": "last_operation",
    },
}

SHARED_CONTROLS = [
    {"tag": "INPUT", "id": "input", "disabled": False, "label": "输入元素", "value": "1"},
    {"tag": "BUTTON", "id": "pl", "disabled": False, "label": "左端入栈", "value": ""},
    {"tag": "BUTTON", "id": "pr", "disabled": False, "label": "右端入栈", "value": ""},
    {"tag": "BUTTON", "id": "ol", "disabled": False, "label": "左端出栈", "value": ""},
    {"tag": "BUTTON", "id": "or", "disabled": False, "label": "右端出栈", "value": ""},
    {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
]

SHARED_INITIAL = {
    "cells": [None, None, None],
    "left": -1,
    "right": 3,
    "accepted": True,
    "removed": None,
}

SHARED_RESET_EXPECTED = {
    "cells": [None, None, None],
    "left": -1,
    "right": 3,
    "accepted": True,
    "removed": None,
}

SHARED_RESET_CASE = {
    "name": "复位核对共享数组初态",
    "steps": [
        {
            "action": "click",
            "selector": "#reset",
            "value": "",
            "expected": copy.deepcopy(SHARED_RESET_EXPECTED),
        },
    ],
    "expected": copy.deepcopy(SHARED_RESET_EXPECTED),
}


def test_shared_stack_schema_generate_with_shared_mapping(monkeypatch):
    slot = {
        "id": "shared",
        "section_id": "main",
        "delivery": "canvas",
        "form": "共享栈实验",
        "required_actions": [],
        "acceptance": [{"id": "c1", "check": "双端共享空间状态一致"}],
        "evidence_refs": [],
        "state_schema": "shared.stack.v1",
        "risk": "low",
    }
    result, model, browser = run_generate(
        monkeypatch,
        slot=slot,
        intent={"data_policy": "exact"},
        product_for=lambda payload: {
            "title": "共享栈实验",
            "html": "<div>共享栈实验</div>",
            "snapshot_fields": SHARED_FIELDS,
            "shared_stack": SHARED_SPEC,
        },
        cases_for=lambda payload: [copy.deepcopy(SHARED_RESET_CASE)],
        discover={
            "controls": copy.deepcopy(SHARED_CONTROLS),
            "initial": copy.deepcopy(SHARED_INITIAL),
            "error": None,
        },
        instruction="共享栈动态空间竞争演示",
    )
    assert_generated_contract(
        result,
        model,
        slot_id="shared",
        state_schema="shared.stack.v1",
        expected_cases=4,
        reference_count=3,
        oracle_basis="independent_reference",
        coverage_status="unsupported",
        coverage_checked=0,
        coverage_diagnostics=["shared_stack_unsupported"],
    )
    output = result[0]
    assert output["artifact"]["shared_stack"] == SHARED_SPEC
    assert browser.discover_calls == 1
    assert len(browser.suites) == 1
    assert len(browser.suites[0]) == 4
    selectors = {
        step["selector"] for case in browser.suites[0] for step in case["steps"]
    }
    assert {"#input", "#pl", "#pr", "#ol", "#or", "#reset"} <= selectors


GRAPH_STATE = {
    "traversalKind": "graph-v1",
    "start": "A",
    "adjacency": {
        "A": ["B", "C"],
        "B": ["D"],
        "C": ["D"],
        "D": [],
    },
}

GRAPH_FIELDS = {
    "bfsOrder": {
        "kind": "array",
        "item_kind": "string",
        "meaning": "广度优先访问序列",
    },
    "dfsOrder": {
        "kind": "array",
        "item_kind": "string",
        "meaning": "深度优先访问序列",
    },
}

GRAPH_CONTROLS = [
    {"tag": "BUTTON", "id": "next", "disabled": False, "label": "下一步", "value": ""},
    {"tag": "BUTTON", "id": "runAll", "disabled": False, "label": "直接完成", "value": ""},
    {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
]

GRAPH_MODEL_CASE = {
    "name": "运行全部并复位核对同图序列",
    "steps": [
        {
            "action": "click",
            "selector": "#runAll",
            "expected": {
                "bfsOrder": ["A", "B", "C", "D"],
                "dfsOrder": ["A", "B", "D", "C"],
            },
        },
        {
            "action": "click",
            "selector": "#reset",
            "expected": {"bfsOrder": [], "dfsOrder": []},
        },
    ],
    "expected": {"bfsOrder": [], "dfsOrder": []},
}


def test_graph_traversal_generate_uses_protocol_snapshot(monkeypatch):
    slot = {
        "id": "graph",
        "section_id": "main",
        "delivery": "canvas",
        "form": "图遍历实验",
        "required_actions": [],
        "acceptance": [{"id": "c1", "check": "同图广搜与深搜序列一致"}],
        "evidence_refs": [],
        "state_schema": "traversal.graph.v1",
        "risk": "low",
    }
    result, model, browser = run_generate(
        monkeypatch,
        slot=slot,
        intent={"data_policy": "exact"},
        product_for=lambda payload: {
            "title": "图遍历实验",
            "html": "<div>同图广度优先与深度优先遍历</div>",
            "snapshot_fields": GRAPH_FIELDS,
        },
        cases_for=lambda payload: [copy.deepcopy(GRAPH_MODEL_CASE)],
        discover={
            "controls": copy.deepcopy(GRAPH_CONTROLS),
            "initial": copy.deepcopy(GRAPH_STATE),
            "error": None,
        },
        instruction="同图广度优先与深度优先遍历演示",
    )
    assert_generated_contract(
        result,
        model,
        slot_id="graph",
        state_schema="traversal.graph.v1",
        expected_cases=3,
        reference_count=2,
        oracle_basis="independent_reference",
        coverage_status="unsupported",
        coverage_checked=0,
        coverage_diagnostics=["multiple_sequence_fields"],
    )
    assert browser.discover_calls == 1
    assert len(browser.suites) == 1
    assert len(browser.suites[0]) == 3
    selectors = {
        step["selector"] for case in browser.suites[0] for step in case["steps"]
    }
    assert {"#next", "#runAll", "#reset"} <= selectors
    next_steps = [
        step
        for case in browser.suites[0]
        for step in case["steps"]
        if step["selector"] == "#next"
    ]
    assert len(next_steps) == len(GRAPH_STATE["adjacency"])
    tests_call = next(call for call in model.calls if call["phase"] == "tests")
    observations = tests_call["payload"]["observations"]
    assert observations["initial"]["traversalKind"] == "graph-v1"
    assert observations["initial"]["start"] == "A"
    assert observations["initial"]["adjacency"] == GRAPH_STATE["adjacency"]


TREE_LINKS = {
    "R": ["L", "M"],
    "L": [None, None],
    "M": [None, None],
}

TREE_STATE = {
    "traversalKind": "tree-v1",
    "treeRoot": "R",
    "treeLinks": copy.deepcopy(TREE_LINKS),
}

TREE_FIELDS = {
    "preorder": {"kind": "array", "item_kind": "string", "meaning": "先序遍历序列"},
    "inorder": {"kind": "array", "item_kind": "string", "meaning": "中序遍历序列"},
    "postorder": {"kind": "array", "item_kind": "string", "meaning": "后序遍历序列"},
    "treeRoot": {"kind": "string", "meaning": "二叉树根节点标识"},
    "treeLinks": {"kind": "object", "meaning": "左右孩子连接关系"},
}

TREE_CONTROLS = [
    {"tag": "SELECT", "id": "target", "disabled": False, "label": "选择节点", "value": "R"},
    {"tag": "INPUT", "id": "label", "disabled": False, "label": "新节点标识", "value": ""},
    {"tag": "BUTTON", "id": "addLeft", "disabled": False, "label": "添加左孩子", "value": ""},
    {"tag": "BUTTON", "id": "addRight", "disabled": False, "label": "添加右孩子", "value": ""},
    {"tag": "BUTTON", "id": "deleteLeaf", "disabled": False, "label": "删除叶子", "value": ""},
    {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
]

TREE_UNCHANGED = {
    "preorder": ["R", "L", "M"],
    "inorder": ["L", "R", "M"],
    "postorder": ["L", "M", "R"],
    "treeRoot": "R",
    "treeLinks": copy.deepcopy(TREE_LINKS),
}

TREE_MODEL_CASE = {
    "name": "选择根节点后删除被拒并保留三序",
    "steps": [
        {"action": "select", "selector": "#target", "value": "R"},
        {
            "action": "click",
            "selector": "#deleteLeaf",
            "expected": copy.deepcopy(TREE_UNCHANGED),
        },
    ],
    "expected": copy.deepcopy(TREE_UNCHANGED),
}


def test_tree_traversal_generate_uses_protocol_snapshot(monkeypatch):
    slot = {
        "id": "tree",
        "section_id": "main",
        "delivery": "canvas",
        "form": "二叉树实验",
        "required_actions": [],
        "acceptance": [{"id": "c1", "check": "编辑后三序遍历与恢复一致"}],
        "evidence_refs": [],
        "state_schema": "traversal.tree.v1",
        "risk": "low",
    }
    result, model, browser = run_generate(
        monkeypatch,
        slot=slot,
        intent={"data_policy": "exact"},
        product_for=lambda payload: {
            "title": "二叉树实验",
            "html": "<div>二叉树编辑与三序遍历</div>",
            "snapshot_fields": TREE_FIELDS,
        },
        cases_for=lambda payload: [copy.deepcopy(TREE_MODEL_CASE)],
        discover={
            "controls": copy.deepcopy(TREE_CONTROLS),
            "initial": copy.deepcopy(TREE_STATE),
            "error": None,
        },
        instruction="二叉树编辑与三序遍历演示",
    )
    assert_generated_contract(
        result,
        model,
        slot_id="tree",
        state_schema="traversal.tree.v1",
        expected_cases=4,
        reference_count=3,
        oracle_basis="independent_reference",
        coverage_status="unsupported",
        coverage_checked=0,
        coverage_diagnostics=["multiple_sequence_fields"],
    )
    assert browser.discover_calls == 1
    assert len(browser.suites) == 1
    assert len(browser.suites[0]) == 4
    selectors = {
        step["selector"] for case in browser.suites[0] for step in case["steps"]
    }
    assert {"#target", "#label", "#addLeft", "#addRight", "#deleteLeaf"} <= selectors
    order_steps = [
        step
        for case in browser.suites[0]
        for step in case["steps"]
        if isinstance(step.get("expected"), dict)
        and {"preorder", "inorder", "postorder"} <= set(step["expected"])
    ]
    assert len(order_steps) >= 2
    tests_call = next(call for call in model.calls if call["phase"] == "tests")
    observations = tests_call["payload"]["observations"]
    assert observations["initial"]["traversalKind"] == "tree-v1"
    assert observations["initial"]["treeRoot"] == "R"
    assert observations["initial"]["treeLinks"] == TREE_STATE["treeLinks"]


SORT_FIELDS = {
    "values": {"kind": "array", "item_kind": "number", "meaning": "当前待排序数组"},
    "selected": {"kind": "mixed", "nullable": True, "meaning": "本趟选中的最小元素"},
    "minIndex": {"kind": "number", "meaning": "本趟最小元素所在下标"},
    "sortedCount": {"kind": "number", "meaning": "已确定最终位置的元素个数"},
    "ok": {"kind": "boolean", "meaning": "本趟选择是否完成"},
}

SORT_CONTROLS = [
    {"tag": "BUTTON", "id": "start", "disabled": False, "label": "开始排序", "value": ""},
    {"tag": "BUTTON", "id": "step", "disabled": False, "label": "下一步", "value": ""},
    {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
]

SORT_CASES = [
    {
        "name": "推进一趟选择排序",
        "steps": [
            {
                "action": "click",
                "selector": "#step",
                "expected": {"minIndex": 3, "sortedCount": 1, "ok": True},
            },
        ],
        "expected": {"minIndex": 3, "sortedCount": 1, "ok": True},
    },
    {
        "name": "复位恢复待排序初值",
        "steps": [
            {
                "action": "click",
                "selector": "#reset",
                "expected": {
                    "values": [4, 2, 3, 1],
                    "minIndex": 0,
                    "sortedCount": 0,
                    "ok": False,
                },
            },
        ],
        "expected": {
            "values": [4, 2, 3, 1],
            "minIndex": 0,
            "sortedCount": 0,
            "ok": False,
        },
    },
]


def test_sorting_custom_experiment_generate_contract(monkeypatch):
    slot = {
        "id": "sort",
        "section_id": "main",
        "delivery": "canvas",
        "form": "排序实验",
        "required_actions": [],
        "acceptance": [{"id": "c1", "check": "每趟选择最小元素并推进"}],
        "evidence_refs": [],
        "state_schema": "custom.sort.v1",
        "risk": "low",
    }
    initial = {"values": [4, 2, 3, 1], "selected": None, "minIndex": 0, "sortedCount": 0, "ok": False}
    result, model, browser = run_generate(
        monkeypatch,
        slot=slot,
        intent={"data_policy": "exact"},
        product_for=lambda payload: {
            "title": "选择排序实验",
            "html": "<div>简单选择排序实验</div>",
            "snapshot_fields": SORT_FIELDS,
        },
        cases_for=lambda payload: copy.deepcopy(SORT_CASES),
        discover={
            "controls": copy.deepcopy(SORT_CONTROLS),
            "initial": copy.deepcopy(initial),
            "error": None,
        },
        instruction="简单选择排序演示",
    )
    assert_generated_contract(
        result,
        model,
        slot_id="sort",
        state_schema="custom.sort.v1",
        expected_cases=2,
        reference_count=0,
        oracle_basis="observations_only",
        coverage_status="unsupported",
        coverage_checked=0,
        coverage_diagnostics=["ambiguous_structure"],
    )
    assert browser.discover_calls == 1
    assert len(browser.suites) == 1
    assert len(browser.suites[0]) == 2


STATIC_FIELDS = {
    "values": {"kind": "array", "item_kind": "number", "meaning": "顺序表元素"},
    "target": {"kind": "number", "meaning": "按位查找的位置"},
    "foundIndex": {"kind": "number", "meaning": "查找结果下标"},
}


def test_static_linear_list_generate_contract(monkeypatch):
    slot = {
        "id": "list",
        "section_id": "main",
        "delivery": "static",
        "form": "线性表实验",
        "required_actions": [],
        "acceptance": [{"id": "c1", "check": "顺序表元素与按位查找说明一致"}],
        "evidence_refs": [],
        "state_schema": "custom.list.v1",
        "risk": "low",
    }
    result, model, browser = run_generate(
        monkeypatch,
        slot=slot,
        intent={"data_policy": "exact"},
        product_for=lambda payload: {
            "title": "顺序表按位查找",
            "html": "<div>顺序表按位查找静态演示</div>",
            "snapshot_fields": STATIC_FIELDS,
        },
        cases_for=lambda payload: pytest.fail("静态制品不应请求交互测试用例"),
        discover={"controls": [], "initial": None, "error": None},
        instruction="顺序表按位查找演示",
    )
    assert_generated_contract(
        result,
        model,
        slot_id="list",
        state_schema="custom.list.v1",
        expected_cases=1,
        reference_count=0,
        oracle_basis="observations_only",
        coverage_status="unsupported",
        coverage_checked=0,
        coverage_diagnostics=["case_invalid"],
        expect_tests=False,
        expect_regression=False,
    )
    assert browser.discover_calls == 0
    assert len(browser.suites) == 1
    assert browser.suites[0] == [{"name": "静态呈现", "steps": [], "expected": {}}]


def test_edit_round_inherits_previous_state_schema_and_keeps_control_fields(monkeypatch):
    previous_intent = {
        "goal": "共享栈编辑",
        "required": ["共享空间"],
        "excluded": ["固定分区"],
        "convention": "左栈顶",
        "data_policy": "exact",
        "givens": ["容量3"],
        "assumptions": [],
        "supersedes": [],
    }
    old_case = {
        "name": "旧版复位检查",
        "steps": [
            {
                "action": "click",
                "selector": "#reset",
                "value": "",
                "expected": copy.deepcopy(SHARED_RESET_EXPECTED),
            },
        ],
        "expected": copy.deepcopy(SHARED_RESET_EXPECTED),
    }
    old_pack = gate.build_slot_pack(freeze_cases([], [copy.deepcopy(old_case)]))
    previous_verification = {
        "scope": "limited",
        "validator": "browser-v3",
        "digest": "d" * 64,
        "checks": [{"id": "old-check", "status": "pass", "reason": "旧版合成证据"}],
        "screenshots": ["a" * 64],
        "intent": copy.deepcopy(previous_intent),
        "slot": {
            "id": "shared-edit",
            "section_id": "main",
            "delivery": "canvas",
            "form": "共享栈实验",
            "required_actions": ["复位"],
            "acceptance": [{"id": "c1", "check": "双端共享空间状态一致"}],
            "evidence_refs": [],
            "state_schema": "shared.stack.v1",
            "risk": "low",
        },
        "oracle": {
            "scope": "limited",
            "sha256": "a" * 64,
            "case_count": 1,
            "reference_count": 0,
            "basis": "observations_only",
        },
        gate.PRIVATE_KEY: old_pack,
    }
    previous = {
        "app_id": "app-synthetic",
        "version": 1,
        "parent": 0,
        "head_version": 1,
        "title": "共享栈旧版",
        "source": {"kind": "workspace", "excerpt": "合成来源"},
        "instruction": "旧版共享栈实验",
        "favorite": False,
        "verification": previous_verification,
        "artifact": {
            "title": "共享栈旧版",
            "html": "<div>旧版共享栈</div>",
            "runtime_version": "2",
            "slot_id": "shared-edit",
            "state_schema": "shared.stack.v1",
            "plan_hash": "old-plan",
            "snapshot_fields": copy.deepcopy(SHARED_FIELDS),
            "shared_stack": copy.deepcopy(SHARED_SPEC),
        },
        "state": {
            "schema": "shared.stack.v1",
            "revision": 1,
            "last_seq": 0,
            "snapshot": copy.deepcopy(SHARED_INITIAL),
        },
        "student_id": 1,
        "created": 1.0,
    }
    previous_snapshot = copy.deepcopy(previous)

    # 编辑计划显式返回漂移协议，且不带旧 required_actions，验证基版继承。
    edit_slot = {
        "id": "shared-edit",
        "section_id": "main",
        "delivery": "canvas",
        "form": "共享栈实验",
        "acceptance": [{"id": "c1", "check": "双端共享空间状态一致"}],
        "evidence_refs": [],
        "state_schema": "shared.stack.drifted.v1",
        "risk": "low",
    }
    edit_intent = {
        "goal": "共享栈编辑",
        "convention": "左栈顶",
        "data_policy": "exact",
    }
    result, model, browser = run_generate(
        monkeypatch,
        slot=edit_slot,
        intent=edit_intent,
        product_for=lambda payload: {
            "title": "共享栈编辑版",
            "html": "<div>共享栈编辑版</div>",
            "snapshot_fields": SHARED_FIELDS,
            "shared_stack": copy.deepcopy(previous["artifact"]["shared_stack"]),
        },
        cases_for=lambda payload: [copy.deepcopy(SHARED_RESET_CASE)],
        discover={
            "controls": copy.deepcopy(SHARED_CONTROLS),
            "initial": copy.deepcopy(SHARED_INITIAL),
            "error": None,
        },
        instruction="共享栈增加复位按钮",
        extra_payload={"previous": previous},
    )
    assert_generated_contract(
        result,
        model,
        slot_id="shared-edit",
        state_schema="shared.stack.v1",
        expected_cases=4,
        reference_count=3,
        oracle_basis="independent_reference",
        coverage_status="unsupported",
        coverage_checked=0,
        coverage_diagnostics=["shared_stack_unsupported"],
    )
    output = result[0]
    assert edit_slot["state_schema"] == "shared.stack.drifted.v1"
    assert output["artifact"]["state_schema"] == "shared.stack.v1"
    assert output["verification"]["slot"]["state_schema"] == "shared.stack.v1"
    assert output["verification"]["slot"]["required_actions"] == ["复位"]
    assert output["verification"]["intent"]["convention"] == "左栈顶"
    assert output["verification"]["intent"]["required"] == ["共享空间"]
    assert output["verification"]["intent"]["excluded"] == ["固定分区"]

    compose_call = next(call for call in model.calls if call["phase"] == "compose")
    assert compose_call["payload"]["slot"]["state_schema"] == "shared.stack.v1"
    assert compose_call["payload"]["slot"]["required_actions"] == ["复位"]
    assert compose_call["payload"]["plan_hash"] == output["verification"]["plan_hash"]
    assert compose_call["payload"]["previous"]["artifact"]["shared_stack"] == previous["artifact"]["shared_stack"]

    for key in gate.SHARED_KEYS:
        assert output["artifact"]["shared_stack"][key] == previous["artifact"]["shared_stack"][key]
    assert output["artifact"]["shared_stack"] == previous["artifact"]["shared_stack"]
    before_archive = archive_from_detail(previous)
    after_archive = archive_from_detail(
        {"version": previous["version"] + 1, "verification": output["verification"]}
    )
    assert gate.control_change(previous, output["artifact"], before_archive, after_archive) is None

    pack = output["_regression"]
    assert isinstance(pack, dict) and pack
    assert pack["schema"] == "visual.regression.v1"
    assert pack["cases"] and pack["history"]
    assert gate.PRIVATE_KEY in previous["verification"]
    assert previous["verification"][gate.PRIVATE_KEY] == old_pack
    assert previous == previous_snapshot
    assert browser.discover_calls == 1
    assert len(browser.suites) == 1
    assert len(browser.suites[0]) == 4
