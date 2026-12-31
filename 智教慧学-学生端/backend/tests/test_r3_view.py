"""R3-V 跨题展示离线自测：四组片段、单一注入、合成 DOM 与冻结清单。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import r1_view
import r3_view
from app.services import visual_pipeline as pipeline


EXPECTED_SOURCE_SHA = "e906d5a5241c09855c7779d9e2e3f24dd56fdf119efdde46108fa83cb087880f"
WIDTHS = (360, 390, 768, 960)
STACK_PATHS = ("P", "ABCUP", "AAPP", "ABPUCP", "AZCP", "CAP", "BCUP", "APU", "AUCP")
STACK_REBUILD = {"ABCUP": 3, "ABPUCP": 3, "BCUP": 2}
STACK_TOKENS = {"A": "pushA", "B": "pushB", "C": "pushC", "P": "pop", "U": "back", "Z": "reset"}
STACK_CONTROLS = (
    ("pushA", "A", "压入 A"),
    ("pushB", "B", "压入 B"),
    ("pushC", "C", "压入 C"),
    ("pop", "P", "弹出"),
    ("back", None, "回退"),
    ("reset", None, "复位"),
)
STACK_FALLBACK = "选择压入 A/B/C 或弹出。"
FIFO_MAIN_PATHS = ("N", "NN", "NNN", "NNNN", "NNNNN", "NNNB", "NF", "FB", "NNZ")
FIFO_SPECS = (
    ("initial", ""),
    *((path, path) for path in FIFO_MAIN_PATHS),
    ("F", "F"),
    ("restore_nn", "NN"),
    ("NNNBN", "NNNBN"),
    ("NNZN", "NNZN"),
)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _layer(text: str) -> dict:
    data = text.encode("utf-8")
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


@pytest.fixture(scope="session")
def source_html() -> str:
    value = os.environ.get("R3_SOURCE")
    if not value:
        pytest.skip("缺少 R3_SOURCE，跳过依赖原片段的构建与清单检查")
    path = Path(value)
    if not path.is_file():
        pytest.skip(f"R3_SOURCE 不存在：{path}")
    current = json.loads(path.read_text(encoding="utf-8"))
    for _ in range(4):
        if isinstance(current, str):
            current = json.loads(current)
            continue
        if isinstance(current, dict) and isinstance(current.get("html"), str):
            html = current["html"]
            break
        current = json.dumps(current)
    else:
        raise AssertionError("R3_SOURCE 未解析出 html")
    assert _digest(html) == EXPECTED_SOURCE_SHA
    return html


def _scripts(html: str) -> list[str]:
    return [match.group(1) for match in re.finditer(r"<script\b[^>]*>(.*?)</script\s*>", html, re.I | re.S)]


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
    this.dataset = {};
    this.textContent = '';
    this.disabled = false;
    this.onclick = null;
    this.id = '';
    this._innerHTML = '';
    this._parent = null;
    this._removed = false;
    this.classList = new FakeClassList(this);
  }
  get children(){ return this._children; }
  get firstChild(){ return this._children[0] || null; }
  appendChild(child){ child._parent = this; this._children.push(child); return child; }
  removeChild(child){
    const index = this._children.indexOf(child);
    if(index >= 0){ this._children.splice(index, 1); child._parent = null; }
    return child;
  }
  setAttribute(name, value){
    name = String(name);
    const text = String(value);
    this.attributes[name] = text;
    if(name === 'id') this.id = text;
    if(name.startsWith('data-')){
      const key = name.slice(5).replace(/-([a-z])/g, function(_, ch){ return ch.toUpperCase(); });
      this.dataset[key] = text;
    }
  }
  getAttribute(name){
    return Object.prototype.hasOwnProperty.call(this.attributes, name) ? this.attributes[name] : null;
  }
  get className(){ return this._classes.join(' '); }
  set className(value){ this._classes = String(value).trim().split(/\s+/).filter(Boolean); }
  set innerHTML(value){ this._innerHTML = String(value); this._children = []; }
  get innerHTML(){ return this._innerHTML; }
  remove(){ this._removed = true; if(this._parent) this._parent.removeChild(this); }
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
  function run(){
    const container = new FakeEl('div');
    const stale = new FakeEl('div');
    stale.textContent = '旧内容';
    container.appendChild(stale);
    const explain = new FakeEl('div');
    if(payload.mode === 'new') drawDisplay(container, test.items, test.labels, test.emptyText, test.explanation, explain);
    else drawDisplay(container, test.items, test.labels, test.explanation, explain);
    return { container: serialize(container), explanation: explain.textContent };
  }
  const first = run();
  const again = new FakeEl('div');
  const explainAgain = new FakeEl('div');
  if(payload.mode === 'new') drawDisplay(again, test.items, test.labels, test.emptyText, test.explanation, explainAgain);
  else drawDisplay(again, test.items, test.labels, test.explanation, explainAgain);
  if(payload.mode === 'new') drawDisplay(again, test.items, test.labels, test.emptyText, test.explanation, explainAgain);
  else drawDisplay(again, test.items, test.labels, test.explanation, explainAgain);
  return { first: first, repeated: { container: serialize(again), explanation: explainAgain.textContent } };
});
process.stdout.write(JSON.stringify(results));
"""

_FLOW_PROGRAM = _FAKE_DOM + r"""
const fs = require('fs');
const vm = require('vm');
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
function makePage(){
  const elements = {};
  for(const spec of payload.elements){
    const el = new FakeEl(spec.tag || 'div');
    el.id = spec.id;
    el.setAttribute('id', spec.id);
    if(spec.text != null) el.textContent = String(spec.text);
    if(spec.trace != null) el.dataset.trace = String(spec.trace);
    elements[spec.id] = el;
  }
  const traceButtons = payload.elements.filter(spec => spec.trace != null).map(spec => elements[spec.id]);
  const document = {
    getElementById: id => elements[id] || null,
    querySelector: selector => (typeof selector === 'string' && selector.charAt(0) === '#')
      ? (elements[selector.slice(1)] || null)
      : null,
    querySelectorAll: selector => selector === 'button[data-trace]' ? traceButtons : [],
    createElement: tag => new FakeEl(tag),
    body: new FakeEl('body'),
  };
  const states = [];
  const listeners = {};
  const LearningUI = {
    stateChanged(snapshot){ states.push(JSON.parse(JSON.stringify(snapshot))); },
    on(name, fn){ listeners[name] = fn; },
  };
  const context = vm.createContext({
    document: document,
    LearningUI: LearningUI,
    TextEncoder: global.TextEncoder,
    structuredClone: global.structuredClone,
    console: console,
  });
  vm.runInContext(payload.scripts.join('\n;\n'), context, { timeout: 5000 });
  return {
    elements: elements,
    states: states,
    restore(saved){ if(listeners.restore) listeners.restore(saved); },
  };
}
function capture(page, token, delta){
  const out = {
    token: token,
    delta: delta,
    state: page.states.length ? page.states[page.states.length - 1] : null,
    text: page.elements[payload.report.text].textContent,
    feedback: page.elements[payload.report.feedback].textContent,
    notice: page.elements[payload.report.notice].textContent,
    tree: serialize(page.elements[payload.report.view]),
    controls: {},
  };
  for(const id of payload.report.buttons){
    const el = page.elements[id];
    out.controls[id] = { disabled: !!el.disabled, text: el.textContent };
  }
  return out;
}
const output = [];
for(const width of payload.widths){
  for(const scenario of payload.scenarios){
    let page = makePage();
    const record = {
      width: width,
      name: scenario.name,
      initial: capture(page, 'initial', 0),
      steps: [],
      restores: [],
      final: null,
    };
    scenario.tokens.forEach((token, index) => {
      const before = page.states.length;
      page.elements[token].onclick();
      const delta = page.states.length - before;
      record.steps.push(capture(page, token, delta));
      if(scenario.rebuildAfter === index + 1){
        const saved = JSON.parse(JSON.stringify(page.states[page.states.length - 1]));
        const noticeBefore = page.elements[payload.report.notice].textContent;
        page = makePage();
        const beforeRestore = page.states.length;
        page.restore(saved);
        const restoreDelta = page.states.length - beforeRestore;
        record.restores.push({
          afterStep: index + 1,
          saved: saved,
          noticeBefore: noticeBefore,
          capture: capture(page, 'restore', restoreDelta),
        });
      }
    });
    record.final = capture(page, 'final', 0);
    output.push(record);
  }
}
process.stdout.write(JSON.stringify(output));
"""


def _node_run(payload: dict, program: str):
    node = shutil.which("node")
    if not node:
        raise AssertionError("需要本机 node 执行离线合成样本")
    completed = subprocess.run(
        [node, "-e", program],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stderr[-4000:]
    return json.loads(completed.stdout)


def _position_in_code(script: str, offset: int) -> bool:
    index = 0
    quote = None
    depth = 0
    while index < offset:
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
            index += 1
            continue
        if script.startswith("//", index):
            end = script.find("\n", index + 2)
            index = len(script) if end < 0 else end + 1
            continue
        if script.startswith("/*", index):
            end = script.find("*/", index + 2)
            if end < 0:
                return False
            index = end + 2
            continue
        if ch in "{([":
            depth += 1
        elif ch in "})]":
            depth = max(0, depth - 1)
        index += 1
    return quote is None and depth == 0


def _injection_sample() -> str:
    return (
        "<style>.cell {}</style>\n<script>\n"
        + r3_view.DISPLAY_MARKER
        + "\nconst render = (snapshot) => {\n  return snapshot;\n};\n</script>"
    )


def test_build_groups_and_shared_helper_bytes(source_html: str):
    groups = r3_view.build(source_html)
    assert list(groups) == list(r3_view.GROUPS)
    for name, item in groups.items():
        assert set(item) == {"authored", "fragment", "helper"}
        assert isinstance(item["authored"], str) and item["authored"]
        assert isinstance(item["fragment"], str) and item["fragment"]
        assert isinstance(item["helper"], str)
    controls = r1_view.build(source_html)["controls"]
    assert groups["fifo_local"]["authored"] == controls
    assert groups["fifo_local"]["fragment"] == controls
    assert groups["fifo_local"]["helper"] == ""
    assert groups["stack_local"]["authored"] == groups["stack_local"]["fragment"]
    assert groups["stack_local"]["helper"] == ""
    assert _layer(groups["fifo_local"]["helper"]) == _layer("")
    assert _layer(groups["stack_local"]["helper"]) == _layer("")

    shared_helper = r3_view.DISPLAY_HELPER
    for name in ("fifo_shared", "stack_shared"):
        item = groups[name]
        assert item["helper"] == shared_helper
        assert item["authored"].count(r3_view.DISPLAY_MARKER) == 1
        assert item["fragment"] == item["authored"].replace(r3_view.DISPLAY_MARKER, shared_helper)
    assert _digest(groups["fifo_shared"]["helper"]) == _digest(groups["stack_shared"]["helper"])
    assert _layer(groups["fifo_shared"]["helper"]) == _layer(groups["stack_shared"]["helper"])

    for token in (
        "队首", "队尾", "栈底", "栈顶", "空队列", "空栈", "（空队列）", "队列：", "栈：",
        "FIFO", "LIFO", "fifo", "stack", "next", "runAll", "@controls", "innerHTML",
        "outerHTML", "document.write", "eval(", "new Function", "fetch(",
        "XMLHttpRequest", "postMessage", "srcdoc", "window.open", "import(",
    ):
        assert token not in shared_helper, f"共用 helper 含题目专有字面量或禁止能力：{token}"
    for token in ("textContent", "createElement", "removeChild", "firstChild", "empty-hint", "cell", "badges", "badge", "letter"):
        assert token in shared_helper
    assert {"front", "rear", "bottom", "top"} == set(re.findall(r'"(front|rear|bottom|top)"', shared_helper))

    assert len(FIFO_SPECS) == 14
    old_helper = r1_view._display_helper("", "\n")
    assert "（空队列）" in old_helper and "（空队列）" not in shared_helper


def test_shared_groups_preserve_state_controls_style_and_copy(source_html: str):
    groups = r3_view.build(source_html)
    for local_name, shared_name in (("fifo_local", "fifo_shared"), ("stack_local", "stack_shared")):
        local = groups[local_name]["authored"]
        shared = groups[shared_name]["authored"]
        local_style = re.search(r"<style\b[^>]*>(.*?)</style\s*>", local, re.S).group(1)
        shared_style = re.search(r"<style\b[^>]*>(.*?)</style\s*>", shared, re.S).group(1)
        assert local_style == shared_style
        local_body = local[:local.index("<script>")]
        shared_body = shared[:shared.index("<script>")]
        assert local_body == shared_body
        assert _layer(shared)["bytes"] < _layer(local)["bytes"]

    fifo_local = groups["fifo_local"]["authored"]
    fifo_shared = groups["fifo_shared"]["authored"]
    parts_local = r1_view._state_parts(fifo_local)
    parts_shared = r1_view._state_parts(fifo_shared)
    parts_source = r1_view._state_parts(source_html)
    for key in ("fixedInputs", "initial", "applyInput"):
        assert parts_local[key] == parts_shared[key] == parts_source[key]
    assert fifo_local.count("@controls") == 1 and fifo_shared.count("@controls") == 1
    assert "queueView.innerHTML" not in fifo_shared
    assert "explain.textContent" not in fifo_shared
    assert 'drawDisplay(queueView, q, displayLabels, "（空队列）", snapshot.explanation || "", explain);' in fifo_shared
    assert 'queueText.textContent = q.length === 0 ? "队列：空" : "队列：" + q.join("");' in fifo_shared
    assert 'if (backBtn) backBtn.disabled = stepsDone === 0;' in fifo_shared
    assert 'if (nextBtn) nextBtn.disabled = !!snapshot.done;' in fifo_shared
    assert 'if (runAllBtn) runAllBtn.disabled = !!snapshot.done;' in fifo_shared

    stack_local = groups["stack_local"]["authored"]
    stack_shared = groups["stack_shared"]["authored"]
    assert stack_local.startswith("@playTrace:read\n") and stack_shared.startswith("@playTrace:read\n")
    for text in (stack_local, stack_shared):
        assert "@controls" not in text
        assert 'id="next"' not in text and 'id="runAll"' not in text
        assert "innerHTML" not in text
        assert len(re.findall(r"^\s*(?:const|let|var)\s+initial\s*=", _scripts(text)[0], re.M)) == 1
        assert len(re.findall(r"^\s*(?:const|let|var)\s+applyInput\s*=", _scripts(text)[0], re.M)) == 1
        assert len(re.findall(r"^\s*(?:const|let|var)\s+read\s*=", _scripts(text)[0], re.M)) == 1
        assert len(re.findall(r"^\s*(?:const|let|var)\s+render\s*=", _scripts(text)[0], re.M)) == 1
        for control_id, trace, label in STACK_CONTROLS:
            if trace is None:
                pattern = rf'<button id="{control_id}" type="button">{label}</button>'
            else:
                pattern = rf'<button id="{control_id}" type="button" data-trace="{trace}">{label}</button>'
            assert len(re.findall(pattern, text)) == 1, (control_id, label)
        assert 'data-trace="A"' in text and 'data-trace="B"' in text
        assert 'data-trace="C"' in text and 'data-trace="P"' in text
        for token in ("栈：空", "空栈", "栈底", "栈顶", "栈空", "栈满", "压入 ", "弹出 "):
            assert token in text
    assert "feedback.textContent" not in stack_shared
    assert 'drawDisplay(stackView, s, displayLabels, "空栈", snapshot.last || "选择压入 A/B/C 或弹出。", feedback);' in stack_shared
    assert 'stackText.textContent = s.length === 0 ? "栈：空" : "栈：" + s.join("");' in stack_shared
    assert 'if (notice) notice.textContent = "";' in stack_shared


def test_injection_is_single_declaration_site_and_rejects_bad_positions():
    helper = r3_view.DISPLAY_HELPER
    good = _injection_sample()
    fragment = r3_view.inject_helper(good, helper)
    assert fragment == good.replace(r3_view.DISPLAY_MARKER, helper)
    assert fragment.count(helper) == 1
    with pytest.raises(ValueError):
        r3_view.inject_helper(fragment, helper)

    with pytest.raises(ValueError):
        r3_view.inject_helper(good.replace(r3_view.DISPLAY_MARKER + "\n", ""), helper)
    with pytest.raises(ValueError):
        r3_view.inject_helper(good.replace("const render", r3_view.DISPLAY_MARKER + "\nconst render", 1), helper)
    with pytest.raises(ValueError):
        r3_view.inject_helper(good.replace(r3_view.DISPLAY_MARKER, "  " + r3_view.DISPLAY_MARKER, 1), helper)
    inside_render = (
        "<style>.cell {}</style>\n<script>\nconst render = (snapshot) => {\n"
        + r3_view.DISPLAY_MARKER
        + "\n  return snapshot;\n};\n</script>"
    )
    with pytest.raises(ValueError):
        r3_view.inject_helper(inside_render, helper)
    inside_string = (
        "<style></style>\n<script>\nconst text = `start\n"
        + r3_view.DISPLAY_MARKER
        + "\nconst render = (snapshot) => {\n  return snapshot;\n};\n`;\n</script>"
    )
    with pytest.raises(ValueError):
        r3_view.inject_helper(inside_string, helper)
    outside_script = (
        r3_view.DISPLAY_MARKER
        + "\nconst render = (snapshot) => {};\n<script>\nconst x = 1;\n</script>"
    )
    with pytest.raises(ValueError):
        r3_view.inject_helper(outside_script, helper)
    with pytest.raises(ValueError):
        r3_view.inject_helper(good, "")
    with pytest.raises(ValueError):
        r3_view.inject_helper(good, helper + r3_view.DISPLAY_MARKER)
    # 公开实现与内部扫描规则保持同一判定
    start, end, script = r3_view._script_span(good)
    marker = good.index(r3_view.DISPLAY_MARKER)
    assert start <= marker < end
    assert _position_in_code(script, marker - start)


def test_old_empty_hint_misleads_stack_and_new_helper_parameterizes():
    old_helper = r1_view._display_helper("", "\n")
    new_helper = r3_view.DISPLAY_HELPER
    cases = [{"items": [], "labels": [], "emptyText": "空栈", "explanation": "栈空：没有元素可以弹出。"}]
    old_output = _node_run({"helper": old_helper, "mode": "old", "cases": cases}, _HELPER_PROGRAM)
    new_output = _node_run({"helper": new_helper, "mode": "new", "cases": cases}, _HELPER_PROGRAM)
    old_hint = old_output[0]["first"]["container"]["children"]
    new_hint = new_output[0]["first"]["container"]["children"]
    assert len(old_hint) == 1 and old_hint[0]["text"] == "（空队列）"
    assert len(new_hint) == 1 and new_hint[0]["text"] == "空栈"
    assert old_output[0]["first"]["explanation"] == "栈空：没有元素可以弹出。"
    assert new_output[0]["first"]["explanation"] == "栈空：没有元素可以弹出。"


def test_shared_helper_synthetic_dom_cases():
    helper = r3_view.DISPLAY_HELPER
    role = lambda kind, text: {"kind": kind, "text": text}
    cases = [
        {"name": "empty-stack", "items": [], "labels": [], "emptyText": "空栈", "explanation": "栈空提示"},
        {"name": "empty-fifo", "items": [], "labels": [], "emptyText": "（空队列）", "explanation": "队空提示"},
        {"name": "double-role", "items": ["S"],
         "labels": [[role("bottom", "栈底"), role("top", "栈顶")]], "emptyText": "空栈",
         "explanation": "单元素同时标记两端"},
        {"name": "same-value-different-roles", "items": ["A", "A"],
         "labels": [[role("bottom", "栈底")], [role("top", "栈顶")]], "emptyText": "空栈",
         "explanation": "同值不同位置"},
        {"name": "special-chars", "items": ["<b>&\""],
         "labels": [[role("top", "<i>标签")]], "emptyText": "<空>",
         "explanation": "<script>说明</script>"},
        {"name": "invalid-role", "items": ["X"],
         "labels": [["坏", None, {}, role("evil", "坏角色"), role("x y", "坏类名"),
                    role("TOP", "大写不合法"), role("top", "栈顶")]], "emptyText": "空栈",
         "explanation": "只接受固定白名单角色"},
        {"name": "caller-mapping", "items": ["C", "A", "B"],
         "labels": [[role("front", "队首")], [], [role("rear", "队尾")]], "emptyText": "（空队列）",
         "explanation": "映射由调用方决定"},
        {"name": "null-empty-and-explanation", "items": [], "labels": [],
         "emptyText": None, "explanation": None},
    ]
    output = _node_run({"helper": helper, "mode": "new", "cases": cases}, _HELPER_PROGRAM)
    by_name = {case["name"]: item for case, item in zip(cases, output)}
    for name, item in by_name.items():
        assert item["repeated"] == item["first"], name

    empty = by_name["empty-stack"]["first"]
    assert len(empty["container"]["children"]) == 1
    hint = empty["container"]["children"][0]
    assert hint["tag"] == "DIV" and hint["classes"] == ["empty-hint"]
    assert hint["text"] == "空栈" and empty["explanation"] == "栈空提示"
    fifo_empty = by_name["empty-fifo"]["first"]["container"]["children"][0]
    assert fifo_empty["classes"] == ["empty-hint"] and fifo_empty["text"] == "（空队列）"

    double = by_name["double-role"]["first"]["container"]["children"]
    assert len(double) == 1
    assert double[0]["classes"] == ["cell", "is-bottom", "is-top"]
    badges = double[0]["children"][0]["children"]
    assert [node["text"] for node in badges] == ["栈底", "栈顶"]
    assert [node["classes"] for node in badges] == [["badge", "bottom"], ["badge", "top"]]
    assert double[0]["children"][1]["text"] == "S"

    same = by_name["same-value-different-roles"]["first"]["container"]["children"]
    assert [cell["children"][1]["text"] for cell in same] == ["A", "A"]
    assert [cell["classes"] for cell in same] == [["cell", "is-bottom"], ["cell", "is-top"]]
    assert [cell["children"][0]["children"][0]["text"] for cell in same] == ["栈底", "栈顶"]

    special = by_name["special-chars"]["first"]
    cell = special["container"]["children"][0]
    assert cell["children"][1]["text"] == "<b>&\""
    assert cell["children"][0]["children"][0]["text"] == "<i>标签"
    assert special["container"]["children"][0]["classes"] == ["cell", "is-top"]
    assert special["explanation"] == "<script>说明</script>"

    invalid = by_name["invalid-role"]["first"]["container"]["children"]
    assert len(invalid) == 1
    assert invalid[0]["classes"] == ["cell", "is-top"]
    invalid_badges = invalid[0]["children"][0]["children"]
    assert len(invalid_badges) == 1
    assert invalid_badges[0]["classes"] == ["badge", "top"] and invalid_badges[0]["text"] == "栈顶"

    mapped = by_name["caller-mapping"]["first"]["container"]["children"]
    assert [cell["classes"] for cell in mapped] == [["cell", "is-front"], ["cell"], ["cell", "is-rear"]]
    assert [cell["children"][0]["children"][0]["text"] for cell in mapped[:1] + mapped[2:]] == ["队首", "队尾"]

    nulls = by_name["null-empty-and-explanation"]["first"]
    assert nulls["container"]["children"][0]["text"] == ""
    assert nulls["explanation"] == ""


def test_assembly_checks_and_repeated_assembly(source_html: str):
    groups = r3_view.build(source_html)
    assembled = {}
    for name, item in groups.items():
        page = pipeline.workspace_trace(item["fragment"], True)
        pipeline.check_html(page)
        assert pipeline.workspace_trace(page, True) == page
        assert pipeline.workspace_trace(item["fragment"], True) == page
        assert "@playTrace:" not in page
        assembled[name] = page
    fifo_page = assembled["fifo_local"]
    assert fifo_page.count('aria-label="播放控制"') == 1
    for control in ("next", "back", "runAll", "reset"):
        assert fifo_page.count(f'id="{control}"') == 1
    assert "@controls" not in fifo_page
    for name in ("stack_local", "stack_shared"):
        page = assembled[name]
        assert page.count('data-trace="A"') == 1
        assert page.count('data-trace="B"') == 1
        assert page.count('data-trace="C"') == 1
        assert page.count('data-trace="P"') == 1
        assert 'aria-label="播放控制"' not in page
        assert 'id="next"' not in page and 'id="runAll"' not in page
    assert pipeline.workspace_trace(groups["stack_shared"]["fragment"], True) == assembled["stack_shared"]
    assert pipeline.workspace_trace(groups["fifo_shared"]["fragment"], True) == assembled["fifo_shared"]


def _stack_state(inputs: list[str]) -> dict:
    stack: list[str] = []
    last = ""
    for token in inputs:
        if token == "P":
            removed = stack.pop()
            last = "弹出 " + removed
        else:
            stack.append(token)
            last = "压入 " + token
    return {"stack": stack, "last": last, "index": len(inputs), "inputs": list(inputs)}


def _stack_click(state: dict, token: str) -> tuple[dict, str, bool]:
    stack = list(state["stack"])
    inputs = list(state["inputs"])
    if token in ("A", "B", "C"):
        if len(stack) >= 2:
            return state, "栈满", False
        inputs.append(token)
        return _stack_state(inputs), "", True
    if token == "P":
        if not stack:
            return state, "栈空", False
        inputs.append("P")
        return _stack_state(inputs), "", True
    if token == "U":
        inputs = inputs[:-1]
        return _stack_state(inputs), "", True
    if token == "Z":
        return _stack_state([]), "", True
    raise AssertionError(f"未知栈操作：{token}")


def _stack_tree(stack: list[str]) -> dict:
    root = {"tag": "DIV", "classes": [], "attributes": {"id": "stackView"}, "text": "", "children": []}
    if not stack:
        root["children"].append({
            "tag": "DIV", "classes": ["empty-hint"], "attributes": {}, "text": "空栈", "children": [],
        })
        return root
    cells = []
    for index, value in enumerate(stack):
        classes = ["cell"]
        if index == 0:
            classes.append("is-bottom")
        if index == len(stack) - 1:
            classes.append("is-top")
        badges = []
        if index == 0:
            badges.append({"tag": "SPAN", "classes": ["badge", "bottom"], "attributes": {}, "text": "栈底", "children": []})
        if index == len(stack) - 1:
            badges.append({"tag": "SPAN", "classes": ["badge", "top"], "attributes": {}, "text": "栈顶", "children": []})
        cells.append({
            "tag": "DIV",
            "classes": classes,
            "attributes": {"role": "listitem"},
            "text": "",
            "children": [
                {"tag": "DIV", "classes": ["badges"], "attributes": {}, "text": "", "children": badges},
                {"tag": "SPAN", "classes": ["letter"], "attributes": {}, "text": value, "children": []},
            ],
        })
    return {"tag": "DIV", "classes": [], "attributes": {"id": "stackView"}, "text": "", "children": cells}


def _stack_text(stack: list[str]) -> str:
    return "栈：空" if not stack else "栈：" + "".join(stack)


def _stack_feedback(last: str) -> str:
    return last or STACK_FALLBACK


def _stack_controls() -> dict:
    return {
        control_id: {"disabled": False, "text": label}
        for control_id, _, label in STACK_CONTROLS
    }


def _stack_flow_payload(html: str) -> dict:
    elements = []
    for control_id, trace, label in STACK_CONTROLS:
        spec = {"id": control_id, "tag": "button", "text": label}
        if trace is not None:
            spec["trace"] = trace
        elements.append(spec)
    elements.extend([
        {"id": "stackView", "tag": "div"},
        {"id": "stackText", "tag": "div"},
        {"id": "feedback", "tag": "div"},
        {"id": "notice", "tag": "div"},
    ])
    scenarios = []
    for path in STACK_PATHS:
        scenarios.append({
            "name": path,
            "tokens": [STACK_TOKENS[token] for token in path],
            "rebuildAfter": STACK_REBUILD.get(path),
        })
    return {
        "scripts": _scripts(html),
        "elements": elements,
        "report": {
            "view": "stackView",
            "text": "stackText",
            "feedback": "feedback",
            "notice": "notice",
            "buttons": [control_id for control_id, _, _ in STACK_CONTROLS],
        },
        "scenarios": scenarios,
        "widths": list(WIDTHS),
    }


def _assert_stack_capture(capture: dict, state: dict, expected_delta: int, token: str, rejection: str = ""):
    assert capture["token"] == token
    assert capture["delta"] == expected_delta
    assert capture["state"] == state
    assert capture["text"] == _stack_text(state["stack"])
    assert capture["feedback"] == _stack_feedback(state["last"])
    if rejection:
        assert rejection in capture["notice"]
    else:
        assert capture["notice"] == ""
    assert capture["tree"] == _stack_tree(state["stack"])
    assert capture["controls"] == _stack_controls()


def test_stack_runtime_flows_four_widths_and_restore(source_html: str):
    groups = r3_view.build(source_html)
    records_by_group = {}
    for group in ("stack_local", "stack_shared"):
        page = pipeline.workspace_trace(groups[group]["fragment"], True)
        pipeline.check_html(page)
        records = _node_run(_stack_flow_payload(page), _FLOW_PROGRAM)
        assert len(records) == len(WIDTHS) * len(STACK_PATHS)
        records_by_group[group] = records
        index = {(record["width"], record["name"]): record for record in records}
        for width in WIDTHS:
            for path in STACK_PATHS:
                record = index[(width, path)]
                state = _stack_state([])
                last_rejection = ""
                _assert_stack_capture(record["initial"], state, 0, "initial")
                rebuild_at = STACK_REBUILD.get(path)
                for step_number, token in enumerate(path, 1):
                    click_id = STACK_TOKENS[token]
                    step = record["steps"][step_number - 1]
                    next_state, rejection, success = _stack_click(state, token)
                    last_rejection = rejection if not success else ""
                    _assert_stack_capture(
                        step,
                        next_state,
                        1 if success else 0,
                        click_id,
                        last_rejection,
                    )
                    if rebuild_at == step_number:
                        assert len(record["restores"]) == 1
                        restore = record["restores"][0]
                        assert restore["afterStep"] == step_number
                        assert restore["saved"] == next_state
                        if rejection:
                            assert rejection in restore["noticeBefore"]
                        else:
                            assert restore["noticeBefore"] == ""
                        _assert_stack_capture(restore["capture"], next_state, 1, "restore")
                    state = next_state
                assert len(record["restores"]) == (1 if rebuild_at else 0)
                final = record["final"]
                assert final["token"] == "final" and final["delta"] == 0
                assert final["state"] == state
                assert final["text"] == _stack_text(state["stack"])
                assert final["feedback"] == _stack_feedback(state["last"])
                if last_rejection:
                    assert last_rejection in final["notice"]
                else:
                    assert final["notice"] == ""
                assert final["tree"] == _stack_tree(state["stack"])
                assert final["controls"] == _stack_controls()
    assert records_by_group["stack_local"] == records_by_group["stack_shared"]


def test_manifest_contract_layers_and_exclusive_write(source_html: str):
    groups = r3_view.build(source_html)
    manifest = r3_view.manifest(source_html)
    assert r3_view.manifest(source_html) == manifest
    assert manifest["schema"] == "r3.v1"
    assert manifest["baseline"] == "8057b4e70110b3dbeec4c27d421b60b8df0fd4bd"
    assert list(manifest["groups"]) == list(r3_view.GROUPS)
    assert set(manifest) == {"schema", "baseline", "groups"}

    for name in r3_view.GROUPS:
        entry = manifest["groups"][name]
        assert set(entry) == {"version", "authored", "helper", "fragment", "assembled"}
        assert entry["version"] == f"r3.v1/{name}"
        item = groups[name]
        assert entry["authored"] == _layer(item["authored"])
        assert entry["helper"] == _layer(item["helper"])
        assert entry["fragment"] == _layer(item["fragment"])
        assembled = pipeline.workspace_trace(item["fragment"], True)
        assert entry["assembled"] == _layer(assembled)
        for layer_name in ("authored", "helper", "fragment", "assembled"):
            layer = entry[layer_name]
            assert set(layer) == {"sha256", "bytes"}
            assert re.fullmatch(r"[0-9a-f]{64}", layer["sha256"])
            assert isinstance(layer["bytes"], int) and layer["bytes"] >= 0
        for layer_name in ("authored", "helper", "fragment"):
            payload = item[layer_name].encode("utf-8")
            assert entry[layer_name]["bytes"] == len(payload)
            assert entry[layer_name]["sha256"] == hashlib.sha256(payload).hexdigest()
        assembled_payload = assembled.encode("utf-8")
        assert entry["assembled"]["bytes"] == len(assembled_payload)
        assert entry["assembled"]["sha256"] == hashlib.sha256(assembled_payload).hexdigest()

    assert manifest["groups"]["fifo_local"]["helper"] == _layer("")
    assert manifest["groups"]["stack_local"]["helper"] == _layer("")
    assert manifest["groups"]["fifo_local"]["helper"]["bytes"] == 0
    assert manifest["groups"]["fifo_local"]["helper"]["sha256"] == hashlib.sha256(b"").hexdigest()
    assert manifest["groups"]["fifo_shared"]["helper"] == manifest["groups"]["stack_shared"]["helper"]

    fifo_local = manifest["groups"]["fifo_local"]["authored"]["bytes"]
    fifo_shared = manifest["groups"]["fifo_shared"]["authored"]["bytes"]
    stack_local = manifest["groups"]["stack_local"]["authored"]["bytes"]
    stack_shared = manifest["groups"]["stack_shared"]["authored"]["bytes"]
    helper_bytes = manifest["groups"]["fifo_shared"]["helper"]["bytes"]
    assert fifo_shared < fifo_local
    assert stack_shared < stack_local
    assert fifo_shared + stack_shared + helper_bytes < fifo_local + stack_local
    assert manifest["groups"]["fifo_shared"]["helper"]["bytes"] == manifest["groups"]["stack_shared"]["helper"]["bytes"]

    out_value = os.environ.get("R3_OUT")
    if out_value:
        out_dir = Path(out_value)
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / "manifest.json"
        text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        with target.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        assert target.read_text(encoding="utf-8") == text
        with pytest.raises(FileExistsError):
            with target.open("x", encoding="utf-8", newline="\n"):
                pass
