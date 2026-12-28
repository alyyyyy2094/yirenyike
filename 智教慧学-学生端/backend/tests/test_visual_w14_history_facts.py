"""只提取公开合成用例已验证的事实，不读取页面措辞或猜测模型表达。"""
import asyncio

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_action_buttons import DEQUE, TREE, click, fill, page


def public_facts(case, rows, *, removed_step, result_key, members_key):
    # 宿主事先选择公开样例和成功删除步骤。步号取自状态，不能把输入框填值算作一次回退。
    evidence = [r for r in rows if r.get("name") == case["name"]]
    if len(evidence) != 4 or {r.get("width") for r in evidence} != {960, 360, 390, 768}:
        return None
    if any(r.get("ok") is not True or r.get("matched") is not True or
           r.get("mismatches") != [] for r in evidence):
        return None
    if not 1 <= removed_step <= len(case["steps"]):
        return None
    event = case["steps"][removed_step - 1].get("expected", {})
    current = case["expected"]
    value = event.get(result_key)
    members = current.get(members_key)
    then, now = event.get("index"), current.get("index")
    if (event.get("reason") != "" or not isinstance(value, str) or value not in tuple("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
            or current.get(result_key) != value or not isinstance(members, list)
            or not all(isinstance(item, str) for item in members)
            or type(then) is not int or type(now) is not int or not 1 <= then <= now <= 255):
        return None
    return dict(removed=value, present=value in members, steps_to_before=now - then + 1)


def examples():
    deleted = dict(index=1, reason="", last_result="B", items=["C"])
    return [
        dict(name="删除后从另一端放回", steps=[click("do_pop_front", **deleted), fill("B"),
             click("do_push_rear")], restoreAfter=1,
             expected=dict(index=2, last_result="B", items=["C", "B"])),
        dict(name="两端同值只删除一项", steps=[fill("B"), click("do_push_rear"),
             click("do_pop_front", index=2, reason="", last_result="B", items=["C", "B"])],
             expected=dict(index=2, last_result="B", items=["C", "B"])),
        dict(name="删除后放入不同值", steps=[click("do_pop_front", **deleted), fill("X"),
             click("do_push_front")], restoreAfter=1,
             expected=dict(index=2, last_result="B", items=["X", "C"])),
    ]


def check_undo(html, plans):
    # 真正点击回退；额外检查回退前的状态，避免只看初始与终态。
    probes = []
    for case, facts, target in plans:
        steps = [*case["steps"][:-1], dict(case["steps"][-1], expected=case["expected"])]
        steps.extend(click("back") for _ in range(facts["steps_to_before"]))
        probes.append(dict(name=case["name"], steps=steps, expected=target))
    rows = asyncio.run(pipeline.inspect_browser(html, probes))
    assert len(rows) == 4 * len(plans)
    assert all(r["ok"] and r["matched"] and not r["mismatches"] for r in rows)


def test_deque_history():
    cases = examples()
    html = page(DEQUE, dict(pop_front="队首删除", push_rear="队尾插入", push_front="队首插入"))
    rows = asyncio.run(pipeline.inspect_browser(html, cases))
    plans = []
    for case, step, present, count in zip(cases, [1, 3, 1], [True, True, False], [2, 1, 2]):
        facts = public_facts(case, rows, removed_step=step, result_key="last_result", members_key="items")
        assert facts == dict(removed="B", present=present, steps_to_before=count)
        target = dict(index=1 if step == 3 else 0, last_result=None, items=list("BCB" if step == 3 else "BC"))
        plans.append((case, facts, target))
    check_undo(html, plans)


def test_tree_history():
    html = page(TREE, dict(insert_child="插入", delete_leaf="删除"))
    case = dict(name="删除后根操作被拒绝", steps=[fill("C"), click("do_delete_leaf",
                index=1, last_deleted="C", reason=""), fill("A"), click("do_delete_leaf")],
                restoreAfter=2, expected=dict(index=2, last_deleted="C", preorder=list("ABD"),
                                              reason="delete_root_rejected"))
    rows = asyncio.run(pipeline.inspect_browser(html, [case]))
    facts = public_facts(case, rows, removed_step=2, result_key="last_deleted", members_key="preorder")
    assert facts == dict(removed="C", present=False, steps_to_before=2)
    check_undo(html, [(case, facts, dict(index=0, last_deleted=None, preorder=list("ABDC")))])


@pytest.mark.parametrize("issue", ["missing", "conflict", "index", "result", "rejected", "duplicate"])
def test_no_unverified_claims(issue):
    case = examples()[0]
    rows = [dict(name=case["name"], width=w, ok=True, matched=True, mismatches=[],
                 layout={"text": "不可回传"}) for w in (960, 360, 390, 768)]
    if issue == "missing":
        rows.pop()
    elif issue == "conflict":
        rows[0]["matched"] = False
    elif issue == "index":
        case["expected"]["index"] = 0
    elif issue == "result":
        case["expected"]["last_result"] = "X"
    elif issue == "rejected":
        case["steps"][0]["expected"]["reason"] = "拒绝"
    else:
        rows[0]["width"] = 360
    assert public_facts(case, rows, removed_step=1, result_key="last_result", members_key="items") is None
