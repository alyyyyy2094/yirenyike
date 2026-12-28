"""只读核对冻结 C 组与轻量运行时。控件映射仅供合成页面离线验证。"""
import asyncio
import json
from collections import Counter

import pytest

from app.services import visual_experiment_routes as routes, visual_pipeline as pipeline, visual_spec_cases
from test_visual_w14_action_buttons import click, fill, page
from test_visual_w14_open_representatives import (
    DEQUE, PANEL, RECURSION, TOPICS, TOURNAMENT, TREE, browser_case,
)
from tools.visual_w14_paid_manifest import DEFAULT_MANIFEST_PATH


TASKS = {r["topic_id"]: r for r in json.loads(DEFAULT_MANIFEST_PATH.read_bytes())["tasks"]
         if r["route"] == "c"}
BUTTONS = {
    "deque_endpoints": (DEQUE, dict(push_front="首插", push_rear="尾插", pop_front="首删",
                                    pop_rear="尾删", peek_front="查看队首", peek_rear="查看队尾")),
    "editable_binary_tree": (TREE, dict(insert_child="插入", delete_leaf="删除")),
    "tournament_tree": (TOURNAMENT, dict(update_leaf="更新")),
}


def frozen(topic):
    task = TASKS[topic["id"]]
    req = task["request"]
    assert req["instruction"] == topic["prompt"] and req["experiment_spec"] == topic["spec"]
    context = req["context"]
    assert context["experiment_control_protocol"] == "w14_controls_v1"
    raw = context["experiment_contract"]
    report, contract = routes.prepare_c(topic["spec"], req["experiment_actions"], raw)
    assert report["all_hold"] and contract == raw
    bound = req["experiment_semantic_cases"]
    formal = visual_spec_cases.spec_cases(topic["spec"], contract, bound)
    by_name = {c["name"]: c for c in formal}
    assert len(formal) == len(bound)
    assert set(by_name) == set(bound) == set(task["c_binding"]["semantic_case_names"])
    suite = []
    for case in topic["semantic_cases"]:
        if case["name"] not in bound:
            assert case["name"] == "recursion_out_of_range"
            continue
        assert bound[case["name"]]["actions"] == case["actions"]
        probe = browser_case(topic, case)
        # 保留正式用例的动作和参数顺序，仅在测试中将多输入控件适配到共享输入框。
        original = by_name[case["name"]]
        assert original["expected"]
        assert all(case["expected"][k] == v for k, v in original["expected"].items())
        checks = [s["expected"] for s in probe["steps"] if s["action"] == "click"]
        steps, args = [], []
        for step in original["steps"]:
            if step["action"] == "fill":
                args.append(step["value"])
                continue
            assert step["action"] == "click" and step["selector"].startswith("#w14_")
            op = step["selector"].removeprefix("#w14_")
            if args:
                steps.append(fill(" ".join(args)))
                args.clear()
            if op in ("advance", "reset"):
                key = "next" if op == "advance" else "reset"
            else:
                assert op in BUTTONS[topic["id"]][1]
                key = "do_" + op
            steps.append(click(key, **checks.pop(0)))
        assert not checks and not args
        probe["steps"] = steps
        if topic["id"] in BUTTONS:
            probe["restoreAfter"] = next(i for i, s in enumerate(steps, 1) if s["action"] == "click")
        suite.append(probe)
    assert len(suite) == len(bound)
    return contract["initial_snapshot"], suite


def run(html, suite):
    pipeline.check_html(html)
    rows = asyncio.run(pipeline.inspect_browser(html, suite))
    assert Counter((r["name"], r["width"]) for r in rows) == Counter(
        (c["name"], w) for c in suite for w in (360, 390, 768, 960))
    return rows


def test_missing_peeks():
    code, buttons = BUTTONS["deque_endpoints"]
    html = page(code, {k: v for k, v in buttons.items() if not k.startswith("peek")})
    rows = run(html, peeks())
    assert all(not r["ok"] and any(m.get("error") == "控件不可用" for m in r["mismatches"])
               for r in rows), rows[0]["mismatches"]


def peeks():
    return [dict(name=op, steps=[click("do_" + op)], expected=dict(items=["B", "C"], size=2,
                 last_result=value)) for op, value in (("peek_front", "B"), ("peek_rear", "C"))]


def test_wrong_leaves():
    topic = next(t for t in TOPICS if t["id"] == "tournament_tree")
    initial, suite = frozen(topic)
    wrong = TOURNAMENT.replace("[8,3,6,2],winner_index:0,winner_value:8",
                               "[4,9,5,7],winner_index:1,winner_value:9")
    rows = run(page(wrong, BUTTONS[topic["id"]][1]), suite)
    assert initial["leaves"] == [8, 3, 6, 2]
    assert all(any(m["key"] == "leaves" for m in r["mismatches"]) for r in rows)


@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t["id"])
def test_frozen(topic):
    initial, suite = frozen(topic)
    key = topic["id"]
    if key == "recursion_call_return":
        source = "@playTrace:batch\n" + PANEL.replace("算法", RECURSION).replace(
            "额外按钮", '<button id="runAll">完成</button>')
        # 窄屏优先展示当前步骤与栈，避免关键变化落在长串快照末尾。
        source = source.replace("JSON.stringify(s)",
                                "'步骤 '+s.index+' 栈 '+JSON.stringify(s.call_stack)+' 阶段 '+s.phase"
                                "+' 返回 '+s.last_return+' 来源 '+s.last_return_from")
        html = pipeline.bundle_trace(source)
    else:
        html = page(*BUTTONS[key])
    steps = suite[0]["steps"]
    cut = next(i for i, step in enumerate(steps, 1) if step["action"] == "click")
    suite.append(dict(name="变更后复位", steps=steps[:cut] + [click("reset")], expected=initial))
    if key == "deque_endpoints":
        suite.extend(peeks())
    for row in run(html, suite):
        assert row["ok"] and row["matched"] and not row["mismatches"], (
            row["name"], row["width"], row["mismatches"], row.get("diagnostic"), row["unchanged_viewport"])
