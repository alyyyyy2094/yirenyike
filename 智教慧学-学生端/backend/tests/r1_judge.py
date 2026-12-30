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


def _diagram_state_key(spec):
    path = spec["path"]
    index = spec["final"]["index"]
    if spec["kind"] == "initial":
        return "initial"
    if "Z" in path and index == 0:
        return "reset"
    return STATE_NAMES[index]


def _check_endpoint(spec, width, obs, probe, ids):
    issues = []
    exp = spec["final"]
    expected_line = "队列：" + ("空" if not exp["queue"] else "".join(exp["queue"]))
    expected_explanation = None
    if spec["ops"] and spec["ops"][-1] == "N" and exp["index"] in STEP_ACTIONS:
        action, letter = STEP_ACTIONS[exp["index"]]
        expected_explanation = f"移出 {letter}" if action == "dequeue" else f"入队 {letter}"
    result = {
        "issues": issues,
        "actual_index": None,
        "actual_queue": None,
        "done": None,
        "visible": None,
        "explanation": None,
        "raw_line": None,
        "diagram": None,
        "manual": False,
        "expected_view": {
            "index": exp["index"],
            "queue": exp["queue"],
            "done": exp["done"],
            "visible": expected_line,
            "explanation": expected_explanation,
        },
        "observed_view": {},
    }
    if obs is None:
        issues.append(("insufficient", f"缺少宽度 {width} 的浏览器观测", False))
        return result
    if isinstance(probe, dict) and probe.get("unsafe") is True:
        issues.append(("unsafe", "隔离浏览器检测到联网或桥接违规", False))
    elif isinstance(probe, dict) and probe.get("failed") is True:
        issues.append(("insufficient", "隔离图示探针不可用：" + str(probe.get("reason", "")), False))
    layout = obs.get("layout") if isinstance(obs.get("layout"), dict) else {}
    text = layout.get("text") if isinstance(layout.get("text"), str) else ""
    issues.extend(_layout_findings(obs))
    issues.extend(_browser_error_findings(obs))
    queue_issues, visible, _, line_item = _queue_line_findings(text, exp["queue"])
    issues.extend(queue_issues)
    expl_issues, explanation = _explanation_findings(
        text, exp["index"], spec["ops"][-1] if spec["ops"] else "",
    )
    issues.extend(expl_issues)
    snap_issues, actual = _snapshot_findings(obs, exp, len(spec["ops"]))
    issues.extend(snap_issues)
    state_key = _diagram_state_key(spec)
    probe_width = probe.get("widths", {}).get(str(width)) if isinstance(probe, dict) and isinstance(probe.get("widths"), dict) else None
    measure = None
    if isinstance(probe_width, dict):
        states = probe_width.get("states") if isinstance(probe_width.get("states"), dict) else {}
        measure = states.get(state_key)
        if isinstance(probe_width, dict) and probe_width.get("unsafe") is True:
            issues.append(("unsafe", "该宽度隔离浏览器检测到联网或桥接违规", False))
        elif measure is None:
            detail = probe_width.get("errors")
            reason = "待人工目检：缺少该状态图示观测"
            if detail:
                reason += "；探针未完整到达"
            issues.append(("insufficient", reason, True))
    else:
        if not isinstance(probe, dict) or probe.get("failed") is not True:
            issues.append(("insufficient", "待人工目检：缺少该宽度图示观测", True))
    diagram_issues, diagram_evidence = _diagram_check(measure, exp["queue"], layout, ids)
    issues.extend(diagram_issues)
    if any(verdict == "insufficient" and reason.startswith("动作未命中") for verdict, reason, _ in issues):
        issues = [issue for issue in issues if issue[0] in ("unsafe", "insufficient")]
    result["diagram"] = diagram_evidence
    result["manual"] = diagram_evidence.get("manual", False) or any(manual for _, _, manual in issues)
    result["actual_index"] = actual.get("index")
    result["actual_queue"] = actual.get("queue")
    result["done"] = actual.get("done")
    result["visible"] = visible
    result["explanation"] = explanation
    result["raw_line"] = (
        {"text": line_item["text"], "line": line_item["line"], "offset": line_item["offset"], "source": "layout.text"}
        if line_item else None
    )
    if obs.get("ok") is False and not issues:
        if obs.get("matched") is False:
            issues.append(("insufficient", "浏览器未通过但缺少可归因差异", False))
        else:
            issues.append(("fail", "交互缺少真实可见变化", False))
    result["observed_view"] = {
        "index": result["actual_index"],
        "queue": result["actual_queue"],
        "done": result["done"],
        "visible": result["visible"],
        "explanation": result["explanation"],
    }
    return result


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
    checks = {}
    for spec in specs:
        for width in WIDTHS:
            obs = obs_map.get((spec["name"], width))
            checks[(spec["name"], width)] = _check_endpoint(spec, width, obs, probe, ids)
    rows = []
    for spec in specs:
        for width in WIDTHS:
            endpoint = checks[(spec["name"], width)]
            step_rows = []
            for position, token in enumerate(spec["ops"], 1):
                prefix = spec["path"][:position]
                prefix_name = spec_by_path(prefix)[0]
                prefix_check = checks[(prefix_name, width)]
                state = spec["states"][position - 1]
                step_rows.append({
                    "step": position,
                    "op": token,
                    "index": prefix_check["actual_index"],
                    "expected_index": state["index"],
                    "queue": state["queue"],
                    "actual_queue": prefix_check["actual_queue"],
                    "done": prefix_check["done"],
                    "visible": prefix_check["visible"],
                    "explanation": prefix_check["explanation"],
                    "raw_line": prefix_check["raw_line"],
                    "verdict": _worst_verdict(prefix_check["issues"]),
                    "reason": _combine_issues(prefix_check["issues"])[1],
                    "diagram": prefix_check["diagram"],
                })
            ordered_issues = []
            for position in range(1, len(spec["ops"]) + 1):
                prefix_name = spec_by_path(spec["path"][:position])[0]
                for issue in checks[(prefix_name, width)]["issues"]:
                    ordered_issues.append((position, issue))
            for issue in endpoint["issues"]:
                ordered_issues.append((len(spec["ops"]), issue))
            verdict, reason = _combine_issues([item[1] for item in ordered_issues])
            failure_step = len(spec["ops"])
            failure_check = endpoint
            if ordered_issues:
                worst = SEVERITY[verdict]
                for step_no, issue in ordered_issues:
                    if SEVERITY[issue[0]] == worst:
                        reason = issue[1]
                        failure_step = step_no
                        if step_no == len(spec["ops"]):
                            failure_check = endpoint
                        else:
                            failure_check = checks[(spec_by_path(spec["path"][:step_no])[0], width)]
                        break
            row = {
                "path": spec["path"],
                "width": width,
                "step": len(spec["ops"]),
                "queue": list(spec["final"]["queue"]),
                "visible": endpoint["visible"],
                "verdict": verdict,
                "reason": reason,
                "actual_index": endpoint["actual_index"],
                "actual_queue": endpoint["actual_queue"],
                "done": endpoint["done"],
                "explanation": endpoint["explanation"],
                "raw_line": endpoint["raw_line"],
                "kind": spec["kind"],
                "restore_after": spec["restore_after"],
                "spec": spec["name"],
                "steps": step_rows,
                "diagram": endpoint["diagram"],
                "manual": endpoint["manual"] or any(
                    checks[(spec_by_path(spec["path"][:position])[0], width)]["manual"]
                    for position in range(1, len(spec["ops"]) + 1)
                ),
            }
            if verdict != "pass":
                row["failure"] = {
                    "width": width,
                    "path": spec["path"],
                    "step": failure_step,
                    "verdict": verdict,
                    "reason": reason,
                    "expected": failure_check["expected_view"],
                    "observed": failure_check["observed_view"],
                    "diagram": failure_check["diagram"],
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
let raw = ''
for await (const chunk of process.stdin) raw += chunk
const request = JSON.parse(raw)
const { html, ids, widths } = request
const { sandbox } = await import('file:///check/src/features/visual-apps/runtime.ts')
const browser = await chromium.launch({ chromiumSandbox: true, timeout: 8000 })
const output = { widths: {}, unsafe: false }
try {
  const context = await browser.newContext({ offline: true, serviceWorkers: 'block', acceptDownloads: false })
  await context.route('**/*', route => { output.unsafe = true; return route.abort() })
  for (const width of widths) {
    const page = await context.newPage()
    page.setDefaultTimeout(2500)
    page.on('pageerror', () => { output.unsafe = true })
    await page.setViewportSize({ width, height: 720 })
    const channel = 'r1_probe_' + width + '_' + Math.random().toString(36).slice(2)
    await page.route('https://validator.invalid/', route => route.fulfill({
      contentType: 'text/html',
      body: '<body style="margin:0"><iframe sandbox="allow-scripts" style="border:0;width:100%;height:710px"></iframe>'
    }))
    await page.goto('https://validator.invalid/')
    await page.evaluate(({ channel, src }) => {
      const frame = document.querySelector('iframe')
      window.report = { ready: false, count: 0 }
      addEventListener('message', event => {
        if (event.source !== frame.contentWindow || event.data?.channel !== channel) return
        window.report.count += 1
        if (event.data.type === 'ready') window.report.ready = true
      })
      frame.srcdoc = src
    }, { channel, src: sandbox(html, channel) })
    await page.waitForFunction(() => window.report.ready)
    const frame = page.frames()[1]
    const measure = async () => frame.evaluate(() => {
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
          parent: {
            tag: parent.tagName,
            id: (parent.id || '').slice(0, 80),
            cls: typeof parent.className === 'string' ? parent.className.slice(0, 120) : '',
            aria: (parent.getAttribute('aria-label') || '').slice(0, 80),
          },
        })
        if (pieces.length >= 400) break
      }
      const controls = [...document.querySelectorAll('button,input,select,textarea,[role=button]')].slice(0, 80).map(element => {
        const rect = element.getBoundingClientRect()
        const style = getComputedStyle(element)
        const cx = rect.left + rect.width / 2
        const cy = rect.top + rect.height / 2
        let hit = null
        if (cx > 0 && cx < innerWidth && cy > 0 && cy < innerHeight) {
          const top = document.elementFromPoint(cx, cy)
          hit = !top ? 'none' : (top === element || element.contains(top) || top.closest?.('label')?.control === element ? 'self' : (top.id || top.tagName))
        }
        return {
          id: element.id,
          tag: element.tagName,
          rect: { left: rect.left, top: rect.top, width: rect.width, height: rect.height },
          visible: visibleStyle(element),
          disabled: !!element.disabled,
          pointerEvents: style.pointerEvents,
          hit,
        }
      })
      return {
        viewport,
        text: document.body.innerText.slice(0, 4000),
        pieces,
        controls,
        rootScrollWidth: document.documentElement.scrollWidth,
        bodyScrollWidth: document.body.scrollWidth,
      }
    })
    const states = {}
    const errors = []
    try {
      await frame.evaluate(() => window.scrollTo(0, 0))
      states.initial = await measure()
      for (const [name, token] of [['D', 'N'], ['DE', 'N'], ['E', 'N'], ['EF', 'N'], ['F', 'N'], ['reset', 'Z']]) {
        const selector = '#' + ids[token]
        try {
          const control = frame.locator(selector).first()
          await control.scrollIntoViewIfNeeded()
          await control.click({ timeout: 2000 })
          await page.waitForTimeout(60)
          await frame.evaluate(() => window.scrollTo(0, 0))
          states[name] = await measure()
        } catch (error) {
          errors.push({ state: name, selector, error: String(error?.message || error).slice(0, 200) })
          break
        }
      }
    } catch (error) {
      errors.push({ state: 'setup', error: String(error?.message || error).slice(0, 200) })
    }
    output.widths[String(width)] = { states, errors }
    await page.close()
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


def _run_probe(html, ids, timeout=75):
    try:
        payload = json.dumps({"html": html, "ids": ids, "widths": list(WIDTHS)}, ensure_ascii=False).encode()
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
    probe = _run_probe(assembled, normalized)
    return _build_rows(specs, obs_map, probe, normalized)
