"""W14-AG 并行任务 A：固定规格 C 路精简生成管线与真实本地 Chrome 端到端零付费验证。

证据分层（测试内显式区分，不互相冒充）：
- 真实浏览器：经 frontend/tools/visual-check.mjs 在本地无头 Chrome（playwright
  channel=chrome）四视口实际执行合成页面，产出真实截图摘要、布局测量、轨迹与诊断。
- 固定模型替身：monkeypatch PlanningClient._post 返回完全合成的教学页面与固定审查结果；
  真实模型调用、网络、业务数据库、密钥与隔离容器均为 0，tokens 仅为替身合成占位。
- 模拟依赖：仅把需要 Docker 隔离容器的 isolated_report 传输层桥接到本地已有真实浏览器
  工具；check_html、browser_rows、确定性用例、覆盖审计、W14 仲裁、冻结与回归包仍由真实管线执行，
  桥接内不伪造任何浏览器观测行。
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.core.config import settings
from app.services import visual_experiment_contract as exp_contract
from app.services import visual_experiment_routes as routes
from app.services import visual_pipeline as pipeline
from app.services import visual_spec_cases as spec_cases
from app.services import visual_teaching_spec as teaching_spec
from app.services import visual_w14_contracts as contracts

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
FIXTURES = Path(__file__).resolve().parents[1] / "tools" / "fixtures" / "w14"
VIEWPORTS = (960, 360, 390, 768)
_HEX64 = re.compile(r"^[a-f0-9]{64}$")

_STYLE = """<style>
body{margin:0;padding:10px;font:13px/1.4 system-ui}
button{min-height:32px;margin:2px;padding:4px 8px;cursor:pointer;border:1px solid #777;border-radius:4px;background:#f3f3f3;color:#111}
input{min-height:32px;width:64px;padding:2px 4px;border:1px solid #777;border-radius:4px;background:#fff;color:#111}
.row{display:flex;flex-wrap:wrap;gap:4px;align-items:center;max-width:100%}
#view{display:flex;flex-wrap:wrap;gap:4px;margin:6px 0;max-width:100%}
.cell{min-width:30px;min-height:28px;display:grid;place-items:center;border:1px solid #777;border-radius:4px;padding:2px 3px;font-size:12px}
#status{display:block;margin-top:4px;white-space:pre-wrap;overflow-wrap:anywhere;max-width:100%;font-size:12px}
</style>"""


def _load_topics():
    topics = {}
    for name in ("representative_topics.json", "extension_topics.json"):
        data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        for topic in data["topics"]:
            topics[topic["id"]] = topic
    return topics


def _deque_html():
    return _STYLE + """
<h3>双端队列</h3>
<div class="row">
  <label>队首入 <input id="w14_push_front_value" value="X"></label>
  <button id="w14_push_front">push_front</button>
  <label>队尾入 <input id="w14_push_rear_value" value="Y"></label>
  <button id="w14_push_rear">push_rear</button>
</div>
<div class="row">
  <button id="w14_pop_front">pop_front</button>
  <button id="w14_pop_rear">pop_rear</button>
  <button id="w14_peek_front">peek_front</button>
  <button id="w14_peek_rear">peek_rear</button>
  <button id="w14_reset">reset</button>
</div>
<div id="view"></div>
<output id="status" role="status"></output>
<script>
  const CAP = 4
  let items, lastResult, feedback
  function reset(){ items = ['B', 'C']; lastResult = null; feedback = 'ready' }
  function render(){
    const view = document.querySelector('#view')
    view.replaceChildren(...items.map(value => {
      const cell = document.createElement('span')
      cell.className = 'cell'
      cell.textContent = String(value)
      return cell
    }))
    document.querySelector('#status').textContent =
      'items=' + JSON.stringify(items) + ' size=' + items.length +
      ' last=' + JSON.stringify(lastResult) + ' feedback=' + feedback
    LearningUI.stateChanged({ items: items.slice(), size: items.length, last_result: lastResult })
  }
  function push(side){
    const input = document.querySelector(side === 'front' ? '#w14_push_front_value' : '#w14_push_rear_value')
    const value = input.value.trim()
    if(!value){ feedback = 'rejected:invalid_value'; render(); return }
    if(items.length >= CAP){ feedback = 'rejected:capacity_full'; render(); return }
    if(side === 'front') items.unshift(value); else items.push(value)
    feedback = 'ok:push_' + side
    render()
  }
  function pop(side){
    if(!items.length){ feedback = 'rejected:empty_removal_rejected'; render(); return }
    lastResult = side === 'front' ? items.shift() : items.pop()
    feedback = 'ok:pop_' + side
    render()
  }
  function peek(side){
    if(!items.length){ feedback = 'rejected:empty_removal_rejected'; render(); return }
    lastResult = side === 'front' ? items[0] : items[items.length - 1]
    feedback = 'ok:peek_' + side
    render()
  }
  document.querySelector('#w14_push_front').addEventListener('click', () => push('front'))
  document.querySelector('#w14_push_rear').addEventListener('click', () => push('rear'))
  document.querySelector('#w14_pop_front').addEventListener('click', () => pop('front'))
  document.querySelector('#w14_pop_rear').addEventListener('click', () => pop('rear'))
  document.querySelector('#w14_peek_front').addEventListener('click', () => peek('front'))
  document.querySelector('#w14_peek_rear').addEventListener('click', () => peek('rear'))
  document.querySelector('#w14_reset').addEventListener('click', () => { reset(); render() })
  reset()
  render()
</script>
"""


def _recursion_html():
    return _STYLE + """
<h3>递归调用返回</h3>
<div class="row">
  <label>初值 <input id="w14_reset_value" value="3"></label>
  <button id="w14_advance">advance</button>
  <button id="w14_reset">reset</button>
</div>
<div id="view"></div>
<output id="status" role="status"></output>
<script>
  const START = 3, BASE = 0, STEP = -1, MINV = 0, MAXV = 6, MAX_DEPTH = 8
  let model, feedback
  function initial(value){
    return { input_value: value, call_stack: [], current: null, phase: 'idle',
      last_return: null, last_return_from: null, finished: false }
  }
  function reset(){ model = initial(START); feedback = 'ready' }
  function render(){
    const view = document.querySelector('#view')
    view.replaceChildren(...model.call_stack.map(frame => {
      const cell = document.createElement('span')
      cell.className = 'cell'
      cell.textContent = String(frame)
      return cell
    }))
    document.querySelector('#status').textContent =
      'stack=' + JSON.stringify(model.call_stack) + ' current=' + JSON.stringify(model.current) +
      ' phase=' + model.phase + ' last=' + JSON.stringify(model.last_return) +
      ' from=' + JSON.stringify(model.last_return_from) + ' finished=' + model.finished +
      ' input=' + model.input_value + ' feedback=' + feedback
    LearningUI.stateChanged({
      input_value: model.input_value, call_stack: model.call_stack.slice(),
      current: model.current, phase: model.phase, last_return: model.last_return,
      last_return_from: model.last_return_from, finished: model.finished,
      restored_value: model.input_value,
    })
  }
  function advance(){
    if(model.finished){ feedback = 'rejected:already_finished'; render(); return }
    const stack = model.call_stack.slice()
    const phase = model.phase
    if(phase === 'idle'){
      stack.push(model.input_value)
      if(stack.length > MAX_DEPTH){ feedback = 'rejected:depth_exceeded'; render(); return }
      const nextPhase = stack[stack.length - 1] === BASE ? 'base' : 'descending'
      model = Object.assign({}, model, { call_stack: stack, current: stack[stack.length - 1], phase: nextPhase })
    } else if(phase === 'descending'){
      const next = stack[stack.length - 1] + STEP
      stack.push(next)
      if(stack.length > MAX_DEPTH){ feedback = 'rejected:depth_exceeded'; render(); return }
      const nextPhase = next === BASE ? 'base' : 'descending'
      model = Object.assign({}, model, { call_stack: stack, current: next, phase: nextPhase })
    } else if(phase === 'base'){
      stack.pop()
      const done = stack.length === 0
      model = Object.assign({}, model, {
        call_stack: stack, current: stack.length ? stack[stack.length - 1] : null,
        last_return: BASE, last_return_from: BASE,
        phase: done ? 'done' : 'returning', finished: done,
      })
    } else if(phase === 'returning'){
      const frame = stack.pop()
      const returned = frame + model.last_return
      const done = stack.length === 0
      model = Object.assign({}, model, {
        call_stack: stack, current: stack.length ? stack[stack.length - 1] : null,
        last_return: returned, last_return_from: frame,
        phase: done ? 'done' : 'returning', finished: done,
      })
    } else {
      feedback = 'error'
      render()
      return
    }
    feedback = 'ok:advance'
    render()
  }
  function applyReset(){
    const raw = document.querySelector('#w14_reset_value').value.trim()
    let value = START
    if(raw !== ''){
      const next = Number(raw)
      if(!Number.isInteger(next)){ feedback = 'rejected:parameter_out_of_range'; render(); return }
      if(next < MINV || next > MAXV){ feedback = 'rejected:parameter_out_of_range'; render(); return }
      if(next - BASE + 1 > MAX_DEPTH){ feedback = 'rejected:depth_exceeded'; render(); return }
      value = next
    }
    model = initial(value)
    feedback = 'ok:reset'
    render()
  }
  document.querySelector('#w14_advance').addEventListener('click', advance)
  document.querySelector('#w14_reset').addEventListener('click', applyReset)
  reset()
  render()
</script>
"""


def _tree_html():
    return _STYLE + """
<h3>可编辑二叉树</h3>
<div class="row">
  <label>父 <input id="w14_insert_child_parent" value="B"></label>
  <label>侧 <input id="w14_insert_child_side" value="right"></label>
  <label>标签 <input id="w14_insert_child_label" value="X"></label>
  <button id="w14_insert_child">insert_child</button>
</div>
<div class="row">
  <label>删除标签 <input id="w14_delete_leaf_label" value="X"></label>
  <button id="w14_delete_leaf">delete_leaf</button>
  <button id="w14_reset">reset</button>
</div>
<div id="view"></div>
<output id="status" role="status"></output>
<script>
  const CAP = 8
  const INITIAL_NODES = {
    A: { left: 'B', right: 'C' },
    B: { left: 'D', right: null },
    C: { left: null, right: null },
    D: { left: null, right: null },
  }
  let root, nodes, lastDeleted, feedback
  function cloneNodes(source){
    const result = {}
    for(const [label, pair] of Object.entries(source)) result[label] = { left: pair.left, right: pair.right }
    return result
  }
  function reset(){
    root = 'A'
    nodes = cloneNodes(INITIAL_NODES)
    lastDeleted = null
    feedback = 'ready'
  }
  function traversals(){
    const pre = [], mid = [], post = []
    function walk(node){
      if(node === null || node === undefined) return
      const pair = nodes[node]
      if(!pair) return
      pre.push(node)
      walk(pair.left)
      mid.push(node)
      walk(pair.right)
      post.push(node)
    }
    walk(root)
    return { pre: pre, mid: mid, post: post }
  }
  function render(){
    const order = traversals()
    const view = document.querySelector('#view')
    view.replaceChildren(...Object.keys(nodes).sort().map(label => {
      const cell = document.createElement('span')
      cell.className = 'cell'
      const pair = nodes[label]
      cell.textContent = label + ':' + (pair.left === null ? '-' : pair.left) + '/' + (pair.right === null ? '-' : pair.right)
      return cell
    }))
    document.querySelector('#status').textContent =
      'root=' + root + ' count=' + Object.keys(nodes).length +
      ' pre=' + JSON.stringify(order.pre) + ' in=' + JSON.stringify(order.mid) +
      ' post=' + JSON.stringify(order.post) + ' deleted=' + JSON.stringify(lastDeleted) +
      ' feedback=' + feedback
    LearningUI.stateChanged({
      root: root, nodes: cloneNodes(nodes), node_count: Object.keys(nodes).length,
      preorder: order.pre, inorder: order.mid, postorder: order.post, last_deleted: lastDeleted,
    })
  }
  function insertChild(){
    const target = document.querySelector('#w14_insert_child_parent').value.trim()
    const side = document.querySelector('#w14_insert_child_side').value.trim()
    const label = document.querySelector('#w14_insert_child_label').value.trim()
    if(!(target in nodes)){ feedback = 'rejected:missing_parent'; render(); return }
    if(label in nodes){ feedback = 'rejected:duplicate_label'; render(); return }
    if(side !== 'left' && side !== 'right'){ feedback = 'rejected:invalid_side'; render(); return }
    if(nodes[target][side] !== null){ feedback = 'rejected:slot_occupied'; render(); return }
    if(Object.keys(nodes).length >= CAP){ feedback = 'rejected:node_limit_reached'; render(); return }
    nodes[target][side] = label
    nodes[label] = { left: null, right: null }
    feedback = 'ok:insert_child'
    render()
  }
  function deleteLeaf(){
    const label = document.querySelector('#w14_delete_leaf_label').value.trim()
    if(!(label in nodes)){ feedback = 'rejected:unknown_node'; render(); return }
    if(label === root){ feedback = 'rejected:delete_root_rejected'; render(); return }
    const pair = nodes[label]
    if(pair.left !== null || pair.right !== null){ feedback = 'rejected:non_leaf_delete_rejected'; render(); return }
    for(const [nodeLabel, nodePair] of Object.entries(nodes)){
      if(nodePair.left === label){ nodes[nodeLabel].left = null; break }
      if(nodePair.right === label){ nodes[nodeLabel].right = null; break }
    }
    delete nodes[label]
    lastDeleted = label
    feedback = 'ok:delete_leaf'
    render()
  }
  document.querySelector('#w14_insert_child').addEventListener('click', insertChild)
  document.querySelector('#w14_delete_leaf').addEventListener('click', deleteLeaf)
  document.querySelector('#w14_reset').addEventListener('click', () => { reset(); render() })
  reset()
  render()
</script>
"""


def _ring_html(*, buggy_wrap=False, revision="r0"):
    template = _STYLE + """
<h3>循环队列（容量 3）</h3>
<div class="row">
  <label>入队值 <input id="w14_push_rear_value" value="0"></label>
  <button id="w14_push_rear">push_rear</button>
  <button id="w14_pop_front">pop_front</button>
  <button id="w14_peek_front">peek_front</button>
  <button id="w14_reset">reset</button>
</div>
<div id="view"></div>
<output id="status" role="status"></output>
<script>
  /* rev __REV__ */
  const CAP = 3
  const COUNT_WRAP = __COUNT_WRAP__
  let slots, head, tail, count, wrapCount, lastResult, feedback
  function reset(){
    slots = [1, 2, null]
    head = 0
    tail = 2
    count = 2
    wrapCount = 0
    lastResult = null
    feedback = 'ready'
  }
  function ringItems(){
    const result = []
    for(let offset = 0; offset < count; offset++) result.push(slots[(head + offset) % CAP])
    return result
  }
  function render(){
    const items = ringItems()
    const view = document.querySelector('#view')
    view.replaceChildren(...slots.map((value, index) => {
      const cell = document.createElement('span')
      cell.className = 'cell'
      cell.textContent = index + ':' + (value === null ? '-' : value)
      return cell
    }))
    document.querySelector('#status').textContent =
      'items=' + JSON.stringify(items) + ' size=' + items.length +
      ' last=' + JSON.stringify(lastResult) + ' slots=' + JSON.stringify(slots) +
      ' head=' + head + ' tail=' + tail + ' count=' + count +
      ' wrap=' + wrapCount + ' feedback=' + feedback
    LearningUI.stateChanged({
      items: items, size: items.length, last_result: lastResult,
      slots: slots.slice(), head: head, tail: tail, count: count, wrap_count: wrapCount,
    })
  }
  function pushRear(){
    const value = Number(document.querySelector('#w14_push_rear_value').value.trim())
    if(!Number.isFinite(value)){ feedback = 'rejected:invalid_value'; render(); return }
    if(count >= CAP){ feedback = 'rejected:capacity_full'; render(); return }
    slots[tail] = value
    if(COUNT_WRAP && tail === CAP - 1) wrapCount += 1
    tail = (tail + 1) % CAP
    count += 1
    feedback = 'ok:push_rear'
    render()
  }
  function popFront(){
    if(count === 0){ feedback = 'rejected:empty_removal_rejected'; render(); return }
    const value = slots[head]
    slots[head] = null
    if(COUNT_WRAP && head === CAP - 1) wrapCount += 1
    head = (head + 1) % CAP
    count -= 1
    lastResult = value
    feedback = 'ok:pop_front'
    render()
  }
  function peekFront(){
    if(count === 0){ feedback = 'rejected:empty_removal_rejected'; render(); return }
    lastResult = slots[head]
    feedback = 'ok:peek_front'
    render()
  }
  document.querySelector('#w14_push_rear').addEventListener('click', pushRear)
  document.querySelector('#w14_pop_front').addEventListener('click', popFront)
  document.querySelector('#w14_peek_front').addEventListener('click', peekFront)
  document.querySelector('#w14_reset').addEventListener('click', () => { reset(); render() })
  reset()
  render()
</script>
"""
    return (
        template.replace("__REV__", revision)
        .replace("__COUNT_WRAP__", "false" if buggy_wrap else "true")
    )


def _sorting_html():
    return _STYLE + """
<h3>排序稳定性（选择排序）</h3>
<div class="row">
  <button id="w14_advance">advance</button>
  <button id="w14_reset">reset</button>
</div>
<div id="view"></div>
<output id="status" role="status"></output>
<script>
  const N = 3
  let keys, labels, passIndex, cursor, minIndex, done, compareCount, swapCount, lastAction, feedback
  function reset(){
    keys = [2, 2, 1]
    labels = ['a', 'b', 'c']
    passIndex = 0
    cursor = 1
    minIndex = 0
    done = false
    compareCount = 0
    swapCount = 0
    lastAction = 'init'
    feedback = 'ready'
  }
  function isSorted(){
    for(let index = 1; index < keys.length; index++) if(keys[index - 1] > keys[index]) return false
    return true
  }
  function render(){
    const view = document.querySelector('#view')
    view.replaceChildren(...keys.map((key, index) => {
      const cell = document.createElement('span')
      cell.className = 'cell'
      cell.textContent = key + ':' + labels[index]
      return cell
    }))
    document.querySelector('#status').textContent =
      'keys=' + JSON.stringify(keys) + ' labels=' + JSON.stringify(labels) +
      ' done=' + done + ' sorted=' + isSorted() + ' compare=' + compareCount +
      ' swap=' + swapCount + ' pass=' + passIndex + ' cursor=' + cursor +
      ' min=' + minIndex + ' last=' + lastAction + ' feedback=' + feedback
    LearningUI.stateChanged({
      keys: keys.slice(), labels: labels.slice(), size: N, algorithm: 'selection',
      done: done, is_sorted: isSorted(), compare_count: compareCount,
      swap_count: swapCount, last_action: lastAction, pass_index: passIndex,
      cursor: cursor, min_index: minIndex,
    })
  }
  function advance(){
    if(done){ feedback = 'rejected:already_finished'; render(); return }
    compareCount += 1
    if(keys[cursor] < keys[minIndex]) minIndex = cursor
    cursor += 1
    if(cursor >= N){
      if(minIndex !== passIndex){
        const key = keys[passIndex]; keys[passIndex] = keys[minIndex]; keys[minIndex] = key
        const label = labels[passIndex]; labels[passIndex] = labels[minIndex]; labels[minIndex] = label
        swapCount += 1
        lastAction = 'swap'
      } else {
        lastAction = 'commit'
      }
      passIndex += 1
      cursor = passIndex + 1
      minIndex = passIndex
      done = passIndex >= N - 1
    } else {
      lastAction = 'compare'
      done = false
    }
    feedback = 'ok:advance'
    render()
  }
  document.querySelector('#w14_advance').addEventListener('click', advance)
  document.querySelector('#w14_reset').addEventListener('click', () => { reset(); render() })
  reset()
  render()
</script>
"""


def _graph_html(traversal):
    template = _STYLE + """
<h3>图 __TRAVERSAL__ 遍历</h3>
<div class="row">
  <button id="w14_advance">advance</button>
  <button id="w14_reset">reset</button>
</div>
<div id="view"></div>
<output id="status" role="status"></output>
<script>
  const TRAVERSAL = '__TRAVERSAL__'
  const START = 'A'
  const ADJ = { A: ['B', 'C'], B: ['A', 'D'], C: ['A', 'D', 'E'], D: ['B', 'C', 'F'], E: ['C'], F: ['D'] }
  const ORDER = ['A', 'B', 'C', 'D', 'E', 'F']
  let frontier, visited, lastVisited, stepCount, done, feedback
  function reset(){
    frontier = [START]
    visited = []
    lastVisited = null
    stepCount = 0
    done = false
    feedback = 'ready'
  }
  function copyAdj(){
    const result = {}
    for(const label of ORDER) result[label] = ADJ[label].slice()
    return result
  }
  function render(){
    const view = document.querySelector('#view')
    view.replaceChildren(...ORDER.map(label => {
      const cell = document.createElement('span')
      cell.className = 'cell'
      cell.textContent = label
      return cell
    }))
    document.querySelector('#status').textContent =
      'frontier=' + JSON.stringify(frontier) + ' visited=' + JSON.stringify(visited) +
      ' last=' + JSON.stringify(lastVisited) + ' steps=' + stepCount +
      ' done=' + done + ' feedback=' + feedback
    LearningUI.stateChanged({
      adjacency: copyAdj(), traversal: TRAVERSAL, start: START, directed: false,
      frontier: frontier.slice(), visited: visited.slice(), last_visited: lastVisited,
      step_count: stepCount, done: done,
    })
  }
  function advance(){
    if(done){ feedback = 'rejected:already_finished'; render(); return }
    const vertex = TRAVERSAL === 'bfs' ? frontier.shift() : frontier.pop()
    visited.push(vertex)
    const undiscovered = ADJ[vertex].filter(label => !visited.includes(label) && !frontier.includes(label))
    if(TRAVERSAL === 'bfs'){
      for(const label of undiscovered) frontier.push(label)
    } else {
      for(let index = undiscovered.length - 1; index >= 0; index--) frontier.push(undiscovered[index])
    }
    lastVisited = vertex
    stepCount += 1
    done = frontier.length === 0
    feedback = 'ok:advance'
    render()
  }
  document.querySelector('#w14_advance').addEventListener('click', advance)
  document.querySelector('#w14_reset').addEventListener('click', () => { reset(); render() })
  reset()
  render()
</script>
"""
    return template.replace("__TRAVERSAL__", traversal)


TOPIC_BUILDERS = {
    "deque_endpoints": _deque_html,
    "recursion_call_return": _recursion_html,
    "editable_binary_tree": _tree_html,
    "circular_queue": lambda: _ring_html(buggy_wrap=False, revision="fixed"),
    "sorting_stability": _sorting_html,
    "graph_bfs": lambda: _graph_html("bfs"),
    "graph_dfs": lambda: _graph_html("dfs"),
}


def _snapshot_fields(spec):
    fields = {}
    for name, obs in spec["observables"].items():
        if obs["timing"] not in ("after_action", "terminal", "restore"):
            continue
        entry = {
            "kind": obs["kind"],
            "meaning": (obs.get("meaning") or f"{name} 可观察字段")[:160],
        }
        if "item_kind" in obs:
            entry["item_kind"] = obs["item_kind"]
        if "nullable" in obs:
            entry["nullable"] = obs["nullable"]
        fields[name] = entry
    return fields


def _raw_contract(topic):
    spec = topic["spec"]
    fields = _snapshot_fields(spec)
    names = [case["name"] for case in topic["semantic_cases"]]
    contract = {
        "schema": exp_contract.EXPERIMENT_CONTRACT_SCHEMA,
        "topic": topic["topic"],
        "topic_id": topic["id"],
        "spec_digest": contracts.teaching_spec_digest(spec),
        "snapshot_fields": fields,
        "initial_snapshot": {},
        "allowed_expected_fields": list(fields),
        "semantic_cases": [
            {"name": name, "description": f"合成语义用例 {name}"} for name in names
        ],
    }
    exp_contract.validate_experiment_contract(contract)
    return contract


def _build_payload(topic):
    return {
        "stu_id": 9101,
        "instruction": topic["prompt"],
        "source": {"kind": "workspace"},
        "mode": "explicit",
        "context": {
            "original": topic["prompt"],
            "experiment_contract": _raw_contract(topic),
            "experiment_control_protocol": spec_cases.CONTROL_PROTOCOL,
        },
        "experiment_spec": copy.deepcopy(topic["spec"]),
        "experiment_actions": copy.deepcopy(topic["preflight_actions"]),
        "experiment_semantic_cases": {
            case["name"]: {"actions": copy.deepcopy(case["actions"])}
            for case in topic["semantic_cases"]
        },
    }


def _expected_control_ids(spec):
    ids = set()
    for action in spec["actions"]:
        ids.add(f"w14_{action['name']}")
        for param in action["params"]:
            ids.add(f"w14_{action['name']}_{param['name']}")
    return ids


def _install_model_double(monkeypatch, topic, *, compose_html, repair_html=None):
    recorder = {
        "phases": [],
        "compose_calls": 0,
        "repair_calls": 0,
        "review_calls": 0,
        "compose_payloads": [],
        "repair_payloads": [],
        "review_payloads": [],
        "forbidden_phases": [],
    }

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        recorder["phases"].append(phase)
        if phase == "compose":
            recorder["compose_calls"] += 1
            recorder["compose_payloads"].append(copy.deepcopy(payload))
            html = compose_html(recorder["compose_calls"]) if callable(compose_html) else compose_html
        elif phase == "repair":
            recorder["repair_calls"] += 1
            recorder["repair_payloads"].append(copy.deepcopy(payload))
            if repair_html is None:
                raise AssertionError("固定规格首过路径不应调用 repair")
            html = repair_html(recorder["repair_calls"]) if callable(repair_html) else repair_html
        elif phase == "review":
            recorder["review_calls"] += 1
            recorder["review_payloads"].append(copy.deepcopy(payload))
            acceptance = payload["slot"]["acceptance"]
            checks = [
                {"id": item["id"], "status": "pass", "reason": "固定模型替身合成审查通过"}
                for item in acceptance
            ]
            return {
                "verdict": "pass",
                "checks": checks,
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }
        else:
            recorder["forbidden_phases"].append(phase)
            raise AssertionError(f"固定规格 C 路不应调用模型阶段 {phase}")
        contract = payload["context"]["experiment_contract"]
        return {
            "slot_id": payload["slot"]["id"],
            "title": contract.get("topic", topic["topic"]),
            "plan_hash": payload["plan_hash"],
            "state_schema": payload["slot"]["state_schema"],
            "runtime_version": "2",
            "html": html,
            "snapshot_fields": copy.deepcopy(contract["snapshot_fields"]),
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    return recorder


def _install_real_browser_bridge(monkeypatch):
    node = shutil.which("node")
    assert node, "需要本地 node 运行 frontend/tools/visual-check.mjs"
    check_script = FRONTEND / "tools" / "visual-check.mjs"
    assert check_script.is_file(), "缺少本地真实浏览器工具 visual-check.mjs"
    log = {"calls": []}

    async def bridge(request, *, reference=False):
        if reference:
            raise AssertionError("固定规格低风险路径不应调用 reference 隔离执行器")
        assert isinstance(request, dict) and isinstance(request.get("html"), str), "浏览器请求非法"
        cases = request.get("cases")
        assert isinstance(cases, list), "浏览器用例非法"
        entry = {
            "source": "direct_visual_check_stdout",
            "artifact_digest": pipeline.digest(request["html"]),
            "discover": bool(request.get("discover")),
            "cases": copy.deepcopy(cases),
            "case_count": len(cases),
            "engine": "local Chrome (playwright channel=chrome) via frontend/tools/visual-check.mjs",
        }
        try:
            proc = await asyncio.to_thread(
                subprocess.run,
                [node, "--experimental-strip-types", str(check_script)],
                input=json.dumps(request, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                cwd=str(FRONTEND),
                capture_output=True,
                timeout=115,  # subprocess 的超时单位是秒
                env=os.environ.copy(),
            )
        except subprocess.TimeoutExpired:
            raise TimeoutError("本地真实浏览器执行超时") from None
        if proc.returncode != 0:
            detail = (proc.stderr or b"").decode("utf-8", "replace")[-400:]
            raise pipeline.VerificationUnavailable(
                f"本地真实浏览器进程失败（code={proc.returncode}）：{detail}"
            )
        if not proc.stdout:
            raise pipeline.VerificationUnavailable("本地真实浏览器未返回观测")
        try:
            observations = json.loads(proc.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise pipeline.VerificationUnavailable("本地真实浏览器观测无法解析") from exc
        entry["raw_observations"] = observations
        log["calls"].append(entry)
        return observations

    monkeypatch.setattr(pipeline, "isolated_report", bridge)
    return log


def _assert_deterministic_cases(spec, topic, semantic_cases, bound_contract, cases):
    assert list(semantic_cases) == [item["name"] for item in bound_contract["semantic_cases"]]
    computed = spec_cases.spec_cases(spec, bound_contract, semantic_cases)
    assert computed == cases, "浏览器用例必须由固定规格确定性生成"
    assert spec_cases.spec_cases(spec, bound_contract, semantic_cases) == computed
    assert [case["name"] for case in cases] == list(semantic_cases)
    fixture_cases = {item["name"]: item for item in topic["semantic_cases"]}
    for case in cases:
        assert 1 <= len(case["steps"]) <= spec_cases.MAX_BROWSER_CASE_STEPS
        assert case["expected"]
        assert set(case["expected"]) <= set(bound_contract["allowed_expected_fields"])
        actions = semantic_cases[case["name"]]
        actions = actions["actions"] if isinstance(actions, dict) else actions
        trace = teaching_spec.evaluate_teaching_spec(spec, copy.deepcopy(actions))
        for key, value in case["expected"].items():
            assert key in trace["terminal_state"]
            assert trace["terminal_state"][key] == value
        for key, value in fixture_cases[case["name"]]["expected"].items():
            if key in case["expected"]:
                assert case["expected"][key] == value
        clicks = [step for step in case["steps"] if step["action"] == "click"]
        assert len(clicks) == len(actions)
        for click, row in zip(clicks[:-1], trace["steps"][:-1], strict=True):
            assert click["expected"] == {k: v for k, v in row["observables"].items()
                                         if k in bound_contract["allowed_expected_fields"]}
        for step in case["steps"]:
            assert step["action"] in ("click", "fill")
            assert step["selector"].startswith("#w14_")


def _assert_discover_evidence(observations, contract, spec):
    assert isinstance(observations, list) and len(observations) == 1
    row = observations[0]
    assert not row.get("error")
    controls = row.get("controls")
    assert isinstance(controls, list) and controls
    ids = {item["id"] for item in controls if isinstance(item.get("id"), str)}
    assert _expected_control_ids(spec) <= ids, "W14 控件协议控件应全部存在"
    assert all(item.get("disabled") is not True for item in controls)
    initial = row.get("initial")
    assert isinstance(initial, dict), "真实浏览器未读取到合法初态快照"
    expected_initial = teaching_spec.derive_initial_state(spec)
    for field in contract["snapshot_fields"]:
        assert field in initial, f"初态快照缺少字段 {field}"
        assert initial[field] == expected_initial[field], f"初态字段 {field} 与教学规格不一致"


def _assert_browser_rows(observations, cases):
    assert isinstance(observations, list)
    assert len(observations) == len(VIEWPORTS) * len(cases)
    for position, row in enumerate(observations):
        assert isinstance(row, dict)
        expected_width = VIEWPORTS[position // len(cases)]
        expected_case = cases[position % len(cases)]
        assert row.get("width") == expected_width
        assert row.get("name") == expected_case["name"]
        assert row.get("ok") is True, json.dumps(row.get("mismatches") or [], ensure_ascii=False)
        assert row.get("matched") is True
        assert row.get("mismatches") == []
        assert _HEX64.fullmatch(row.get("before", "")), "缺少真实执行前截图摘要"
        assert _HEX64.fullmatch(row.get("after", "")), "缺少真实执行后截图摘要"
        layout = row.get("layout")
        assert isinstance(layout, dict)
        assert layout.get("overflow") is False
        assert layout.get("obscured") == []
        assert layout.get("clipped") == []
        assert str(layout.get("text") or "").strip()
        assert row.get("domChanged") is True or row.get("stateChanged") is True
        assert "diagnostic" not in row and not row.get("diagnostics")
        if expected_width == 960 and expected_case["steps"]:
            assert isinstance(row.get("trace"), list) and row["trace"]


def _assert_first_pass_result(result, topic, contract, cases, preflight, recorder, events):
    assert isinstance(result, list) and len(result) == 1
    accepted = result[0]
    assert accepted["slot_id"] == "w14_slot"
    assert accepted["title"] == topic["topic"]
    verification = accepted["verification"]
    names = [case["name"] for case in cases]
    assert verification["scope"] == "limited"
    assert verification["tested"] == names
    acceptance = topic["spec"]["acceptance"]
    assert {item["id"] for item in verification["checks"]} == {item["id"] for item in acceptance}
    assert all(item["status"] == "pass" for item in verification["checks"])
    assert _HEX64.fullmatch(verification["digest"])
    assert len(verification["screenshots"]) == len(VIEWPORTS) * len(cases)
    assert all(_HEX64.fullmatch(value) for value in verification["screenshots"])
    oracle = verification["oracle"]
    assert oracle["case_count"] == len(cases)
    assert oracle["reference_count"] == 0
    assert oracle["basis"] == "observations_only"
    assert _HEX64.fullmatch(oracle["sha256"])
    assert verification["reference_coverage"]["status"] != "conflict"
    experiment = verification["w14_experiment"]
    assert experiment["spec_digest"] == preflight["spec_digest"]
    assert experiment["property_count"] == preflight["property_count"]
    assert experiment["all_hold"] is True
    assert experiment["arbitrations"] == []
    pack = accepted["_regression"]
    assert pack["schema"] == "visual.regression.v1"
    assert len(pack["cases"]) == len(cases)
    assert len(pack["history"]) == len(cases)
    assert all(entry["core"] is True for entry in pack["history"])
    assert pack["reference_count"] == 0
    assert _HEX64.fullmatch(pack["digest"])
    usage = verification["usage"]
    assert usage["calls"] == 2
    assert usage["repairs"] == 0
    assert usage["compose_calls"] == 1
    assert usage["review_calls"] == 1
    assert usage.get("plan_calls") is None and usage.get("tests_calls") is None
    assert usage.get("unknown_calls", 0) == 0
    assert usage["tokens"] == 30
    assert recorder["phases"] == ["compose", "review"]
    assert recorder["compose_calls"] == 1
    assert recorder["repair_calls"] == 0
    assert recorder["review_calls"] == 1
    assert not recorder["forbidden_phases"]
    assert len(events) == 1
    summary = events[0]["summary"]
    assert summary["failed"] == 0
    assert summary["runs"] == len(VIEWPORTS) * len(cases)
    assert summary["stop_reason"] is None
    assert len(events[0].get("runs") or []) == len(VIEWPORTS) * len(cases)


@pytest.mark.parametrize("topic_id", list(TOPIC_BUILDERS))
def test_fixed_spec_first_pass_in_real_chrome(topic_id, monkeypatch):
    topic = _load_topics()[topic_id]
    spec = topic["spec"]
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", "c")

    payload = _build_payload(topic)
    semantic_cases = payload["experiment_semantic_cases"]
    raw_contract = copy.deepcopy(payload["context"]["experiment_contract"])
    preflight, bound_contract = routes.prepare_c(
        spec, payload["experiment_actions"], raw_contract,
    )
    assert preflight["all_hold"] is True
    assert preflight["failed_codes"] == []
    expected_cases = spec_cases.spec_cases(spec, bound_contract, semantic_cases)

    bridge_log = _install_real_browser_bridge(monkeypatch)
    recorder = _install_model_double(
        monkeypatch, topic, compose_html=TOPIC_BUILDERS[topic_id](),
    )
    events = []

    async def capture(_slot_id, event):
        events.append(copy.deepcopy(event))

    payload["on_evidence"] = capture
    result = asyncio.run(pipeline.generate(payload))

    assert len(bridge_log["calls"]) == 2, "真实浏览器应执行一次发现与一次四视口用例运行"
    discover_call, run_call = bridge_log["calls"]
    assert discover_call["discover"] is True
    assert run_call["discover"] is False
    assert all(call["source"] == "direct_visual_check_stdout" for call in bridge_log["calls"])
    _assert_discover_evidence(discover_call["raw_observations"], bound_contract, spec)
    _assert_browser_rows(run_call["raw_observations"], expected_cases)
    _assert_deterministic_cases(
        spec, topic, semantic_cases, bound_contract, run_call["cases"],
    )
    _assert_first_pass_result(
        result, topic, bound_contract, expected_cases, preflight, recorder, events,
    )
    assert result[0]["artifact"]["html"] == TOPIC_BUILDERS[topic_id]()

    evidence = {
        "topic_id": topic_id,
        "real_browser": {
            "engine": run_call["engine"],
            "calls": len(bridge_log["calls"]),
            "rows": len(run_call["raw_observations"]),
            "passed_rows": sum(
                1 for row in run_call["raw_observations"] if row.get("ok") is True
            ),
            "widths": list(VIEWPORTS),
            "screenshot_hash_rows": sum(
                1 for row in run_call["raw_observations"]
                if _HEX64.fullmatch(row.get("after", ""))
            ),
        },
        "fixed_model_double": {
            "phases": recorder["phases"],
            "calls": len(recorder["phases"]),
            "tokens_synthetic": result[0]["verification"]["usage"]["tokens"],
        },
        "simulated_dependencies": {
            "faked_browser_rows": 0,
            "real_model_calls": 0,
            "network_calls": 0,
            "database_calls": 0,
            "container_calls": 0,
        },
    }
    print(json.dumps(evidence, ensure_ascii=False))


def test_fixed_spec_error_page_is_intercepted_and_repaired_in_real_chrome(monkeypatch):
    topic = _load_topics()["circular_queue"]
    spec = topic["spec"]
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", "c")

    payload = _build_payload(topic)
    semantic_cases = payload["experiment_semantic_cases"]
    raw_contract = copy.deepcopy(payload["context"]["experiment_contract"])
    preflight, bound_contract = routes.prepare_c(
        spec, payload["experiment_actions"], raw_contract,
    )
    assert preflight["all_hold"] is True
    expected_cases = spec_cases.spec_cases(spec, bound_contract, semantic_cases)

    bridge_log = _install_real_browser_bridge(monkeypatch)
    buggy_html = _ring_html(buggy_wrap=True, revision="buggy")
    fixed_html = _ring_html(buggy_wrap=False, revision="fixed")
    recorder = _install_model_double(
        monkeypatch, topic, compose_html=buggy_html, repair_html=fixed_html,
    )
    events = []

    async def capture(_slot_id, event):
        events.append(copy.deepcopy(event))

    payload["on_evidence"] = capture
    result = asyncio.run(pipeline.generate(payload))

    assert [call["discover"] for call in bridge_log["calls"]] == [True, False, False]
    buggy_rows = bridge_log["calls"][1]["raw_observations"]
    fixed_rows = bridge_log["calls"][2]["raw_observations"]
    assert len(buggy_rows) == len(VIEWPORTS) * len(expected_cases)
    assert len(fixed_rows) == len(VIEWPORTS) * len(expected_cases)

    failed_rows = [row for row in buggy_rows if row.get("ok") is not True]
    assert len(failed_rows) == 8, "环形队列回绕与容量用例应在四个视口全部识别错误"
    for row in failed_rows:
        assert row.get("matched") is False
        assert row.get("mismatches"), "失败运行必须保留最小差异"
        keyed = [item for item in row["mismatches"] if "key" in item]
        assert keyed and all(
            item["key"] == "wrap_count"
            and item["expected"] == "1"
            and item["actual"] == "0"
            for item in keyed
        )
        assert row.get("diagnostic") is None and not row.get("diagnostics")
        assert row["layout"]["overflow"] is False
        assert row["layout"]["obscured"] == [] and row["layout"]["clipped"] == []
    for row in fixed_rows:
        assert row.get("ok") is True and row.get("matched") is True
        assert row.get("mismatches") == []
        assert _HEX64.fullmatch(row.get("after", ""))

    assert recorder["phases"] == ["compose", "repair", "review"]
    assert recorder["compose_calls"] == 1
    assert recorder["repair_calls"] == 1
    assert recorder["review_calls"] == 1
    assert not recorder["forbidden_phases"]
    repair_payload = recorder["repair_payloads"][0]
    issues = repair_payload["issues"]
    assert isinstance(issues, dict)
    first_failure = issues["first_failure"]
    assert first_failure["name"] == expected_cases[0]["name"]
    assert first_failure["width"] == 960
    mismatch = first_failure["mismatches"][0]
    assert mismatch["key"] == "wrap_count"
    assert mismatch["expected"] == "1"
    assert mismatch["actual"] == "0"
    assert issues["cases"] == expected_cases
    assert "html" not in issues and "artifact" not in issues

    assert len(events) == 2
    assert events[0]["summary"]["failed"] == 8
    assert events[0]["summary"]["category"] is not None
    assert events[0]["summary"]["stop_reason"] is None
    assert events[1]["summary"]["failed"] == 0

    accepted = result[0]
    verification = accepted["verification"]
    assert verification["tested"] == [case["name"] for case in expected_cases]
    assert accepted["artifact"]["html"] == fixed_html
    assert accepted["artifact"]["html"] != buggy_html
    experiment = verification["w14_experiment"]
    assert experiment["all_hold"] is True
    arbitrations = experiment["arbitrations"]
    assert len(arbitrations) == 1
    assert arbitrations[0]["fault"] == "page_error"
    assert arbitrations[0]["action"] == "repair_page"
    assert accepted["_regression"]["schema"] == "visual.regression.v1"
    usage = verification["usage"]
    assert usage["calls"] == 3
    assert usage["repairs"] == 1
    assert usage["compose_calls"] == 1
    assert usage["repair_calls"] == 1
    assert usage["review_calls"] == 1
    assert usage.get("plan_calls") is None and usage.get("tests_calls") is None
    assert usage["tokens"] == 45

    evidence = {
        "topic_id": "circular_queue",
        "scenario": "error_page_repaired_once",
        "real_browser": {
            "engine": bridge_log["calls"][1]["engine"],
            "calls": len(bridge_log["calls"]),
            "buggy_rows": len(buggy_rows),
            "buggy_failed_rows": len(failed_rows),
            "fixed_rows": len(fixed_rows),
            "fixed_passed_rows": sum(1 for row in fixed_rows if row.get("ok") is True),
            "widths": list(VIEWPORTS),
        },
        "fixed_model_double": {
            "phases": recorder["phases"],
            "calls": len(recorder["phases"]),
            "tokens_synthetic": usage["tokens"],
        },
        "arbitration": {
            "fault": arbitrations[0]["fault"],
            "action": arbitrations[0]["action"],
            "minimal_counterexample": {
                "name": first_failure["name"],
                "width": first_failure["width"],
                "mismatch": {
                    "key": mismatch["key"],
                    "expected": mismatch["expected"],
                    "actual": mismatch["actual"],
                },
            },
        },
        "simulated_dependencies": {
            "faked_browser_rows": 0,
            "real_model_calls": 0,
            "network_calls": 0,
            "database_calls": 0,
            "container_calls": 0,
        },
    }
    print(json.dumps(evidence, ensure_ascii=False))


def test_unrepaired_error_state_is_intercepted_and_minimal_counterexample_retained(monkeypatch):
    topic = _load_topics()["circular_queue"]
    spec = topic["spec"]
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", "c")

    payload = _build_payload(topic)
    semantic_cases = payload["experiment_semantic_cases"]
    raw_contract = copy.deepcopy(payload["context"]["experiment_contract"])
    preflight, bound_contract = routes.prepare_c(
        spec, payload["experiment_actions"], raw_contract,
    )
    assert preflight["all_hold"] is True
    expected_cases = spec_cases.spec_cases(spec, bound_contract, semantic_cases)

    bridge_log = _install_real_browser_bridge(monkeypatch)
    compose_html = _ring_html(buggy_wrap=True, revision="r0")

    def make_repair(number):
        return _ring_html(buggy_wrap=True, revision=f"r{number}")

    recorder = _install_model_double(
        monkeypatch, topic, compose_html=compose_html, repair_html=make_repair,
    )
    events = []

    async def capture(_slot_id, event):
        events.append(copy.deepcopy(event))

    payload["on_evidence"] = capture
    with pytest.raises(ValueError, match="无可安全发布的制品") as exc_info:
        asyncio.run(pipeline.generate(payload))
    assert isinstance(exc_info.value.__cause__, pipeline.BudgetExceeded)

    assert recorder["phases"] == ["compose", "repair", "repair"]
    assert recorder["review_calls"] == 0
    assert not recorder["forbidden_phases"]
    assert [call["discover"] for call in bridge_log["calls"]] == [True, False, False, False]
    run_calls = [call for call in bridge_log["calls"] if not call["discover"]]
    assert len(run_calls) == 3
    for call in run_calls:
        rows = call["raw_observations"]
        assert len(rows) == len(VIEWPORTS) * len(expected_cases)
        failed = [row for row in rows if row.get("ok") is not True]
        assert len(failed) == 8
        assert all(row.get("matched") is False for row in failed)

    assert len(events) == 3
    assert events[0]["summary"]["stop_reason"] is None
    assert events[1]["summary"]["stop_reason"] is None
    assert events[2]["summary"]["stop_reason"] == "budget_insufficient"
    for event in events:
        assert event["summary"]["failed"] == 8
        assert "artifact" not in event
        assert "html" not in event
        failing = [row for row in event["runs"] if row.get("ok") is not True]
        assert failing
        counterexample = failing[0]["mismatches"][0]
        assert counterexample["key"] == "wrap_count"
        assert counterexample["expected"] == "1"
        assert counterexample["actual"] == "0"

    evidence = {
        "topic_id": "circular_queue",
        "scenario": "unrepaired_error_state_not_published",
        "real_browser": {
            "engine": run_calls[0]["engine"],
            "calls": len(bridge_log["calls"]),
            "rows_checked": sum(len(call["raw_observations"]) for call in run_calls),
            "failed_rows_per_round": [8, 8, 8],
            "widths": list(VIEWPORTS),
        },
        "fixed_model_double": {
            "phases": recorder["phases"],
            "calls": len(recorder["phases"]),
            "review_calls": recorder["review_calls"],
        },
        "minimal_counterexample": {
            "name": events[0]["runs"][0]["name"],
            "width": events[0]["runs"][0]["width"],
            "mismatch": {
                "key": "wrap_count",
                "expected": "1",
                "actual": "0",
            },
        },
        "published": False,
        "simulated_dependencies": {
            "faked_browser_rows": 0,
            "real_model_calls": 0,
            "network_calls": 0,
            "database_calls": 0,
            "container_calls": 0,
        },
    }
    print(json.dumps(evidence, ensure_ascii=False))


def test_transient_wrong_queue_with_correct_final_state(monkeypatch):
    topic = _load_topics()["deque_endpoints"]
    payload = _build_payload(topic)
    spec = topic["spec"]
    _, contract = routes.prepare_c(spec, payload["experiment_actions"], payload["context"]["experiment_contract"])
    cases = spec_cases.spec_cases(spec, contract, payload["experiment_semantic_cases"])
    case = next(c for c in cases if c["name"] == "deque_endpoints")
    # 仅首插后错误展示和上报，第二次操作开始恢复正常，最终队列完全正确。
    page = _deque_html().replace("function render(){", """function render(){
    const shown = items.join("") === "ABC" ? ["C","B","A"] : items""").replace(
        "items.map(value", "shown.map(value").replace("JSON.stringify(items)", "JSON.stringify(shown)").replace(
        "items: items.slice()", "items: shown.slice()")
    terminal = copy.deepcopy(case)
    terminal["name"] = "terminal_only"
    for step in terminal["steps"]:
        step.pop("expected", None)
    _install_real_browser_bridge(monkeypatch)
    rows = asyncio.run(pipeline.inspect_browser(page, [case, terminal]))
    assert len(rows) == 2 * len(VIEWPORTS)
    for row in rows:
        if row["name"] == "terminal_only":
            assert row["ok"]
        else:
            assert not row["ok"]
            assert any(m.get("key") == "items" and m["index"] == 2 for m in row["mismatches"])
    failed = [row for row in rows if row["name"] == case["name"]]
    evidence = routes.c_observation(spec, payload["experiment_semantic_cases"], [case], failed)
    assert evidence["reference_matches_test"] and not evidence["reference_matches_page"]
    failed[0]["mismatches"][0]["index"] = 1
    assert routes.c_observation(spec, payload["experiment_semantic_cases"], [case], failed) is None


def test_checkpoint_arbitration_requires_shared_witness_and_frozen_arguments():
    topic = _load_topics()["deque_endpoints"]
    payload = _build_payload(topic)
    spec = topic["spec"]
    semantic = payload["experiment_semantic_cases"]
    cases = spec_cases.spec_cases(spec, payload["context"]["experiment_contract"], semantic)
    case = next(c for c in cases if c["name"] == "deque_endpoints")
    trace = teaching_spec.evaluate_teaching_spec(spec, semantic[case["name"]]["actions"])
    rows = [dict(width=w, mismatches=[dict(index=2, key="size", expected="3", actual="2")])
            for w in VIEWPORTS]
    assert routes._checkpoint_disagreement(case, trace, rows)
    assert not routes._checkpoint_disagreement(case, trace, rows[:-1])
    rows[0]["mismatches"][0]["actual"] = "1"
    assert not routes._checkpoint_disagreement(case, trace, rows)
    rows[0]["mismatches"][0]["actual"] = "2"
    case["steps"][0]["value"] = "X"
    assert not routes._checkpoint_disagreement(case, trace, rows)
