"""W14-AM：只把公开题面交给固定页面，独立裁判读取 Chrome 的可见记录。"""
import asyncio
import json
import re
from html import escape

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_holdout_acceptance import build_model_input, verify_trajectory

QUESTION = "holdout_fenwick_specified_25"

# 两组共享页面算法。逐次更新树节点，查询用两个前缀和之差。
PAGE = """
<h3>树状数组</h3><p>题面</p>
<button id="next">下一步</button> <button id="back">回退</button>
<button id="reset">复位</button>
<p id="view"></p><strong>操作记录</strong>
<div id="log" style="overflow-wrap:anywhere"></div>
<script>
const size = 容量
const commands = 操作序列
const initial = {events:[{op:'init',state:{tree:Array(size).fill(0)}}]}
function advance({events}, input) {
  const command = commands[events.length - 1]
  if (!command || input !== String(events.length - 1)) return
  const [op,a,b] = command
  const tree = events.at(-1).state.tree.slice()
  const state = {tree}
  let args
  if (op === 'add') {
    args = {index:a,delta:b}
    state.affected = []
    for (let i=a; i<=size; i+=i&-i) {
      tree[i-1] += b
      state.affected.push(i)
    }
  } else {
    args = {left:a,right:b}
    function prefix(i) {
      let sum = 0
      while (i>0) { sum += tree[i-1]; i -= i&-i }
      return sum
    }
    state.range_sum = prefix(b) - prefix(a-1)
  }
  return {events:[...events,{op,args,state,result:'ok'}]}
}
function render({events}) {
  const state = events.at(-1).state
  document.querySelector('#view').textContent = '树节点值 ' + state.tree.join(' ') +
    (state.affected ? '，更新节点 ' + state.affected.join(' → ') :
      state.range_sum !== undefined ? '，区间和 ' + state.range_sum : '')
  document.querySelector('#log').textContent = JSON.stringify(events)
}
"""

MANUAL = """
let historyFrames = [initial]
function show() {
  const current = historyFrames.at(-1)
  render(current)
  LearningUI.stateChanged({...current,index:historyFrames.length-1})
}
document.querySelector('#next').onclick = () => {
  const next = advance(historyFrames.at(-1), String(historyFrames.length-1))
  if (next) { historyFrames.push(next); show() }
}
document.querySelector('#back').onclick = () => {
  if (historyFrames.length>1) historyFrames.pop()
  show()
}
document.querySelector('#reset').onclick = () => { historyFrames = [initial]; show() }
LearningUI.on('restore', ({events}) => {
  historyFrames = events.map((_,i) => ({events:events.slice(0,i+1)}))
  show()
})
show()
"""

TRACE = """
let cursor = 0</script><script>
playTrace({
  initial,
  read: () => String(cursor),
  applyInput: advance
}, state => { cursor = state.index; render(state) })
"""


def fixed_page(prompt, interaction, faulty):
    size = re.search(r"容量 (\d+)", prompt).group(1)
    commands = [["add", int(i), int(d)] for i, d in re.findall(r"add\((\d+),(\d+)\)", prompt)]
    left, right = re.search(r"区间 \[(\d+),(\d+)\]", prompt).groups()
    commands.append(["range_sum", int(left), int(right)])
    page = PAGE.replace("容量", size).replace("操作序列", json.dumps(commands))
    if faulty:
        page = page.replace("i<=size", "i<size")
    return page.replace("题面", escape(prompt)) + interaction + "</script>"


def scenario(name, indices, restore=None):
    steps = []
    previous = 0
    for index in indices:
        selector = "#next" if index > previous else "#back"
        steps.append(dict(action="click", selector=selector, expected={"index": index}))
        previous = index
    return dict(name=name, steps=steps, expected={"index": previous}, restoreAfter=restore)


@pytest.mark.parametrize("interaction", [MANUAL, TRACE], ids=["A", "C"])
@pytest.mark.parametrize("faulty", [False, True], ids=["正常", "漏更新末节点"])
def test_fenwick_browser(monkeypatch, interaction, faulty):
    fragment = fixed_page(**build_model_input(QUESTION), interaction=interaction, faulty=faulty)
    page = pipeline.bundle_trace(fragment)
    assert ("function playTrace(" in page) == (interaction == TRACE)
    pipeline.check_html(page)
    _install_real_browser_bridge(monkeypatch)
    cases = [
        scenario("完整", [1, 2, 3, 4]),
        scenario("重载", [1, 2, 3], 3),
        scenario("回退", [1, 2, 3, 2], 3),
        scenario("重做", [1, 2, 3, 2, 3, 4], 3),
    ]
    rows = asyncio.run(pipeline.isolated_report({"html": page, "cases": cases}))
    assert len(rows) == 16
    for width in (360, 390, 768, 960):
        observed = {}
        for row in rows:
            if row["width"] != width:
                continue
            assert row["ok"] and row["domChanged"] and row["stateChanged"], row
            observed[row["name"]] = json.loads(row["layout"]["text"].split("操作记录")[-1])
            if width == 960 and row["name"] == "完整":
                snapshots = [json.loads(item["snapshot"]) for item in row["trace"]]
                assert len(snapshots) == 5
                for i, snapshot in enumerate(snapshots):
                    assert snapshot["events"] == observed["完整"][:i+1]
        events = observed["完整"]
        assert len(events) == 5
        assert observed["重载"] == events[:4]
        assert observed["回退"] == events[:3]
        assert observed["重做"] == events
        violations = verify_trajectory(QUESTION, {"events": events})
        if faulty:
            assert "fenwick_update_path_mismatch:step=1" in violations
            assert "fenwick_tree_invariant_violated:step=1" in violations
            assert "fenwick_range_sum_mismatch:step=4" not in violations
        else:
            assert not violations, violations
    print(f"交互字节={len(interaction.encode())} 页面字节={len(fragment.encode())} 装配后={len(page.encode())} 行数={len(rows)}")
