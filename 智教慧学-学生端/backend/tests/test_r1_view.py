"""R1-V 展示副本离线自测：合成片段、装配检查与展示辅助函数验证。"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess

import pytest

import r1_view
from app.services import visual_pipeline as pipeline


FIXED_INPUTS = '["入队D", "入队E", "出队", "入队F", "出队"]'
INITIAL = (
    '{ queue: [], stepsDone: 0, done: false, '
    'explanation: "初始队列为空，点击「下一步」开始。", result: "" }'
)
APPLY_INPUT = """(state, input) => {
  const q = state.queue.slice();
  let explanation = "";
  if (input.indexOf("入队") === 0) {
    const ch = input.slice(2);
    q.push(ch);
    explanation = "入队 " + ch + "：放到队尾（最右端）。";
  } else if (input === "出队") {
    if (q.length > 0) {
      const removed = q.shift();
      explanation = "出队：从队首（最左端）移出 " + removed + "。";
    } else {
      explanation = "出队：队列为空，没有元素可移除。";
    }
  } else {
    explanation = "未知操作：" + input;
  }
  const stepsDone = state.stepsDone + 1;
  return {
    queue: q,
    stepsDone: stepsDone,
    done: stepsDone >= fixedInputs.length,
    explanation: explanation,
    result: q.join("")
  };
}"""


def synthetic_page() -> str:
    return f"""@playTrace:fixedInputs
<style>
#app {{ padding: 12px; }}
.title {{ font-size: 18px; }}
.convention {{ font-size: 13px; }}
.queue-view {{
  display: flex; flex-wrap: wrap; justify-content: center; align-items: stretch;
  gap: 10px; min-height: 92px; padding: 10px; overflow-x: auto;
}}
.empty-hint {{ color: #6b7280; font-size: 15px; padding: 22px 8px; }}
.cell {{ position: relative; min-width: 64px; padding: 8px; border: 2px solid #cbd5e1; display: flex; flex-direction: column; flex: 0 0 auto; }}
.cell.is-front {{ border-color: #0f766e; }}
.cell.is-rear {{ border-color: #b45309; }}
.cell.is-front.is-rear {{ border-color: #2563eb; }}
.badges {{ display: flex; gap: 4px; min-height: 20px; flex-wrap: wrap; }}
.badge {{ font-size: 11px; }}
.badge.front {{ color: #0f766e; }}
.badge.rear {{ color: #b45309; }}
.letter {{ font-size: 28px; font-weight: 700; }}
.queue-text {{ margin: 10px 0 0; font-size: 18px; text-align: center; }}
.explain {{ margin: 8px 0 0; font-size: 15px; }}
.status {{ margin: 8px 0 0; font-size: 13px; text-align: center; }}
.controls {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }}
.controls button {{
  flex: 1 1 calc(50% - 8px); min-height: 46px; padding: 10px 12px; font-size: 16px;
}}
.controls button:hover:not(:disabled) {{ border-color: #2563eb; }}
.controls button:focus-visible {{ outline: 3px solid #2563eb; }}
.controls button:disabled {{ opacity: 0.45; cursor: not-allowed; }}
#runAll {{ background: #2563eb; color: #fff; }}
#reset {{ background: transparent; }}
@media (max-width: 420px) {{
  .title {{ font-size: 16px; }}
  .convention {{ font-size: 12px; }}
}}
@media (min-width: 640px) {{
  .controls button {{ flex: 1 1 auto; }}
}}
</style>
<div id="app">
  <h1 class="title">FIFO 队列演示</h1>
  <p class="convention">约定：队首在左、队尾在右；入队追加到右端，出队移除左端。</p>
  <div id="queueView" class="queue-view" role="list" aria-label="队列，队首在左，队尾在右"></div>
  <div id="queueText" class="queue-text" aria-live="polite">队列：空</div>
  <div id="explain" class="explain" aria-live="polite">初始队列为空，点击「下一步」开始。</div>
  <div id="status" class="status">第 0 / 5 步</div>
  <div id="controls" class="controls">
    <button id="next" type="button">下一步</button>
    <button id="back" type="button">回退</button>
    <button id="runAll" type="button">一键完成</button>
    <button id="reset" type="button">复位</button>
  </div>
</div>
<script>
const fixedInputs = {FIXED_INPUTS};
const initial = {INITIAL};
const applyInput = {APPLY_INPUT};
const render = (snapshot) => {{
  const q = Array.isArray(snapshot.queue) ? snapshot.queue : [];
  const queueView = document.getElementById("queueView");
  const queueText = document.getElementById("queueText");
  const explain = document.getElementById("explain");
  const status = document.getElementById("status");
  const nextBtn = document.getElementById("next");
  const backBtn = document.getElementById("back");
  const runAllBtn = document.getElementById("runAll");
  if (!queueView || !queueText || !explain || !status) return;

  queueView.innerHTML = "";
  if (q.length === 0) {{
    const hint = document.createElement("div");
    hint.className = "empty-hint";
    hint.textContent = "（空队列）";
    queueView.appendChild(hint);
  }} else {{
    q.forEach(function (ch, i) {{
      const cell = document.createElement("div");
      cell.className = "cell";
      cell.setAttribute("role", "listitem");
      if (i === 0) cell.classList.add("is-front");
      if (i === q.length - 1) cell.classList.add("is-rear");
      const badges = document.createElement("div");
      badges.className = "badges";
      if (i === 0) {{
        const b = document.createElement("span");
        b.className = "badge front";
        b.textContent = "队首";
        badges.appendChild(b);
      }}
      if (i === q.length - 1) {{
        const b = document.createElement("span");
        b.className = "badge rear";
        b.textContent = "队尾";
        badges.appendChild(b);
      }}
      const letter = document.createElement("span");
      letter.className = "letter";
      letter.textContent = ch;
      cell.appendChild(badges);
      cell.appendChild(letter);
      queueView.appendChild(cell);
    }});
  }}

  queueText.textContent = q.length === 0 ? "队列：空" : "队列：" + q.join("");
  explain.textContent = snapshot.explanation || "";
  const stepsDone = typeof snapshot.stepsDone === "number" ? snapshot.stepsDone : 0;
  status.textContent = snapshot.done ? "已完成全部 5 步（终态）" : "第 " + stepsDone + " / " + fixedInputs.length + " 步";

  if (nextBtn) nextBtn.disabled = !!snapshot.done;
  if (backBtn) backBtn.disabled = stepsDone === 0;
  if (runAllBtn) runAllBtn.disabled = !!snapshot.done;
}};
</script>"""


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _script(html: str) -> str:
    match = re.search(r"<script\b[^>]*>(.*?)</script\s*>", html, re.I | re.S)
    assert match
    return match.group(1)


def _extract_helper(bound: str) -> str:
    script = _script(bound)
    start = script.index("function drawDisplay(")
    index = script.index("{", start)
    depth = 0
    quote = None
    while index < len(script):
        ch = script[index]
        if quote:
            if ch == "\\":
                index += 2
                continue
            if ch == quote:
                quote = None
            index += 1
            continue
        if ch in "'\"`":
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return script[start:index + 1]
        index += 1
    raise AssertionError("drawDisplay 未闭合")


def _node_run(payload: dict, program: str):
    node = shutil.which("node")
    if not node:
        raise AssertionError("需要本机 node 执行离线展示辅助函数")
    completed = subprocess.run(
        [node, "-e", program],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    return json.loads(completed.stdout)


_FAKE_DOM = r"""
class FakeClassList {
  constructor(el){ this.el = el; }
  add(name){ if(!this.el._classes.includes(name)) this.el._classes.push(name); }
  contains(name){ return this.el._classes.includes(name); }
}
class FakeEl {
  constructor(tag){
    this.tagName = String(tag).toUpperCase();
    this._children = [];
    this._classes = [];
    this.attributes = {};
    this.textContent = '';
    this.disabled = false;
    this.onclick = null;
    this._innerHTML = '';
    this.classList = new FakeClassList(this);
  }
  get children(){ return this._children; }
  get firstChild(){ return this._children[0] || null; }
  appendChild(child){ this._children.push(child); return child; }
  removeChild(child){
    const index = this._children.indexOf(child);
    if(index >= 0) this._children.splice(index, 1);
    return child;
  }
  setAttribute(name, value){ this.attributes[name] = String(value); }
  getAttribute(name){ return Object.prototype.hasOwnProperty.call(this.attributes, name) ? this.attributes[name] : null; }
  get className(){ return this._classes.join(' '); }
  set className(value){
    this._classes = String(value).trim().split(/\s+/).filter(Boolean);
  }
  set innerHTML(value){ this._innerHTML = String(value); this._children = []; }
  get innerHTML(){ return this._innerHTML; }
  remove(){}
  append(child){ this.appendChild(child); }
}
function serialize(el){
  return {
    tag: el.tagName,
    classes: [...el._classes],
    attributes: {...el.attributes},
    text: el.textContent,
    children: el._children.map(serialize),
  };
}
"""

_HELPER_PROGRAM = _FAKE_DOM + r"""
const fs = require('fs');
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
global.document = { createElement: tag => new FakeEl(tag) };
const drawDisplay = new Function(payload.helper + '\n; return drawDisplay;')();
const results = payload.cases.map(test => {
  const container = new FakeEl('div');
  const explain = new FakeEl('div');
  drawDisplay(container, test.items, test.labels, test.explanation, explain);
  return { container: serialize(container), explanation: explain.textContent };
});
process.stdout.write(JSON.stringify(results));
"""

_FLOW_PROGRAM = _FAKE_DOM + r"""
const fs = require('fs');
const vm = require('vm');
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const ids = ['queueView','queueText','explain','status','next','back','runAll','reset'];
const elements = {};
for(const id of ids) elements[id] = new FakeEl(id === 'queueView' ? 'div' : 'div');
const document = {
  getElementById: id => elements[id] || null,
  querySelector: selector => selector.startsWith('#') ? (elements[selector.slice(1)] || null) : null,
  querySelectorAll: () => [],
  createElement: tag => new FakeEl(tag),
  body: new FakeEl('body'),
};
const states = [];
const LearningUI = {
  listeners: {},
  stateChanged(snapshot){ states.push(JSON.parse(JSON.stringify(snapshot))); },
  on(name, fn){ this.listeners[name] = fn; },
};
const context = vm.createContext({
  document,
  LearningUI,
  TextEncoder: global.TextEncoder,
  structuredClone: global.structuredClone,
  console,
});
const source = payload.scripts.join('\n;\n');
vm.runInContext(source, context, { timeout: 3000 });
const captures = [];
function capture(name){
  captures.push({
    name,
    queueText: elements.queueText.textContent,
    explain: elements.explain.textContent,
    status: elements.status.textContent,
    disabled: {
      next: elements.next.disabled,
      back: elements.back.disabled,
      runAll: elements.runAll.disabled,
      reset: elements.reset.disabled,
    },
    tree: serialize(elements.queueView),
    state: states[states.length - 1],
  });
}
capture('initial');
for(let i = 0; i < 5; i++){
  elements.next.onclick();
  if(i === 0 || i === 1 || i === 2 || i === 4) capture('next' + (i + 1));
}
elements.back.onclick();
capture('back');
elements.reset.onclick();
capture('reset');
elements.runAll.onclick();
capture('runAll');
process.stdout.write(JSON.stringify({ captures, states }));
"""


def _scripts(html: str) -> list[str]:
    return [match.group(1) for match in re.finditer(r"<script\b[^>]*>(.*?)</script\s*>", html, re.I | re.S)]


def test_build_returns_three_unassembled_fragments():
    raw = synthetic_page()
    result = r1_view.build(raw)
    assert list(result) == ["original", "controls", "bound"]
    assert result["original"] == raw
    controls, bound = result["controls"], result["bound"]
    assert controls.splitlines()[0] == "@playTrace:fixedInputs"
    assert controls.splitlines()[1] == "@controls"
    assert bound.splitlines()[1] == "@controls"
    assert "@controls" not in raw
    assert "<div id=\"controls\"" not in controls
    for name in ("next", "back", "runAll", "reset"):
        assert f'id="{name}"' not in controls
        assert f'id="{name}"' not in bound
    assert ".controls button" not in controls
    assert "#runAll" not in controls
    assert "#reset" not in controls
    assert "@media (min-width: 640px)" not in controls
    assert "@media (max-width: 420px)" in controls
    assert ".title { font-size: 16px; }" in controls
    assert ".queue-view" in controls and "overflow-x: auto" in controls
    assert "（空队列）" in bound
    assert "队列：空" in bound and "队首" in bound and "队尾" in bound
    assert "约定：队首在左、队尾在右" in controls and "约定：队首在左、队尾在右" in bound
    assert "innerHTML" not in bound


def test_state_and_input_declarations_identical_across_three_groups():
    result = r1_view.build(synthetic_page())
    parts = {name: r1_view._state_parts(html) for name, html in result.items()}
    for key in ("fixedInputs", "initial", "applyInput"):
        assert parts["original"][key] == parts["controls"][key] == parts["bound"][key]
        assert _digest(parts["original"][key]) == _digest(parts["bound"][key])
    controls_script = _script(result["controls"])
    assert controls_script == _script(result["original"])
    assert "initial" in parts["bound"] and "fixedInputs" in parts["controls"]


def test_controls_assembly_once_and_explicit_only():
    result = r1_view.build(synthetic_page())
    controls = result["controls"]
    page = pipeline.workspace_trace(controls, True)
    pipeline.check_html(page)
    assert pipeline.workspace_trace(page, True) == page
    assert pipeline.workspace_trace(controls, False) == controls
    assert page.count('aria-label="播放控制"') == 1
    for name in ("next", "back", "runAll", "reset"):
        assert page.count(f'id="{name}"') == 1
    assert page.index('id="next"') < page.index("const fixedInputs")
    assert "@controls" not in page
    assert "data-trace=" not in page
    bound_page = pipeline.workspace_trace(result["bound"], True)
    pipeline.check_html(bound_page)
    for name in ("next", "back", "runAll", "reset"):
        assert bound_page.count(f'id="{name}"') == 1
    assert pipeline.workspace_trace(bound_page, True) == bound_page


def test_controls_rejects_duplicate_ids_and_missing_anchors():
    raw = synthetic_page()
    with pytest.raises(ValueError):
        r1_view.build(raw.replace('<div id="app">', '<div id="app"><span id="next"></span>', 1))
    with pytest.raises(ValueError):
        r1_view.build(raw.replace('<button id="reset" type="button">复位</button>', "", 1))
    with pytest.raises(ValueError):
        r1_view.build(raw.replace('<div id="controls" class="controls">', '<div class="box">', 1))
    with pytest.raises(ValueError):
        r1_view.build(raw.replace('<button id="next" type="button">下一步</button>',
                                  '<button id="next" type="button">下一步</button><span>x</span>', 1))
    with pytest.raises(ValueError):
        r1_view.build(raw.replace("@playTrace:fixedInputs", "@playTrace:read", 1))
    with pytest.raises(ValueError):
        r1_view.build(raw.replace("\n<style>", "\n@controls\n<style>", 1))
    with pytest.raises(ValueError):
        r1_view.build(raw.replace("queueView.innerHTML", "queueView.text", 1))


def test_bound_keeps_queue_mapping_in_caller_and_helper_is_generic():
    result = r1_view.build(synthetic_page())
    bound = result["bound"]
    helper = _extract_helper(bound)
    for token in ("队首", "队尾", "snapshot", "queue", "stepsDone", "fixedInputs"):
        assert token not in helper
    assert 'const displayLabels = q.map' in bound
    assert 'index === 0' in bound and 'index === q.length - 1' in bound
    assert 'kind: "front"' in bound and 'kind: "rear"' in bound
    assert 'snapshot.explanation || ""' in bound
    for token in ("innerHTML", "eval(", "new Function", "fetch(", "postMessage", "srcdoc", "XMLHttpRequest"):
        assert token not in bound
    assert "queueText.textContent = q.length === 0 ? \"队列：空\" : \"队列：\" + q.join(\"\");" in bound
    assert "if (nextBtn) nextBtn.disabled = !!snapshot.done;" in bound
    assert "if (backBtn) backBtn.disabled = stepsDone === 0;" in bound
    assert "if (runAllBtn) runAllBtn.disabled = !!snapshot.done;" in bound
    assert helper.count("textContent") >= 3
    assert "container.firstChild" in helper and "removeChild" in helper


def test_bound_display_helper_synthetic_cases():
    result = r1_view.build(synthetic_page())
    helper = _extract_helper(result["bound"])
    role = lambda kind, text: {"kind": kind, "text": text}
    cases = [
        {"name": "empty", "items": [], "labels": [], "explanation": "空说明"},
        {"name": "double-role", "items": ["S"],
         "labels": [[role("front", "队首"), role("rear", "队尾")]], "explanation": "两端都在"},
        {"name": "same-value-different-labels", "items": ["X", "X"],
         "labels": [[role("front", "甲")], [role("rear", "乙")]], "explanation": "同值异标记"},
        {"name": "angle-brackets", "items": ["<b>&"],
         "labels": [[role("front", "<i>标签")]], "explanation": "<script>说明</script>"},
        {"name": "non-fifo", "items": ["C", "A", "B"],
         "labels": [[], [], [role("rear", "尾")]], "explanation": "另一顺序"},
        {"name": "caller-mapping", "items": ["C", "A", "B"],
         "labels": [[role("front", "首")], [], []], "explanation": "映射由调用方决定"},
    ]
    output = _node_run({"helper": helper, "cases": cases}, _HELPER_PROGRAM)
    by_name = dict(zip([case["name"] for case in cases], output))
    empty = by_name["empty"]
    assert len(empty["container"]["children"]) == 1
    hint = empty["container"]["children"][0]
    assert hint["classes"] == ["empty-hint"] and hint["text"] == "（空队列）"
    assert empty["explanation"] == "空说明"
    double = by_name["double-role"]["container"]["children"]
    assert len(double) == 1 and double[0]["classes"] == ["cell", "is-front", "is-rear"]
    badges = double[0]["children"][0]["children"]
    assert [node["text"] for node in badges] == ["队首", "队尾"]
    assert [node["classes"] for node in badges] == [["badge", "front"], ["badge", "rear"]]
    assert double[0]["children"][1]["text"] == "S"
    same = by_name["same-value-different-labels"]["container"]["children"]
    assert [cell["children"][1]["text"] for cell in same] == ["X", "X"]
    assert [cell["children"][0]["children"][0]["text"] for cell in same] == ["甲", "乙"]
    assert by_name["same-value-different-labels"]["explanation"] == "同值异标记"
    angles = by_name["angle-brackets"]["container"]["children"][0]
    assert angles["children"][1]["text"] == "<b>&"
    assert angles["children"][0]["children"][0]["text"] == "<i>标签"
    assert by_name["angle-brackets"]["explanation"] == "<script>说明</script>"
    non_fifo = by_name["non-fifo"]["container"]["children"]
    assert [cell["children"][1]["text"] for cell in non_fifo] == ["C", "A", "B"]
    assert non_fifo[0]["classes"] == ["cell"] and non_fifo[2]["classes"] == ["cell", "is-rear"]
    mapped = by_name["caller-mapping"]["container"]["children"]
    assert mapped[0]["classes"] == ["cell", "is-front"] and mapped[2]["classes"] == ["cell"]
    assert by_name["caller-mapping"]["explanation"] == "映射由调用方决定"
    assert "innerHTML" not in helper


def test_controls_and_bound_runtime_flow_keep_control_logic():
    result = r1_view.build(synthetic_page())
    controls_page = pipeline.workspace_trace(result["controls"], True)
    bound_page = pipeline.workspace_trace(result["bound"], True)
    controls_run = _node_run({"scripts": _scripts(controls_page)}, _FLOW_PROGRAM)
    bound_run = _node_run({"scripts": _scripts(bound_page)}, _FLOW_PROGRAM)
    assert controls_run["states"] == bound_run["states"]
    captures = {item["name"]: item for item in bound_run["captures"]}
    initial = captures["initial"]
    assert initial["queueText"] == "队列：空"
    assert initial["disabled"] == {"next": False, "back": True, "runAll": False, "reset": False}
    assert initial["tree"]["children"][0]["classes"] == ["empty-hint"]
    assert initial["tree"]["children"][0]["text"] == "（空队列）"
    step1 = captures["next1"]
    assert step1["state"]["queue"] == ["D"] and step1["queueText"] == "队列：D"
    assert step1["explain"] == "入队 D：放到队尾（最右端）。"
    assert step1["tree"]["children"][0]["classes"] == ["cell", "is-front", "is-rear"]
    assert [node["text"] for node in step1["tree"]["children"][0]["children"][0]["children"]] == ["队首", "队尾"]
    step2 = captures["next2"]
    assert step2["state"]["queue"] == ["D", "E"] and step2["queueText"] == "队列：DE"
    assert step2["tree"]["children"][0]["classes"] == ["cell", "is-front"]
    assert step2["tree"]["children"][1]["classes"] == ["cell", "is-rear"]
    step3 = captures["next3"]
    assert step3["state"]["queue"] == ["E"] and step3["queueText"] == "队列：E"
    assert step3["explain"] == "出队：从队首（最左端）移出 D。"
    assert step3["tree"]["children"][0]["classes"] == ["cell", "is-front", "is-rear"]
    step5 = captures["next5"]
    assert step5["state"]["queue"] == ["F"] and step5["state"]["done"] is True
    assert step5["queueText"] == "队列：F"
    assert step5["disabled"]["next"] is True and step5["disabled"]["runAll"] is True
    back = captures["back"]
    assert back["state"]["queue"] == ["E", "F"] and back["queueText"] == "队列：EF"
    assert back["state"]["done"] is False and back["disabled"]["next"] is False
    reset = captures["reset"]
    assert reset["state"]["queue"] == [] and reset["queueText"] == "队列：空"
    assert reset["disabled"]["back"] is True
    run_all = captures["runAll"]
    assert run_all["state"]["queue"] == ["F"] and run_all["state"]["done"] is True
    assert run_all["disabled"]["next"] is True and run_all["disabled"]["runAll"] is True
    for name in ("initial", "next2", "next3", "next5", "back", "reset", "runAll"):
        assert captures[name]["status"].startswith("第 ") or captures[name]["status"].startswith("已完成")


def test_byte_and_digest_measurements_are_stable():
    result = r1_view.build(synthetic_page())
    sizes = {name: len(html.encode("utf-8")) for name, html in result.items()}
    helper_bytes = len(_extract_helper(result["bound"]).encode("utf-8"))
    assert sizes["original"] > 0 and sizes["controls"] > 0 and sizes["bound"] > 0
    assert helper_bytes > 0
    assert sizes["controls"] < sizes["original"]
    assert sizes["bound"] > sizes["controls"] - helper_bytes
    digests = {name: _digest(html) for name, html in result.items()}
    assert len(set(digests.values())) == 3
