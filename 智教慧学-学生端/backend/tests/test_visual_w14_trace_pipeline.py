"""开放工作台：合成模型、内存账号、真实浏览器和版本保存。"""
import asyncio

import pytest

import test_visual_w14_entry_restore_isolation as workspace
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_unseen_algorithm_oracles import (
    _nested_expected_after, _nested_inorder, naive_matches,
)
from app.services import visual_pipeline as pipeline


# 页面算法与 Python 参考分开实现。输入逐次提交，结果采用零基下标。
KMP = """
const pattern = 'aba', lps = [0]
for (let i=1, j=0; i<pattern.length; i++) {
  while (j && pattern[i] !== pattern[j]) j = lps[j-1]
  if (pattern[i] === pattern[j]) j++
  lps.push(j)
}
let j=0
const result=[]
for (let i=0; i<text.length; i++) {
  while (j && pattern[j] !== text[i]) j=lps[j-1]
  if (pattern[j] === text[i]) j++
  if (j === pattern.length) {
    result.push(i-j+1)
    j=lps[j-1]
  }
}
return result
"""

AVL = """
const height = n => n ? 1 + Math.max(height(n.left),height(n.right)) : 0
function rotate(n, side) {
  const other = side === 'left' ? 'right' : 'left'
  const root = n[side]
  n[side] = root[other]
  root[other] = n
  return root
}
function insert(n, key) {
  if (!n) return {key}
  if (key === n.key) return n
  const side = key < n.key ? 'left' : 'right'
  n[side] = insert(n[side],key)
  if (Math.abs(height(n.left)-height(n.right)) <= 1) return n
  const child = n[side]
  const path = key < child.key ? 'left' : 'right'
  if (path !== side) n[side] = rotate(child,path)
  return rotate(n,side)
}
const preorder = n => n ? [n.key,...preorder(n.left),...preorder(n.right)] : []
return preorder(text.split(',').map(Number).reduce(insert,null))
"""

INSERT = """
const items = [10,20,30]
for (const action of text.split(',')) {
  const [index,value] = action.split(' ').map(Number)
  if (!Number.isInteger(index) || index < 0 || index > items.length) return
  if (value === undefined && index < items.length) items.splice(index,1)
  else if (Number.isInteger(value)) items.splice(index,0,value)
  else return
}
return items
"""


def fragment(code, title):
    return f"""<h3>{title}</h3><label>输入 <input id="value"></label>
<button id="next">执行</button> <button id="back">回退</button> <button id="reset">复位</button>
<p id="view"></p>
<script>playTrace({{
  initial: {{result: []}},
  read: () => document.querySelector('#value').value,
  applyInput(state,text) {{
    const result = (()=>{{{code}}})()
    if (result) return {{result}}
  }}
}}, state => {{
  document.querySelector('#value').value = state.inputs.at(-1) ?? ''
  LearningUI.array(document.querySelector('#view'), state.result)
}})</script>"""


def manual_page(code, title):
    """对照组独立维护事件和历史，沿用相同控件、算法、显示和快照。"""
    prefix = fragment(code, title).split("<script>")[0]
    return prefix + """<script>
const input = document.querySelector('#value')
let inputs = []
function compute(text) {""" + code + """}
function show() {
  input.value = inputs.at(-1) ?? ''
  const result = inputs.length ? compute(input.value) : []
  LearningUI.array(document.querySelector('#view'), result)
  LearningUI.stateChanged({inputs, index: inputs.length, result})
}
document.querySelector('#next').onclick = () => {
  if (compute(input.value)) { inputs.push(input.value); show() }
}
document.querySelector('#back').onclick = () => { inputs.pop(); show() }
document.querySelector('#reset').onclick = () => { inputs = []; show() }
LearningUI.on('restore', snapshot => { inputs = snapshot.inputs; show() })
show()
</script>"""


def exercise(name, values, expected):
    steps = []
    for value, result in zip(values, expected, strict=True):
        steps.extend([dict(action="fill", selector="#value", value=value),
                      dict(action="click", selector="#next", expected={"result": result})])
    # 重载后回退，必须回到前一个输入的结果。
    steps.append(dict(action="click", selector="#back"))
    return dict(name=name, steps=steps, restoreAfter=4,
                expected=dict(result=expected[0], inputs=values[:1], index=1))


def avl_preorder(values):
    tree = None
    for key in map(int, values.split(",")):
        tree = _nested_expected_after(tree, key)[0]
    assert list(_nested_inorder(tree)) == sorted(set(map(int, values.split(","))))

    def walk(node):
        return [node[0], *walk(node[1]), *walk(node[2])] if node else []
    return walk(tree)


def examples(name):
    if name == "kmp":
        values = ["ababa", "abbababa"]
        return KMP, "查找 aba 的全部匹配起点", [
            exercise("重叠与失配", values, [list(naive_matches(v, "aba")) for v in values])]
    if name == "avl":
        pairs = [["3,2,1", "4,5,6"], ["3,1,2", "4,6,5"]]
        return AVL, "AVL 插入后的先序遍历", [
            exercise(label, pair, [avl_preorder(v) for v in pair])
            for label, pair in zip(("单旋", "双旋"), pairs)]
    return INSERT, "顺序表从零计位，输入位置和值插入，仅位置删除", [
        exercise("插入后删除", ["1 15", "1 15,2"], [[10, 15, 20, 30], [10, 15, 30]])]


def test_bundle_is_explicit_idempotent_and_checked():
    assert pipeline.bundle_trace("<p>playTrace()</p>") == "<p>playTrace()</p>"
    page = pipeline.bundle_trace(fragment(KMP, "匹配"))
    assert pipeline.bundle_trace(page) == page
    pipeline.check_html(page)
    with pytest.raises(pipeline.FragmentRejected):
        pipeline.check_html(page + "x" * 65536)


@pytest.mark.parametrize("name", ["insert", "avl", "kmp"])
@pytest.mark.parametrize("route", ["a", "c"])
def test_workspace_trace(monkeypatch, name, route):
    asyncio.run(run_workspace(monkeypatch, name, route))


async def run_workspace(monkeypatch, name, route):
    code, title, cases = examples(name)
    schema = f"lesson.{name}.v1"
    fields = dict(result=dict(kind="array", item_kind="number", meaning="算法结果"),
                  inputs=dict(kind="array", item_kind="string", meaning="输入历史"),
                  index=dict(kind="number", meaning="步号"))
    phases = []

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        expected = "playTrace" if route == "c" and phase == "compose" else None
        assert payload["context"].get("experiment_control_protocol") == expected
        usage = {"prompt_tokens": 10, "completion_tokens": 5}
        if phase == "plan":
            slot = dict(workspace.slot(schema), form=title, required_actions=["执行与回退"],
                        acceptance=[dict(id="a", check=title)])
            return dict(intent=dict(workspace.intent(), goal=title, required=[title], convention=title),
                        plan=dict(slots=[slot]), usage=usage)
        if phase == "compose":
            page = fragment if route == "c" else manual_page
            return dict(workspace.product(payload, page(code, title), fields), title=title)
        if phase == "tests":
            return dict(cases=cases, usage=usage)
        assert phase == "review"
        return dict(verdict="pass", checks=[dict(id="a", status="pass", reason="符合预期")], usage=usage)

    async with workspace.environment(monkeypatch, route=route, model=post) as env:
        log = _install_real_browser_bridge(monkeypatch)
        async with env.session() as db:
            await workspace.seed_workspace(db, workspace.STUDENT_A, name, title)
            await db.commit()
        job = await workspace.submit_job(env.client, request_id="trace-" + name, source_kind="workspace",
                                         source_id=name, instruction=title)
        assert await workspace.store.run_one()
        result = (await env.client.get(f"/a/jobs/{job}")).json()
        assert result["status"] == "ready", (result["status"], phases)
        assert phases == ["plan", "compose", "tests", "review"]
        rows = log["calls"][-1]["raw_observations"]
        assert len(rows) == 4 * len(cases)
        assert all(row["ok"] and row["matched"] for row in rows)
        base = f"/a/{result['slots'][0]['app_id']}/versions/1"
        detail = (await env.client.get(base)).json()
        assert ("function playTrace(" in detail["artifact"]["html"]) == (route == "c")
        snapshot = cases[0]["expected"]
        saved = await env.client.put(base + "/state", json=dict(
            schema=schema, revision=0, last_seq=1, snapshot=snapshot))
        assert saved.status_code == 200
        assert (await env.client.get(base)).json()["state"]["snapshot"] == snapshot
        env.user["id"] = workspace.STUDENT_B
        assert (await env.client.get(base)).status_code == 404


@pytest.mark.parametrize("lost", ["none", "value", "side"])
@pytest.mark.parametrize("terminal_only", [False, True])
def test_mixed_controls_after_reload(monkeypatch, lost, terminal_only):
    """快照仍正确但控件丢值时，只有不重新填写的第二次提交能暴露错误。"""
    _install_real_browser_bridge(monkeypatch)
    fragment_html = """<label>元素<input id="item" value="B"></label>
<label>位置<select id="side"><option value="right">队尾</option><option value="left">队首</option></select></label>
<button id="next">入队</button><button id="back">回退</button><button id="reset">复位</button>
<p id="view"></p><script>
const item=document.querySelector('#item'), side=document.querySelector('#side')
const initial={items:['X']}
const read=()=>JSON.stringify([item.value,side.value])
function applyInput(state,input){
 const [value,where]=JSON.parse(input)
 return {items:where==='left'?[value,...state.items]:[...state.items,value]}
}
function render(s){
 const [value,where]=s.index?JSON.parse(s.inputs.at(-1)):['B','right']
 item.value=value
 side.value=where
 document.querySelector('#view').textContent=s.items.join(' → ')
}
</script><script>playTrace({initial,read,applyInput},render)</script>"""
    if lost == "value":
        fragment_html = fragment_html.replace("item.value=value", "")
    if lost == "side":
        fragment_html = fragment_html.replace("side.value=where", "")
    html = pipeline.bundle_trace(fragment_html)
    steps = [dict(action="fill", selector="#item", value="A"),
             dict(action="select", selector="#side", value="left"),
             dict(action="click", selector="#next")]
    cases = [dict(name="一次提交", steps=steps, expected={"items": ["A", "X"]}),
             dict(name="再次提交", steps=steps + [steps[-1]], expected={"items": ["A", "A", "X"]})]
    if terminal_only:
        cases = cases[1:]
    probes = pipeline.workspace_restore_cases(cases, {"items": ["X"]})
    if terminal_only:
        assert probes[0]["restoreAfter"] == 4 and probes[1]["restoreAfter"] == 3
        assert probes[1]["resumeOnly"] and probes[1]["steps"][2]["expected"] == {}
        assert pipeline.freeze_cases([], cases + probes).cases == cases + probes
    assert len(probes) == 2
    rows = asyncio.run(pipeline.inspect_browser(html, cases + probes))
    count = 3 if terminal_only else 4
    assert len(rows) == 4 * count
    for i, row in enumerate(rows):
        if lost == "none" or i % count != count - 1:
            assert row["matched"] and row["ok"], row
        else:
            assert not row["matched"] and not row["ok"]
            wrong = '["B","A","X"]' if lost == "value" else '["A","X","A"]'
            assert any(diff["key"] == "items" and diff["actual"] == wrong for diff in row["mismatches"])
