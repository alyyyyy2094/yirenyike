"""生成式 UI 首轮 R1-V 展示副本构造。

只离线生成 original、controls、bound 三个未装配片段，不改运行时代码。
遇到缺失锚点、重复标识、结构不符或已装配片段立即抛出 ValueError。
"""
from __future__ import annotations

import re
from collections import Counter
from html.parser import HTMLParser

BUTTON_IDS = ("next", "back", "runAll", "reset")
_BUTTON_SET = frozenset(BUTTON_IDS)
_ATTR_RE = re.compile(
    r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*(?:=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?"""
)
_CSS_CONTROL_SELECTOR = re.compile(
    r"^(?:\.controls(?![-\w])|#controls(?![-\w])|#(?:next|back|runAll|reset)(?![-\w]))"
)


class _IdParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.ids: list[str] = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name.lower() == "id" and value is not None:
                self.ids.append(value)


def _all_ids(html: str) -> list[str]:
    parser = _IdParser()
    parser.feed(html)
    parser.close()
    return parser.ids


def _parse_attrs(raw: str) -> dict[str, str]:
    attrs = {}
    for match in _ATTR_RE.finditer(raw):
        value = next((part for part in match.groups()[1:] if part is not None), "")
        attrs[match.group(1).lower()] = value
    return attrs


def _cdata_ranges(html: str) -> list[tuple[int, int]]:
    pattern = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.I | re.S)
    return [(match.start(), match.end()) for match in pattern.finditer(html)]


def _inside(pos: int, ranges: list[tuple[int, int]]) -> bool:
    return any(start <= pos < end for start, end in ranges)


def _declaration(raw: str) -> tuple[str, int, str]:
    match = re.match(r"@playTrace:(fixedInputs|batch)[ \t]*(\r?\n)", raw)
    if not match:
        raise ValueError("首行不是固定序列或批量的统一轨迹声明")
    if not raw[match.end():].strip():
        raise ValueError("统一轨迹声明缺少正文")
    if any(line.strip() == "@controls" for line in raw.splitlines()):
        raise ValueError("片段已包含 @controls 或存在重复装配声明")
    return match.group(1), match.end(), match.group(2)


def _control_anchor(html: str) -> tuple[int, int]:
    ranges = _cdata_ranges(html)
    anchors = []
    for match in re.finditer(r"<div\b([^>]*)>", html, re.I):
        if _inside(match.start(), ranges):
            continue
        attrs = _parse_attrs(match.group(1))
        if attrs.get("id") == "controls" or "controls" in attrs.get("class", "").split():
            anchors.append(match)
    if len(anchors) != 1:
        raise ValueError("控制组锚点缺失或位置不唯一")
    opening = anchors[0]
    depth = 1
    token = re.compile(r"<div\b[^>]*>|</div\s*>", re.I)
    for match in token.finditer(html, opening.end()):
        if _inside(match.start(), ranges):
            continue
        if match.group(0).lower().startswith("</"):
            depth -= 1
            if depth == 0:
                return opening.start(), match.end()
        else:
            depth += 1
    raise ValueError("控制组锚点没有闭合")


def _validate_control_buttons(html: str, start: int, end: int) -> None:
    opening_end = html.find(">", start) + 1
    inner = html[opening_end:end - len("</div>")]
    buttons = list(re.finditer(r"<button\b([^>]*)>(.*?)</button\s*>", inner, re.I | re.S))
    if len(buttons) != 4:
        raise ValueError("控制组须恰好提供四个播放按钮")
    found = []
    for button in buttons:
        attrs = _parse_attrs(button.group(1))
        name = attrs.get("id")
        if name not in _BUTTON_SET:
            raise ValueError("控制组按钮 ID 不在允许集合")
        found.append(name)
    if len(set(found)) != 4 or set(found) != _BUTTON_SET:
        raise ValueError("控制组四个按钮 ID 须各出现一次")
    rest = inner
    for button in reversed(buttons):
        rest = rest[:button.start()] + rest[button.end():]
    rest = re.sub(r"<!--.*?-->", "", rest, flags=re.S)
    if rest.strip():
        raise ValueError("控制组包含额外内容，拒绝猜测删除范围")


def _split_selectors(header: str) -> list[str]:
    parts, depth, start = [], 0, 0
    quote = None
    index = 0
    while index < len(header):
        ch = header[index]
        if quote:
            if ch == "\\":
                index += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(header[start:index])
            start = index + 1
        index += 1
    parts.append(header[start:])
    return [part for part in parts if part.strip()]


def _control_only_rule(header: str) -> bool:
    selectors = _split_selectors(header)
    return bool(selectors) and all(_CSS_CONTROL_SELECTOR.match(item.strip()) for item in selectors)


def _strip_control_css(css: str) -> tuple[str, int]:
    output = []
    removed = 0
    index = 0
    length = len(css)
    while index < length:
        if css.startswith("/*", index):
            end = css.find("*/", index + 2)
            if end < 0:
                output.append(css[index:])
                break
            output.append(css[index:end + 2])
            index = end + 2
            continue
        if css[index].isspace():
            output.append(css[index])
            index += 1
            continue
        cursor = index
        depth = 0
        quote = None
        while cursor < length:
            ch = css[cursor]
            if quote:
                if ch == "\\":
                    cursor += 2
                    continue
                if ch == quote:
                    quote = None
            elif ch in "\"'":
                quote = ch
            elif ch in "([":
                depth += 1
            elif ch in ")]":
                depth = max(0, depth - 1)
            elif ch in "{;}" and depth == 0:
                break
            cursor += 1
        if cursor >= length:
            output.append(css[index:])
            break
        if css[cursor] in ";}" :
            output.append(css[index:cursor + 1])
            index = cursor + 1
            continue
        header = css[index:cursor]
        close = cursor + 1
        depth = 1
        quote = None
        while close < length and depth > 0:
            ch = css[close]
            if quote:
                if ch == "\\":
                    close += 2
                    continue
                if ch == quote:
                    quote = None
            elif ch in "\"'":
                quote = ch
            elif css.startswith("/*", close):
                end = css.find("*/", close + 2)
                if end < 0:
                    raise ValueError("样式注释未闭合")
                close = end + 2
                continue
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            close += 1
        if depth != 0:
            raise ValueError("样式规则未闭合")
        body = css[cursor + 1:close - 1]
        title = header.strip()
        if title.startswith("@"):
            if title.startswith(("@media", "@supports", "@layer", "@container")):
                nested, nested_removed = _strip_control_css(body)
                if nested_removed and not nested.strip():
                    removed += nested_removed
                    index = close
                    continue
                output.append(header + "{" + nested + "}")
                removed += nested_removed
            else:
                output.append(css[index:close])
        elif _control_only_rule(header):
            removed += 1
        else:
            output.append(css[index:close])
        index = close
    return "".join(output), removed


def _erase_block_edit(text: str, start: int, end: int) -> tuple[int, int, str]:
    line_start = text.rfind("\n", 0, start) + 1
    begin = start
    if not text[line_start:start].strip():
        begin = line_start
    finish = end
    while finish < len(text) and text[finish] in " \t":
        finish += 1
    line_end = text.find("\n", finish)
    if line_end >= 0 and not text[finish:line_end].strip():
        finish = line_end + 1
    return begin, finish, ""


def _apply_edits(text: str, edits: list[tuple[int, int, str]]) -> str:
    ordered = sorted(edits, key=lambda item: (item[0], item[1]), reverse=True)
    previous = len(text) + 1
    for start, end, replacement in ordered:
        if end > previous:
            raise ValueError("替换范围重叠")
        text = text[:start] + replacement + text[end:]
        previous = start
    return text


def _make_controls(raw: str) -> str:
    _, decl_end, newline = _declaration(raw)
    ids = _all_ids(raw)
    duplicated = [name for name, count in Counter(ids).items() if count > 1]
    if duplicated:
        raise ValueError("片段存在重复 ID")
    start, end = _control_anchor(raw)
    _validate_control_buttons(raw, start, end)
    edits = [_erase_block_edit(raw, start, end)]
    removed_css = 0
    for match in re.finditer(r"<style\b[^>]*>(.*?)</style\s*>", raw, re.I | re.S):
        css = match.group(1)
        stripped, removed = _strip_control_css(css)
        removed_css += removed
        if stripped != css:
            edits.append((match.start(1), match.end(1), stripped))
    if removed_css == 0:
        raise ValueError("缺少专属播放控件样式")
    edits.append((decl_end, decl_end, "@controls" + newline))
    controls = _apply_edits(raw, edits)
    lines = controls.splitlines()
    if len(lines) < 2 or lines[0].splitlines()[0] != raw.splitlines()[0] or lines[1] != "@controls":
        raise ValueError("未能把 @controls 放到第二行")
    remaining_ids = _all_ids(controls)
    if any(name in _BUTTON_SET for name in remaining_ids):
        raise ValueError("controls 仍残留手写控制按钮标识")
    if any(count > 1 for count in Counter(remaining_ids).values()):
        raise ValueError("controls 出现重复 ID")
    for match in re.finditer(r"<style\b[^>]*>(.*?)</style\s*>", controls, re.I | re.S):
        _, still_removed = _strip_control_css(match.group(1))
        if still_removed:
            raise ValueError("controls 仍存在专属播放控件样式")
    return controls


def _script_block(html: str) -> tuple[int, int, str]:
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


def _display_hint_end(text: str, assign_end: int) -> int:
    cursor = assign_end
    while cursor < len(text) and text[cursor].isspace():
        cursor += 1
    match = re.match(r"if\s*\(", text[cursor:])
    if not match:
        raise ValueError("展示清理后缺少条件分支")
    first = _next_brace(text, cursor + match.end())
    cursor = _find_matching_brace(text, first) + 1
    while cursor < len(text) and text[cursor].isspace():
        cursor += 1
    if not re.match(r"else\s*\{", text[cursor:]):
        raise ValueError("展示清理缺少 else 分支")
    second = _next_brace(text, cursor + 4)
    return _find_matching_brace(text, second) + 1


def _state_parts(html: str) -> dict[str, str]:
    _, _, script = _script_block(html)
    parts = {}
    for name in ("fixedInputs", "initial", "applyInput"):
        matches = list(re.finditer(rf"(?m)^[ \t]*(?:const|let|var)\s+{name}\s*=", script))
        if len(matches) != 1:
            raise ValueError(f"状态声明 {name} 缺失或重复")
        start = matches[0].start()
        depth = 0
        index = start
        quote = None
        end = None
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
                index += 1
                continue
            if script.startswith("//", index):
                line_end = script.find("\n", index + 2)
                index = len(script) if line_end < 0 else line_end + 1
                continue
            if script.startswith("/*", index):
                comment_end = script.find("*/", index + 2)
                if comment_end < 0:
                    raise ValueError("脚本注释未闭合")
                index = comment_end + 2
                continue
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif ch == ";" and depth == 0:
                end = index + 1
                break
            index += 1
        if end is None:
            raise ValueError(f"状态声明 {name} 未闭合")
        parts[name] = script[start:end]
    return parts


def _display_helper(indent: str, newline: str) -> str:
    lines = [
        "function drawDisplay(container, items, labels, explanation, explainNode) {",
        "  while (container.firstChild) container.removeChild(container.firstChild);",
        "  const list = Array.isArray(items) ? items : [];",
        "  if (list.length === 0) {",
        '    const hint = document.createElement("div");',
        '    hint.className = "empty-hint";',
        '    hint.textContent = "（空队列）";',
        "    container.appendChild(hint);",
        "  } else {",
        "    list.forEach(function (value, index) {",
        "      const roles = labels && Array.isArray(labels[index]) ? labels[index] : [];",
        '      const cell = document.createElement("div");',
        '      cell.className = "cell";',
        '      cell.setAttribute("role", "listitem");',
        "      roles.forEach(function (role) {",
        "        if (role && role.kind) cell.classList.add(\"is-\" + role.kind);",
        "      });",
        '      const badges = document.createElement("div");',
        '      badges.className = "badges";',
        "      roles.forEach(function (role) {",
        "        if (!role) return;",
        '        const badge = document.createElement("span");',
        '        badge.className = "badge" + (role.kind ? " " + role.kind : "");',
        '        badge.textContent = String(role.text == null ? "" : role.text);',
        "        badges.appendChild(badge);",
        "      });",
        '      const letter = document.createElement("span");',
        '      letter.className = "letter";',
        "      letter.textContent = String(value);",
        "      cell.appendChild(badges);",
        "      cell.appendChild(letter);",
        "      container.appendChild(cell);",
        "    });",
        "  }",
        '  if (explainNode) explainNode.textContent = explanation == null ? "" : String(explanation);',
        "}",
    ]
    return newline.join(indent + line for line in lines)


def _make_bound(controls: str) -> str:
    offset, limit, script = _script_block(controls)
    render_matches = list(re.finditer(
        r"(?m)^([ \t]*)(?:const\s+render\s*=\s*\([^)\r\n]*\)\s*=>|function\s+render\s*\([^)\r\n]*\))\s*\{",
        script,
    ))
    if len(render_matches) != 1:
        raise ValueError("render 声明缺失或重复")
    if script.count("innerHTML") != 1:
        raise ValueError("动态 HTML 清理位置不唯一")
    inner = re.search(r"queueView\.innerHTML\s*=\s*(['\"])\1\s*;", script)
    if not inner:
        raise ValueError("缺少可替换的队列显示清理锚点")
    if len(list(re.finditer(r"if\s*\(\s*!queueView\s*\|\|\s*!queueText\s*\|\|\s*!explain\s*\|\|\s*!status\s*\)\s*return\s*;", script))) != 1:
        raise ValueError("缺少唯一的展示元素检查锚点")
    queue_lines = list(re.finditer(r"(?m)^([ \t]*)queueText\.textContent\s*=[^\r\n;]*;[ \t]*\r?$", script))
    if len(queue_lines) != 1:
        raise ValueError("队列文字绘制行缺失或重复")
    explain_lines = list(re.finditer(r"(?m)^[ \t]*explain\.textContent\s*=[^\r\n;]*;[ \t]*\r?\n?", script))
    if len(explain_lines) != 1:
        raise ValueError("说明文字绘制行缺失或重复")
    old_end = _display_hint_end(script, inner.end())
    edits = [
        (inner.start(), old_end, ""),
        (explain_lines[0].start(), explain_lines[0].end(), ""),
    ]
    updated = _apply_edits(script, edits)
    if "innerHTML" in updated:
        raise ValueError("展示副本仍含动态 HTML 写入")
    queue_line = re.search(r"(?m)^([ \t]*)queueText\.textContent\s*=", updated)
    if not queue_line:
        raise ValueError("队列文字绘制行丢失")
    newline = "\r\n" if "\r\n" in updated else "\n"
    indent = queue_line.group(1)
    block = newline.join([
        f"{indent}const displayLabels = q.map(function (_, index) {{",
        f"{indent}  const roles = [];",
        f'{indent}  if (index === 0) roles.push({{ kind: "front", text: "队首" }});',
        f'{indent}  if (index === q.length - 1) roles.push({{ kind: "rear", text: "队尾" }});',
        f"{indent}  return roles;",
        f"{indent}}});",
        f'{indent}drawDisplay(queueView, q, displayLabels, snapshot.explanation || "", explain);',
        "",
    ])
    updated = updated[:queue_line.start()] + block + updated[queue_line.start():]
    render = re.search(
        r"(?m)^([ \t]*)(?:const\s+render\s*=\s*\([^)\r\n]*\)\s*=>|function\s+render\s*\([^)\r\n]*\))\s*\{",
        updated,
    )
    if not render:
        raise ValueError("展示副本缺少 render 声明")
    helper = _display_helper(render.group(1), newline)
    updated = updated[:render.start()] + helper + newline + newline + updated[render.start():]
    if updated.count("function drawDisplay(") != 1 or updated.count("drawDisplay(queueView,") != 1:
        raise ValueError("展示辅助函数装配次数不为一次")
    if "explain.textContent" in updated:
        raise ValueError("展示副本仍直接写入说明节点")
    forbidden = ("innerHTML", "outerHTML", "document.write", "eval(", "new Function",
                 "XMLHttpRequest", "WebSocket", "fetch(", "postMessage", "srcdoc",
                 "window.open", "import(")
    for token in forbidden:
        if token in updated:
            raise ValueError("展示副本含禁止能力 " + token)
    bound = controls[:offset] + updated + controls[limit:]
    if controls[:offset] != bound[:offset]:
        raise ValueError("脚本之前的内容被改写")
    helper_start = updated.find("function drawDisplay(")
    helper_end = _find_matching_brace(updated, updated.find("{", helper_start)) + 1
    helper_source = updated[helper_start:helper_end]
    for token in ("队首", "队尾", "snapshot", "queue", "stepsDone", "fixedInputs"):
        if token in helper_source:
            raise ValueError("独立展示辅助函数混入队列映射")
    return bound


def build(raw: str) -> dict[str, str]:
    """返回 original、controls、bound 三个未装配片段，不做组装。"""
    if not isinstance(raw, str):
        raise ValueError("输入必须是解码后的 HTML 字符串")
    original = raw
    controls = _make_controls(raw)
    bound = _make_bound(controls)
    original_parts = _state_parts(original)
    if original_parts != _state_parts(controls) or original_parts != _state_parts(bound):
        raise ValueError("三组状态与输入声明不一致")
    return {"original": original, "controls": controls, "bound": bound}
