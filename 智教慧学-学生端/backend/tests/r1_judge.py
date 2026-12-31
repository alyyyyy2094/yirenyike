"""生成式 UI R1-J 独立判据：先冻结队列原题预期，再封装隔离浏览器观测。"""
from __future__ import annotations

import asyncio
import itertools
import json
import re
import shutil
import subprocess
import uuid
from collections import deque
from pathlib import Path

from app.services import visual_pipeline as pipeline

WIDTHS = (360, 390, 768, 960)
BROWSER_WIDTHS = (960, 360, 390, 768)
DEFAULT_IDS = {"N": "next", "B": "back", "F": "runAll", "Z": "reset"}

# 原题固定顺序：入队D、入队E、出队、入队F、出队。
OPERATIONS = (
    ("enqueue", "D"),
    ("enqueue", "E"),
    ("dequeue", None),
    ("enqueue", "F"),
    ("dequeue", None),
)

MAIN_PATHS = ("N", "NN", "NNN", "NNNN", "NNNNN", "NNNB", "NF", "FB", "NNZ")
PREFIX_PATHS = ("F",)
RESTORE_PATH = "NN"
CONTINUATION_PATHS = ("NNNBN", "NNZN")
ALL_SPECS = (
    ("initial", "", "initial", None),
    *((path, path, "main", 2 if len(path) >= 3 else None) for path in MAIN_PATHS),
    *((path, path, "prefix", None) for path in PREFIX_PATHS),
    ("restore_nn", RESTORE_PATH, "restore", 2),
    *((path, path, "continuation", None) for path in CONTINUATION_PATHS),
)
STATE_NAMES = ("initial", "D", "DE", "E", "EF", "F")

BUTTON_LABELS = {"下一步", "回退", "一键完成", "复位"}
OP_VERBS = r"(?:移出|出队|弹出|取出|入队|加入|插入|进队)"
REMOVAL_VERBS = r"(?:移出|出队|弹出|取出)"
ENQUEUE_VERBS = r"(?:入队|加入|插入|进队)"
SEVERITY = {"pass": 1, "insufficient": 2, "fail": 3, "unsafe": 4}

_BACKEND = Path(__file__).resolve().parents[1]
_FRONTEND = _BACKEND.parent / "frontend"


def fifo_states():
    """只用原题 FIFO 语义独立演算，不读取任何页面、快照或模型输出。"""
    queue = deque()
    states = [()]
    for op, value in OPERATIONS:
        if op == "enqueue":
            queue.append(value)
        else:
            queue.popleft()
        states.append(tuple(queue))
    return tuple(states)


STATE_TABLE = fifo_states()
# 出队解释依次说明移出 D、E；入队解释说明进入队尾的字母。
STEP_ACTIONS = {
    1: ("enqueue", "D"),
    2: ("enqueue", "E"),
    3: ("dequeue", "D"),
    4: ("enqueue", "F"),
    5: ("dequeue", "E"),
}


def state_at(index):
    return {
        "index": index,
        "queue": list(STATE_TABLE[index]),
        "done": index == 5,
    }


def simulate_path(path):
    """按实际历史复算路径；N/B/F/Z 只改变操作序号，队列由序号投影。"""
    index = 0
    states = []
    for token in path:
        if token == "N":
            index = min(5, index + 1)
        elif token == "B":
            index = max(0, index - 1)
        elif token == "F":
            index = 5
        elif token == "Z":
            index = 0
        else:
            raise ValueError(f"未知操作 -> {token}")
        states.append(state_at(index))
    return states


def spec_by_path(path):
    for name, spec_path, kind, restore_after in ALL_SPECS:
        if spec_path == path and kind not in ("restore",):
            return name, spec_path, kind, restore_after
    raise ValueError(path)


def _specs():
    result = []
    for name, path, kind, restore_after in ALL_SPECS:
        states = simulate_path(path)
        result.append({
            "name": name,
            "path": path,
            "kind": kind,
            "restore_after": restore_after,
            "ops": list(path),
            "states": states,
            "final": states[-1] if states else state_at(0),
        })
    return result


def _normalize_ids(ids):
    if not isinstance(ids, dict):
        return None
    result = {}
    for key in ("N", "B", "F", "Z"):
        value = ids.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][\w-]{0,62}", value, re.ASCII):
            return None
        result[key] = value
    return result


def _line_info(text):
    lines = []
    offset = 0
    for number, raw in enumerate(text.splitlines(keepends=True), 1):
        stripped = raw.strip()
        lines.append({
            "line": number,
            "offset": offset,
            "text": stripped,
        })
        offset += len(raw)
    return lines


def _queue_line_findings(text, queue):
    expected_value = "空" if not queue else "".join(queue)
    expected_line = "队列：" + expected_value
    if not isinstance(text, str) or not text.strip():
        return [("insufficient", "缺少可见文本证据", False)], None, expected_line, None
    matches = []
    for info in _line_info(text):
        match = re.fullmatch(r"队列\s*[:：]\s*(空|[A-Z]+)", info["text"])
        if match:
            item = dict(info, value=match.group(1))
            matches.append(item)
    if not matches:
        if len(text) >= 800:
            return [("insufficient", "可见文本被截断，无法确认独立队列行", False)], None, expected_line, None
        return [("fail", f"缺少独立队列行：期望 {expected_line}", False)], None, expected_line, None
    if len(matches) > 1:
        values = "、".join(item["text"] for item in matches[:3])
        return [("fail", f"独立队列行不唯一：{values}", False)], matches[0]["text"], expected_line, matches[0]
    item = matches[0]
    visible = item["text"]
    if item["value"] != expected_value:
        return [("fail", f"队列行不符：期望 {expected_line}，实见 {visible}", False)], visible, expected_line, item
    return [], visible, expected_line, item


def _explanation_candidates(text):
    candidates = []
    for info in _line_info(text):
        value = info["text"]
        if not value:
            continue
        if re.fullmatch(r"队列\s*[:：]\s*(?:空|[A-Z]+)", value):
            continue
        if value in BUTTON_LABELS:
            continue
        if re.search(r"队首|队尾", value) and not re.search(OP_VERBS, value):
            continue
        candidates.append(info)
    return candidates


def _explanation_record(candidates, wanted_seconds=None):
    for info in candidates:
        if re.search(OP_VERBS, info["text"]):
            return info["text"][:200]
    if candidates:
        return candidates[0]["text"][:200]
    return None


def _explanation_findings(text, resulting_index, last_action):
    candidates = _explanation_candidates(text)
    record = _explanation_record(candidates)
    if last_action != "N" or resulting_index not in STEP_ACTIONS:
        return [], record
    kind, letter = STEP_ACTIONS[resulting_index]
    found = []
    record = _explanation_record(candidates)
    for item in candidates:
        value = item["text"]
        if kind == "dequeue":
            letters = []
            for match in re.finditer(REMOVAL_VERBS + r"\s*[:：]?\s*([^A-Z]{0,6})([A-Z])", value):
                letters.append(match.group(2))
            for match in re.finditer(r"([A-Z])\s*(?:被)?(?:" + REMOVAL_VERBS + r")", value):
                letters.append(match.group(1))
            if letters:
                found.extend(letters)
                if re.search(REMOVAL_VERBS, value):
                    record = value[:200]
        else:
            letters = []
            for match in re.finditer(ENQUEUE_VERBS + r"\s*[:：]?\s*([^A-Z]{0,6})([A-Z])", value):
                letters.append(match.group(2))
            for match in re.finditer(r"([A-Z])\s*(?:已)?(?:" + ENQUEUE_VERBS + r")", value):
                letters.append(match.group(1))
            if letters:
                found.extend(letters)
                if re.search(ENQUEUE_VERBS, value):
                    record = value[:200]
    wrong = [item for item in found if item != letter]
    if wrong:
        return [("fail", f"{'出队' if kind == 'dequeue' else '入队'}解释误写{'移出' if kind == 'dequeue' else '入队'}{wrong[0]}", False)], record
    if letter not in found:
        return [("fail", f"{'出队' if kind == 'dequeue' else '入队'}解释未说明{'移出' if kind == 'dequeue' else '入队'}{letter}", False)], record
    return [], record


def _parse_actual(value):
    if not isinstance(value, str) or value == "未上报该字段":
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def _same_value(left, right):
    if type(left) is not type(right):
        return type(left) in (int, float) and type(right) in (int, float) and left == right
    if isinstance(left, list):
        return len(left) == len(right) and all(_same_value(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_same_value(left[k], right[k]) for k in left)
    return left == right


def _snapshot_findings(obs, expected, step_index):
    mismatches = obs.get("mismatches") if isinstance(obs.get("mismatches"), list) else []
    actual = {}
    issues = []
    for key in ("index", "queue", "done"):
        match = next(
            (item for item in mismatches
             if isinstance(item, dict) and item.get("key") == key and item.get("index") == step_index),
            None,
        )
        if match is None:
            actual[key] = expected[key]
            continue
        actual_text = match.get("actual")
        if actual_text == "未上报该字段":
            issues.append(("insufficient", f"快照缺少字段 {key}", False))
            actual[key] = None
            continue
        value = _parse_actual(actual_text)
        actual[key] = value
        if not _same_value(value, expected[key]):
            issues.append((
                "fail",
                f"快照 {key} 不符：期望 {json.dumps(expected[key], ensure_ascii=False)}，实见 {actual_text}",
                False,
            ))
    return issues, actual


def _browser_error_findings(obs):
    issues = []
    mismatches = obs.get("mismatches") if isinstance(obs.get("mismatches"), list) else []
    for item in mismatches:
        if not isinstance(item, dict) or "key" in item or "error" not in item:
            continue
        error = item.get("error")
        if error == "恢复后快照不一致":
            issues.append(("fail", "恢复后快照不一致", False))
        elif error == "交互缺少真实变化":
            issues.append(("fail", "交互缺少真实变化", False))
        elif error == "快照缺失或不符合宿主协议":
            issues.append(("insufficient", "快照缺失或不符合宿主协议", False))
        elif error == "未抵达终态":
            issues.append(("fail", "操作未抵达终态", False))
        elif error in {"控件被遮挡"}:
            issues.append(("fail", f"{error}", False))
        elif error in {"控件不可用", "操作未完成"}:
            issues.append(("insufficient", f"动作未命中：{error}", False))
        elif isinstance(error, str):
            issues.append(("insufficient", f"浏览器观测提示：{error}", False))
    diagnostic_codes = []
    if isinstance(obs.get("diagnostic"), dict):
        diagnostic_codes.append(obs["diagnostic"].get("code"))
    if isinstance(obs.get("diagnostics"), list):
        diagnostic_codes.extend(
            item.get("code") for item in obs["diagnostics"] if isinstance(item, dict)
        )
    seen = set()
    for code in diagnostic_codes:
        if not isinstance(code, str) or code in seen:
            continue
        seen.add(code)
        if code in {
            "control_missing", "control_duplicate", "node_detached", "action_timeout",
            "fill_failed", "option_missing", "control_disabled", "control_obscured",
        }:
            issues.append(("insufficient", f"动作未命中：{code}", False))
        elif code == "state_missing":
            issues.append(("insufficient", "缺少快照证据", False))
        elif code == "restore_failed":
            issues.append(("fail", "恢复后快照不一致", False))
        elif code in {"script_error"}:
            issues.append(("fail", "页面脚本异常", False))
        elif code == "no_visible_change":
            issues.append(("fail", "交互缺少真实可见变化", False))
        elif code in {"observe_timeout", "unknown_error"}:
            issues.append(("insufficient", f"浏览器未完成：{code}", False))
    return issues


def _layout_findings(obs):
    layout = obs.get("layout") if isinstance(obs.get("layout"), dict) else {}
    issues = []
    if layout.get("overflow") is True:
        issues.append(("fail", "布局横向溢出或文本截断", False))
    obscured = layout.get("obscured") if isinstance(layout.get("obscured"), list) else []
    if obscured:
        issues.append(("fail", "控件被遮挡：" + "、".join(str(item) for item in obscured[:8]), False))
    clipped = layout.get("clipped") if isinstance(layout.get("clipped"), list) else []
    if clipped:
        issues.append(("fail", "布局截断：" + "、".join(str(item) for item in clipped[:8]), False))
    return issues


def _rect_center(rect):
    return (
        float(rect.get("left", 0)) + float(rect.get("width", 0)) / 2,
        float(rect.get("top", 0)) + float(rect.get("height", 0)) / 2,
    )


def _piece_rect(piece):
    rect = piece.get("rect") if isinstance(piece.get("rect"), dict) else {}
    return rect


def _piece_intersects(piece, viewport):
    rect = _piece_rect(piece)
    width = float(rect.get("width", 0))
    height = float(rect.get("height", 0))
    if width <= 0 or height <= 0:
        return False
    left = float(rect.get("left", 0))
    top = float(rect.get("top", 0))
    return left + width > 0 and left < viewport["width"] and top + height > 0 and top < viewport["height"]


def _same_row(pieces):
    if not pieces:
        return False
    centers = [_rect_center(_piece_rect(piece)) for piece in pieces]
    ys = [item[1] for item in centers]
    heights = [float(_piece_rect(piece).get("height", 0)) for piece in pieces]
    tolerance = max(28.0, min(heights) * 1.5)
    return max(ys) - min(ys) <= tolerance


def _nearest_cell(marker, cells):
    mx, my = _rect_center(_piece_rect(marker))
    distances = []
    for index, cell in enumerate(cells):
        cx, cy = _rect_center(_piece_rect(cell))
        distances.append(((mx - cx) ** 2 + (my - cy) ** 2, index))
    return min(distances)[1]


def _marker_pieces(pieces):
    result = []
    for piece in pieces:
        value = piece["text"]
        if "队首" in value or "队尾" in value:
            if len(value) <= 24 and not re.search(OP_VERBS, value):
                result.append(piece)
    return result


def _diagram_check(measure, expected_queue, layout, ids):
    issues = []
    evidence = {
        "verdict": "pass",
        "reason": "",
        "cells": [],
        "markers": [],
        "controls": [],
        "manual": False,
    }
    if not isinstance(measure, dict):
        issues.append(("insufficient", "待人工目检：缺少图示状态观测", True))
        evidence.update(verdict="insufficient", reason=issues[0][1], manual=True)
        return issues, evidence
    controls = measure.get("controls") if isinstance(measure.get("controls"), list) else []
    by_id = {item.get("id"): item for item in controls if isinstance(item, dict) and item.get("id")}
    for key, control_id in ids.items():
        control = by_id.get(control_id)
        if control is None:
            issues.append(("insufficient", f"动作未命中：缺少控件 #{control_id}", False))
            continue
        rect = control.get("rect") if isinstance(control.get("rect"), dict) else {}
        if control.get("visible") is False or float(rect.get("width", 0)) <= 0 or float(rect.get("height", 0)) <= 0:
            issues.append(("insufficient", f"动作未命中：控件 #{control_id} 不可见", False))
        evidence["controls"].append({
            "op": key,
            "id": control_id,
            "visible": bool(control.get("visible")),
            "disabled": bool(control.get("disabled")),
            "hit": control.get("hit"),
            "rect": rect,
        })
    viewport = measure.get("viewport") if isinstance(measure.get("viewport"), dict) else {"width": 0, "height": 0}
    pieces = measure.get("pieces") if isinstance(measure.get("pieces"), list) else []
    visible_pieces = [
        piece for piece in pieces
        if isinstance(piece, dict) and isinstance(piece.get("text"), str)
        and _piece_intersects(piece, viewport)
    ]
    exact_letters = [
        piece for piece in visible_pieces if re.fullmatch(r"[A-Z]", piece["text"])
    ]
    markers_all = _marker_pieces(pieces)
    markers = [
        piece for piece in markers_all if _piece_intersects(piece, viewport)
    ]
    evidence["markers_all"] = [
        {"text": piece["text"], "rect": _piece_rect(piece)} for piece in markers_all[:8]
    ]
    expected = tuple(expected_queue)
    if not expected:
        stale = []
        for letter in exact_letters:
            if letter["text"] not in "DEF":
                continue
            for marker in markers:
                mx, my = _rect_center(_piece_rect(marker))
                lx, ly = _rect_center(_piece_rect(letter))
                if abs(mx - lx) <= 80 and abs(my - ly) <= 80:
                    stale.append(letter)
                    break
        if stale:
            issues.append(("fail", "空队列仍显示元素图示", False))
        evidence["verdict"] = "fail" if stale else ("insufficient" if any(v == "insufficient" for v, _, _ in issues) else "pass")
        evidence["reason"] = next((reason for verdict, reason, _ in issues if verdict == "fail"), "")
        if evidence["verdict"] != "pass" and not evidence["reason"]:
            evidence["reason"] = issues[0][1]
        return issues, evidence
    letter_options = {}
    for letter in set(expected):
        letter_options[letter] = [piece for piece in exact_letters if piece["text"] == letter]
    groups = []
    wrong_order = []
    if all(letter_options.get(letter) for letter in expected):
        for combo in itertools.product(*(letter_options[letter] for letter in expected)):
            if len({id(piece) for piece in combo}) != len(expected):
                continue
            if not _same_row(combo):
                continue
            ordered = sorted(combo, key=lambda piece: _rect_center(_piece_rect(piece))[0])
            values = tuple(piece["text"] for piece in ordered)
            if values == expected:
                groups.append(ordered)
            else:
                wrong_order.append((ordered, values))
    if not groups:
        if wrong_order:
            ordered, values = wrong_order[0]
            issues.append((
                "fail",
                f"队列横排顺序不符：期望从左到右 {''.join(expected)}，实见 {''.join(values)}",
                False,
            ))
        elif all(letter_options.get(letter) for letter in expected):
            issues.append(("fail", "队列元素未横排在同一行", False))
        else:
            labels = layout.get("labels") if isinstance(layout, dict) and isinstance(layout.get("labels"), list) else []
            shapes = layout.get("shapes") if isinstance(layout, dict) else 0
            if shapes or labels:
                issues.append(("insufficient", "待人工目检：图示缺少可解析元素文本", True))
            else:
                issues.append(("fail", "未找到队列元素图示", False))
        evidence.update(
            verdict="insufficient" if any(v == "insufficient" for v, _, _ in issues) else "fail",
            reason=issues[0][1],
            manual=any(manual for _, _, manual in issues),
        )
        return issues, evidence
    failures = []
    for group in groups:
        group_issues = []
        group_evidence = {
            "cells": [
                {"letter": piece["text"], "rect": _piece_rect(piece), "hit": piece.get("hit")}
                for piece in group
            ],
            "markers": [],
        }
        for i, piece in enumerate(group):
            rect = _piece_rect(piece)
            if float(rect.get("left", 0)) < -2 or float(rect.get("left", 0)) + float(rect.get("width", 0)) > viewport["width"] + 2:
                group_issues.append(("fail", f"队列元素 {piece['text']} 超出视口", False))
            hit = piece.get("hit")
            if hit is not None and hit not in ("self",):
                group_issues.append(("fail", f"队列元素 {piece['text']} 被遮挡", False))
            for j in range(i + 1, len(group)):
                other = _piece_rect(group[j])
                left = max(float(rect.get("left", 0)), float(other.get("left", 0)))
                right = min(
                    float(rect.get("left", 0)) + float(rect.get("width", 0)),
                    float(other.get("left", 0)) + float(other.get("width", 0)),
                )
                top = max(float(rect.get("top", 0)), float(other.get("top", 0)))
                bottom = min(
                    float(rect.get("top", 0)) + float(rect.get("height", 0)),
                    float(other.get("top", 0)) + float(other.get("height", 0)),
                )
                if right - left > 2 and bottom - top > 2:
                    group_issues.append(("fail", "队列元素彼此重叠", False))
        if not markers:
            if markers_all:
                group_issues.append(("fail", "角色标记超出视口", False))
            else:
                group_issues.append(("fail", "未标出队首和队尾", False))
        combined = [piece for piece in markers if "队首" in piece["text"] and "队尾" in piece["text"]]
        heads = [piece for piece in markers if "队首" in piece["text"] and "队尾" not in piece["text"]]
        tails = [piece for piece in markers if "队尾" in piece["text"] and "队首" not in piece["text"]]
        if not heads or not tails:
            if combined and len(group) == 1:
                cell_index = _nearest_cell(combined[0], group)
                group_evidence["markers"].append({"text": combined[0]["text"], "nearest": cell_index, "rect": _piece_rect(combined[0])})
                if cell_index != 0:
                    group_issues.append(("fail", "角色标记位置不符", False))
            elif combined and len(group) > 1:
                group_issues.append(("insufficient", "待人工目检：队首与队尾标记未分开", True))
            else:
                group_issues.append(("fail", "缺少单双角色标记：须同时标出队首和队尾", False))
        else:
            for marker in heads:
                cell_index = _nearest_cell(marker, group)
                group_evidence["markers"].append({"text": marker["text"], "nearest": cell_index, "rect": _piece_rect(marker)})
                if cell_index != 0:
                    group_issues.append((
                        "fail",
                        f"角色标记位置不符：队首应指向左端 {expected[0]}，实见指向 {expected[cell_index]}",
                        False,
                    ))
            for marker in tails:
                cell_index = _nearest_cell(marker, group)
                group_evidence["markers"].append({"text": marker["text"], "nearest": cell_index, "rect": _piece_rect(marker)})
                if cell_index != len(group) - 1:
                    group_issues.append((
                        "fail",
                        f"角色标记位置不符：队尾应指向右端 {expected[-1]}，实见指向 {expected[cell_index]}",
                        False,
                    ))
        group_evidence.update(
            verdict="pass" if not group_issues else (
                "insufficient" if all(v == "insufficient" for v, _, _ in group_issues) else "fail"
            ),
            reason=group_issues[0][1] if group_issues else "",
            manual=any(manual for _, _, manual in group_issues),
        )
        if not group_issues:
            evidence.update(group_evidence)
            evidence.update(verdict="pass", reason="", manual=False)
            evidence.setdefault("markers", group_evidence["markers"])
            evidence["cells"] = group_evidence["cells"]
            return issues, evidence
        failures.append((group_issues, group_evidence))
    order = {"fail": 3, "insufficient": 2, "pass": 1}
    group_issues, group_evidence = max(
        failures,
        key=lambda item: max(order[verdict] for verdict, _, _ in item[0]),
    )
    issues.extend(group_issues)
    evidence.update(group_evidence)
    evidence["verdict"] = "insufficient" if all(v == "insufficient" for v, _, _ in group_issues) else "fail"
    evidence["reason"] = group_issues[0][1]
    evidence["manual"] = any(manual for _, _, manual in group_issues)
    return issues, evidence


def _evidence_entries(spec, width):
    entries = [(f"{spec['name']}|{width}|0|initial", 0, "initial")]
    for position in range(1, len(spec["ops"]) + 1):
        entries.append((f"{spec['name']}|{width}|{position}|click", position, "click"))
        if spec["restore_after"] == position:
            entries.append((f"{spec['name']}|{width}|{position}|restore", position, "restore"))
    return entries


def _expected_evidence_keys(spec, width):
    return [key for key, _, _ in _evidence_entries(spec, width)]


def _format_value(value):
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


def _snapshot_value_findings(snapshot, expected):
    actual = {"index": None, "queue": None, "done": None}
    issues = []
    if not isinstance(snapshot, dict):
        issues.append(("insufficient", "缺少快照证据", False))
        return issues, actual
    for key in ("index", "queue", "done"):
        if key not in snapshot:
            issues.append(("insufficient", f"快照缺少字段 {key}", False))
            continue
        value = snapshot[key]
        actual[key] = value
        if not _same_value(value, expected[key]):
            issues.append((
                "fail",
                f"快照 {key} 不符：期望 {_format_value(expected[key])}，实见 {_format_value(value)}",
                False,
            ))
    return issues, actual


def _expected_explanation(expected_state, last_action):
    if last_action == "N" and expected_state["index"] in STEP_ACTIONS:
        action, letter = STEP_ACTIONS[expected_state["index"]]
        return f"移出 {letter}" if action == "dequeue" else f"入队 {letter}"
    return None


def _evaluate_capture(spec, width, expected_state, last_action, step, phase, record, ids, layout_override=None):
    expected_queue = list(expected_state["queue"])
    expected_index = expected_state["index"]
    expected_explanation = _expected_explanation(expected_state, last_action)
    text = record.get("text") if isinstance(record.get("text"), str) else ""
    issues = []
    queue_issues, visible, _, line_item = _queue_line_findings(text, expected_queue)
    issues.extend(queue_issues)
    expl_issues, explanation = _explanation_findings(text, expected_index, last_action)
    issues.extend(expl_issues)
    snap_issues, actual = _snapshot_value_findings(record.get("snapshot"), expected_state)
    issues.extend(snap_issues)
    measure = record.get("measure") if isinstance(record.get("measure"), dict) else None
    if isinstance(layout_override, dict):
        layout = layout_override
    else:
        layout = {
            "labels": measure.get("labels") if isinstance(measure, dict) and isinstance(measure.get("labels"), list) else [],
            "shapes": measure.get("shapes") if isinstance(measure, dict) else 0,
        }
    diagram_issues, diagram_evidence = _diagram_check(measure, expected_queue, layout, ids)
    issues.extend(diagram_issues)
    if record.get("error") is True:
        issues.append(("fail", "页面脚本异常", False))
    if record.get("restore_equal") is False:
        issues.append(("fail", "恢复后快照不一致", False))
    return {
        "key": f"{spec['name']}|{width}|{step}|{phase}",
        "spec": spec["name"],
        "width": width,
        "step": step,
        "phase": phase,
        "issues": issues,
        "manual": False,
        "verdict": "pass",
        "reason": "",
        "diagram": diagram_evidence,
        "visible": visible,
        "actual_index": actual.get("index"),
        "actual_queue": actual.get("queue"),
        "done": actual.get("done"),
        "explanation": explanation,
        "raw_line": (
            {"text": line_item["text"], "line": line_item["line"], "offset": line_item["offset"], "source": "layout.text"}
            if line_item else None
        ),
        "expected_view": {
            "index": expected_index,
            "queue": expected_queue,
            "done": expected_state["done"],
            "visible": "队列：" + ("空" if not expected_queue else "".join(expected_queue)),
            "explanation": expected_explanation,
        },
        "observed_view": {
            "index": actual.get("index"),
            "queue": actual.get("queue"),
            "done": actual.get("done"),
            "visible": visible,
            "explanation": explanation,
        },
        "restore_equal": record.get("restore_equal"),
    }


def _finalize_capture_check(check):
    issues = check["issues"]
    verdict, reason = _combine_issues(issues)
    manual = bool(isinstance(check.get("diagram"), dict) and check["diagram"].get("manual", False))
    manual = manual or any(item[2] for item in issues)
    check["verdict"] = verdict
    check["reason"] = reason
    check["manual"] = manual
    check["capture"] = {
        "key": check["key"],
        "verdict": verdict,
        "diagram": check["diagram"],
        "visible": check["visible"],
        "actual_queue": check["actual_queue"],
        "actual_index": check["actual_index"],
        "done": check["done"],
    }
    return check


def _capture_structure_issues(captures, expected_keys):
    issues = []
    actual_keys = [capture.get("key") for capture in captures if isinstance(capture, dict)]
    if actual_keys != expected_keys:
        missing = [key for key in expected_keys if key not in actual_keys]
        extra = [key for key in actual_keys if key not in expected_keys]
        if not missing and (extra or actual_keys != expected_keys):
            issues.append((0, ("insufficient", "证据键顺序或数量不符", False)))
    for capture in captures:
        if not isinstance(capture, dict):
            issues.append((0, ("insufficient", "观测结构不完整", False)))
            continue
        key = capture.get("key")
        try:
            step = int(key.split("|")[2]) if isinstance(key, str) else 0
        except (ValueError, IndexError):
            step = 0
        if capture.get("verdict") != "pass":
            continue
        diagram = capture.get("diagram")
        valid = (
            isinstance(key, str)
            and isinstance(capture.get("verdict"), str)
            and isinstance(diagram, dict) and isinstance(diagram.get("verdict"), str)
            and isinstance(capture.get("visible"), str)
            and isinstance(capture.get("actual_queue"), list)
            and type(capture.get("actual_index")) is int
            and type(capture.get("done")) is bool
        )
        if not valid:
            issues.append((step, ("insufficient", f"观测结构不完整：{key}", False)))
    return issues


def _worst_verdict(issues):
    if not issues:
        return "pass"
    return max((verdict for verdict, _, _ in issues), key=lambda item: SEVERITY[item])


def _combine_issues(issues):
    if not issues:
        return "pass", ""
    worst = _worst_verdict(issues)
    for verdict, reason, _ in issues:
        if verdict == worst:
            return verdict, reason
    return worst, issues[0][1]


def _build_blank_rows(specs, verdict, reason):
    rows = []
    for spec in specs:
        final = spec["final"]
        for width in WIDTHS:
            row = {
                "path": spec["path"],
                "width": width,
                "step": len(spec["ops"]),
                "queue": list(final["queue"]),
                "visible": None,
                "verdict": verdict,
                "reason": reason,
                "actual_index": None,
                "actual_queue": None,
                "done": None,
                "explanation": None,
                "raw_line": None,
                "kind": spec["kind"],
                "restore_after": spec["restore_after"],
                "spec": spec["name"],
                "steps": [],
                "diagram": None,
                "manual": False,
                "evidence_keys": [],
                "captures": [],
                "failure": {
                    "width": width,
                    "path": spec["path"],
                    "step": len(spec["ops"]),
                    "verdict": verdict,
                    "reason": reason,
                    "expected": {
                        "index": final["index"],
                        "queue": final["queue"],
                        "done": final["done"],
                    },
                    "observed": {},
                },
            }
            rows.append(row)
    _mark_first_failure(rows)
    return rows


def _mark_first_failure(rows):
    for row in rows:
        if row["verdict"] != "pass":
            failure = row.get("failure") or {
                "width": row["width"],
                "path": row["path"],
                "step": row["step"],
                "verdict": row["verdict"],
                "reason": row["reason"],
                "expected": {},
                "observed": {},
            }
            row["first_failure"] = failure
            return
    return


def _build_rows(specs, obs_map, probe, ids):
    probe_widths = probe.get("widths") if isinstance(probe, dict) and isinstance(probe.get("widths"), dict) else {}
    probe_failed = isinstance(probe, dict) and probe.get("failed") is True
    probe_reason = probe.get("reason") if isinstance(probe, dict) and isinstance(probe.get("reason"), str) else ""
    probe_unsafe = isinstance(probe, dict) and probe.get("unsafe") is True
    rows = []
    for spec in specs:
        operations = spec["ops"]
        step_count = len(operations)
        for width in WIDTHS:
            obs = obs_map.get((spec["name"], width)) if isinstance(obs_map, dict) else None
            base_issues = []
            if obs is None:
                base_issues.append((step_count, ("insufficient", f"缺少宽度 {width} 的浏览器观测", False)))
            if probe_failed:
                base_issues.append((step_count, ("insufficient", f"隔离图示探针不可用：{probe_reason}", False)))
            if probe_unsafe:
                base_issues.append((step_count, ("unsafe", "隔离浏览器检测到联网或桥接违规", False)))
            width_probe = probe_widths.get(str(width)) if isinstance(probe_widths, dict) else None
            if not probe_failed and not isinstance(width_probe, dict):
                base_issues.append((step_count, ("insufficient", f"缺少宽度 {width} 的图示探针观测", False)))
            if isinstance(width_probe, dict) and width_probe.get("unsafe") is True:
                base_issues.append((step_count, ("unsafe", "该宽度隔离浏览器检测到联网或桥接违规", False)))
            spec_probe = None
            if isinstance(width_probe, dict) and isinstance(width_probe.get("specs"), dict):
                spec_probe = width_probe["specs"].get(spec["name"])
            if not probe_failed and isinstance(width_probe, dict) and not isinstance(spec_probe, dict):
                base_issues.append((step_count, ("insufficient", f"缺少该宽度图示观测：{spec['name']}", False)))
            records = {}
            if isinstance(spec_probe, dict) and isinstance(spec_probe.get("steps"), list):
                for record in spec_probe["steps"]:
                    if (isinstance(record, dict) and isinstance(record.get("step"), int)
                            and not isinstance(record.get("step"), bool)
                            and isinstance(record.get("phase"), str)):
                        records.setdefault((record["step"], record["phase"]), record)
            entries = _evidence_entries(spec, width)
            final_key = entries[-1][0]
            capture_checks = []
            missing_by_step = {}
            extra_by_step = {position: [] for position in range(0, step_count + 1)}
            for order, (entry_key, step, phase) in enumerate(entries):
                record = records.get((step, phase))
                if record is None:
                    issue = (
                        ("insufficient", f"恢复证据缺失：{entry_key}", False)
                        if phase == "restore"
                        else ("insufficient", f"缺少实测观测：{entry_key}", False)
                    )
                    missing_by_step.setdefault(step, []).append(issue)
                    continue
                expected_state = state_at(0) if step == 0 else spec["states"][step - 1]
                last_action = "" if step == 0 else operations[step - 1]
                layout_override = None
                if entry_key == final_key and isinstance(obs, dict):
                    layout = obs.get("layout") if isinstance(obs.get("layout"), dict) else {}
                    layout_override = {
                        "labels": layout.get("labels") if isinstance(layout.get("labels"), list) else [],
                        "shapes": layout.get("shapes") if isinstance(layout.get("shapes"), (int, float)) else 0,
                    }
                check = _evaluate_capture(spec, width, expected_state, last_action, step, phase, record, ids, layout_override)
                check["entry_order"] = order
                check["is_final"] = entry_key == final_key
                capture_checks.append(check)
            if isinstance(spec_probe, dict) and isinstance(spec_probe.get("errors"), list):
                for error in spec_probe["errors"]:
                    if not isinstance(error, dict):
                        continue
                    estep = error.get("step") if isinstance(error.get("step"), int) and not isinstance(error.get("step"), bool) else step_count
                    ephase = error.get("phase") if isinstance(error.get("phase"), str) else ""
                    code = error.get("code") if isinstance(error.get("code"), str) else ""
                    message = error.get("message") if isinstance(error.get("message"), str) else ""
                    if code in {"action_missing", "action_timeout", "click_failed"}:
                        issue = ("insufficient", f"动作未命中：{message or code}", False)
                    elif code in {"restore_snapshot_missing", "restore_timeout", "restore_failed"}:
                        issue = ("insufficient", f"恢复证据缺失：{message or code}", False)
                    elif code == "restore_state_missing":
                        issue = ("insufficient", "缺少恢复后快照证据", False)
                    elif code == "restore_mismatch":
                        issue = ("fail", "恢复后快照不一致", False)
                    elif code == "probe_error":
                        issue = ("insufficient", f"隔离图示探针不可用：{message or code}", False)
                    else:
                        issue = ("insufficient", f"浏览器观测提示：{message or code}", False)
                    target = next((c for c in capture_checks if c["step"] == estep and c["phase"] == ephase), None)
                    if target is not None:
                        if issue not in target["issues"]:
                            target["issues"].append(issue)
                    else:
                        extra_by_step.setdefault(estep if 0 <= estep <= step_count else step_count, []).append(issue)
            if isinstance(obs, dict):
                obs_issues = []
                for issue in _layout_findings(obs) + _browser_error_findings(obs):
                    if issue not in obs_issues:
                        obs_issues.append(issue)
                obs_snap_issues, _ = _snapshot_findings(obs, spec["final"], step_count)
                for issue in obs_snap_issues:
                    if issue not in obs_issues:
                        obs_issues.append(issue)
                final_check = next((c for c in capture_checks if c.get("is_final")), None)
                restore_check = next(
                    (c for c in capture_checks if c["step"] == spec["restore_after"] and c["phase"] == "restore"),
                    None,
                )
                for issue in obs_issues:
                    target = restore_check if (issue[1] == "恢复后快照不一致" and restore_check is not None) else final_check
                    if target is not None:
                        if issue not in target["issues"]:
                            target["issues"].append(issue)
                    else:
                        extra_by_step.setdefault(step_count, []).append(issue)
                if obs.get("ok") is False and not obs_issues:
                    fallback = (
                        ("insufficient", "浏览器未通过但缺少可归因差异", False)
                        if obs.get("matched") is False
                        else ("fail", "交互缺少真实可见变化", False)
                    )
                    if final_check is not None:
                        if not final_check["issues"]:
                            final_check["issues"].append(fallback)
                    else:
                        extra_by_step.setdefault(step_count, []).append(fallback)
            for check in capture_checks:
                _finalize_capture_check(check)
            captures = [check["capture"] for check in capture_checks]
            evidence_keys = [capture["key"] for capture in captures]
            expected_keys = [key for key, _, _ in entries]
            for step, issue in _capture_structure_issues(captures, expected_keys):
                extra_by_step.setdefault(step if 0 <= step <= step_count else step_count, []).append(issue)
            issues_by_step = {position: [] for position in range(0, step_count + 1)}
            step_captures = {position: [] for position in range(1, step_count + 1)}
            for check in capture_checks:
                position = check["step"]
                if position in issues_by_step:
                    issues_by_step[position].extend(check["issues"])
                if position >= 1:
                    step_captures.setdefault(position, []).append(check)
            for step, issues in missing_by_step.items():
                if step in issues_by_step:
                    issues_by_step[step].extend(issues)
                else:
                    extra_by_step.setdefault(step_count, []).extend(issues)
            for step, issues in extra_by_step.items():
                if step in issues_by_step:
                    issues_by_step[step].extend(issues)
            row_flat = [(step, issue) for step, issue in base_issues]
            for position in range(0, step_count + 1):
                for issue in issues_by_step[position]:
                    row_flat.append((position, issue))
            action_missing = any(
                verdict == "insufficient" and reason.startswith("动作未命中")
                for _, (verdict, reason, _) in row_flat
            )
            if action_missing:
                row_flat = [(step, issue) for step, issue in row_flat if issue[0] in ("unsafe", "insufficient")]
            row_issues = [issue for _, issue in row_flat]
            verdict, reason = _combine_issues(row_issues)
            row_manual = any(check["manual"] for check in capture_checks) or any(
                manual for _, _, manual in row_issues
            )
            step_rows = []
            for position in range(1, step_count + 1):
                state = spec["states"][position - 1]
                token = operations[position - 1]
                checks = step_captures.get(position, [])
                step_issues = []
                for check in checks:
                    step_issues.extend(check["issues"])
                step_issues.extend(missing_by_step.get(position, []))
                step_issues.extend(extra_by_step.get(position, []))
                if position == step_count:
                    step_issues.extend(issue for _, issue in base_issues)
                if action_missing:
                    step_issues = [issue for issue in step_issues if issue[0] in ("unsafe", "insufficient")]
                step_verdict, step_reason = _combine_issues(step_issues)
                if not checks and not step_issues:
                    step_verdict = "insufficient"
                    step_reason = f"缺少实测观测：{spec['name']}|{width}|{position}|click"
                last_check = checks[-1] if checks else None
                step_rows.append({
                    "step": position,
                    "op": token,
                    "index": last_check["actual_index"] if last_check else None,
                    "expected_index": state["index"],
                    "queue": list(state["queue"]),
                    "actual_queue": last_check["actual_queue"] if last_check else None,
                    "done": last_check["done"] if last_check else None,
                    "visible": last_check["visible"] if last_check else None,
                    "explanation": last_check["explanation"] if last_check else None,
                    "raw_line": last_check["raw_line"] if last_check else None,
                    "verdict": step_verdict,
                    "reason": step_reason,
                    "diagram": last_check["diagram"] if last_check else None,
                })
            final_capture = captures[-1] if captures else None
            final_check = capture_checks[-1] if capture_checks else None
            row = {
                "path": spec["path"],
                "width": width,
                "step": step_count,
                "queue": list(spec["final"]["queue"]),
                "visible": final_capture["visible"] if final_capture else None,
                "verdict": verdict,
                "reason": reason,
                "actual_index": final_capture["actual_index"] if final_capture else None,
                "actual_queue": final_capture["actual_queue"] if final_capture else None,
                "done": final_capture["done"] if final_capture else None,
                "explanation": final_check["explanation"] if final_check else None,
                "raw_line": final_check["raw_line"] if final_check else None,
                "kind": spec["kind"],
                "restore_after": spec["restore_after"],
                "spec": spec["name"],
                "steps": step_rows,
                "diagram": final_capture["diagram"] if final_capture else None,
                "manual": row_manual,
                "evidence_keys": list(evidence_keys),
                "captures": list(captures),
            }
            all_captures_pass = bool(captures) and all(capture.get("verdict") == "pass" for capture in captures)
            all_steps_pass = all(step_row["verdict"] == "pass" for step_row in step_rows)
            complete_keys = evidence_keys == expected_keys and len(captures) == len(expected_keys)
            safe_pass = (
                verdict == "pass"
                and all_captures_pass
                and all_steps_pass
                and row_manual is False
                and complete_keys
                and isinstance(obs, dict)
                and not probe_failed
                and not probe_unsafe
                and final_capture is not None
                and final_capture.get("key") == expected_keys[-1]
                and isinstance(final_capture.get("visible"), str)
                and isinstance(final_capture.get("actual_queue"), list)
                and type(final_capture.get("actual_index")) is int
                and type(final_capture.get("done")) is bool
                and isinstance(final_capture.get("diagram"), dict)
                and final_capture["diagram"].get("verdict") == "pass"
            )
            if verdict == "pass" and not safe_pass:
                verdict = "insufficient"
                reason = "证据不完整：无法确认通过"
                row["verdict"] = verdict
                row["reason"] = reason
            if verdict != "pass":
                failure_step = step_count
                failure_check = None
                if row_issues:
                    worst = SEVERITY[_worst_verdict(row_issues)]
                    for step, issue in row_flat:
                        if SEVERITY[issue[0]] == worst:
                            failure_step = step
                            for check in capture_checks:
                                if check["step"] == step and issue in check["issues"]:
                                    failure_check = check
                                    break
                            break
                if failure_check is not None:
                    expected_view = failure_check["expected_view"]
                    observed_view = failure_check["observed_view"]
                    failure_diagram = failure_check["diagram"]
                else:
                    if 1 <= failure_step <= step_count:
                        fallback_state = spec["states"][failure_step - 1]
                    else:
                        fallback_state = state_at(0) if step_count == 0 else spec["final"]
                    expected_view = {
                        "index": fallback_state["index"],
                        "queue": list(fallback_state["queue"]),
                        "done": fallback_state["done"],
                        "visible": "队列：" + ("空" if not fallback_state["queue"] else "".join(fallback_state["queue"])),
                        "explanation": None,
                    }
                    observed_view = {}
                    failure_diagram = None
                row["failure"] = {
                    "width": width,
                    "path": spec["path"],
                    "step": failure_step,
                    "verdict": verdict,
                    "reason": reason,
                    "expected": expected_view,
                    "observed": observed_view,
                    "diagram": failure_diagram,
                }
            rows.append(row)
    _mark_first_failure(rows)
    return rows


def _build_cases(ids, specs):
    cases = []
    for spec in specs:
        steps = [{"action": "click", "selector": "#" + ids[token]} for token in spec["ops"]]
        if spec["restore_after"]:
            steps[spec["restore_after"] - 1]["expected"] = spec["states"][spec["restore_after"] - 1]
        case = {
            "name": spec["name"],
            "steps": steps,
            "expected": dict(spec["final"]),
        }
        if spec["restore_after"]:
            case["restoreAfter"] = spec["restore_after"]
        cases.append(case)
    return cases


def _is_safety_rejection(exc):
    code = getattr(exc, "code", None)
    if code in {"tag", "resource", "external", "global", "document"}:
        return True
    if code == "api" and str(exc).startswith("禁止标签或接口"):
        return True
    return False


_PROBE_SCRIPT = r"""
import { chromium } from 'playwright'
import { isDeepStrictEqual } from 'node:util'
let raw = ''
for await (const chunk of process.stdin) raw += chunk
const request = JSON.parse(raw)
const { html, ids, widths, specs } = request
const roleWhitelist = ['队首', '队尾', '栈底', '栈顶']
const roleLabels = Array.isArray(request.roles) && request.roles.length === 2 &&
  request.roles.every(label => roleWhitelist.includes(label))
  ? request.roles : ['队首', '队尾']
const { sandbox, validSnapshot, messageBudget } = await import('file:///check/src/features/visual-apps/runtime.ts')
const browser = await chromium.launch({ chromiumSandbox: true, timeout: 8000 })
const output = { widths: {}, unsafe: false }
try {
  const context = await browser.newContext({ offline: true, serviceWorkers: 'block', acceptDownloads: false })
  await context.route('**/*', route => { output.unsafe = true; return route.abort() })
  for (const width of widths) {
    const widthOut = { specs: {}, unsafe: false, errors: [] }
    output.widths[String(width)] = widthOut
    let page = null
    let channelSeed = 0
    try {
      page = await context.newPage()
      page.setDefaultTimeout(2500)
      page.on('pageerror', () => { output.unsafe = true; widthOut.unsafe = true })
      await page.setViewportSize({ width, height: 720 })
      await page.route('https://validator.invalid/', route => route.fulfill({
        contentType: 'text/html',
        body: '<body style="margin:0"><iframe sandbox="allow-scripts" style="border:0;width:100%;height:710px"></iframe>'
      }))
      await page.goto('https://validator.invalid/')
      await page.addScriptTag({ content: `${validSnapshot}\n${messageBudget}` })
      await page.evaluate(() => {
        window._channel = ''
        window.report = { ready: false, state: null, error: false, count: 0, allow: messageBudget() }
        if (!window._probeListener) {
          window._probeListener = true
          addEventListener('message', event => {
            const iframe = document.querySelector('iframe')
            if (!iframe || event.source !== iframe.contentWindow || event.data?.channel !== window._channel) return
            if (typeof event.data.seq === 'number') window.report.count += 1
            if (window.report.count > 500 || !window.report.allow(performance.now()) || event.data.type === 'error') {
              window.report.error = true
            }
            if (event.data.type === 'ready') window.report.ready = true
            if (event.data.type === 'stateChanged') {
              let ok = false
              try { ok = validSnapshot(event.data.payload) } catch { ok = false }
              if (ok) window.report.state = event.data.payload
              else window.report.error = true
            }
          })
        }
      })
      const measure = async (frame, labels) => frame.evaluate((roles) => {
        const viewport = { width: innerWidth, height: innerHeight }
        const visibleStyle = element => {
          const style = getComputedStyle(element)
          return style.display !== 'none' && style.visibility === 'visible' && Number(style.opacity) > 0
        }
        const pieces = []
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
        let node
        while ((node = walker.nextNode())) {
          const text = node.textContent.replace(/\s+/g, ' ').trim()
          if (!text) continue
          const marker = (text.includes(roles[0]) || text.includes(roles[1])) && text.length <= 24
          const letter = /^[A-Z]$/.test(text)
          if (!marker && !letter) continue
          const parent = node.parentElement
          if (!parent || !visibleStyle(parent)) continue
          const range = document.createRange()
          range.selectNodeContents(node)
          const rects = [...range.getClientRects()].filter(rect => rect.width > 0 && rect.height > 0)
          if (!rects.length) continue
          const rect = rects[0]
          const cx = rect.left + rect.width / 2
          const cy = rect.top + rect.height / 2
          let hit = null
          if (cx > 0 && cx < innerWidth && cy > 0 && cy < innerHeight) {
            const top = document.elementFromPoint(cx, cy)
            hit = !top ? 'none' : (top === parent || parent.contains(top) || top.contains(parent) ? 'self' : (top.id || top.tagName))
          }
          pieces.push({
            text: text.slice(0, 160),
            rect: {
              left: Math.round(rect.left * 100) / 100,
              top: Math.round(rect.top * 100) / 100,
              width: Math.round(rect.width * 100) / 100,
              height: Math.round(rect.height * 100) / 100,
            },
            hit,
          })
          if (pieces.length >= 120) break
        }
        const controls = [...document.querySelectorAll('button,input,select,textarea,[role=button]')].slice(0, 80).map(element => {
          const rect = element.getBoundingClientRect()
          const cx = rect.left + rect.width / 2
          const cy = rect.top + rect.height / 2
          let hit = null
          if (cx > 0 && cx < innerWidth && cy > 0 && cy < innerHeight) {
            const top = document.elementFromPoint(cx, cy)
            hit = !top ? 'none' : (top === element || element.contains(top) || top.closest?.('label')?.control === element ? 'self' : (top.id || top.tagName))
          }
          return {
            id: (element.id || '').slice(0, 64),
            rect: { left: rect.left, top: rect.top, width: rect.width, height: rect.height },
            visible: visibleStyle(element),
            disabled: !!element.disabled,
            hit,
          }
        })
        return {
          viewport,
          text: document.body ? document.body.innerText.slice(0, 4000) : '',
          pieces,
          controls,
          rootScrollWidth: document.documentElement.scrollWidth,
          bodyScrollWidth: document.body ? document.body.scrollWidth : 0,
          labels: [...document.querySelectorAll('svg text')].slice(0, 24).map(item => item.textContent.slice(0, 48)),
          shapes: document.querySelectorAll('svg path,svg line,canvas').length,
        }
      }, labels)
      const capture = async (frame, step, phase) => {
        const measured = await measure(frame, roleLabels)
        const report = await page.evaluate(() => ({ state: window.report.state, error: window.report.error }))
        return {
          step,
          phase,
          text: typeof measured.text === 'string' ? measured.text : '',
          snapshot: report.state && typeof report.state === 'object' ? report.state : null,
          error: report.error === true,
          measure: {
            viewport: measured.viewport,
            pieces: measured.pieces,
            controls: measured.controls,
            rootScrollWidth: measured.rootScrollWidth,
            bodyScrollWidth: measured.bodyScrollWidth,
            labels: measured.labels,
            shapes: measured.shapes,
          },
        }
      }
      for (const spec of specs) {
        const record = { steps: [], errors: [], unsafe: false }
        widthOut.specs[spec.name] = record
        try {
          channelSeed += 1
          const channel = 'r1_probe_' + width + '_' + channelSeed + '_' + Math.random().toString(36).slice(2)
          const src = sandbox(html, channel)
          await page.evaluate(({ channel, src }) => {
            window._channel = channel
            window.report = { ready: false, state: null, error: false, count: 0, allow: messageBudget() }
            const iframe = document.querySelector('iframe')
            iframe.srcdoc = src
          }, { channel, src })
          await page.waitForFunction(() => window.report.ready, null, { timeout: 2500 })
          await page.waitForTimeout(60)
          let frame = page.frames()[1]
          await frame.evaluate(() => window.scrollTo(0, 0))
          record.steps.push(await capture(frame, 0, 'initial'))
          for (let i = 0; i < spec.ops.length; i++) {
            const step = i + 1
            const token = spec.ops[i]
            const selector = '#' + ids[token]
            try {
              const control = frame.locator(selector).first()
              await control.scrollIntoViewIfNeeded()
              await control.click({ timeout: 2000 })
              await page.waitForTimeout(60)
              await frame.evaluate(() => window.scrollTo(0, 0))
            } catch (error) {
              record.errors.push({
                step, phase: 'click', code: 'action_missing', selector,
                message: String(error?.message || error).slice(0, 200),
              })
              break
            }
            record.steps.push(await capture(frame, step, 'click'))
            if (spec.restore_after === step) {
              const before = record.steps[record.steps.length - 1].snapshot
              if (!before || !validSnapshot(before)) {
                record.errors.push({
                  step, phase: 'restore', code: 'restore_snapshot_missing', message: '缺少恢复前快照',
                })
                break
              }
              try {
                await page.evaluate(({ channel, src, snapshot }) => {
                  const iframe = document.querySelector('iframe')
                  window._channel = channel
                  window.report = { ready: false, state: null, error: false, count: 0, allow: messageBudget() }
                  const onReady = event => {
                    const current = document.querySelector('iframe')
                    if (!current || event.source !== current.contentWindow || event.data?.channel !== channel || event.data.type !== 'ready') return
                    removeEventListener('message', onReady)
                    const restore = document.querySelector('iframe').contentWindow
                    restore.postMessage({ channel, type: 'restore', payload: snapshot }, '*')
                  }
                  addEventListener('message', onReady)
                  iframe.srcdoc = src
                }, { channel, src, snapshot: before })
                await page.waitForFunction(() => window.report.ready, null, { timeout: 2500 })
              } catch (error) {
                record.errors.push({
                  step, phase: 'restore', code: 'restore_timeout',
                  message: String(error?.message || error).slice(0, 200),
                })
                break
              }
              await page.waitForTimeout(80)
              frame = page.frames()[1]
              await frame.evaluate(() => window.scrollTo(0, 0))
              const afterState = await page.evaluate(() => window.report.state)
              if (!afterState || typeof afterState !== 'object' || !validSnapshot(afterState)) {
                record.errors.push({
                  step, phase: 'restore', code: 'restore_state_missing', message: '恢复后缺少完整快照',
                })
                break
              }
              const restored = await capture(frame, step, 'restore')
              restored.restore_equal = isDeepStrictEqual(afterState, before)
              record.steps.push(restored)
              if (!restored.restore_equal) {
                record.errors.push({
                  step, phase: 'restore', code: 'restore_mismatch', message: '恢复后快照不一致',
                })
              }
            }
          }
        } catch (error) {
          record.errors.push({
            step: record.steps.length, phase: 'setup', code: 'probe_error',
            message: String(error?.message || error).slice(0, 200),
          })
        }
      }
    } catch (error) {
      widthOut.errors.push({
        step: 0, phase: 'setup', code: 'probe_error',
        message: String(error?.message || error).slice(0, 200),
      })
    } finally {
      if (page) { try { await page.close() } catch {} }
    }
  }
} catch (error) {
  output.failed = true
  output.environment = true
  output.reason = String(error?.message || error).slice(0, 200)
} finally {
  await browser.close()
}
process.stdout.write(JSON.stringify(output))
"""


def _docker_command(name):
    seccomp = _FRONTEND / "tools" / "visual-isolation" / "chromium-seccomp.json"
    return [
        shutil.which("docker") or "docker",
        "run", "--rm", "--pull=never", "--name", name,
        "--network=none", "--read-only", "--user=pwuser",
        "--cap-drop=ALL", "--security-opt=no-new-privileges", "--init",
        "--security-opt=seccomp=" + str(seccomp),
        "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m,mode=1777",
        "--shm-size=256m", "--memory=1g", "--memory-swap=1g", "--cpus=1",
        "--pids-limit=128", "--ulimit=nofile=1024:1024", "--log-driver=none",
        "--entrypoint=node", "-i", "gui-visual-check:v3",
        "--experimental-strip-types", "--input-type=module", "-e", _PROBE_SCRIPT,
    ]


def _run_probe(html, ids, specs=None, timeout=75, role_labels=None):
    if role_labels is not None:
        if (not isinstance(role_labels, (list, tuple)) or len(role_labels) != 2
                or any(not isinstance(item, str) or item not in {"队首", "队尾", "栈底", "栈顶"}
                       for item in role_labels)):
            raise ValueError("角色标签非法")
    try:
        spec_payload = [
            {"name": spec["name"], "ops": list(spec["ops"]), "restore_after": spec["restore_after"]}
            for spec in (specs if specs is not None else _specs())
        ]
        request = {"html": html, "ids": ids, "widths": list(WIDTHS), "specs": spec_payload}
        if role_labels is not None:
            request["roles"] = list(role_labels)
        payload = json.dumps(request, ensure_ascii=False).encode()
        name = "r1-probe-" + uuid.uuid4().hex[:12]
        command = _docker_command(name)
        proc = subprocess.run(
            command,
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            cwd=str(_FRONTEND),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not proc.stdout or len(proc.stdout) > 2097152:
            return {"failed": True, "environment": True, "reason": "探针未返回有效报告"}
        return json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        try:
            subprocess.run(
                ["docker", "rm", "-f", name],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
            )
        except Exception:
            pass
        return {"failed": True, "environment": True, "reason": "timeout"}
    except Exception as exc:
        return {"failed": True, "environment": True, "reason": type(exc).__name__}


def evaluate(fragment: str, ids: dict[str, str]) -> list[dict]:
    """同步封装隔离检查；输入只需片段与操作映射，组名由外层添加。"""
    if not isinstance(fragment, str):
        raise ValueError("fragment 必须为切片字符串")
    specs = _specs()
    normalized = _normalize_ids(ids)
    if normalized is None:
        return _build_blank_rows(specs, "insufficient", "操作映射缺失或非法：需 N/B/F/Z 对应的合法控件 id")
    try:
        pipeline.check_html(fragment)
    except pipeline.FragmentRejected as exc:
        verdict = "unsafe" if _is_safety_rejection(exc) else "fail"
        return _build_blank_rows(specs, verdict, f"片段静态检查未通过：{exc}")
    except Exception as exc:
        return _build_blank_rows(specs, "insufficient", f"片段静态检查不可用：{type(exc).__name__}")
    try:
        assembled = pipeline.workspace_trace(fragment, True)
    except pipeline.FragmentRejected as exc:
        verdict = "unsafe" if _is_safety_rejection(exc) else "fail"
        return _build_blank_rows(specs, verdict, f"轨迹装配未通过：{exc}")
    except pipeline.VerificationUnavailable as exc:
        return _build_blank_rows(specs, "insufficient", f"轨迹运行时不可用：{exc}")
    except Exception as exc:
        return _build_blank_rows(specs, "insufficient", f"轨迹装配不可用：{type(exc).__name__}")
    try:
        pipeline.check_html(assembled)
    except pipeline.FragmentRejected as exc:
        verdict = "unsafe" if _is_safety_rejection(exc) else "fail"
        return _build_blank_rows(specs, verdict, f"装配后安全检查未通过：{exc}")
    cases = _build_cases(normalized, specs)
    try:
        observations = asyncio.run(pipeline.inspect_browser(assembled, cases))
    except pipeline.VerificationUnavailable as exc:
        return _build_blank_rows(specs, "insufficient", f"浏览器验证不可用：{exc}")
    except pipeline.ActionFailure as exc:
        return _build_blank_rows(specs, "insufficient", f"动作未命中：{exc}")
    except Exception as exc:
        return _build_blank_rows(specs, "insufficient", f"浏览器观测失败：{type(exc).__name__}")
    if not isinstance(observations, list):
        return _build_blank_rows(specs, "insufficient", "浏览器观测格式错误")
    obs_map = {}
    for row in observations:
        if isinstance(row, dict):
            obs_map[(row.get("name"), row.get("width"))] = row
    probe = _run_probe(assembled, normalized, specs)
    return _build_rows(specs, obs_map, probe, normalized)
