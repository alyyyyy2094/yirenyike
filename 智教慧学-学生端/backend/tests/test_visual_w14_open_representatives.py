"""开放工作台四题适用性探针。只验证合成操作面板，不运行付费计划。"""
import asyncio
import json

import pytest

from app.services import visual_pipeline as pipeline
from app.services.visual_teaching_spec import evaluate_teaching_spec
from test_visual_w14_fixed_browser_e2e import FIXTURES, _install_real_browser_bridge
from test_visual_w14_open_pair import ROOT, capture


TOPICS = json.loads((FIXTURES / "representative_topics.json").read_text("utf8"))["topics"]

DEQUE = """
const initial={items:['B','C'],size:2,last_result:null}
function change(s,op,x){
  const [kind,end]=op.split('_'), front=end==='front'
  if(kind==='push'){
    if(s.size===4)return 'capacity_full'
    front?s.items.unshift(x):s.items.push(x)
  }else{
    if(!s.size)return 'empty_removal_rejected'
    s.last_result=s.items.at(front?0:-1)
    if(kind==='pop')front?s.items.shift():s.items.pop()
  }
  s.size=s.items.length
}
"""

TREE = """
const initial={root:'A',nodes:{A:['B','C'],B:['D',null],C:[null,null],D:[null,null]},
  node_count:4,preorder:['A','B','D','C'],inorder:['D','B','A','C'],
  postorder:['D','B','C','A'],last_deleted:null}
function change(s,op,x,side,label){
  const nodes=s.nodes
  if(op==='insert_child'){
    if(nodes[label])return 'duplicate_label'
    const i=side==='left'?0:1
    if(nodes[x][i])return 'occupied'
    nodes[x][i]=label
    nodes[label]=[null,null]
  }else{
    if(x===s.root)return 'delete_root_rejected'
    if(nodes[x].some(Boolean))return 'non_leaf_delete_rejected'
    for(const pair of Object.values(nodes))if(pair.includes(x))pair[pair.indexOf(x)]=null
    delete nodes[x]
    s.last_deleted=x
  }
  s.node_count=Object.keys(nodes).length
  s.preorder=[];s.inorder=[];s.postorder=[]
  function walk(k){
    if(!k)return
    s.preorder.push(k);walk(nodes[k][0]);s.inorder.push(k);walk(nodes[k][1]);s.postorder.push(k)
  }
  walk(s.root)
}
"""

TOURNAMENT = """
const initial={leaves:[8,3,6,2],winner_index:0,winner_value:8}
function change(s,op,x,y){
  const i=Number(x), v=Number(y)
  if(!Number.isInteger(i)||i<0||i>=4)return 'index_out_of_range'
  if(!Number.isFinite(v)||v<0||v>100)return 'value_out_of_range'
  s.leaves[i]=v
  const win=(a,b)=>s.leaves[a]>=s.leaves[b]?a:b
  s.winner_index=win(win(0,1),win(2,3))
  s.winner_value=s.leaves[s.winner_index]
}
"""

RECURSION = """
const initial={input_value:3,restored_value:3,call_stack:[],current:null,phase:'idle',
  last_return:null,last_return_from:null,finished:false,done:false}
function change(s,op,x){
  const stack=s.call_stack
  if(s.phase==='idle'){
    const n=Number(x)
    if(!Number.isInteger(n)||n<0||n>6)return 'parameter_out_of_range'
    s.input_value=n
    stack.push(n)
  }else if(s.phase==='descending')stack.push(s.current-1)
  else{
    s.last_return_from=stack.pop()
    s.last_return=(s.last_return??0)+s.last_return_from
    s.done=s.finished=!stack.length
  }
  s.current=stack.at(-1)??null
  s.phase=s.done?'done':s.last_return!==null?'returning':s.current===0?'base':'descending'
}
"""

PANEL = """<input id="cmd" value="advance 3"><button id="next">执行</button>
<button id="back">回退</button><button id="reset">复位</button>
额外按钮<pre id="out"></pre><script>
算法
initial.reason=''
function read(s){return document.querySelector('#cmd').value}
function applyInput(s,input){
  s.reason=change(s,...input.split(' '))||''
  return s
}
function render(s){
  document.querySelector('#cmd').value=s.inputs.at(-1)??'advance 3'
  document.querySelector('#out').textContent=JSON.stringify(s)
}
</script>"""


def browser_case(topic, case):
    trace = evaluate_teaching_spec(topic["spec"], case["actions"])
    assert trace["violations"] == case["violations"]
    steps = []
    errors = {v["step"]: v["code"] for v in case["violations"]}
    for i, item in enumerate(case["actions"], 1):
        op, args = item["action"], item["args"]
        state = trace["steps"][i - 1]["state"]
        expected = {key: state[key] for key in case["expected"] if key in state}
        expected["reason"] = errors.get(i, "")
        if "finished" in state:
            expected["done"] = state["finished"]
        if op == "reset" and not args:
            steps.append(dict(action="click", selector="#reset", expected=expected))
            continue
        if op != "advance":
            # 冻结复位带值时，显式改为首次提交参数，不能证明原生复位支持参数。
            keys = {"insert_child": ["parent", "side", "label"], "delete_leaf": ["label"],
                    "update_leaf": ["index", "value"]}.get(op, ["value"] if args else [])
            command = " ".join(["advance" if op == "reset" else op] + [str(args[k]) for k in keys])
            steps.append(dict(action="fill", selector="#cmd", value=command))
        steps.append(dict(action="click", selector="#next", expected=expected))
    cut = next(i for i, step in enumerate(steps, 1) if step["action"] == "click")
    if len(steps) == 8 and all(s["action"] == "click" for s in steps):
        cut = 5
    return dict(name=case["name"], steps=steps, restoreAfter=cut, expected=case["expected"])


@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t["id"])
def test_open_representative(monkeypatch, topic):
    monkeypatch.syspath_prepend(str(ROOT / "agents" / "learning_agent"))
    calls = asyncio.run(capture(monkeypatch, "c", topic["prompt"]))
    system, user = calls[1][1]
    assert json.loads(user["content"])["instruction"] == topic["prompt"]
    assert "experiment_contract" not in user["content"]
    # 仅在测试夹具中绑定预先指定的人工实现。
    code = {"deque_endpoints": DEQUE, "recursion_call_return": RECURSION,
            "editable_binary_tree": TREE, "tournament_tree": TOURNAMENT}[topic["id"]]
    batch = code == RECURSION
    marker = "@playTrace:batch" if batch else "@playTrace:read"
    assert marker in system["content"]
    extra = '<button id="runAll">完成</button>' if batch else ""
    source = marker + "\n" + PANEL.replace("算法", code).replace("额外按钮", extra)
    html = pipeline.bundle_trace(source)
    assert html != source
    pipeline.check_html(html)
    cases = [browser_case(topic, c) for c in topic["semantic_cases"]]
    _install_real_browser_bridge(monkeypatch)
    rows = asyncio.run(pipeline.inspect_browser(html, cases))
    assert len(rows) == len(cases)*4
    for row in rows:
        assert row["ok"] and row["matched"], (row["name"], row["width"], row["mismatches"], row.get("diagnostic"))


def test_transient_traversal_error(monkeypatch):
    topic = next(t for t in TOPICS if t["id"] == "editable_binary_tree")
    case = browser_case(topic, topic["semantic_cases"][0])
    faulty = TREE.replace("walk(s.root)", "walk(s.root); if(nodes.E) s.preorder.reverse()")
    source = "@playTrace:read\n" + PANEL.replace("算法", faulty).replace("额外按钮", "")
    html = pipeline.bundle_trace(source)
    pipeline.check_html(html)
    _install_real_browser_bridge(monkeypatch)
    # 删除后重新遍历，故障只在插入后存在。对照保留相同恢复点。
    weak = json.loads(json.dumps(case))
    weak["name"] = "仅终态"
    weak["steps"][1]["expected"] = {}
    rows = asyncio.run(pipeline.inspect_browser(html, [weak, case]))
    assert len(rows) == 8
    for row in rows:
        if row["name"] == "仅终态":
            assert row["ok"]
        else:
            assert not row["ok"]
            assert [(m["index"], m["key"]) for m in row["mismatches"]] == [(2, "preorder")]
