"""开放式互动图示的纯函数：触发判定、锚点解析、生成结果校验与权威数据提取。"""
from __future__ import annotations

import json
import re
from typing import Any

EXPLICIT_REQUEST = re.compile(
    r"画[^，。\n]{0,8}图|流程图|可视化|演示|动手试试|让我试试|用图(?:讲|说明)|状态图|时间线|动图|动画"
)
_TEXT_ONLY = re.compile(r"纯文字|只(?:用|要|给)文字|不要(?:画|图|演示)|不用(?:图|演示)")
_DOC_TAG = re.compile(r"<!doctype\b|</?(?:html|head|body)\b", re.I)
_UNSAFE_PARAGRAPH = re.compile(r"(?m)^(?: {2}|[#>|~]|[-*+] |\d+[.)] )|[\x60$]")
_LIST_LINE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_HEADING_LINE = re.compile(r"^\s*#{1,6}\s")
_KINDS = {"interaction", "flowchart", "diagram", "chart", "simulation", "other"}
_FLOW_KINDS = frozenset({"flowchart", "simulation"})
_PLACEHOLDER_TITLES = frozenset({"开始", "读取输入", "执行核心计算", "输出结果", "结束", "处理"})
_ALLOWED_HEX = frozenset({
    "#fff", "#ffffff", "#000", "#000000",
    "#973760", "#f0adc8", "#391d2b", "#fbf9fa", "#1c1720", "#f2edf4", "#211b26",
    "#f7f2f6", "#312735", "#f1e8ef", "#3b2f40", "#f8f4f7", "#2b2330", "#e5dce6",
    "#493a4c", "#2d2234", "#f6edf4", "#554a5d", "#d6c8d5", "#6b5e71", "#bdacbd",
    "#756978", "#aa97aa", "#eae1e8", "#3d3142", "#c6b4c4", "#816b81", "#396347",
    "#a7c9aa", "#995028", "#edb389", "#b32f4f", "#f2a3b4", "#8b294b", "#f18cae",
    "#9b5d12", "#e5ac5b", "#56728a", "#8bb9d6", "#e7f0e6", "#2a392d", "#f6e6ee",
    "#412d3d", "#c58aa8", "#8d5b78", "#6b566b", "#1e1e2e", "#cdd6f4", "#a6adc8",
    "#cba6f7", "#45475a", "#2b2430", "#6b6472", "#7c3aed", "#ddd4e4",
})
_CANVAS_FORBIDDEN = re.compile(
    r"(?:href|src)\s*=\s*[\"']\s*(?:https?:)?//|url\(\s*[\"']?\s*(?:https?:)?//"
    r"|@import|<\s*(?:link|iframe|object|embed|form)\b",
    re.I,
)
_CANVAS_API = re.compile(
    r"\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(|localStorage|sessionStorage|document\.cookie"
    r"|\balert\s*\(|\bconfirm\s*\(|\bprompt\s*\(|\bwindow\.open\s*\(|\bwindow\.top\b|\bwindow\.parent\b",
    re.I,
)
_HEX_COLOR = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def _clean_state(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 4:
        raise ValueError("state 必须是最多 4 条的字符串数组")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item.strip()) > 60:
            raise ValueError("state 条目必须是 1–60 字文本")
        result.append(item.strip())
    return result


def _validate_steps(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value or len(value) > 24:
        raise ValueError("steps 必须是 1–24 个步骤")
    result: list[dict[str, Any]] = []
    for raw in value:
        if not isinstance(raw, dict):
            raise ValueError("steps 每一项必须是对象")
        title = str(raw.get("title") or "").strip()
        if not title or len(title) > 40:
            raise ValueError("步骤 title 必须是 1–40 字")
        detail = str(raw.get("detail") or "").strip()
        if len(detail) > 160:
            raise ValueError("步骤 detail 不能超过 160 字")
        state = _clean_state(raw.get("state"))
        branch = str(raw.get("branch") or "").strip()
        if len(branch) > 40:
            raise ValueError("步骤 branch 不能超过 40 字")
        raw_substeps = raw.get("substeps") or []
        if not isinstance(raw_substeps, list) or len(raw_substeps) > 4:
            raise ValueError("substeps 必须是最多 4 项的数组")
        substeps: list[dict[str, Any]] = []
        for sub in raw_substeps:
            if not isinstance(sub, dict):
                raise ValueError("子步骤必须是对象")
            sub_detail = str(sub.get("detail") or "").strip()
            if not sub_detail or len(sub_detail) > 100:
                raise ValueError("子步骤 detail 必须是 1–100 字")
            item: dict[str, Any] = {"detail": sub_detail}
            sub_state = _clean_state(sub.get("state"))
            if sub_state:
                item["state"] = sub_state
            substeps.append(item)
        if not detail and not substeps:
            raise ValueError("步骤缺少说明")
        item = {"title": title, "detail": detail}
        if state:
            item["state"] = state
        if branch:
            item["branch"] = branch
        if substeps:
            item["substeps"] = substeps
        result.append(item)
    if all(step["title"] in _PLACEHOLDER_TITLES for step in result):
        raise ValueError("步骤不能全部是空泛占位标题")
    return result


def _validate_canvas_html(html: str) -> None:
    if "gv-canvas" not in html or not re.search(r"class\s*=\s*[\"'][^\"']*\bgv-canvas\b", html):
        raise ValueError("复杂图缺少 gv-canvas 标准画布容器")
    if _CANVAS_FORBIDDEN.search(html):
        raise ValueError("复杂图包含外部资源或禁止标签")
    if _CANVAS_API.search(html):
        raise ValueError("复杂图包含禁止的网络/存储/弹窗接口")
    bad_colors = sorted({color.lower() for color in _HEX_COLOR.findall(html) if color.lower() not in _ALLOWED_HEX})
    if bad_colors:
        raise ValueError("复杂图使用了标准色板之外的颜色：" + "、".join(bad_colors[:3]))


def visual_expectation(message: str) -> str:
    return "explicit" if EXPLICIT_REQUEST.search(str(message or "")) else "auto"


def is_text_only(message: str) -> bool:
    return bool(_TEXT_ONLY.search(str(message or "")))


def normalize_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def _ground_norm(value: Any) -> str:
    text = re.sub(r"[`*_~]+", "", normalize_text(value))
    return re.sub(r"\s+", "", text)


_GROUND_SPLIT = re.compile(r"[，,。；;：:、/|→←⇒=>]+")


def _ground_match(value: Any, norms: tuple[str, ...]) -> bool:
    norm = _ground_norm(value)
    if not norm:
        return True
    if any(norm in item for item in norms):
        return True
    parts = [part for part in _GROUND_SPLIT.split(str(value or "")) if _ground_norm(part)]
    if len(parts) > 1:
        return all(_ground_match(part, norms) for part in parts)
    return False


def _lines(text: str) -> list[tuple[int, str, str]]:
    result: list[tuple[int, str, str]] = []
    pos = 0
    for raw in text.splitlines(keepends=True):
        content = raw.rstrip("\r\n")
        result.append((pos, content, raw))
        pos += len(raw)
    return result


def _safe_paragraph(part: str) -> bool:
    if not part.strip():
        return False
    if _UNSAFE_PARAGRAPH.search(part):
        return False
    if re.search(r"(?m)^\s*\[[^\]]+\]:", part):
        return False
    return part.count("*") % 2 == 0 and part.count("_") % 2 == 0


def _starts_other_block(content: str) -> bool:
    stripped = content.strip()
    return bool(
        _LIST_LINE.match(content) or _HEADING_LINE.match(content)
        or re.match(r"^\s*[>|]", content)
        or stripped.startswith("```") or stripped.startswith("~~~")
        or stripped.startswith("$$") or stripped.startswith("\\[")
    )


def _markdown_blocks(text: str) -> list[dict[str, Any]]:
    lines = _lines(text)
    blocks: list[dict[str, Any]] = []
    index = 0
    while index < len(lines):
        start, content, raw = lines[index]
        stripped = content.strip()
        if not stripped:
            index += 1
            continue
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            cursor = index + 1
            while cursor < len(lines) and not lines[cursor][1].strip().startswith(marker):
                cursor += 1
            if cursor < len(lines):
                cursor += 1
            end = lines[cursor - 1][0] + len(lines[cursor - 1][2])
            blocks.append({"start": start, "end": end, "kind": "unsafe"})
            index = cursor
            continue
        if _HEADING_LINE.match(content):
            end = start + len(raw)
            blocks.append({"start": start, "end": end, "kind": "unsafe"})
            index += 1
            continue
        if re.match(r"^\s*>", content):
            cursor = index
            while cursor < len(lines) and lines[cursor][1].strip() and re.match(r"^\s*>", lines[cursor][1]):
                cursor += 1
            end = lines[cursor - 1][0] + len(lines[cursor - 1][2])
            blocks.append({"start": start, "end": end, "kind": "unsafe"})
            index = cursor
            continue
        if content.lstrip().startswith("|") or stripped.startswith("$$") or stripped.startswith("\\["):
            cursor = index
            while cursor < len(lines) and lines[cursor][1].strip():
                cursor += 1
            end = lines[cursor - 1][0] + len(lines[cursor - 1][2])
            blocks.append({"start": start, "end": end, "kind": "unsafe"})
            index = cursor
            continue
        if _LIST_LINE.match(content):
            cursor = index
            while cursor < len(lines):
                current = lines[cursor][1]
                if not current.strip():
                    break
                if cursor > index:
                    stripped_current = current.strip()
                    if (_HEADING_LINE.match(current) or re.match(r"^\s*[>|]", current)
                            or stripped_current.startswith("```")
                            or stripped_current.startswith("~~~")
                            or stripped_current.startswith("$$")
                            or stripped_current.startswith("\\[")):
                        break
                cursor += 1
            end = lines[cursor - 1][0] + len(lines[cursor - 1][2])
            blocks.append({"start": start, "end": end, "kind": "list"})
            index = cursor
            continue
        cursor = index
        while cursor < len(lines):
            current = lines[cursor][1]
            if not current.strip():
                break
            if cursor > index and _starts_other_block(current):
                break
            cursor += 1
        end = lines[cursor - 1][0] + len(lines[cursor - 1][2])
        part = text[start:end]
        blocks.append({
            "start": start, "end": end,
            "kind": "paragraph" if _safe_paragraph(part) else "unsafe",
        })
        index = cursor
    for position, block in enumerate(blocks):
        block["boundary"] = blocks[position + 1]["start"] if position + 1 < len(blocks) else len(text)
    return blocks


def _quote_pattern(quote: str) -> re.Pattern[str]:
    if not isinstance(quote, str) or not quote.strip():
        raise ValueError("锚点不能为空")
    parts = quote.strip().split()
    return re.compile(r"\s+".join(re.escape(part) for part in parts))


def _find_matches(text: str, quote: str) -> list[re.Match[str]]:
    return list(_quote_pattern(quote).finditer(text))


def locate_anchor(answer_text: str, quote: str, selected_quote: str | None = None) -> dict[str, Any]:
    text = str(answer_text or "")
    matches = _find_matches(text, quote)
    if selected_quote:
        selected_matches = _find_matches(text, selected_quote)
        if len(selected_matches) == 1:
            selected = selected_matches[0]
            inside = [m for m in matches if m.start() >= selected.start() and m.end() <= selected.end()]
            if inside:
                matches = inside
    if len(matches) != 1:
        raise ValueError("锚点缺失或不唯一")
    match = matches[0]
    blocks = _markdown_blocks(text)
    for block in blocks:
        if block["kind"] not in ("paragraph", "list"):
            continue
        if block["start"] <= match.start() and match.end() <= block["end"]:
            return {
                "start": match.start(),
                "end": block["boundary"],
                "block_start": block["start"],
                "block_end": block["end"],
                "block_text": text[block["start"]:block["end"]],
            }
    raise ValueError("锚点不在可插入的段落或列表块")


def anchor_offset(answer_text: str, quote: str, selected_quote: str | None = None) -> int:
    return int(locate_anchor(answer_text, quote, selected_quote)["end"])


def _validate_parameters(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or len(value) > 20:
        raise ValueError("parameters 必须是对象且最多 20 项")
    result: dict[str, Any] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not key.strip() or len(key) > 60:
            raise ValueError("parameters 键不合法")
        if isinstance(item, list):
            if len(item) > 8 or any(not isinstance(x, (str, int, float, bool)) for x in item):
                raise ValueError("parameters 数组过长或含非标量")
        elif not isinstance(item, (str, int, float, bool)):
            raise ValueError("parameters 值必须是标量或短数组")
        result[key] = item
    return result


def _validate_claims(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 8:
        raise ValueError("claims 最多 8 条")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item) > 120:
            raise ValueError("claims 条目必须是 ≤120 字的文本")
        result.append(item.strip())
    return result


def _grounded_value(value: Any, norms: tuple[str, ...]) -> bool:
    if isinstance(value, bool):
        return True
    if isinstance(value, list):
        return all(_grounded_value(item, norms) for item in value)
    return _ground_match(value, norms)


def _grounded(parameters: dict[str, Any], claims: list[str], answer_text: str,
              block_text: str = "") -> bool:
    norms = (_ground_norm(answer_text), _ground_norm(block_text))
    if any(not _grounded_value(item, norms) for item in parameters.values()):
        return False
    for claim in claims:
        if not _ground_match(claim, norms):
            return False
    return True


def _same_value(left: Any, right: Any) -> bool:
    if isinstance(left, list) or isinstance(right, list):
        return (
            isinstance(left, list) and isinstance(right, list)
            and [normalize_text(item) for item in left] == [normalize_text(item) for item in right]
        )
    return normalize_text(left) == normalize_text(right)


_CONTROL_PARAMETERS = {
    "algorithm", "mode", "partition_scheme", "path_method", "example_id", "prediction", "challenge",
}


def _authoritative_matches_any(parameters: dict[str, Any], expected: Any) -> bool:
    return any(_same_value(item, expected) for item in parameters.values())


def _validate_authoritative(parameters: dict[str, Any], authoritative_data: Any) -> None:
    if not isinstance(authoritative_data, dict):
        return
    expected = authoritative_data.get("parameters")
    if not isinstance(expected, dict) or not expected:
        return
    for key, value in expected.items():
        if key in _CONTROL_PARAMETERS:
            continue
        if key in parameters:
            if not _same_value(parameters[key], value):
                raise ValueError(f"权威参数 {key} 不一致")
            continue
        if not _authoritative_matches_any(parameters, value):
            raise ValueError(f"缺少权威参数 {key}")


def validate_plan(payload: Any, answer_text: str, *, authoritative_data: Any = None,
                  selected_quote: str | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("规划结果必须是对象")
    needed = payload.get("needed")
    if not isinstance(needed, bool):
        raise ValueError("needed 必须是布尔值")
    kind = payload.get("kind", "other")
    if kind not in _KINDS:
        raise ValueError("kind 不合法")
    raw_presentation = payload.get("presentation")
    if raw_presentation not in (None, "steps", "canvas"):
        raise ValueError("presentation 不合法")
    title = str(payload.get("title") or "").strip()
    if len(title) > 80:
        raise ValueError("title 超过 80 字")
    anchor_quote = str(payload.get("anchor_quote") or "").strip()
    brief = str(payload.get("brief") or "").strip()
    if len(brief) > 600:
        raise ValueError("brief 超过 600 字")
    illustrative = payload.get("illustrative", False)
    if not isinstance(illustrative, bool):
        raise ValueError("illustrative 必须是布尔值")
    parameters = _validate_parameters(payload.get("parameters") or {})
    raw_steps = payload.get("steps") or []
    steps = _validate_steps(raw_steps) if raw_steps else []
    presentation = raw_presentation
    if kind in _FLOW_KINDS:
        if presentation == "canvas":
            raise ValueError("流程图/过程演示必须使用步骤布局")
        presentation = "steps"
    if presentation is None:
        presentation = "steps" if steps else "canvas"
    if presentation == "steps" and needed and not steps:
        raise ValueError("步骤布局缺少 steps")
    if presentation == "steps" and kind in {"chart", "diagram"}:
        raise ValueError("图表/结构图应使用 canvas 画布布局")
    if presentation == "canvas" and kind in _FLOW_KINDS:
        raise ValueError("流程图/过程演示不能使用 canvas")
    reason = str(payload.get("reason") or "").strip()[:500]
    anchor = None
    if needed:
        if not title:
            raise ValueError("needed=true 时 title 不能为空")
        if not anchor_quote:
            raise ValueError("needed=true 时 anchor_quote 不能为空")
        anchor = locate_anchor(answer_text, anchor_quote, selected_quote)
    if needed:
        _validate_authoritative(parameters, authoritative_data)
        if not illustrative:
            ground_text = answer_text
            if isinstance(authoritative_data, dict):
                ground_text += "\n" + json.dumps(authoritative_data, ensure_ascii=False)
            if not _grounded(parameters, [], ground_text, anchor["block_text"] if anchor else ""):
                illustrative = True
    result = {
        "needed": needed, "kind": kind, "presentation": presentation, "title": title,
        "anchor_quote": anchor_quote, "parameters": parameters, "steps": steps,
        "brief": brief, "illustrative": illustrative, "reason": reason,
    }
    if anchor:
        result["anchor_start"] = anchor["start"]
        result["anchor_end"] = anchor["end"]
    if isinstance(payload.get("usage"), dict):
        result["usage"] = payload["usage"]
    return result


def validate_steps_plan(plan: dict[str, Any], answer_text: str, *,
                        selected_quote: str | None = None, authoritative_data: Any = None) -> dict[str, Any]:
    if plan.get("presentation") != "steps":
        raise ValueError("不是步骤布局")
    steps = _validate_steps(plan.get("steps"))
    title = str(plan.get("title") or "").strip()
    if not title or len(title) > 80:
        raise ValueError("title 必须是 1–80 字")
    anchor_quote = str(plan.get("anchor_quote") or "").strip()
    if not anchor_quote:
        raise ValueError("anchor_quote 不能为空")
    parameters = _validate_parameters(plan.get("parameters") or {})
    illustrative = bool(plan.get("illustrative"))
    anchor = locate_anchor(answer_text, anchor_quote, selected_quote)
    _validate_authoritative(parameters, authoritative_data)
    if not illustrative:
        ground_text = answer_text
        if isinstance(authoritative_data, dict):
            ground_text += "\n" + json.dumps(authoritative_data, ensure_ascii=False)
        if not _grounded(parameters, [], ground_text, anchor["block_text"]):
            illustrative = True
    return {
        "title": title, "anchor_quote": anchor_quote, "height": 360, "html": "",
        "presentation": "steps", "steps": steps, "parameters": parameters,
        "illustrative": illustrative, "claims": [],
        "anchor_start": anchor["start"], "anchor_end": anchor["end"],
    }


def validate_canvas_contract(html: str) -> None:
    _validate_canvas_html(html)


def validate_generated(payload: Any, answer_text: str, selected_quote: str | None = None,
                       mode: str = "auto", authoritative_data: Any = None,
                       max_html_bytes: int = 24576) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("生成结果必须是对象")
    html_value = payload.get("html")
    if not isinstance(html_value, str) or not html_value.strip():
        raise ValueError("html 不能为空")
    if len(html_value.encode("utf-8")) > max_html_bytes:
        raise ValueError("html 超过容量上限")
    if _DOC_TAG.search(html_value):
        raise ValueError("html 不得包含文档级标签")
    title = str(payload.get("title") or "").strip()
    if not title or len(title) > 80:
        raise ValueError("title 必须是 1–80 字")
    height = payload.get("height")
    if not isinstance(height, int) or not 180 <= height <= 640:
        raise ValueError("height 必须在 180–640 之间")
    anchor_quote = str(payload.get("anchor_quote") or "").strip()
    if not anchor_quote:
        raise ValueError("anchor_quote 不能为空")
    parameters = _validate_parameters(payload.get("parameters") or {})
    claims = _validate_claims(payload.get("claims"))
    illustrative = payload.get("illustrative")
    if illustrative is None:
        illustrative = False
    if not isinstance(illustrative, bool):
        raise ValueError("illustrative 必须是布尔值")
    anchor = locate_anchor(answer_text, anchor_quote, selected_quote if mode == "manual" else None)
    _validate_authoritative(parameters, authoritative_data)
    ground_text = answer_text
    if isinstance(authoritative_data, dict):
        ground_text = answer_text + "\n" + json.dumps(authoritative_data, ensure_ascii=False)
    if not illustrative and not _grounded(parameters, claims, ground_text, anchor["block_text"]):
        illustrative = True
    result = {
        "title": title, "anchor_quote": anchor_quote, "height": height,
        "html": html_value, "parameters": parameters, "illustrative": illustrative,
        "claims": claims, "anchor_start": anchor["start"], "anchor_end": anchor["end"],
    }
    if isinstance(payload.get("usage"), dict):
        result["usage"] = payload["usage"]
    return result


def public_authoritative_data(result: dict[str, Any]) -> dict[str, Any] | None:
    artifacts = result.get("artifacts") if isinstance(result, dict) else None
    if not isinstance(artifacts, list):
        return None
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            continue
        artifact_type = artifact.get("type")
        if artifact_type not in {
            "simulate_example", "example_comparison", "demonstrate_method", "demonstrate_process",
        }:
            continue
        if artifact_type != "demonstrate_process" and artifact.get("status") != "validated":
            continue
        data = artifact.get("data") if isinstance(artifact.get("data"), dict) else {}
        if artifact_type == "demonstrate_process":
            steps: list[str] = []
            for step in (data.get("steps") or [])[:16]:
                if not isinstance(step, dict):
                    continue
                title_text = str(step.get("title") or step.get("label") or "").strip()
                detail_text = str(step.get("detail") or step.get("text") or "").strip()
                combined = "：".join(item for item in (title_text, detail_text) if item)
                if combined:
                    steps.append(combined[:180])
            output = {
                "artifact_type": "demonstrate_process",
                "title": str(data.get("title") or "").strip()[:120],
                "example": str(data.get("example") or "").strip()[:800],
                "parameters": {},
                "steps": steps,
            }
            if len(json.dumps(output, ensure_ascii=False)) > 6000:
                output["steps"] = steps[:8]
            if len(json.dumps(output, ensure_ascii=False)) > 6000:
                output.pop("example", None)
            return output
        case = data.get("after") if artifact.get("type") == "example_comparison" else data
        if not isinstance(case, dict):
            continue
        raw_params = case.get("parameters") or data.get("parameters") or {}
        if not isinstance(raw_params, dict):
            raw_params = {}
        parameters: dict[str, Any] = {}
        for key, value in raw_params.items():
            if not isinstance(key, str) or len(key) > 60 or len(parameters) >= 20:
                continue
            if key in _CONTROL_PARAMETERS:
                continue
            if isinstance(value, list) and len(value) <= 8 and all(
                isinstance(item, (str, int, float, bool)) for item in value
            ):
                parameters[key] = value
            elif isinstance(value, (str, int, float, bool)):
                parameters[key] = value
        steps: list[str] = []
        for step in (case.get("steps") or data.get("steps") or [])[:20]:
            if not isinstance(step, dict):
                continue
            text = str(step.get("label") or step.get("action") or step.get("text") or "").strip()
            if text:
                steps.append(text[:120])
        output = {
            "artifact_type": artifact.get("type"),
            "algorithm": str(case.get("algorithm") or data.get("algorithm") or raw_params.get("algorithm") or ""),
            "parameters": parameters,
            "steps": steps,
        }
        if len(json.dumps(output, ensure_ascii=False)) > 6000:
            output["steps"] = steps[:8]
        return output
    return None
