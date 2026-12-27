"""双端队列单次开放诊断的离线预演。控件与字段由合成夹具预先绑定。"""
import asyncio
from collections import Counter
from copy import deepcopy

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_action_buttons import source_page
from test_visual_w14_deque_open import DEQUE, PANEL, suites
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge

WIDTHS = (360, 390, 768, 960)


def classify(rows, cases, *, bound, fields, rejection):
    """仅在操作与字段已确认后归因。缺少反馈证据不能推断页面一定没有反馈。"""
    if bound is not True:
        return "binding_unknown"
    expected = Counter((c["name"], w) for c in cases for w in WIDTHS)
    if not fields or len(cases) != 4 or Counter((r["name"], r["width"]) for r in rows) != expected:
        return "missing_evidence"
    for case in cases:
        clicks = [s for s in case["steps"] if s["action"] == "click"]
        if not clicks or any(not fields.issubset(s.get("expected", {})) for s in clicks[:-1]):
            return "missing_evidence"
        if not fields.issubset(case["expected"]):
            return "missing_evidence"
    if any(not r.get("after") or not isinstance(r.get("mismatches"), list) for r in rows):
        return "missing_evidence"
    diffs = [m for r in rows for m in r["mismatches"]]
    if any("error" in m for m in diffs):
        return "browser_failed"
    if any(m.get("key") not in fields or m.get("actual") in (None, "未上报该字段") for m in diffs):
        return "missing_evidence"
    if diffs:
        return "semantic_failed"
    if any(r.get("ok") is not True or r.get("matched") is not True for r in rows):
        return "browser_failed"
    if rejection is not True:
        return "missing_evidence"
    return "diagnostic_pass"


def diagnostic_cases(buttons=False):
    fixed, cases = suites()
    if buttons:
        cases = fixed
        for case in cases:
            for step in case["steps"]:
                op = step["selector"].removeprefix("#w14_")
                step["selector"] = "#arg" if step["action"] == "fill" else (
                    "#reset" if op == "reset" else "#do_" + op)
    # 首插后重建，验证再插入另一端时顺序仍正确。
    first = cases[0]
    first["restoreAfter"] = next(i for i, s in enumerate(first["steps"], 1) if s["action"] == "click")
    return pipeline.freeze_cases([], cases).cases


@pytest.mark.parametrize("variant,outcome", [
    ("正确", "diagnostic_pass"), ("接反", "semantic_failed"),
    ("多按钮", "diagnostic_pass"), ("空删清空", "semantic_failed"),
    ("缺字段", "missing_evidence"), ("无拒绝提示", "missing_evidence"),
])
def test_diagnostic(monkeypatch, variant, outcome):
    code = DEQUE
    if variant == "接反":
        code = code.replace("const [kind,end]", "if(op==='pop_rear')op='pop_front';const [kind,end]")
    buttons = variant in ("多按钮", "空删清空")
    if variant == "空删清空":
        code = code.replace("if(!s.size)return", "if(!s.size)s.last_result=null;if(!s.size)return")
    source = PANEL.replace("算法", code)
    if buttons:
        source = source_page(code, dict(push_front="队首插入", push_rear="队尾插入", pop_front="队首删除",
                                        pop_rear="队尾删除", peek_front="查看队首", peek_rear="查看队尾"))
        source = source.replace("<pre", '<output id="tip"></output><pre').replace(
            "function render(s){", """function render(s){
  document.querySelector('#tip').textContent=s.reason==='capacity_full'?'队满，拒绝插入':s.reason?'队空，拒绝操作':'操作成功'
""")
    if variant == "缺字段":
        source = source.replace("  return s\n", "  delete s.last_result; return s\n")
    if variant == "无拒绝提示":
        source = source.replace("textContent=s.notice", "textContent=''")
    html = pipeline.bundle_trace(source)
    pipeline.check_html(html)
    _install_real_browser_bridge(monkeypatch)
    cases = diagnostic_cases(buttons)
    rows = asyncio.run(pipeline.inspect_browser(html, cases))
    desktop = {r["name"]: r["trace"] for r in rows if r["width"] == 960}
    # 拒绝提示必须出现在实际拒绝的第三次提交，不能借用其他时刻的文本。
    required = {"deque_capacity_reject": "队满，拒绝插入",
                "deque_empty_removal_and_reset": "队空，拒绝操作"}
    rejection = True
    for case in cases:
        name = case["name"]
        if name in required:
            index = [i for i, s in enumerate(case["steps"], 1) if s["action"] == "click"][2]
            rejection &= any(t["index"] == index and t.get("feedback") == required[name]
                             for t in desktop.get(name, []))
    fields = {"items", "size", "last_result"}
    assert classify(rows, cases, bound=True, fields=fields, rejection=rejection) == outcome
    assert classify(rows, cases, bound=None, fields=fields, rejection=rejection) == "binding_unknown"
    if variant == "正确":
        assert all(r["ok"] and r["matched"] for r in rows)
        weak = deepcopy(cases)
        del weak[0]["steps"][2]["expected"]["items"]
        assert classify(rows, weak, bound=True, fields=fields, rejection=True) == "missing_evidence"
        duplicate = deepcopy(rows)
        duplicate[0] = duplicate[1]
        assert classify(duplicate, cases, bound=True, fields=fields, rejection=True) == "missing_evidence"
    if variant == "空删清空":
        errors = [m for r in rows for m in r["mismatches"]]
        assert rejection and len(errors) == 4
        assert all((m["index"], m["key"], m["expected"], m["actual"]) ==
                   (3, "last_result", '"C"', "null") for m in errors)
    if variant == "接反":
        assert sum(not r["matched"] for r in rows) == 4
