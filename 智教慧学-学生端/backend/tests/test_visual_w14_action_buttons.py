"""多入口操作共用 read 的历史与恢复，独立核验拒绝后的最近成功结果。"""
import asyncio

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_deque_open import suites
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_open_representatives import DEQUE, TREE


def source_page(code, actions):
    buttons = "".join(f'<button id="do_{op}" data-trace="{op}">{label}</button>'
                      for op, label in actions.items())
    source = """@playTrace:read
<input id="arg" maxlength="24" aria-label="参数">操作区
<button id="back">回退</button><button id="reset">复位</button><pre id="view"></pre>
<script>
算法
initial.reason=''
function read(op){
  const args=document.querySelector('#arg').value
  return [op,args].join(' ').trim()
}
function applyInput(s,input){
  s.reason=change(s,...input.split(' '))||''
  return s
}
function render(s){
  document.querySelector('#view').textContent=JSON.stringify(s)
  document.querySelector('#arg').value=(s.inputs.at(-1)||'').split(' ').slice(1).join(' ')
}
</script>""".replace("操作区", buttons).replace("算法", code)
    return source


def page(code, actions):
    source = source_page(code, actions)
    html = pipeline.bundle_trace(source)
    assert source != html and pipeline.bundle_trace(html) == html
    pipeline.check_html(html)
    return html


def click(key, **expected):
    return dict(action="click", selector="#" + key, expected=expected)


def fill(value):
    return dict(action="fill", selector="#arg", value=value)


def run(monkeypatch, html, cases):
    _install_real_browser_bridge(monkeypatch)
    rows = asyncio.run(pipeline.inspect_browser(html, pipeline.freeze_cases([], cases).cases))
    assert len(rows) == 4 * len(cases)
    return rows


@pytest.mark.parametrize("faulty", [False, True])
def test_deque_buttons(monkeypatch, faulty):
    code = DEQUE
    if faulty:
        code = code.replace("if(!s.size)return 'empty_removal_rejected'",
                            "if(!s.size){s.last_result=null;return 'empty_removal_rejected'}")
    html = page(code, dict(push_front="队首插入", push_rear="队尾插入", pop_front="队首删除",
                           pop_rear="队尾删除", peek_front="查看队首", peek_rear="查看队尾"))
    cases, _ = suites()
    for case in cases:
        for step in case["steps"]:
            op = step["selector"].removeprefix("#w14_")
            step["selector"] = "#arg" if step["action"] == "fill" else "#do_" + op
            if op == "reset":
                step["selector"] = "#reset"
    cases[0]["restoreAfter"] = 2
    cases[1]["expected"]["reason"] = "capacity_full"
    cases[2]["steps"][2]["expected"]["reason"] = "empty_removal_rejected"
    steps = [click("do_peek_rear", last_result="C"), fill("A"),
             click("do_push_front", items=["A","B","C"], last_result="C"),
             click("back", items=["B","C"], last_result="C"), fill("X"),
             click("do_push_rear", items=["B","C","X"], last_result="C", index=2,
                   inputs=["peek_rear", "push_rear X"])]
    cases.append(dict(name="回退换端", steps=steps, restoreAfter=3, expected=steps[-1]["expected"]))
    for row in run(monkeypatch, html, cases):
        if faulty and row["name"] == "deque_empty_removal_and_reset":
            assert not row["ok"]
            assert [(m["index"], m["key"]) for m in row["mismatches"]] == [(3, "last_result")]
        else:
            assert row["ok"] and row["matched"], (row["name"], row["mismatches"])


def test_tree_buttons(monkeypatch):
    html = page(TREE, dict(insert_child="插入子节点", delete_leaf="删除叶子"))
    steps = [fill("D left E"), click("do_insert_child", preorder=list("ABDEC"), node_count=5),
             fill("E"), click("do_delete_leaf", preorder=list("ABDC"), last_deleted="E"),
             click("back", preorder=list("ABDEC"), last_deleted=None, index=1),
             fill("B"), click("do_delete_leaf", reason="non_leaf_delete_rejected",
                              preorder=list("ABDEC"), node_count=5, last_deleted=None),
             click("reset", preorder=list("ABDC"), index=0, inputs=[])]
    cases = [dict(name="插入删除后拒绝非叶", steps=steps, restoreAfter=4, expected=steps[-1]["expected"])]
    for row in run(monkeypatch, html, cases):
        assert row["ok"] and row["matched"], row["mismatches"]
