"""W14-BP：同总权不同选边。复用浏览器逐步断言，不依赖并查集的具体合并方向。"""
import asyncio
import json
from itertools import combinations

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_holdout_acceptance import _edges_have_cycle
from test_visual_w14_holdout_browser_e2e import graph_page


BASE = ("A-C", "C-D", "B-C", "A-B", "B-D")
SWAP = ("A-C", "C-D", "A-B", "B-C", "B-D")


def reference(order):
    # 独立穷举每个前缀的最大无环子集，再取最小权。两题边权互异，最优解唯一。
    weights = {edge: i for i, edge in enumerate(order, 1)}
    frames = []
    for i, edge in enumerate(order, 1):
        candidates = (group for size in range(4) for group in combinations(order[:i], size)
                      if not _edges_have_cycle(group))
        selected = min(candidates, key=lambda group: (-len(group), sum(weights[e] for e in group)))
        frames.append(dict(selected=list(selected), total=sum(weights[e] for e in selected),
                           considered=edge, result="selected" if edge in selected else "skipped"))
    return frames


def fragment(order, stale, reverse=False):
    # 两实现共享原图。正确实现按输入取边，反例始终查旧表。两者的运行时输入历史相同。
    commands = [f"{edge}={i}" for i, edge in enumerate(order, 1)]
    original = "、".join(f"{edge}={i}" for i, edge in enumerate(BASE, 1))
    code = """
const fixedInputs = 指令
function applyInput(previous, input) {
  const [edge, value] = input.split('=')
  const event = calculate(previous, previous.count, {edge, weight:Number(value)})
  return {...event.state, count:previous.count+1, considered:event.args.edge, result:event.result}
}
function render(state) {
  display({state, result:state.result, args:state.count ? {edge:state.considered, weight:state.count} : null})
}
""".replace("指令", json.dumps(commands))
    body = graph_page(original, code, False, history=False)
    assert body.count(original) == 1
    body = body.replace(original, "、".join(commands)).replace(
        "const initial = {events:[{op:'init',state:{links,selected:[],total:0}}]}",
        "const initial = {links,selected:[],total:0,count:0,considered:'',result:''}")
    if not stale:
        body = body.replace("previous, index) {\n  const args = edges[index]", "previous, index, args) {")
    if reverse:
        body = body.replace("state.links[a] = b", "state.links[b] = a")
    return '@playTrace:fixedInputs\n<button id="runAll">完成</button>' + body, commands


@pytest.mark.parametrize("order,stale,reverse", [
    (BASE, True, False), (SWAP, False, False), (SWAP, False, True), (SWAP, True, False),
], ids=["旧表原题", "按换参选边", "等价反向合并", "换参仍读旧表"])
def test_same_weight_different_tree(monkeypatch, order, stale, reverse):
    source, commands = fragment(order, stale, reverse)
    html = pipeline.bundle_trace(source)
    pipeline.check_html(html)
    frames = reference(order)
    assert frames[-1]["total"] == 6
    assert reference(BASE)[-1]["selected"] != reference(SWAP)[-1]["selected"]

    def case(name, detailed):
        steps = []
        for i, frame in enumerate(frames, 1):
            expected = dict(index=i, inputs=commands[:i], done=i == len(commands), total=frame["total"])
            if detailed:
                expected.update(frame)
            steps.append(dict(action="click", selector="#next", expected=expected))
        return dict(name=name, steps=steps, restoreAfter=3, expected=steps[-1]["expected"])

    cases = [case("只核对历史与累计权重", False), case("同时核对边与取舍", True)]
    _install_real_browser_bridge(monkeypatch)
    rows = asyncio.run(pipeline.isolated_report(dict(html=html, cases=cases)))
    assert len(rows) == 8
    wrong = stale and order == SWAP
    for width in (360, 390, 768, 960):
        light, strict = [next(r for r in rows if r["width"] == width and r["name"] == c["name"])
                         for c in cases]
        assert light["ok"] and light["matched"]
        assert strict["domChanged"] and strict["stateChanged"]
        assert strict["ok"] == strict["matched"] == (not wrong)
        visible = " → ".join(reference(BASE if wrong else order)[-1]["selected"])
        assert visible in strict["layout"]["text"]
        if wrong:
            # 第三步已错，重载后第四步仍检查错误的边；权值、步号、输入均无法揭露它。
            assert {(m["index"], m["key"]) for m in strict["mismatches"]} == {
                (3, "selected"), (3, "considered"), (4, "selected"), (4, "considered")}
