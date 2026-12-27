"""合成开放页面的独立序列补测。"""
import asyncio
from copy import deepcopy

import pytest

from app.services import visual_pipeline as pipeline
from app.services.visual_oracle import OracleConflict, freeze_cases
from tools.audits.visual_sequence_references import sequence_references
from tools.audits.visual_intermediate_coverage import audit_intermediate
from test_visual_reference_coverage import queue_fields, stack_fields, discovery_controls
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge, _STYLE


def sample(stack=False):
    push, pop = ("入栈", "出栈") if stack else ("入队", "出队")
    controls = discovery_controls(push_id="push", pop_id="pop", push_label=push, pop_label=pop)
    fields = stack_fields(item_kind="number") if stack else queue_fields()
    steps = []
    for value in ("1", "2", "3"):
        steps.extend([dict(action="fill", selector="#val", value=value),
                      dict(action="click", selector="#push", expected={"size": int(value)})])
    steps.extend([dict(action="click", selector="#pop"), dict(action="click", selector="#reset")])
    return dict(cases=[dict(name="数量与复位", steps=steps, expected={"items": [], "size": 0})],
                instruction="栈实验" if stack else "队列实验", slot={"state_schema": "custom.v1"},
                initial={"items": [], "size": 0}, controls=controls,
                snapshot_fields={k: fields[k] for k in ("items", "size")})


def test_conflict_and_unsupported():
    context = sample()
    step = context["cases"][0]["steps"][3]
    step["expected"]["items"] = [2, 1]
    with pytest.raises(OracleConflict):
        sequence_references(**context)
    assert step["expected"]["items"] == [2, 1]
    del step["expected"]["items"]
    step["selector"] = "#unknown"
    assert sequence_references(**context) == []


@pytest.mark.parametrize("stack", [False, True])
def test_independent_pop(monkeypatch, stack):
    context = sample(stack)
    controls = context["controls"]
    source = _STYLE + """
    <label>输入元素<input id="val" value="1"></label>
    <button id="push">添加</button><button id="pop">移除</button>
    <button id="reset">复位</button><pre id="view"></pre>
    <script>
    const values=[]
    function render(){
      document.querySelector('#view').textContent=JSON.stringify(values)
      LearningUI.stateChanged({items:values.slice(),size:values.length})
    }
    document.querySelector('#push').onclick=()=>{values.push(Number(document.querySelector('#val').value));render()}
    document.querySelector('#pop').onclick=()=>{values.REMOVE();render()}
    document.querySelector('#reset').onclick=()=>{values.length=0;render()}
    render()
    </script>"""
    source = source.replace("添加", controls[1]["label"]).replace("移除", controls[2]["label"])
    _install_real_browser_bridge(monkeypatch)
    for faulty in (False, True):
        html = source.replace("REMOVE", "pop" if stack != faulty else "shift")
        pipeline.check_html(html)
        discovery = asyncio.run(pipeline.inspect_browser(html, None))
        context.update(initial=discovery["initial"], controls=discovery["controls"])
        original = deepcopy(context)
        refs = sequence_references(**context)
        assert context == original and len(refs) == 1
        assert refs[0]["steps"][6]["expected"]["items"] == ([1, 2] if stack else [2, 3])
        frozen = freeze_cases(refs, context["cases"])
        report = audit_intermediate(frozen, context["snapshot_fields"], field="items")
        assert report["prefixes"] == report["sources"]["reference"] == 4
        rows = asyncio.run(pipeline.inspect_browser(html, frozen.cases))
        assert len(rows) == 8
        for row in rows:
            if faulty and row["name"] == refs[0]["name"]:
                assert not row["ok"]
                assert [(m["index"], m["key"]) for m in row["mismatches"]] == [(7, "items")]
            else:
                assert row["ok"] and row["matched"], row.get("mismatches")


def test_skip_existing_and_restore_evidence():
    context = sample()
    case = context["cases"][0]
    case["steps"][1]["expected"]["items"] = [1]
    refs = sequence_references(**context)
    assert "expected" not in refs[0]["steps"][1]
    assert case["steps"][1]["expected"] == {"size": 1, "items": [1]}
    context["cases"] = refs + [case]
    assert sequence_references(**context) == []
    case["restoreAfter"] = 2
    context["cases"] = [case]
    assert sequence_references(**context) == []
