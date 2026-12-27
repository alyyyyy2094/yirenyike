"""合成手写页，检查无效中间上报和被正确终态遮蔽的恢复故障。"""
import asyncio

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge

PAGE = """
<button id="step">下一步</button><output id="value"></output>
<script>
let n=0
function show(s){
  n=s.n
  document.querySelector('#value').textContent=String(n)
  LearningUI.stateChanged(s)
}
LearningUI.on('restore',s=>show(恢复))
document.querySelector('#step').onclick=()=>{
  故障
  show({n:n+1, items:[n+1]})
}
show({n:0,items:[]})
</script>"""


@pytest.mark.parametrize("fault", ["正常", "非有限数", "消息洪峰", "断点丢值"])
def test_host_contract(monkeypatch, fault):
    _install_real_browser_bridge(monkeypatch)
    check_host_contract(fault)


def check_host_contract(fault):
    inject = {"非有限数": "LearningUI.stateChanged({distance:Infinity})",
              "消息洪峰": "for(let i=0;i<130;i++)LearningUI.stateChanged({n})"}
    html = PAGE.replace("故障", inject.get(fault, "")).replace(
        "恢复", "{n:s.n,items:[]}" if fault == "断点丢值" else "s")
    case = dict(name="恢复后覆盖", steps=[dict(action="click", selector="#step", expected={}),
                                          dict(action="click", selector="#step")],
                expected=dict(n=2, items=[2]), restoreAfter=1, resumeOnly=True)
    rows = asyncio.run(pipeline.inspect_browser(html, [case]))
    assert sorted(row["width"] for row in rows) == [360, 390, 768, 960]
    if fault == "断点丢值":
        assert all(r["mismatches"] == [dict(index=1, error="恢复后快照不一致")] for r in rows)
    assert all(r["ok"] == (fault == "正常") for r in rows)
