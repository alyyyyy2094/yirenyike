"""生成式 UI 第三轮 R3-V 跨题展示离线构造。

只离线生成 FIFO 与栈的 local/shared 四组未装配片段，并计算冻结清单。
"""
from __future__ import annotations

import hashlib
import re

import r1_view
from app.services import visual_pipeline as pipeline

BASELINE = "8057b4e70110b3dbeec4c27d421b60b8df0fd4bd"
DISPLAY_MARKER = "/*R3_DISPLAY*/"
GROUPS = ("fifo_local", "fifo_shared", "stack_local", "stack_shared")

DISPLAY_HELPER = """function drawDisplay(container, items, labels, emptyText, explanation, explainNode) {
  while (container.firstChild) container.removeChild(container.firstChild);
  const list = Array.isArray(items) ? items : [];
  if (list.length === 0) {
    const hint = document.createElement("div");
    hint.className = "empty-hint";
    hint.textContent = emptyText == null ? "" : String(emptyText);
    container.appendChild(hint);
  } else {
    list.forEach(function (value, index) {
      const roles = labels && Array.isArray(labels[index]) ? labels[index] : [];
      const cell = document.createElement("div");
      cell.className = "cell";
      cell.setAttribute("role", "listitem");
      const badges = document.createElement("div");
      badges.className = "badges";
      roles.forEach(function (role) {
        if (!role || typeof role !== "object") return;
        const kind = String(role.kind == null ? "" : role.kind);
        if (["front", "rear", "bottom", "top"].indexOf(kind) < 0) return;
        cell.classList.add("is-" + kind);
        const badge = document.createElement("span");
        badge.className = "badge " + kind;
        badge.textContent = role.text == null ? "" : String(role.text);
        badges.appendChild(badge);
      });
      const letter = document.createElement("span");
      letter.className = "letter";
      letter.textContent = value == null ? "" : String(value);
      cell.appendChild(badges);
      cell.appendChild(letter);
      container.appendChild(cell);
    });
  }
  if (explainNode) explainNode.textContent = explanation == null ? "" : String(explanation);
}"""


def _script_span(html: str) -> tuple[int, int, str]:
    matches = list(re.finditer(r"<script\b[^>]*>(.*?)</script\s*>", html, re.I | re.S))
    if len(matches) != 1:
        raise ValueError("片段须包含唯一脚本块")
    match = matches[0]
    return match.start(1), match.end(1), match.group(1)


def _find_matching_brace(text: str, open_index: int) -> int:
    depth = 0
    index = open_index
    quote = None
    while index < len(text):
        ch = text[index]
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
        if text.startswith("//", index):
            end = text.find("\n", index + 2)
            index = len(text) if end < 0 else end + 1
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                raise ValueError("脚本注释未闭合")
            index = end + 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    raise ValueError("脚本花括号未闭合")


def _next_brace(text: str, start: int) -> int:
    index = start
    quote = None
    while index < len(text):
        ch = text[index]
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
        if text.startswith("//", index):
            end = text.find("\n", index + 2)
            index = len(text) if end < 0 else end + 1
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                raise ValueError("脚本注释未闭合")
            index = end + 2
            continue
        if ch == "{":
            return index
        index += 1
    raise ValueError("脚本缺少代码块")


def _display_block_end(text: str, assign_end: int) -> int:
    cursor = assign_end
    while cursor < len(text) and text[cursor].isspace():
        cursor += 1
    if not re.match(r"if\s*\(", text[cursor:]):
        raise ValueError("展示清理后缺少条件分支")
    first = _next_brace(text, cursor + re.match(r"if\s*\(", text[cursor:]).end())
    cursor = _find_matching_brace(text, first) + 1
    while cursor < len(text) and text[cursor].isspace():
        cursor += 1
    if not re.match(r"else\s*\{", text[cursor:]):
        raise ValueError("展示清理缺少 else 分支")
    second = _next_brace(text, cursor)
    return _find_matching_brace(text, second) + 1


def _line_span_for_clear(script: str, anchor: re.Pattern[str]) -> tuple[int, int]:
    matches = list(anchor.finditer(script))
    if len(matches) != 1:
        raise ValueError("展示清理入口缺失或重复")
    match = matches[0]
    line_start = script.rfind("\n", 0, match.start()) + 1
    if script[line_start:match.start()].strip():
        raise ValueError("展示清理入口不在行首")
    end = _display_block_end(script, match.end())
    newline_at = script.find("\n", end)
    tail = script[end:] if newline_at < 0 else script[end:newline_at]
    if tail.strip():
        raise ValueError("展示条件分支后存在多余内容")
    line_end = len(script) if newline_at < 0 else newline_at + 1
    return line_start, line_end


def _remove_line(script: str, pattern: re.Pattern[str]) -> tuple[int, int]:
    matches = list(pattern.finditer(script))
    if len(matches) != 1:
        raise ValueError("说明文字绘制行缺失或重复")
    match = matches[0]
    line_start = script.rfind("\n", 0, match.start()) + 1
    if script[line_start:match.start()].strip():
        raise ValueError("说明文字绘制行不在行首")
    newline_at = script.find("\n", match.end())
    tail = script[match.end():] if newline_at < 0 else script[match.end():newline_at]
    if tail.strip():
        raise ValueError("说明文字绘制行含额外内容")
    return line_start, len(script) if newline_at < 0 else newline_at + 1


def _newline_of(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _insert_marker_before_render(script: str) -> str:
    render = list(re.finditer(
        r"(?m)^([ \t]*)(?:const\s+render\s*=\s*\([^)\r\n]*\)\s*=>|function\s+render\s*\([^)\r\n]*\))\s*\{",
        script,
    ))
    if len(render) != 1:
        raise ValueError("render 声明缺失或重复")
    newline = _newline_of(script)
    position = render[0].start()
    if script.rfind("\n", 0, position) + 1 != position or script[position:render[0].start(1)].strip():
        raise ValueError("render 声明不在行首")
    marked = script[:position] + DISPLAY_MARKER + newline + script[position:]
    if marked.count(DISPLAY_MARKER) != 1:
        raise ValueError("展示注入标记缺失或重复")
    return marked


def _replace_display(html: str, *, clear_anchor: str, explain_pattern: str, call_lines: list[str]) -> str:
    start, end, script = _script_span(html)
    newline = _newline_of(script)
    clear_re = re.compile(clear_anchor, re.M)
    block_start, block_end = _line_span_for_clear(script, clear_re)
    block_indent = re.match(r"[ \t]*", script[block_start:]).group(0)
    block = newline.join(block_indent + line for line in call_lines) + newline
    script = script[:block_start] + block + script[block_end:]
    explain_start, explain_end = _remove_line(script, re.compile(explain_pattern, re.M))
    script = script[:explain_start] + script[explain_end:]
    script = _insert_marker_before_render(script)
    updated = html[:start] + script + html[end:]
    if updated.count(DISPLAY_MARKER) != 1:
        raise ValueError("展示注入标记缺失或重复")
    return updated


def _make_fifo_shared(controls: str) -> str:
    return _replace_display(
        controls,
        clear_anchor=r"queueView\.innerHTML\s*=\s*(['\"])\1\s*;",
        explain_pattern=r"^[ \t]*explain\.textContent\s*=[^\r\n;]*;[ \t]*$",
        call_lines=[
            "const displayLabels = q.map(function (_, index) {",
            "  const roles = [];",
            '  if (index === 0) roles.push({ kind: "front", text: "队首" });',
            '  if (index === q.length - 1) roles.push({ kind: "rear", text: "队尾" });',
            "  return roles;",
            "});",
            'drawDisplay(queueView, q, displayLabels, "（空队列）", snapshot.explanation || "", explain);',
        ],
    )


def _make_stack_shared(local: str) -> str:
    return _replace_display(
        local,
        clear_anchor=r"while\s*\(\s*stackView\.firstChild\s*\)\s*stackView\.removeChild\(stackView\.firstChild\)\s*;",
        explain_pattern=r"^[ \t]*feedback\.textContent\s*=[^\r\n;]*;[ \t]*$",
        call_lines=[
            "const displayLabels = s.map(function (_, index) {",
            "  const roles = [];",
            '  if (index === 0) roles.push({ kind: "bottom", text: "栈底" });',
            '  if (index === s.length - 1) roles.push({ kind: "top", text: "栈顶" });',
            "  return roles;",
            "});",
            'drawDisplay(stackView, s, displayLabels, "空栈", snapshot.last || "选择压入 A/B/C 或弹出。", feedback);',
        ],
    )


def _inside_js_code(script: str, offset: int) -> bool:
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


def inject_helper(authored: str, helper: str) -> str:
    """只替换脚本顶层单一独立声明行的展示注入标记，位置异常直接拒绝。"""
    if not isinstance(authored, str) or not isinstance(helper, str):
        raise ValueError("展示注入输入必须是字符串")
    if not helper.strip() or DISPLAY_MARKER in helper:
        raise ValueError("展示辅助函数无效")
    if authored.count(DISPLAY_MARKER) != 1:
        raise ValueError("展示注入标记缺失或重复")
    pattern = re.compile(r"(?m)^([ \t]*)" + re.escape(DISPLAY_MARKER) + r"[ \t]*\r?\n")
    matches = list(pattern.finditer(authored))
    if len(matches) != 1 or matches[0].group(1):
        raise ValueError("展示注入标记不在独立声明行")
    match = matches[0]
    next_line = authored[match.end():]
    if not re.match(r"(?:const\s+render\s*=\s*\([^)\r\n]*\)\s*=>|function\s+render\s*\([^)\r\n]*\))\s*\{", next_line):
        raise ValueError("展示注入标记位置错位")
    script_start, script_end, script = _script_span(authored)
    if not (script_start <= match.start() < script_end):
        raise ValueError("展示注入标记不在脚本内")
    if not _inside_js_code(script, match.start() - script_start):
        raise ValueError("展示注入标记不在脚本顶层代码位置")
    fragment = authored.replace(DISPLAY_MARKER, helper)
    if fragment.count(helper) != 1:
        raise ValueError("展示辅助函数装配次数不为一次")
    return fragment


def _stack_local() -> str:
    return """@playTrace:read
<style>
#app, #app * { box-sizing: border-box; }
#app {
  --bg: #f7f9fc; --card: #ffffff; --text: #1f2937; --muted: #6b7280;
  --accent: #2563eb; --accent-soft: #dbeafe; --border: #cbd5e1;
  --bottom: #0f766e; --bottom-bg: #ccfbf1; --top: #b45309; --top-bg: #fef3c7;
  --danger: #b91c1c; --danger-bg: #fee2e2;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans SC", sans-serif;
  max-width: 100%; width: 100%; margin: 0 auto; padding: 12px;
  color: var(--text); background: var(--bg); border-radius: 16px;
  overflow-wrap: anywhere; overflow-x: hidden;
}
@media (prefers-color-scheme: dark) {
  #app {
    --bg: #0f172a; --card: #1e293b; --text: #e2e8f0; --muted: #94a3b8;
    --accent: #60a5fa; --accent-soft: #1e3a8a; --border: #334155;
    --bottom: #5eead4; --bottom-bg: #134e4a; --top: #fbbf24; --top-bg: #78350f;
    --danger: #fca5a5; --danger-bg: #7f1d1d;
  }
}
.title { font-size: 18px; margin: 0 0 4px; line-height: 1.3; }
.convention { font-size: 13px; color: var(--muted); margin: 0 0 10px; line-height: 1.45; }
.stack-view {
  display: flex; flex-wrap: nowrap; justify-content: center; align-items: stretch;
  gap: 10px; min-height: 92px; padding: 10px; background: var(--card);
  border: 1px solid var(--border); border-radius: 12px; max-width: 100%; overflow-x: auto;
}
.empty-hint { color: var(--muted); font-size: 15px; padding: 22px 8px; }
.cell {
  position: relative; min-width: 64px; padding: 8px 8px 10px; border: 2px solid var(--border);
  border-radius: 12px; background: var(--card); display: flex; flex-direction: column;
  align-items: center; gap: 4px; flex: 0 0 auto; transition: border-color .15s, background .15s;
}
.cell.is-bottom { border-color: var(--bottom); }
.cell.is-top { border-color: var(--top); }
.cell.is-bottom.is-top { border-color: var(--accent); }
.badges { display: flex; gap: 4px; min-height: 20px; flex-wrap: wrap; justify-content: center; }
.badge { font-size: 11px; line-height: 1; padding: 3px 5px; border-radius: 999px; white-space: nowrap; }
.badge.bottom { color: var(--bottom); background: var(--bottom-bg); }
.badge.top { color: var(--top); background: var(--top-bg); }
.letter { font-size: 28px; font-weight: 700; line-height: 1.1; }
.stack-text {
  margin: 10px 0 0; padding: 10px 12px; font-size: 18px; font-weight: 600;
  background: var(--card); border: 1px solid var(--border); border-radius: 10px;
  text-align: center; overflow-wrap: anywhere;
}
.feedback {
  margin: 8px 0 0; padding: 10px 12px; background: var(--accent-soft);
  border-left: 4px solid var(--accent); border-radius: 8px; font-size: 15px;
  line-height: 1.5; overflow-wrap: anywhere;
}
.notice {
  margin: 8px 0 0; padding: 8px 12px; min-height: 20px; font-size: 14px;
  color: var(--danger); background: var(--danger-bg); border-radius: 8px;
  overflow-wrap: anywhere;
}
.notice:empty { display: none; }
.controls { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.controls button {
  flex: 1 1 calc(33.333% - 8px); min-height: 46px; padding: 10px 12px; font-size: 16px;
  font-weight: 600; border-radius: 10px; border: 1px solid var(--border);
  background: var(--card); color: var(--text); cursor: pointer;
}
.controls button:hover { border-color: var(--accent); }
.controls button:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
#back, #reset { background: transparent; }
@media (max-width: 420px) {
  .title { font-size: 16px; }
  .convention { font-size: 12px; }
}
</style>
<div id="app">
  <h1 class="title">栈演示（容量 2）</h1>
  <p class="convention">约定：栈底在左、栈顶在右；压入追加到右端，弹出移除右端；容量 2。</p>
  <div id="stackView" class="stack-view" role="list" aria-label="栈，栈底在左，栈顶在右"></div>
  <div id="stackText" class="stack-text" aria-live="polite">栈：空</div>
  <div id="feedback" class="feedback" aria-live="polite">选择压入 A/B/C 或弹出。</div>
  <div id="notice" class="notice" role="alert" aria-live="assertive"></div>
  <div id="controls" class="controls">
    <button id="pushA" type="button" data-trace="A">压入 A</button>
    <button id="pushB" type="button" data-trace="B">压入 B</button>
    <button id="pushC" type="button" data-trace="C">压入 C</button>
    <button id="pop" type="button" data-trace="P">弹出</button>
    <button id="back" type="button">回退</button>
    <button id="reset" type="button">复位</button>
  </div>
</div>
<script>
const initial = { stack: [], last: "" };
const applyInput = (state, input) => {
  const stack = Array.isArray(state.stack) ? state.stack.slice() : [];
  const last = typeof state.last === "string" ? state.last : "";
  if (input === "P") {
    if (stack.length === 0) return { stack: stack, last: last };
    const removed = stack.pop();
    return { stack: stack, last: "弹出 " + removed };
  }
  if (input === "A" || input === "B" || input === "C") {
    if (stack.length >= 2) return { stack: stack, last: last };
    stack.push(input);
    return { stack: stack, last: "压入 " + input };
  }
  return { stack: stack, last: last };
};
let current = initial;
const read = (action) => {
  const stack = Array.isArray(current.stack) ? current.stack : [];
  const notice = document.getElementById("notice");
  if (action === "P") {
    if (stack.length === 0) {
      if (notice) notice.textContent = "栈空：没有元素可以弹出。";
      return undefined;
    }
    return "P";
  }
  if (action === "A" || action === "B" || action === "C") {
    if (stack.length >= 2) {
      if (notice) notice.textContent = "栈满：容量为 2，无法压入 " + action + "。";
      return undefined;
    }
    return action;
  }
  if (notice) notice.textContent = "未知操作：" + String(action);
  return undefined;
};
const render = (snapshot) => {
  const s = Array.isArray(snapshot.stack) ? snapshot.stack : [];
  const stackView = document.getElementById("stackView");
  const stackText = document.getElementById("stackText");
  const feedback = document.getElementById("feedback");
  const notice = document.getElementById("notice");
  if (!stackView || !stackText || !feedback) return;
  current = snapshot;
  if (notice) notice.textContent = "";

  while (stackView.firstChild) stackView.removeChild(stackView.firstChild);
  if (s.length === 0) {
    const hint = document.createElement("div");
    hint.className = "empty-hint";
    hint.textContent = "空栈";
    stackView.appendChild(hint);
  } else {
    s.forEach(function (ch, i) {
      const cell = document.createElement("div");
      cell.className = "cell";
      cell.setAttribute("role", "listitem");
      if (i === 0) cell.classList.add("is-bottom");
      if (i === s.length - 1) cell.classList.add("is-top");
      const badges = document.createElement("div");
      badges.className = "badges";
      if (i === 0) {
        const b = document.createElement("span");
        b.className = "badge bottom";
        b.textContent = "栈底";
        badges.appendChild(b);
      }
      if (i === s.length - 1) {
        const b = document.createElement("span");
        b.className = "badge top";
        b.textContent = "栈顶";
        badges.appendChild(b);
      }
      const letter = document.createElement("span");
      letter.className = "letter";
      letter.textContent = ch;
      cell.appendChild(badges);
      cell.appendChild(letter);
      stackView.appendChild(cell);
    });
  }
  stackText.textContent = s.length === 0 ? "栈：空" : "栈：" + s.join("");
  feedback.textContent = snapshot.last || "选择压入 A/B/C 或弹出。";
};
</script>"""


def build(source_html: str) -> dict[str, dict[str, str]]:
    if not isinstance(source_html, str):
        raise ValueError("输入必须是解码后的 HTML 字符串")
    controls = r1_view.build(source_html)["controls"]
    stack_local = _stack_local()
    fifo_shared_authored = _make_fifo_shared(controls)
    stack_shared_authored = _make_stack_shared(stack_local)
    helper = DISPLAY_HELPER
    helper_bytes = {name: helper for name in ("fifo_shared", "stack_shared")}
    groups = {
        "fifo_local": {"authored": controls, "fragment": controls, "helper": ""},
        "fifo_shared": {
            "authored": fifo_shared_authored,
            "fragment": inject_helper(fifo_shared_authored, helper_bytes["fifo_shared"]),
            "helper": helper_bytes["fifo_shared"],
        },
        "stack_local": {"authored": stack_local, "fragment": stack_local, "helper": ""},
        "stack_shared": {
            "authored": stack_shared_authored,
            "fragment": inject_helper(stack_shared_authored, helper_bytes["stack_shared"]),
            "helper": helper_bytes["stack_shared"],
        },
    }
    if set(groups) != set(GROUPS):
        raise ValueError("分组不完整")
    if groups["fifo_shared"]["helper"].encode("utf-8") != groups["stack_shared"]["helper"].encode("utf-8"):
        raise ValueError("两题共用展示辅助函数不一致")
    return groups


def _layer(text: str) -> dict:
    data = text.encode("utf-8")
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def manifest(source_html: str) -> dict:
    groups = build(source_html)
    output_groups = {}
    for name in GROUPS:
        item = groups[name]
        assembled = pipeline.workspace_trace(item["fragment"], True)
        output_groups[name] = {
            "version": f"r3.v1/{name}",
            "authored": _layer(item["authored"]),
            "helper": _layer(item["helper"]),
            "fragment": _layer(item["fragment"]),
            "assembled": _layer(assembled),
        }
    return {"schema": "r3.v1", "baseline": BASELINE, "groups": output_groups}
