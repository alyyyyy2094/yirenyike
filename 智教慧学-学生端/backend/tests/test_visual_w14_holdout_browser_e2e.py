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
<p id="view"></p>记录区域
<script>
const size = 容量
const commands = 操作序列
const initial = {events:[{op:'init',state:{tree:Array(size).fill(0)}}]}
function calculate(previous, index, command = commands[index]) {
  if (!command) return
  const [op,a,b] = command
  const tree = previous.tree.slice()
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
  return {op,args,state,result:'ok'}
}
function display(event) {
  const state = event.state
  document.querySelector('#view').textContent = '树节点值 ' + state.tree.join(' ') +
    (state.affected ? '，更新节点 ' + state.affected.join(' → ') :
      state.range_sum !== undefined ? '，区间和 ' + state.range_sum : '')
}
"""

# 历史对照页保留可见记录。单步观测页仅复用算法与教学显示，不生成记录区。
HISTORY = """
function advance({events}, input) {
  if (input !== String(events.length - 1)) return
  const next = calculate(events.at(-1).state, events.length - 1)
  if (next) return {events:[...events,next]}
}
function render({events}) {
  display(events.at(-1))
  document.querySelector('#log').textContent = JSON.stringify(记录内容)
}
"""


def assemble(page, interaction, history, *, graph=False):
    if history:
        label = "当前操作" if graph else "操作记录"
        log = f'<strong>{label}</strong><div id="log" style="overflow-wrap:anywhere"></div>'
        page = page.replace("记录区域", log) + HISTORY.replace("记录内容", "events.at(-1)" if graph else "events")
    else:
        page = page.replace("记录区域", "")
    return page + interaction + "</script>"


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


def fixed_page(prompt, interaction, faulty, *, history=True):
    size = re.search(r"容量 (\d+)", prompt).group(1)
    commands = [["add", int(i), int(d)] for i, d in re.findall(r"add\((\d+),(\d+)\)", prompt)]
    left, right = re.search(r"区间 \[(\d+),(\d+)\]", prompt).groups()
    commands.append(["range_sum", int(left), int(right)])
    page = PAGE.replace("容量", size).replace("操作序列", json.dumps(commands))
    if faulty:
        page = page.replace("i<=size", "i<size")
    return assemble(page.replace("题面", escape(prompt)), interaction, history)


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


KRUSKAL = "holdout_kruskal_specified_28"
GRAPH_PAGE = """
<h3>Kruskal 最小生成树</h3><p>题面</p>
<button id="next">下一条边</button> <button id="back">回退</button>
<button id="reset">复位</button>
<p id="decision"></p><p id="forest"></p><p id="sets"></p>
记录区域
<script>
const edges = 边表.sort((a,b) => a.weight-b.weight)
const vertices = new Set(edges.flatMap(item => item.edge.split('-')))
const links = Object.fromEntries([...vertices].map(v => [v,v]))
const initial = {events:[{op:'init',state:{links,selected:[],total:0}}]}
function calculate(previous, index) {
  const args = edges[index]
  if (!args) return
  const state = structuredClone(previous)
  const [u,v] = args.edge.split('-')
  function root(x) {
    while (state.links[x] !== x) x = state.links[x]
    return x
  }
  const a = root(u), b = root(v)
  const take = a !== b
  if (take) {
    state.links[a] = b
    state.selected.push(args.edge)
    state.total += args.weight
  }
  const result = take ? 'selected' : 'skipped'
  return {op:'consider',args,state,result}
}
function display(event) {
  const {links,selected,total} = event.state
  document.querySelector('#decision').textContent = event.args ?
    event.args.edge + ' 权重 ' + event.args.weight +
    (event.result === 'selected' ? '，连接两个分量，选入' : '，形成环，跳过') : '按权重从小到大检查边'
  document.querySelector('#forest').textContent = '已选边 ' + selected.join(' → ') + '，总权重 ' + total
  document.querySelector('#sets').textContent = '并查集父节点 ' +
    Object.entries(links).map(([v,p]) => v+'→'+p).join('  ')
}
"""


def graph_page(prompt, interaction, faulty, *, history=True):
    edges = [dict(edge=edge, weight=int(weight))
             for edge, weight in re.findall(r"([A-Z]-[A-Z])=(\d+)", prompt)]
    page = GRAPH_PAGE.replace("题面", escape(prompt)).replace("边表", json.dumps(edges))
    if faulty:
        # 只比较直接父节点，深度大于一时会错误接受环边。
        page = page.replace("a !== b", "state.links[u] !== state.links[v]")
    return assemble(page, interaction, history, graph=True)


DECLARED = """
const fixedInputs = ['甲','乙','丙','丁','戊']
function applyInput(s, input) {
  return advance(s, String(fixedInputs.indexOf(input)))
}
"""


@pytest.mark.parametrize("interaction", [MANUAL, TRACE, DECLARED], ids=["A", "C", "声明"])
@pytest.mark.parametrize("faulty", [False, True], ids=["正常", "误选环边"])
def test_kruskal_browser(monkeypatch, interaction, faulty):
    fragment = graph_page(**build_model_input(KRUSKAL), interaction=interaction, faulty=faulty)
    if interaction == DECLARED:
        fragment = '@playTrace:fixedInputs\n<button id="runAll">完成</button>' + fragment
    page = pipeline.bundle_trace(fragment)
    assert ("function playTrace(" in page) == (interaction != MANUAL)
    pipeline.check_html(page)
    _install_real_browser_bridge(monkeypatch)
    # 整段记录超出检查器截断长度。每个前缀独立运行，直接读取当前事件。
    path = [1, 2, 3, 4, 5]
    cases = [scenario("初态", [1, 0])]
    cases.extend(scenario(str(i), path[:i]) for i in path)
    cases.extend([
        scenario("重载", path[:4], 4),
        scenario("回退", path[:4] + [3], 4),
        scenario("重做", path[:4] + [3, 4, 5], 4),
    ])
    # 每次独立执行三个场景，避免九场景四视口共用一次浏览器超时额度。
    rows = []
    for start in range(0, len(cases), 3):
        rows.extend(asyncio.run(pipeline.inspect_browser(page, cases[start:start + 3])))
    assert len(rows) == 36
    for width in (360, 390, 768, 960):
        observed = {}
        for row in rows:
            if row["width"] != width:
                continue
            assert row["ok"] and row["domChanged"] and row["stateChanged"], row
            observed[row["name"]] = json.loads(row["layout"]["text"].split("当前操作")[-1])
        events = [observed["初态"], *(observed[str(i)] for i in path)]
        assert observed["重载"] == events[4]
        assert observed["回退"] == events[3]
        assert observed["重做"] == events[5]
        for event in events:
            event["state"]["parent"] = event["state"].pop("links")
        violations = verify_trajectory(KRUSKAL, {"events": events})
        if faulty:
            assert "kruskal_cycle_selected:step=4" in violations
            assert "kruskal_selection_rule_violated:step=4" in violations
            assert "kruskal_spanning_tree_invalid" in violations
            assert "kruskal_mst_not_minimal" in violations
        else:
            assert not violations, violations
    print(f"交互字节={len(interaction.encode())} 页面字节={len(fragment.encode())} 装配后={len(page.encode())} 行数={len(rows)}")
