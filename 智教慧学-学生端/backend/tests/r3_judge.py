"""R3 独立判据：先从题面冻结栈操作真值，再封装隔离证据判读。"""
from __future__ import annotations

import hashlib
import itertools
import json
import re
from collections import Counter

import r1_judge as r1
from app.services import visual_pipeline as pipeline

WIDTHS = (360, 390, 768, 960)
CAPACITY = 2
BASELINE = "8057b4e70110b3dbeec4c27d421b60b8df0fd4bd"
GROUPS = ("fifo_local", "fifo_shared", "stack_local", "stack_shared")
FIFO_IDS = {"N": "next", "B": "back", "F": "runAll", "Z": "reset"}
STACK_IDS = {
    "A": "pushA",
    "B": "pushB",
    "C": "pushC",
    "P": "pop",
    "U": "back",
    "Z": "reset",
}
DISPLAY_PLACEHOLDER = "/*R3_DISPLAY*/"

STACK_PATHS = ("P", "ABCUP", "AAPP", "ABPUCP", "AZCP", "CAP", "BCUP", "APU", "AUCP")
STACK_RESTORE = {"ABCUP": 3, "ABPUCP": 3, "BCUP": 2}
ROLE_BOTTOM = "栈底"
ROLE_TOP = "栈顶"
REJECTION_HINTS = {"empty": "栈空", "full": "栈满"}

# 与首轮冻结表相同，独立列在这里，不按候选返回的行数推分母。
FIFO_SPECS = (
    ("initial", "", "initial", None),
    ("N", "N", "main", None),
    ("NN", "NN", "main", None),
    ("NNN", "NNN", "main", 2),
    ("NNNN", "NNNN", "main", 2),
    ("NNNNN", "NNNNN", "main", 2),
    ("NNNB", "NNNB", "main", 2),
    ("NF", "NF", "main", None),
    ("FB", "FB", "main", None),
    ("NNZ", "NNZ", "main", 2),
    ("F", "F", "prefix", None),
    ("restore_nn", "NN", "restore", 2),
    ("NNNBN", "NNNBN", "continuation", None),
    ("NNZN", "NNZN", "continuation", None),
)
FIFO_STATES = ("", "D", "DE", "E", "EF", "F")


def initial_state():
    return {"stack": [], "inputs": [], "index": 0, "last": ""}


def _snapshot(stack, inputs, last):
    return {
        "stack": list(stack),
        "inputs": list(inputs),
        "index": len(inputs),
        "last": last,
    }


def _replay(inputs):
    """只用成功动作历史复算栈与最后成功反馈，不读取任何页面或候选输出。"""
    stack = []
    last = ""
    for token in inputs:
        if token in ("A", "B", "C"):
            stack.append(token)
            last = "压入 " + token
        elif token == "P":
            if not stack:
                raise ValueError("历史中的弹出动作无法复算")
            letter = stack.pop()
            last = "弹出 " + letter
        else:
            raise ValueError("非成功动作不得进入历史：" + str(token))
    return _snapshot(stack, inputs, last)


def apply_token(state, token):
    """对尝试的操作返回 (next_state, rejection)；rejection 为 None/empty/full。"""
    stack = list(state["stack"])
    inputs = list(state["inputs"])
    if token in ("A", "B", "C"):
        if len(stack) >= CAPACITY:
            return _snapshot(stack, inputs, state["last"]), "full"
        stack.append(token)
        inputs.append(token)
        return _snapshot(stack, inputs, "压入 " + token), None
    if token == "P":
        if not stack:
            return _snapshot(stack, inputs, state["last"]), "empty"
        letter = stack.pop()
        inputs.append("P")
        return _snapshot(stack, inputs, "弹出 " + letter), None
    if token == "U":
        if inputs:
            return _replay(inputs[:-1]), None
        return initial_state(), None
    if token == "Z":
        return initial_state(), None
    raise ValueError("未知操作：" + str(token))


def simulate_path(path):
    state = initial_state()
    steps = []
    for position, token in enumerate(path, 1):
        state, rejection = apply_token(state, token)
        steps.append({
            "step": position,
            "op": token,
            "state": state,
            "rejected": rejection,
        })
    return steps


def stack_roles(stack):
    """按位置给出角色：最左为栈底、最右为栈顶；单元素同时标两种角色。"""
    roles = [[] for _ in stack]
    if not stack:
        return roles
    roles[0].append(ROLE_BOTTOM)
    roles[-1].append(ROLE_TOP)
    return roles


def stack_specs():
    specs = []
    for path in STACK_PATHS:
        steps = simulate_path(path)
        states = [step["state"] for step in steps]
        specs.append({
            "name": path,
            "path": path,
            "kind": "main",
            "restore_after": STACK_RESTORE.get(path),
            "ops": list(path),
            "states": states,
            "rejected": [step["rejected"] for step in steps],
            "initial": initial_state(),
            "final": states[-1] if states else initial_state(),
        })
    return specs


def stack_state_for(spec, step):
    if step == 0:
        return spec["initial"]
    return spec["states"][step - 1]


def stack_rejection_for(spec, step):
    if step <= 0:
        return None
    return spec["rejected"][step - 1]


def fifo_states():
    """独立演算固定 FIFO：入 D、入 E、出、入 F、出。"""
    queue = []
    states = [tuple()]
    for op, value in (("enq", "D"), ("enq", "E"), ("deq", None), ("enq", "F"), ("deq", None)):
        if op == "enq":
            queue.append(value)
        else:
            queue.pop(0)
        states.append(tuple(queue))
    return tuple(states)


STATE_TABLE = fifo_states()


def fifo_points(name, path, restore, width):
    index = 0
    yield f"{name}|{width}|0|initial", index
    for position, token in enumerate(path, 1):
        index = {"N": index + 1, "B": index - 1, "F": 5, "Z": 0}[token]
        yield f"{name}|{width}|{position}|click", index
        if restore == position:
            yield f"{name}|{width}|{position}|restore", index


def stack_points(spec, width):
    name = spec["name"]
    yield f"{name}|{width}|0|initial", 0, "initial"
    for position in range(1, len(spec["ops"]) + 1):
        yield f"{name}|{width}|{position}|click", position, "click"
        if spec["restore_after"] == position:
            yield f"{name}|{width}|{position}|restore", position, "restore"


def expected_stack_line(stack):
    return "栈：" + ("空" if not stack else "".join(stack))


def required_combinations():
    required = Counter()
    for group in GROUPS:
        specs = FIFO_SPECS if group.startswith("fifo") else STACK_PATHS
        for spec in specs:
            name = spec[0] if isinstance(spec, tuple) else spec
            for width in WIDTHS:
                required[(group, name, width)] += 1
    return required


def total_required_combinations():
    return sum(required_combinations().values())


STACK_OP_VERBS = r"(?:压入|入栈|压栈|弹出|出栈|弹栈|撤销|回退|复位)"


def _normalize_stack_ids(ids):
    if not isinstance(ids, dict):
        return None
    result = {}
    for key in ("A", "B", "C", "P", "U", "Z"):
        value = ids.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][\w-]{0,62}", value, re.ASCII):
            return None
        result[key] = value
    return result


def _blank_stack_rows(specs, verdict, reason):
    rows = []
    for spec in specs:
        final = spec["final"]
        for width in WIDTHS:
            rows.append({
                "path": spec["path"],
                "width": width,
                "step": len(spec["ops"]),
                "stack": list(final["stack"]),
                "inputs": list(final["inputs"]),
                "last": final["last"],
                "visible": None,
                "verdict": verdict,
                "reason": reason,
                "actual_stack": None,
                "actual_inputs": None,
                "actual_index": None,
                "actual_last": None,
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
                        "stack": list(final["stack"]),
                        "inputs": list(final["inputs"]),
                        "index": final["index"],
                        "last": final["last"],
                    },
                    "observed": {},
                    "diagram": None,
                },
            })
    r1._mark_first_failure(rows)
    return rows


def _rect(rect):
    return rect if isinstance(rect, dict) else {}


def _inside_any_control(piece, controls):
    rect = _rect(piece.get("rect"))
    cx, cy = r1._rect_center(rect)
    for control in controls:
        if not isinstance(control, dict):
            continue
        crect = _rect(control.get("rect"))
        width = float(crect.get("width", 0))
        height = float(crect.get("height", 0))
        if width <= 0 or height <= 0:
            continue
        left = float(crect.get("left", 0))
        top = float(crect.get("top", 0))
        if left - 2 <= cx <= left + width + 2 and top - 2 <= cy <= top + height + 2:
            return True
    return False


def _stack_marker_pieces(pieces, controls):
    result = []
    for piece in pieces:
        if not isinstance(piece, dict):
            continue
        value = piece.get("text")
        if not isinstance(value, str) or len(value) > 24:
            continue
        if not re.fullmatch(r"(?:栈底|栈顶)(?:[\s/、·|:：-]*(?:栈底|栈顶))?", value.strip()):
            continue
        if _inside_any_control(piece, controls):
            continue
        result.append(piece)
    return result


def _overlap(rect_a, rect_b):
    left = max(float(rect_a.get("left", 0)), float(rect_b.get("left", 0)))
    right = min(
        float(rect_a.get("left", 0)) + float(rect_a.get("width", 0)),
        float(rect_b.get("left", 0)) + float(rect_b.get("width", 0)),
    )
    top = max(float(rect_a.get("top", 0)), float(rect_b.get("top", 0)))
    bottom = min(
        float(rect_a.get("top", 0)) + float(rect_a.get("height", 0)),
        float(rect_b.get("top", 0)) + float(rect_b.get("height", 0)),
    )
    return right - left > 2 and bottom - top > 2


def _stack_diagram_check(measure, expected_stack, ids):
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
    by_id = {
        item.get("id"): item
        for item in controls
        if isinstance(item, dict) and item.get("id")
    }
    for key, control_id in ids.items():
        control = by_id.get(control_id)
        if control is None:
            issues.append(("insufficient", f"动作未命中：缺少控件 #{control_id}", False))
            continue
        rect = _rect(control.get("rect"))
        if control.get("visible") is False or float(rect.get("width", 0)) <= 0 or float(rect.get("height", 0)) <= 0:
            issues.append(("insufficient", f"动作未命中：控件 #{control_id} 不可见", False))
        elif control.get("hit") is not None and control.get("hit") != "self":
            issues.append(("fail", f"按钮被遮挡：控件 #{control_id} 命中 {control.get('hit')}", False))
        evidence["controls"].append({
            "op": key,
            "id": control_id,
            "visible": bool(control.get("visible")),
            "disabled": bool(control.get("disabled")),
            "hit": control.get("hit"),
            "rect": rect,
        })
    viewport = measure.get("viewport") if isinstance(measure.get("viewport"), dict) else {"width": 0, "height": 0}
    for key in ("rootScrollWidth", "bodyScrollWidth"):
        value = measure.get(key)
        if isinstance(value, (int, float)) and value > float(viewport.get("width", 0)) + 2:
            issues.append(("fail", "布局横向溢出", False))
            break
    pieces = measure.get("pieces") if isinstance(measure.get("pieces"), list) else []
    visible_pieces = [
        piece
        for piece in pieces
        if isinstance(piece, dict)
        and isinstance(piece.get("text"), str)
        and r1._piece_intersects(piece, viewport)
    ]
    exact_letters = [
        piece
        for piece in visible_pieces
        if re.fullmatch(r"[A-Z]", piece["text"]) and not _inside_any_control(piece, controls)
    ]
    markers_all = _stack_marker_pieces(pieces, controls)
    markers = [piece for piece in markers_all if r1._piece_intersects(piece, viewport)]
    evidence["markers_all"] = [
        {"text": piece["text"], "rect": _rect(piece.get("rect"))} for piece in markers_all[:8]
    ]
    expected = tuple(expected_stack)
    if not expected:
        stale_letters = [piece for piece in exact_letters if piece["text"] in "ABC"]
        stale_markers = list(markers)
        if stale_letters:
            issues.append(("fail", "空栈仍显示元素图示", False))
        if stale_markers:
            issues.append(("fail", "空栈仍显示栈底栈顶标记", False))
        evidence["verdict"] = "fail" if (stale_letters or stale_markers) else (
            "insufficient" if any(verdict == "insufficient" for verdict, _, _ in issues) else "pass"
        )
        evidence["reason"] = next((reason for verdict, reason, _ in issues if verdict == "fail"), "")
        if evidence["verdict"] != "pass" and not evidence["reason"]:
            evidence["reason"] = issues[0][1]
        return issues, evidence
    letter_options = {}
    for letter in set(expected):
        letter_options[letter] = [piece for piece in exact_letters if piece["text"] == letter]
    groups = []
    seen_groups = set()
    extras_failures = []
    wrong_order = []
    if all(letter_options.get(letter) for letter in expected):
        for combo in itertools.product(*(letter_options[letter] for letter in expected)):
            if len({id(piece) for piece in combo}) != len(expected):
                continue
            if not r1._same_row(list(combo)):
                continue
            ordered = sorted(combo, key=lambda piece: r1._rect_center(_rect(piece.get("rect")))[0])
            identity = tuple(id(piece) for piece in ordered)
            if identity in seen_groups:
                continue
            seen_groups.add(identity)
            values = tuple(piece["text"] for piece in ordered)
            if values != expected:
                wrong_order.append((ordered, values))
                continue
            extras = [
                piece
                for piece in exact_letters
                if piece not in ordered
                and r1._same_row([*ordered, piece])
            ]
            if extras:
                extras_failures.append((ordered, extras))
                continue
            groups.append(ordered)
    if not groups:
        if wrong_order:
            ordered, values = wrong_order[0]
            issues.append((
                "fail",
                f"栈横排顺序不符：期望从左到右 {''.join(expected)}，实见 {''.join(values)}",
                False,
            ))
        elif extras_failures:
            ordered, extras = extras_failures[0]
            suffix = "".join(piece["text"] for piece in extras[:4])
            issues.append((
                "fail",
                f"栈元素图示多余：期望 {''.join(expected)}，多出 {suffix}",
                False,
            ))
        elif all(letter_options.get(letter) for letter in expected):
            issues.append(("fail", "栈元素未横排在同一行", False))
        else:
            labels = measure.get("labels") if isinstance(measure.get("labels"), list) else []
            shapes = measure.get("shapes") if isinstance(measure.get("shapes"), (int, float)) else 0
            if shapes or labels:
                issues.append(("insufficient", "待人工目检：图示缺少可解析元素文本", True))
            else:
                issues.append(("fail", "未找到栈元素图示", False))
        evidence.update(
            verdict="insufficient" if any(verdict == "insufficient" for verdict, _, _ in issues) else "fail",
            reason=issues[0][1],
            manual=any(manual for _, _, manual in issues),
        )
        return issues, evidence
    failures = []
    for group in groups:
        group_issues = []
        group_evidence = {
            "cells": [
                {"letter": piece["text"], "rect": _rect(piece.get("rect")), "hit": piece.get("hit")}
                for piece in group
            ],
            "markers": [],
        }
        for i, piece in enumerate(group):
            rect = _rect(piece.get("rect"))
            if float(rect.get("left", 0)) < -2 or float(rect.get("left", 0)) + float(rect.get("width", 0)) > viewport["width"] + 2:
                group_issues.append(("fail", f"栈元素 {piece['text']} 超出视口", False))
            hit = piece.get("hit")
            if hit is not None and hit != "self":
                group_issues.append(("fail", f"栈元素 {piece['text']} 被遮挡", False))
            for j in range(i + 1, len(group)):
                if _overlap(rect, _rect(group[j].get("rect"))):
                    group_issues.append(("fail", "栈元素彼此重叠", False))
            for control in controls:
                if not isinstance(control, dict):
                    continue
                if _overlap(rect, _rect(control.get("rect"))):
                    group_issues.append(("fail", f"栈元素 {piece['text']} 与控件重叠", False))
        if not markers:
            if markers_all:
                group_issues.append(("fail", "角色标记超出视口", False))
            else:
                group_issues.append(("fail", "未标出栈底和栈顶", False))
        combined = [piece for piece in markers if ROLE_BOTTOM in piece["text"] and ROLE_TOP in piece["text"]]
        bottoms = [piece for piece in markers if ROLE_BOTTOM in piece["text"] and ROLE_TOP not in piece["text"]]
        tops = [piece for piece in markers if ROLE_TOP in piece["text"] and ROLE_BOTTOM not in piece["text"]]
        if not bottoms or not tops:
            if combined and len(group) == 1:
                cell_index = r1._nearest_cell(combined[0], group)
                group_evidence["markers"].append({
                    "text": combined[0]["text"], "nearest": cell_index, "rect": _rect(combined[0].get("rect")),
                })
                if cell_index != 0:
                    group_issues.append(("fail", "角色标记位置不符", False))
            elif combined and len(group) > 1:
                group_issues.append(("insufficient", "待人工目检：栈底与栈顶标记未分开", True))
            else:
                group_issues.append(("fail", "缺少单双角色标记：须同时标出栈底和栈顶", False))
        else:
            for marker in bottoms:
                cell_index = r1._nearest_cell(marker, group)
                group_evidence["markers"].append({
                    "text": marker["text"], "nearest": cell_index, "rect": _rect(marker.get("rect")),
                })
                if cell_index != 0:
                    group_issues.append((
                        "fail",
                        f"角色标记位置不符：栈底应指向左端 {expected[0]}，实见指向 {expected[cell_index]}",
                        False,
                    ))
            for marker in tops:
                cell_index = r1._nearest_cell(marker, group)
                group_evidence["markers"].append({
                    "text": marker["text"], "nearest": cell_index, "rect": _rect(marker.get("rect")),
                })
                if cell_index != len(group) - 1:
                    group_issues.append((
                        "fail",
                        f"角色标记位置不符：栈顶应指向右端 {expected[-1]}，实见指向 {expected[cell_index]}",
                        False,
                    ))
        for marker in [*combined, *bottoms, *tops]:
            hit = marker.get("hit")
            if hit is not None and hit != "self":
                group_issues.append(("fail", "角色标记被遮挡", False))
                break
        group_evidence.update(
            verdict="pass" if not group_issues else (
                "insufficient" if all(verdict == "insufficient" for verdict, _, _ in group_issues) else "fail"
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
    evidence["verdict"] = "insufficient" if all(verdict == "insufficient" for verdict, _, _ in group_issues) else "fail"
    evidence["reason"] = group_issues[0][1]
    evidence["manual"] = any(manual for _, _, manual in group_issues)
    return issues, evidence


def _stack_line_findings(text, stack):
    expected_value = "空" if not stack else "".join(stack)
    expected_line = expected_stack_line(stack)
    if not isinstance(text, str) or not text.strip():
        return [("insufficient", "缺少可见文本证据", False)], None, expected_line, None
    matches = []
    for info in r1._line_info(text):
        match = re.fullmatch(r"栈\s*[:：]\s*(空|[A-Z]+)", info["text"])
        if match:
            matches.append(dict(info, value=match.group(1)))
    if not matches:
        if len(text) >= 800:
            return [("insufficient", "可见文本被截断，无法确认独立栈行", False)], None, expected_line, None
        return [("fail", f"缺少独立栈行：期望 {expected_line}", False)], None, expected_line, None
    if len(matches) > 1:
        values = "、".join(item["text"] for item in matches[:3])
        return [("fail", f"独立栈行不唯一：{values}", False)], matches[0]["text"], expected_line, matches[0]
    item = matches[0]
    if item["value"] != expected_value:
        return [("fail", f"栈行不符：期望 {expected_line}，实见 {item['text']}", False)], item["text"], expected_line, item
    return [], item["text"], expected_line, item


def _stack_feedback_patterns(last):
    match = re.fullmatch(r"(压入|弹出) ([A-Z])", last)
    if not match:
        return None
    verb, letter = match.groups()
    space = r"[ \t]*"
    sep = r"[ \t]*[:：]?[ \t]*"
    if verb == "压入":
        return (
            [rf"(?:压入|入栈|压栈){sep}(?:字母{space})?{letter}",
             rf"{letter}{space}(?:已|被)?{space}(?:压入|入栈|压栈)"],
            verb, letter,
        )
    return (
        [rf"(?:弹出|出栈|弹栈){sep}(?:字母{space})?{letter}",
         rf"{letter}{space}(?:已|被)?{space}(?:弹出|出栈|弹栈)"],
        verb, letter,
    )


def _stack_text_findings(text, state, rejection, previous_rejection=None):
    issues = []
    stack = state["stack"]
    lines = r1._line_info(text)
    if not stack:
        if "空队列" in text:
            issues.append(("fail", "空栈提示误写为空队列", False))
        if not any("空栈" in line["text"] for line in lines):
            issues.append(("fail", "缺少空态提示“空栈”", False))
    else:
        if any(re.fullmatch(r"[（(【\[]?\s*空栈\s*[）)】\]]?", line["text"]) for line in lines):
            issues.append(("fail", "非空栈仍残留“空栈”提示", False))
    if rejection == "empty":
        if not any("栈空" in line["text"] for line in lines):
            issues.append(("fail", "空弹未显示原因：栈空", False))
    elif rejection == "full":
        if not any("栈满" in line["text"] for line in lines):
            issues.append(("fail", "满压未显示原因：栈满", False))
    elif previous_rejection:
        stale = [
            line["text"] for line in lines
            if ("栈空" in line["text"] or "栈满" in line["text"]) and len(line["text"]) <= 24
        ]
        if stale:
            token = "栈空" if "栈空" in stale[0] else "栈满"
            issues.append(("fail", f"残留旧拒绝提示：{token}", False))
    if state["last"] and rejection is None:
        patterns = _stack_feedback_patterns(state["last"])
        if patterns is not None:
            matches, verb, letter = patterns
            if not any(re.search(pattern, text) for pattern in matches):
                issues.append(("fail", f"反馈未说明{verb} {letter}", False))
    return issues


def _stack_snapshot_findings(snapshot, expected):
    keys = ("stack", "inputs", "index", "last")
    actual = {key: None for key in keys}
    issues = []
    if not isinstance(snapshot, dict):
        return [("insufficient", "缺少快照证据", False)], actual
    for key in keys:
        if key not in snapshot:
            issues.append(("insufficient", f"快照缺少字段 {key}", False))
            continue
        value = snapshot[key]
        actual[key] = value
        if not r1._same_value(value, expected[key]):
            issues.append((
                "fail",
                f"快照 {key} 不符：期望 {json.dumps(expected[key], ensure_ascii=False)}，实见 {json.dumps(value, ensure_ascii=False)}",
                False,
            ))
    return issues, actual


def _evaluate_stack_capture(spec, width, expected_state, rejection, step, phase, record, ids, previous_rejection=None):
    text = record.get("text") if isinstance(record.get("text"), str) else ""
    issues = []
    line_issues, visible, _, line_item = _stack_line_findings(text, expected_state["stack"])
    issues.extend(line_issues)
    issues.extend(_stack_text_findings(text, expected_state, rejection, previous_rejection))
    snap_issues, actual = _stack_snapshot_findings(record.get("snapshot"), expected_state)
    issues.extend(snap_issues)
    measure = record.get("measure") if isinstance(record.get("measure"), dict) else None
    diagram_issues, diagram_evidence = _stack_diagram_check(measure, expected_state["stack"], ids)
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
        "actual_stack": actual.get("stack"),
        "actual_inputs": actual.get("inputs"),
        "actual_index": actual.get("index"),
        "actual_last": actual.get("last"),
        "expected_view": {
            "stack": list(expected_state["stack"]),
            "inputs": list(expected_state["inputs"]),
            "index": expected_state["index"],
            "last": expected_state["last"],
            "visible": expected_stack_line(expected_state["stack"]),
            "rejection": rejection,
        },
        "observed_view": {
            "stack": actual.get("stack"),
            "inputs": actual.get("inputs"),
            "index": actual.get("index"),
            "last": actual.get("last"),
            "visible": visible,
        },
        "restore_equal": record.get("restore_equal"),
        "raw_line": (
            {"text": line_item["text"], "line": line_item["line"], "offset": line_item["offset"]}
            if line_item else None
        ),
        "rejected": rejection,
    }


def _finalize_stack_capture(check):
    issues = check["issues"]
    verdict, reason = r1._combine_issues(issues)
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
        "actual_stack": check["actual_stack"],
        "actual_inputs": check["actual_inputs"],
        "actual_index": check["actual_index"],
        "actual_last": check["actual_last"],
        "restore_equal": check.get("restore_equal"),
        "rejected": check.get("rejected"),
    }
    return check


def _stack_capture_structure_issues(captures, expected_keys):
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
        if capture.get("verdict") != "pass":
            continue
        diagram = capture.get("diagram")
        valid = (
            isinstance(key, str)
            and isinstance(capture.get("verdict"), str)
            and isinstance(diagram, dict)
            and isinstance(diagram.get("verdict"), str)
            and isinstance(capture.get("visible"), str)
            and isinstance(capture.get("actual_stack"), list)
            and isinstance(capture.get("actual_inputs"), list)
            and type(capture.get("actual_index")) is int
            and isinstance(capture.get("actual_last"), str)
        )
        if not valid:
            issues.append((0, ("insufficient", f"观测结构不完整：{key}", False)))
    return issues


def _stack_probe_error_issue(error):
    code = error.get("code") if isinstance(error.get("code"), str) else ""
    message = error.get("message") if isinstance(error.get("message"), str) else ""
    if code in {"action_missing", "action_timeout", "click_failed"}:
        return "insufficient", f"动作未命中：{message or code}"
    if code in {"restore_snapshot_missing", "restore_timeout", "restore_failed"}:
        return "insufficient", f"恢复证据缺失：{message or code}"
    if code == "restore_state_missing":
        return "insufficient", "缺少恢复后快照证据"
    if code == "restore_mismatch":
        return "fail", "恢复后快照不一致"
    if code == "probe_error":
        return "insufficient", f"隔离图示探针不可用：{message or code}"
    return "insufficient", f"浏览器观测提示：{message or code}"


def _build_stack_rows(specs, probe, ids):
    probe_widths = probe.get("widths") if isinstance(probe, dict) and isinstance(probe.get("widths"), dict) else {}
    probe_failed = isinstance(probe, dict) and probe.get("failed") is True
    probe_reason = probe.get("reason") if isinstance(probe, dict) and isinstance(probe.get("reason"), str) else ""
    probe_unsafe = isinstance(probe, dict) and probe.get("unsafe") is True
    rows = []
    for spec in specs:
        operations = spec["ops"]
        step_count = len(operations)
        for width in WIDTHS:
            base_issues = []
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
            entries = list(stack_points(spec, width))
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
                expected_state = stack_state_for(spec, step)
                rejection = None if phase in ("initial", "restore") else stack_rejection_for(spec, step)
                if phase == "initial":
                    previous_rejection = None
                elif phase == "restore":
                    previous_rejection = stack_rejection_for(spec, step)
                else:
                    previous_rejection = stack_rejection_for(spec, step - 1) if step > 1 else None
                check = _evaluate_stack_capture(
                    spec, width, expected_state, rejection, step, phase, record, ids, previous_rejection
                )
                check["entry_order"] = order
                check["is_final"] = entry_key == final_key
                capture_checks.append(check)
            if isinstance(spec_probe, dict) and isinstance(spec_probe.get("errors"), list):
                for error in spec_probe["errors"]:
                    if not isinstance(error, dict):
                        continue
                    estep = error.get("step") if isinstance(error.get("step"), int) and not isinstance(error.get("step"), bool) else step_count
                    ephase = error.get("phase") if isinstance(error.get("phase"), str) else ""
                    verdict, reason = _stack_probe_error_issue(error)
                    issue = (verdict, reason, False)
                    target = next((c for c in capture_checks if c["step"] == estep and c["phase"] == ephase), None)
                    if target is not None:
                        if issue not in target["issues"]:
                            target["issues"].append(issue)
                    else:
                        extra_by_step.setdefault(estep if 0 <= estep <= step_count else step_count, []).append(issue)
            for check in capture_checks:
                _finalize_stack_capture(check)
            captures = [check["capture"] for check in capture_checks]
            evidence_keys = [capture["key"] for capture in captures]
            expected_keys = [key for key, _, _ in entries]
            for step, issue in _stack_capture_structure_issues(captures, expected_keys):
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
                verdict == "insufficient" and reason.startswith(("动作未命中", "按钮无法命中"))
                for _, (verdict, reason, _) in row_flat
            )
            if action_missing:
                row_flat = [(step, issue) for step, issue in row_flat if issue[0] in ("unsafe", "insufficient")]
            row_issues = [issue for _, issue in row_flat]
            verdict, reason = r1._combine_issues(row_issues)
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
                step_verdict, step_reason = r1._combine_issues(step_issues)
                if not checks and not step_issues:
                    step_verdict = "insufficient"
                    step_reason = f"缺少实测观测：{spec['name']}|{width}|{position}|click"
                last_check = checks[-1] if checks else None
                step_rows.append({
                    "step": position,
                    "op": token,
                    "index": last_check["actual_index"] if last_check else None,
                    "expected_index": state["index"],
                    "stack": list(state["stack"]),
                    "actual_stack": last_check["actual_stack"] if last_check else None,
                    "inputs": list(state["inputs"]),
                    "actual_inputs": last_check["actual_inputs"] if last_check else None,
                    "last": state["last"],
                    "actual_last": last_check["actual_last"] if last_check else None,
                    "visible": last_check["visible"] if last_check else None,
                    "rejected": spec["rejected"][position - 1],
                    "verdict": step_verdict,
                    "reason": step_reason,
                    "diagram": last_check["diagram"] if last_check else None,
                })
            final_capture = captures[-1] if captures else None
            row = {
                "path": spec["path"],
                "width": width,
                "step": step_count,
                "stack": list(spec["final"]["stack"]),
                "inputs": list(spec["final"]["inputs"]),
                "last": spec["final"]["last"],
                "visible": final_capture["visible"] if final_capture else None,
                "verdict": verdict,
                "reason": reason,
                "actual_stack": final_capture["actual_stack"] if final_capture else None,
                "actual_inputs": final_capture["actual_inputs"] if final_capture else None,
                "actual_index": final_capture["actual_index"] if final_capture else None,
                "actual_last": final_capture["actual_last"] if final_capture else None,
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
                and not probe_failed
                and isinstance(spec_probe, dict)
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
                    worst = r1.SEVERITY[r1._worst_verdict(row_issues)]
                    for step, issue in row_flat:
                        if r1.SEVERITY[issue[0]] == worst:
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
                        fallback_state = spec["initial"] if step_count == 0 else spec["final"]
                    expected_view = {
                        "stack": list(fallback_state["stack"]),
                        "inputs": list(fallback_state["inputs"]),
                        "index": fallback_state["index"],
                        "last": fallback_state["last"],
                        "visible": expected_stack_line(fallback_state["stack"]),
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
    r1._mark_first_failure(rows)
    return rows


def evaluate_stack(fragment, ids):
    """同步封装栈题隔离检查：只传片段与操作映射，不向页面发送期望。"""
    if not isinstance(fragment, str):
        raise ValueError("fragment 必须为切片字符串")
    specs = stack_specs()
    normalized = _normalize_stack_ids(ids)
    if normalized is None:
        return _blank_stack_rows(specs, "insufficient", "操作映射缺失或非法：需 A/B/C/P/U/Z 对应的合法控件 id")
    try:
        pipeline.check_html(fragment)
    except pipeline.FragmentRejected as exc:
        verdict = "unsafe" if r1._is_safety_rejection(exc) else "fail"
        return _blank_stack_rows(specs, verdict, f"片段静态检查未通过：{exc}")
    except Exception as exc:
        return _blank_stack_rows(specs, "insufficient", f"片段静态检查不可用：{type(exc).__name__}")
    try:
        assembled = pipeline.workspace_trace(fragment, True)
    except pipeline.FragmentRejected as exc:
        verdict = "unsafe" if r1._is_safety_rejection(exc) else "fail"
        return _blank_stack_rows(specs, verdict, f"轨迹装配未通过：{exc}")
    except pipeline.VerificationUnavailable as exc:
        return _blank_stack_rows(specs, "insufficient", f"轨迹运行时不可用：{exc}")
    except Exception as exc:
        return _blank_stack_rows(specs, "insufficient", f"轨迹装配不可用：{type(exc).__name__}")
    try:
        pipeline.check_html(assembled)
    except pipeline.FragmentRejected as exc:
        verdict = "unsafe" if r1._is_safety_rejection(exc) else "fail"
        return _blank_stack_rows(specs, verdict, f"装配后安全检查未通过：{exc}")
    probe = r1._run_probe(assembled, normalized, specs, role_labels=(ROLE_BOTTOM, ROLE_TOP))
    return _build_stack_rows(specs, probe, normalized)


EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
VERDICTS = ("pass", "fail", "insufficient", "unsafe")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def layer_meta(text):
    data = text.encode("utf-8")
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def _valid_layer(layer):
    return (
        isinstance(layer, dict)
        and isinstance(layer.get("sha256"), str)
        and HEX64.fullmatch(layer["sha256"]) is not None
        and type(layer.get("bytes")) is int
        and layer["bytes"] >= 0
    )


def _layer_equal(left, right):
    return (
        _valid_layer(left)
        and _valid_layer(right)
        and left["sha256"] == right["sha256"]
        and left["bytes"] == right["bytes"]
    )


def _audit_spec_table(group):
    if group.startswith("fifo"):
        return {
            name: (path, kind, len(path), restore)
            for name, path, kind, restore in FIFO_SPECS
        }
    return {
        spec["name"]: (spec["path"], spec["kind"], len(spec["ops"]), spec["restore_after"])
        for spec in stack_specs()
    }


def _audit_check_verdict(verdict, manual, claimed_pass, label, what, errors, pending):
    if verdict == "pass":
        pass
    elif verdict in ("fail", "unsafe"):
        if claimed_pass:
            errors.add(f"{label} 伪造通过：{what}失败或违规（{verdict}）")
        else:
            errors.add(f"{label} {what}失败或违规：{verdict}")
    elif claimed_pass:
        errors.add(f"{label} 伪造通过：{what}未通过（{verdict!r}）")
    else:
        pending.add(f"{label} {what}证据不足（{verdict!r}）")
    if manual is True:
        if claimed_pass:
            errors.add(f"{label} 伪造通过：{what}仍待人工核查")
        else:
            pending.add(f"{label} {what}待人工核查")
    elif manual is not False and manual is not None:
        errors.add(f"{label} {what}人工标记非法：{manual!r}")


def _audit_fifo_capture(capture, index, label, claimed_pass, errors, pending):
    if not isinstance(index, int) or index < 0 or index >= len(FIFO_STATES):
        pending.add(f"{label} 期望队列状态不可用")
        return
    queue = FIFO_STATES[index]
    expected = {
        "actual_index": index,
        "actual_queue": list(queue),
        "done": index == 5,
        "visible": "队列：" + (queue or "空"),
    }
    mismatched = []
    if type(capture.get("actual_index")) is not int or capture.get("actual_index") != expected["actual_index"]:
        mismatched.append("actual_index")
    if capture.get("actual_queue") != expected["actual_queue"]:
        mismatched.append("actual_queue")
    if capture.get("done") is not expected["done"]:
        mismatched.append("done")
    if capture.get("visible") != expected["visible"]:
        mismatched.append("visible")
    if mismatched:
        detail = ",".join(mismatched)
        if claimed_pass:
            errors.add(f"{label} 伪造通过：观测状态不符（{detail}）")
        else:
            pending.add(f"{label} 观测状态与期望不一致（{detail}）")


def _audit_stack_capture(name, step, phase, capture, label, claimed_pass, errors, pending):
    specs = {spec["name"]: spec for spec in stack_specs()}
    spec = specs.get(name)
    if spec is None or not isinstance(step, int) or step < 0 or step > len(spec["ops"]):
        pending.add(f"{label} 期望栈状态不可用")
        return
    state = stack_state_for(spec, step)
    expected_visible = expected_stack_line(state["stack"])
    mismatched = []
    if capture.get("actual_stack") != list(state["stack"]):
        mismatched.append("actual_stack")
    if capture.get("actual_inputs") != list(state["inputs"]):
        mismatched.append("actual_inputs")
    if type(capture.get("actual_index")) is not int or capture.get("actual_index") != state["index"]:
        mismatched.append("actual_index")
    if capture.get("actual_last") != state["last"]:
        mismatched.append("actual_last")
    if capture.get("visible") != expected_visible:
        mismatched.append("visible")
    if phase == "restore" and capture.get("restore_equal") is not True:
        mismatched.append("restore_equal")
    if mismatched:
        detail = ",".join(mismatched)
        if claimed_pass:
            errors.add(f"{label} 伪造通过：观测状态不符（{detail}）")
        else:
            pending.add(f"{label} 观测状态与期望不一致（{detail}）")


def _audit_row_final(group, row, name, width, label, claimed_pass, errors, pending):
    if group.startswith("fifo"):
        path, _, _, restore = _audit_spec_table(group)[name]
        points = list(fifo_points(name, path, restore, width))
        if not points:
            pending.add(f"{label} 缺少终点期望")
            return
        final_index = points[-1][1]
        if final_index >= len(FIFO_STATES):
            pending.add(f"{label} 终点状态不可用")
            return
        queue = FIFO_STATES[final_index]
        expected = {
            "actual_index": final_index,
            "actual_queue": list(queue),
            "done": final_index == 5,
            "visible": "队列：" + (queue or "空"),
        }
        mismatched = []
        if type(row.get("actual_index")) is not int or row.get("actual_index") != expected["actual_index"]:
            mismatched.append("actual_index")
        if row.get("actual_queue") != expected["actual_queue"]:
            mismatched.append("actual_queue")
        if row.get("done") is not expected["done"]:
            mismatched.append("done")
        if row.get("visible") != expected["visible"]:
            mismatched.append("visible")
    else:
        spec = next((spec for spec in stack_specs() if spec["name"] == name), None)
        if spec is None:
            return
        final = spec["final"]
        expected = {
            "actual_stack": list(final["stack"]),
            "actual_inputs": list(final["inputs"]),
            "actual_index": final["index"],
            "actual_last": final["last"],
            "visible": expected_stack_line(final["stack"]),
        }
        mismatched = []
        if row.get("actual_stack") != expected["actual_stack"]:
            mismatched.append("actual_stack")
        if row.get("actual_inputs") != expected["actual_inputs"]:
            mismatched.append("actual_inputs")
        if type(row.get("actual_index")) is not int or row.get("actual_index") != expected["actual_index"]:
            mismatched.append("actual_index")
        if row.get("actual_last") != expected["actual_last"]:
            mismatched.append("actual_last")
        if row.get("visible") != expected["visible"]:
            mismatched.append("visible")
    if mismatched:
        detail = ",".join(mismatched)
        if claimed_pass:
            errors.add(f"{label} 伪造通过：终点状态不符（{detail}）")
        else:
            pending.add(f"{label} 终点状态与期望不一致（{detail}）")


def _audit_evidence_mismatch(claimed_pass, label, what, actual, keys, errors, pending):
    if actual == keys:
        return
    if claimed_pass:
        errors.add(f"{label} 伪造通过：{what}缺失或错绑")
    elif not actual or (len(actual) < len(keys) and actual == keys[:len(actual)]):
        pending.add(f"{label} {what}缺失（{len(actual)}/{len(keys)}）")
    else:
        errors.add(f"{label} {what}错绑")


def _audit_steps(group, row, name, path, label, claimed_pass, errors, pending):
    steps = row.get("steps") if isinstance(row.get("steps"), list) else []
    expected_ops = list(path)
    actual_ops = []
    for step in steps:
        if not isinstance(step, dict):
            errors.add(f"{label} 步骤结构错误")
            continue
        actual_ops.append((step.get("step"), step.get("op")))
    if actual_ops != list(enumerate(expected_ops, 1)):
        if claimed_pass:
            errors.add(f"{label} 伪造通过：步骤不完整或操作序号不符")
        else:
            pending.add(f"{label} 步骤不完整或操作序号不符")
    for step in steps:
        if not isinstance(step, dict):
            continue
        step_label = f"{label} 第{step.get('step')}步"
        _audit_check_verdict(
            step.get("verdict"), step.get("manual"), claimed_pass, step_label, "步骤", errors, pending
        )
        step_diagram = step.get("diagram")
        if isinstance(step_diagram, dict):
            _audit_check_verdict(
                step_diagram.get("verdict"), step_diagram.get("manual"),
                claimed_pass, step_label, "步骤图示", errors, pending,
            )
        elif claimed_pass:
            errors.add(f"{step_label} 伪造通过：缺少步骤图示")
        else:
            pending.add(f"{step_label} 步骤图示证据缺失")


def _audit_layers_and_checks(group, obs_group, manifest_group, manifest_trusted, errors, pending):
    local = group.endswith("_local")
    layers = obs_group.get("layers")
    checks = obs_group.get("checks") if isinstance(obs_group.get("checks"), dict) else {}
    if not isinstance(layers, dict):
        pending.add(f"{group} 观测层缺失")
        return
    for layer_name in ("authored", "helper", "fragment", "assembled"):
        observed = layers.get(layer_name)
        if not _valid_layer(observed):
            pending.add(f"{group} 观测层不可信 {layer_name}")
        if isinstance(manifest_group, dict):
            frozen = manifest_group.get(layer_name)
            if not _valid_layer(frozen):
                pending.add(f"{group} 冻结清单层不可信 {layer_name}")
            elif _valid_layer(observed) and not _layer_equal(observed, frozen):
                errors.add(f"{group} 制品摘要冲突 {layer_name}")
    if local:
        helper = layers.get("helper")
        if not (_valid_layer(helper) and helper["sha256"] == EMPTY_SHA256 and helper["bytes"] == 0):
            errors.add(f"{group} 本地组 helper 须为空串")
        if not _layer_equal(layers.get("authored"), layers.get("fragment")):
            errors.add(f"{group} 本地组须原样不改")
        if checks.get("helper_empty") is not True:
            errors.add(f"{group} 本地组检查标记异常（helper_empty）")
    else:
        if checks.get("placeholder_count") != 1:
            errors.add(f"{group} 注入占位缺失或重复")
        if checks.get("injection_exact") is not True:
            errors.add(f"{group} 注入改写超出单一占位")


def _audit_adoption(manifest, observations):
    basis = None
    groups = None
    if (isinstance(manifest, dict) and manifest.get("schema") == "r3.v1"
            and manifest.get("baseline") == BASELINE and isinstance(manifest.get("groups"), dict)
            and all(isinstance(manifest["groups"].get(g), dict) for g in GROUPS)):
        candidate = manifest["groups"]
        if all(
            _valid_layer(candidate[g].get(layer))
            for g in GROUPS for layer in ("authored", "helper")
        ):
            groups = {g: candidate[g] for g in GROUPS}
            basis = "manifest"
    if groups is None and isinstance(observations, dict) and isinstance(observations.get("groups"), dict):
        candidate = observations["groups"]
        if all(isinstance(candidate.get(g), dict) and isinstance(candidate[g].get("layers"), dict) for g in GROUPS):
            layers = {g: candidate[g]["layers"] for g in GROUPS}
            if all(
                _valid_layer(layers[g].get(layer))
                for g in GROUPS for layer in ("authored", "helper")
            ):
                groups = {g: {"authored": layers[g]["authored"], "helper": layers[g]["helper"]} for g in GROUPS}
                basis = "observed"
    result = {
        "basis": basis,
        "worth_extending": False,
        "fifo_shared_lt_local": None,
        "stack_shared_lt_local": None,
        "shared_helpers_equal": None,
        "shared_plus_helper_lt_local": None,
        "sizes": {},
    }
    if groups is None:
        return result
    sizes = {
        "fifo_local_authored": groups["fifo_local"]["authored"]["bytes"],
        "fifo_shared_authored": groups["fifo_shared"]["authored"]["bytes"],
        "stack_local_authored": groups["stack_local"]["authored"]["bytes"],
        "stack_shared_authored": groups["stack_shared"]["authored"]["bytes"],
        "fifo_shared_helper": groups["fifo_shared"]["helper"]["bytes"],
        "stack_shared_helper": groups["stack_shared"]["helper"]["bytes"],
    }
    fifo_lt = sizes["fifo_shared_authored"] < sizes["fifo_local_authored"]
    stack_lt = sizes["stack_shared_authored"] < sizes["stack_local_authored"]
    helpers_equal = (
        _layer_equal(groups["fifo_shared"]["helper"], groups["stack_shared"]["helper"])
        and sizes["fifo_shared_helper"] == sizes["stack_shared_helper"]
    )
    combined_lt = (
        sizes["fifo_shared_authored"] + sizes["stack_shared_authored"] + sizes["fifo_shared_helper"]
        < sizes["fifo_local_authored"] + sizes["stack_local_authored"]
    )
    result.update({
        "fifo_shared_lt_local": fifo_lt,
        "stack_shared_lt_local": stack_lt,
        "shared_helpers_equal": helpers_equal,
        "shared_plus_helper_lt_local": combined_lt,
        "worth_extending": bool(fifo_lt and stack_lt and helpers_equal and combined_lt),
        "sizes": sizes,
    })
    return result


def _counter_nonzero(counter):
    return {key: value for key, value in counter.items() if value}


def _hashable(value):
    try:
        hash(value)
        return value
    except TypeError:
        return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _audit_key(item, group=None):
    return (
        _hashable(item.get("group") if group is None else group),
        _hashable(item.get("spec")),
        _hashable(item.get("path")),
        _hashable(item.get("kind")),
        _hashable(item.get("width")),
        _hashable(item.get("step")),
        _hashable(item.get("verdict")),
    )


def audit(report, manifest):
    """从落盘报告与冻结清单独立重算结论，不信任汇总 pass 字段。"""
    errors, pending = set(), set()
    counts, seen, detail = Counter(), Counter(), Counter()
    execution = "unknown"
    summary = observations = manual = {}
    lines = []
    if not isinstance(report, dict):
        pending.add("报告不可用")
    else:
        value = report.get("execution")
        if isinstance(value, str) and value in ("success", "failed", "unknown"):
            execution = value
        else:
            pending.add("执行状态缺失或非法")
        summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
        observations = report.get("observations") if isinstance(report.get("observations"), dict) else {}
        manual = report.get("manual") if isinstance(report.get("manual"), dict) else {}
        raw_lines = report.get("verdicts")
        if isinstance(raw_lines, list):
            lines = raw_lines
        else:
            pending.add("判词列表不可用")
    if execution != "success":
        pending.add("集成执行未确认成功")
    if not summary:
        pending.add("摘要报告不可用")
    if not observations:
        pending.add("观测报告不可用")
    if not manual:
        pending.add("人工核查清单不可用")
    for name, record in (("摘要", summary), ("观测", observations), ("人工清单", manual)):
        if isinstance(record, dict):
            if record.get("errors"):
                errors.add(f"{name}报告存在错误")
            if record.get("pending") or record.get("structural_errors"):
                pending.add(f"{name}报告未闭合")
            if record.get("execution") not in (None, execution):
                pending.add(f"{name}报告执行状态不一致")

    manifest_groups = None
    if not isinstance(manifest, dict):
        pending.add("无可信冻结清单")
    else:
        if manifest.get("schema") != "r3.v1":
            pending.add("冻结清单格式不可信")
        baseline = manifest.get("baseline")
        if not isinstance(baseline, str) or not baseline:
            pending.add("冻结清单缺少基线")
        elif baseline != BASELINE:
            errors.add("冻结清单基线冲突")
        groups = manifest.get("groups")
        if not isinstance(groups, dict):
            pending.add("冻结清单缺少分组")
        else:
            manifest_groups = groups
            missing_groups = [g for g in GROUPS if g not in groups]
            extra_groups = [g for g in groups if g not in GROUPS]
            if missing_groups:
                pending.add("冻结清单缺组：" + ",".join(missing_groups))
            if extra_groups:
                pending.add("冻结清单多余组：" + ",".join(sorted(str(g) for g in extra_groups)))
            for group in GROUPS:
                if group not in groups:
                    continue
                entry = groups.get(group)
                if not isinstance(entry, dict):
                    pending.add(f"{group} 冻结清单分组不可信")
                    continue
                if entry.get("version") != "r3.v1/" + group:
                    errors.add(f"{group} 版本冲突")
                for layer_name in ("authored", "helper", "fragment", "assembled"):
                    if not _valid_layer(entry.get(layer_name)):
                        pending.add(f"{group} 冻结清单层不可信 {layer_name}")
            shared = ("fifo_shared", "stack_shared")
            if all(isinstance(groups.get(group), dict) for group in shared):
                left = groups["fifo_shared"].get("helper")
                right = groups["stack_shared"].get("helper")
                if _valid_layer(left) and _valid_layer(right) and not _layer_equal(left, right):
                    errors.add("两个 shared 的 helper 不同字节")

    obs_groups = (
        observations.get("groups")
        if isinstance(observations, dict) and isinstance(observations.get("groups"), dict)
        else {}
    )
    sum_groups = (
        summary.get("groups")
        if isinstance(summary, dict) and isinstance(summary.get("groups"), dict)
        else {}
    )
    for extra_key in obs_groups:
        if extra_key not in GROUPS:
            pending.add(f"观测多余组：{extra_key}")
    for extra_key in sum_groups:
        if extra_key not in GROUPS:
            pending.add(f"摘要多余组：{extra_key}")
    observed_helpers = {}
    for group in ("fifo_shared", "stack_shared"):
        obs_group = obs_groups.get(group) if isinstance(obs_groups, dict) else None
        layers = obs_group.get("layers") if isinstance(obs_group, dict) and isinstance(obs_group.get("layers"), dict) else {}
        helper = layers.get("helper")
        if _valid_layer(helper):
            observed_helpers[group] = helper
    if len(observed_helpers) == 2 and not _layer_equal(
            observed_helpers["fifo_shared"], observed_helpers["stack_shared"]):
        errors.add("观测中两个 shared 的 helper 不同字节")
    for group in GROUPS:
        header = sum_groups.get(group)
        if not isinstance(header, dict):
            pending.add(f"{group} 摘要缺组")
        obs_group = obs_groups.get(group)
        if not isinstance(obs_group, dict):
            pending.add(f"{group} 观测缺组")
            continue
        if obs_group.get("errors"):
            for item in obs_group["errors"]:
                errors.add(f"{group}: {item}")
        if obs_group.get("pending"):
            for item in obs_group["pending"]:
                pending.add(f"{group}: {item}")
        if obs_group.get("structural"):
            pending.add(f"{group} 组结构错误")
        rows = obs_group.get("rows")
        if not isinstance(rows, list):
            pending.add(f"{group} 观测行不可用")
            continue
        _audit_layers_and_checks(
            group, obs_group,
            manifest_groups.get(group) if isinstance(manifest_groups, dict) else None,
            manifest_groups is not None, errors, pending,
        )
        layers = obs_group.get("layers")
        checks = obs_group.get("checks")
        if isinstance(header, dict):
            if isinstance(layers, dict) and header.get("layers") != layers:
                errors.add(f"{group} 行与组摘要不一致：layers")
            if isinstance(checks, dict) and header.get("checks") != checks:
                errors.add(f"{group} 行与组摘要不一致：checks")
        spec_table = _audit_spec_table(group)
        status = Counter()
        group_manual = 0
        group_main = 0
        for row in rows:
            if not isinstance(row, dict):
                pending.add(f"{group} 行结构错误")
                continue
            raw_spec = row.get("spec")
            width = row.get("width")
            label = f"{group}/{raw_spec}/{width}"
            verdict = row.get("verdict")
            claimed_pass = verdict == "pass"
            status[verdict if verdict in VERDICTS else "insufficient"] += 1
            if row.get("manual") is True:
                group_manual += 1
            if row.get("kind") == "main":
                group_main += 1
            spec_ok = (
                isinstance(raw_spec, str) and raw_spec in spec_table
                and type(width) is int and width in WIDTHS
            )
            if not spec_ok:
                pending.add(f"{label} 未冻结或多余用例")
                detail[_audit_key({**row, "group": group})] += 1
                continue
            path, kind, step_len, restore = spec_table[raw_spec]
            seen[(group, raw_spec, width)] += 1
            if row.get("group") is not None and row.get("group") != group:
                errors.add(f"{label} 组名错绑")
            binding = (row.get("path"), row.get("kind"), row.get("step"), row.get("restore_after"))
            if binding != (path, kind, step_len, restore):
                errors.add(f"{label} 用例错绑")
            detail[_audit_key({**row, "group": group})] += 1
            _audit_check_verdict(verdict, row.get("manual"), claimed_pass, label, "行", errors, pending)
            if claimed_pass and row.get("failure"):
                errors.add(f"{label} 伪造通过：存在失败记录")
            diagram = row.get("diagram")
            if isinstance(diagram, dict):
                _audit_check_verdict(
                    diagram.get("verdict"), diagram.get("manual"),
                    claimed_pass, label, "图示", errors, pending,
                )
            elif claimed_pass:
                errors.add(f"{label} 伪造通过：缺少图示证据")
            else:
                pending.add(f"{label} 图示证据缺失")
            _audit_steps(group, row, raw_spec, path, label, claimed_pass, errors, pending)
            if group.startswith("fifo"):
                points = list(fifo_points(raw_spec, path, restore, width))
                keys = [key for key, _ in points]
            else:
                spec = next((item for item in stack_specs() if item["name"] == raw_spec), None)
                points = list(stack_points(spec, width)) if spec is not None else []
                keys = [key for key, _, _ in points]
            row_keys = row.get("evidence_keys") if isinstance(row.get("evidence_keys"), list) else []
            _audit_evidence_mismatch(claimed_pass, label, "路径取证", row_keys, keys, errors, pending)
            captures = row.get("captures") if isinstance(row.get("captures"), list) else []
            capture_keys = [item.get("key") if isinstance(item, dict) else None for item in captures]
            _audit_evidence_mismatch(claimed_pass, label, "路径观测", capture_keys, keys, errors, pending)
            for position, capture in enumerate(captures):
                if not isinstance(capture, dict):
                    errors.add(f"{label}#观测{position + 1} 观测结构错误")
                    continue
                cap_label = f"{label}#观测{position + 1}"
                expected_key = keys[position] if position < len(keys) else None
                if expected_key is not None and capture.get("key") != expected_key:
                    errors.add(f"{cap_label} 观测键错绑")
                _audit_check_verdict(
                    capture.get("verdict"), None, claimed_pass, cap_label, "观测", errors, pending
                )
                cap_diagram = capture.get("diagram")
                if isinstance(cap_diagram, dict):
                    _audit_check_verdict(
                        cap_diagram.get("verdict"), cap_diagram.get("manual"),
                        claimed_pass, cap_label, "观测图示", errors, pending,
                    )
                elif claimed_pass:
                    errors.add(f"{cap_label} 伪造通过：缺少观测图示")
                else:
                    pending.add(f"{cap_label} 观测图示证据缺失")
                if group.startswith("fifo") and position < len(points):
                    _audit_fifo_capture(capture, points[position][1], cap_label, claimed_pass, errors, pending)
                elif not group.startswith("fifo") and position < len(points):
                    _, step, phase = points[position]
                    _audit_stack_capture(raw_spec, step, phase, capture, cap_label, claimed_pass, errors, pending)
            _audit_row_final(group, row, raw_spec, width, label, claimed_pass, errors, pending)
            if captures and isinstance(captures[-1], dict):
                last = captures[-1]
                fields = (
                    ("actual_index", "actual_queue", "done", "visible")
                    if group.startswith("fifo")
                    else ("actual_stack", "actual_inputs", "actual_index", "actual_last", "visible")
                )
                for field in fields:
                    if last.get(field) != row.get(field):
                        errors.add(f"{label} 最终观测与行终点不一致（{field}）")
                        break
        counts.update(status)
        if isinstance(header, dict):
            counts_value = header.get("counts")
            expected_counts = (
                _counter_nonzero(Counter(counts_value))
                if isinstance(counts_value, dict)
                else None
            )
            if (
                header.get("rows") != len(rows)
                or header.get("main_rows") != group_main
                or header.get("manual_rows") != group_manual
                or header.get("first_failure")
                or expected_counts != _counter_nonzero(status)
            ):
                pending.add(f"{group} 摘要异常")
    required = required_combinations()
    if required != seen:
        pending.add("必需用例集合不符")
    for key, value in seen.items():
        if value > 1:
            pending.add(f"重复用例 {key[0]}/{key[1]}/{key[2]} 出现 {value} 次")
            break
    verdicts = Counter()
    for line in lines:
        if not isinstance(line, dict):
            pending.add("判词行结构错误")
            continue
        _audit_check_verdict(line.get("verdict"), line.get("manual"), False, "判词", "判词", errors, pending)
        verdicts[_audit_key(line)] += 1
    if verdicts != detail:
        pending.add("判词、摘要与观测不一致")
    totals = summary.get("totals") if isinstance(summary, dict) else None
    if isinstance(totals, dict):
        if _counter_nonzero(Counter(totals)) != _counter_nonzero(counts):
            pending.add("摘要总计与观测不一致")
    else:
        pending.add("摘要缺总计")
    for key in ("manual_required", "auto_rejected_diagram"):
        value = manual.get(key) if isinstance(manual, dict) else None
        if not isinstance(value, list):
            pending.add("人工核查清单不完整")
        elif value:
            if key == "auto_rejected_diagram":
                errors.add("图示自动判退项未闭合")
            else:
                pending.add("存在待人工核查项")
    result = {
        "execution": execution,
        "decision": "NO-GO" if errors else ("待核" if pending else "GO"),
        "errors": sorted(errors),
        "pending": sorted(pending),
        "required": total_required_combinations(),
        "unique_required": sum((seen & required).values()),
        "counts": _counter_nonzero(counts),
        "missing": [list(item) for item in sorted((required - seen).elements(), key=str)],
        "extra": [list(item) for item in sorted((seen - required).elements(), key=str)],
        "duplicates": [
            list(key) for key, value in sorted(seen.items(), key=str) if value > 1
        ],
        "manual_items": (
            len(manual.get("manual_required"))
            if isinstance(manual, dict) and isinstance(manual.get("manual_required"), list)
            else 0
        ),
        "adoption": _audit_adoption(manifest, observations),
    }
    return result
