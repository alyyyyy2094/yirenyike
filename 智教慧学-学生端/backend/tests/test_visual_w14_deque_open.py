"""双端队列开放交互与固定控件的同语义对照，不执行付费计划。"""
import asyncio
from copy import deepcopy

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import _deque_html, _install_real_browser_bridge, _raw_contract
from test_visual_w14_open_representatives import DEQUE, TOPICS
from test_visual_w14_process_score import with_intermediate_checks
from tools.visual_w14_minimal_loop import build_browser_cases


# 只在夹具中预先绑定交互和字段，不根据浏览器结果猜测答案。
PANEL = """@playTrace:read
<h3>双端队列 · 左首右尾（容量 4）</h3>
<label>值<input id="element" maxlength="8" value="A"></label>
<select id="choice">
<option value="push_front">队首插入</option><option value="push_rear">队尾插入</option>
<option value="pop_front">队首删除</option><option value="pop_rear">队尾删除</option>
<option value="peek_front">查看队首</option><option value="peek_rear">查看队尾</option>
</select>
<button id="next">执行</button><button id="back">回退</button><button id="reset">复位</button>
<output id="tip"></output><p id="line"></p>
<script>
算法
initial.notice=''
function read(){
  const op=document.querySelector('#choice').value
  return JSON.stringify([op,op.startsWith('push')?document.querySelector('#element').value:''])
}
function applyInput(s,input){
  const error=change(s,...JSON.parse(input))
  s.notice=error==='capacity_full'?'队满，拒绝插入':error?'队空，拒绝操作':'操作成功'
  return s
}
function render(s){
  document.querySelector('#tip').textContent=s.notice
  document.querySelector('#line').textContent='队首 '+s.items.join(' → ')+' 队尾，长度 '+s.size+'，最近结果 '+(s.last_result??'无')
}
</script>"""


def open_case(case):
    # 固定按钮改为先选择再提交。每条业务断言仍附着在提交动作上。
    result = deepcopy(case)
    steps = []
    for step in result["steps"]:
        key = step["selector"].removeprefix("#w14_")
        if step["action"] == "fill":
            step["selector"] = "#element"
        elif key == "reset":
            step["selector"] = "#reset"
        else:
            steps.append(dict(action="select", selector="#choice", value=key))
            step["selector"] = "#next"
        steps.append(step)
    result["steps"] = steps
    return result


def suites():
    topic = deepcopy(next(t for t in TOPICS if t["id"] == "deque_endpoints"))
    topic["semantic_cases"].append(dict(
        name="deque_distinct_ends", actions=[dict(action=op, args={}) for op in
                              ("peek_front", "pop_rear", "peek_rear", "reset")],
        expected=dict(items=["B", "C"], size=2, last_result=None), violations=[]))
    fixed = with_intermediate_checks(topic, build_browser_cases(topic, _raw_contract(topic)))
    assert fixed[-1]["steps"][1]["expected"] == dict(items=["B"], size=1, last_result="C")
    return fixed, [open_case(case) for case in fixed]


@pytest.mark.parametrize("opened", [False, True], ids=["固定控件", "选择操作"])
@pytest.mark.parametrize("faulty", [False, True], ids=["正确", "队尾误删队首"])
def test_endpoint_discrimination(monkeypatch, opened, faulty):
    fixed, alternate = suites()
    if opened:
        code = DEQUE.replace("const [kind,end]", "if(op==='pop_rear')op='pop_front';const [kind,end]") if faulty else DEQUE
        html = pipeline.bundle_trace(PANEL.replace("算法", code))
        assert "function playTrace(" in html and "w14_" not in html
        cases = alternate
    else:
        html = _deque_html()
        if faulty:
            html = html.replace("pop('rear')", "pop('front')")
        cases = fixed
    pipeline.check_html(html)
    _install_real_browser_bridge(monkeypatch)
    rows = asyncio.run(pipeline.inspect_browser(html, pipeline.freeze_cases([], cases).cases))
    assert len(rows) == 16
    for row in rows:
        if row["name"] == "deque_distinct_ends" and faulty:
            assert not row["ok"]
            index = 4 if opened else 2
            keys = {m["key"] for m in row["mismatches"] if m["index"] == index}
            assert {"items", "last_result"} <= keys
        else:
            assert row["ok"] and row["matched"], (row["name"], row["mismatches"])
        if opened and row["width"] == 960:
            feedback = [s["feedback"] for s in row["trace"]]
            if row["name"] == "deque_capacity_reject":
                assert "队满，拒绝插入" in feedback
            if row["name"] == "deque_empty_removal_and_reset":
                assert "队空，拒绝操作" in feedback


def test_same_prompt_distinct_contracts(monkeypatch):
    import json
    from types import SimpleNamespace
    from pydantic import SecretStr
    from test_visual_w14_fixed_browser_e2e import _build_payload, _expected_control_ids
    from test_visual_w14_open_pair import ROOT, ComposeCaptured, capture

    monkeypatch.syspath_prepend(str(ROOT / "agents/learning_agent"))
    from learning_agent.settings import ModelSettings
    from learning_agent.visual_apps import Request, run_app

    topic = next(t for t in TOPICS if t["id"] == "deque_endpoints")
    opened = asyncio.run(capture(monkeypatch, "c", topic["prompt"]))
    system, user = opened[-1][1]
    assert "@playTrace:read" in system["content"]
    assert "experiment_contract" not in user["content"]
    fixed = []

    async def post(self, path, payload, **kwargs):
        assert path.endswith("/compose")

        async def complete(messages, **options):
            fixed.append(messages)
            raise ComposeCaptured

        return await run_app(ModelSettings(api_key=SecretStr("offline")), "compose",
                             Request.model_validate(payload), transport=SimpleNamespace(complete=complete))

    monkeypatch.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", "c")
    monkeypatch.setattr(pipeline.PlanningClient, "_post", post)
    with pytest.raises(ValueError) as stopped:
        asyncio.run(pipeline.generate(_build_payload(topic)))
    assert isinstance(stopped.value.__cause__, ComposeCaptured)
    (fixed_system, fixed_user), = fixed
    assert "@playTrace:read" not in fixed_system["content"]
    data = json.loads(fixed_user["content"])
    assert data["instruction"] == json.loads(user["content"])["instruction"] == topic["prompt"]
    assert data["context"]["experiment_contract"]["topic_id"] == topic["id"]
    ids = _expected_control_ids(topic["spec"])
    assert len(ids) == 9
    for control in ids:
        assert "#" + control in fixed_user["content"]
        assert "#" + control not in user["content"]
