"""R3 独立判据自测：先冻结栈题手算真值，不依赖展示实现或隔离浏览器。"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

import r1_judge
import r3_judge as judge

requires_browser = pytest.mark.skipif(
    os.getenv("R3_BROWSER") != "1",
    reason="需显式开启 R3_BROWSER=1 运行隔离浏览器用例",
)


def stack_page(
    *,
    layout="stacked",
    pop_earliest=False,
    reject_history=False,
    skip_duplicate_roles=False,
    swap_on_reopen=False,
    empty_queue_hint=False,
    residual_branch=False,
    canvas_only=False,
    stale_hint=False,
):
    config = json.dumps({
        "layout": layout,
        "popEarliest": pop_earliest,
        "rejectHistory": reject_history,
        "skipDuplicateRoles": skip_duplicate_roles,
        "swapOnReopen": swap_on_reopen,
        "emptyQueueHint": empty_queue_hint,
        "residualBranch": residual_branch,
        "canvasOnly": canvas_only,
        "staleHint": stale_hint,
    }, ensure_ascii=False)
    cell_extra = "flex-direction:column;" if layout != "inline" else "flex-direction:row;align-items:center;"
    return f"""@playTrace:read
<style>
#app {{ padding: 4px; }}
.stack-view {{
  display: flex; flex-wrap: nowrap; align-items: stretch; justify-content: center;
  gap: 8px; min-height: 72px; padding: 8px; border: 1px solid #cbd5e1;
}}
.empty-hint {{ color: #6b7280; font-size: 15px; padding: 18px 8px; }}
.cell {{ position: relative; min-width: 60px; padding: 6px; border: 2px solid #cbd5e1; display: flex; {cell_extra} gap: 4px; }}
.cell.is-bottom {{ border-color: #0f766e; }}
.cell.is-top {{ border-color: #b45309; }}
.badges {{ display: inline-flex; gap: 4px; }}
.badge {{ font-size: 11px; }}
.badge.bottom {{ color: #0f766e; }}
.badge.top {{ color: #b45309; }}
.letter {{ font-size: 26px; font-weight: 700; }}
.stack-line {{ margin: 8px 0 0; font-size: 18px; text-align: center; }}
.feedback {{ margin: 6px 0 0; font-size: 15px; }}
.hint {{ margin: 4px 0 0; font-size: 14px; color: #b91c1c; min-height: 18px; }}
.controls {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }}
.controls button {{ min-height: 40px; padding: 6px 10px; font-size: 14px; }}
</style>
<div id="app">
  <h1 class="title">栈演示（容量 2）</h1>
  <p class="convention">固定约定：左低右高，最多容纳两个元素，每次操作立即更新。</p>
  <div id="stackView" class="stack-view" role="list" aria-label="栈图示"></div>
  <div id="stackLine" class="stack-line" aria-live="polite">栈：空</div>
  <div id="feedback" class="feedback" aria-live="polite">初始为空</div>
  <div id="hint" class="hint" aria-live="polite"></div>
  <div id="controls" class="controls">
    <button type="button" id="pushA" data-trace="A">压入 A</button>
    <button type="button" id="pushB" data-trace="B">压入 B</button>
    <button type="button" id="pushC" data-trace="C">压入 C</button>
    <button type="button" id="pop" data-trace="P">弹出</button>
    <button type="button" id="back">回退</button>
    <button type="button" id="reset">复位</button>
  </div>
</div>
<script>
const BUG = {config};
const CAPACITY = 2;
const initial = {{ stack: [], last: "" }};
let current = initial;
let reopened = false;
let hiddenStack = [];
if (BUG.swapOnReopen) {{
  LearningUI.on("restore", function () {{ reopened = true; }});
}}
function applyInput(state, input) {{
  let stack;
  if (BUG.residualBranch) {{
    stack = hiddenStack;
  }} else {{
    stack = Array.isArray(state.stack) ? state.stack.slice() : [];
  }}
  let last = state.last || "";
  if (input === "A" || input === "B" || input === "C") {{
    if (stack.length < CAPACITY) {{
      stack.push(input);
      last = "压入 " + input;
    }}
  }} else if (input === "P") {{
    if (stack.length) {{
      const popped = BUG.popEarliest ? stack.shift() : stack.pop();
      last = "弹出 " + popped;
    }}
  }}
  if (BUG.residualBranch) hiddenStack = stack;
  return {{ stack: stack.slice(), last: last }};
}}
function setHint(text) {{
  document.getElementById("hint").textContent = text;
}}
function read(action) {{
  const stack = current && Array.isArray(current.stack) ? current.stack : [];
  if (action === "A" || action === "B" || action === "C") {{
    if (stack.length >= CAPACITY) {{
      setHint("栈满，无法压入 " + action);
      if (BUG.rejectHistory) return action;
      return undefined;
    }}
  }} else if (action === "P") {{
    if (!stack.length) {{
      setHint("栈空，无法弹出");
      if (BUG.rejectHistory) return action;
      return undefined;
    }}
  }}
  if (!BUG.staleHint) setHint("");
  return action;
}}
function rolesFor(stack) {{
  const roles = stack.map(function () {{ return []; }});
  if (!stack.length) return roles;
  const seen = {{}};
  stack.forEach(function (value, index) {{
    if (BUG.skipDuplicateRoles && seen[value]) return;
    seen[value] = true;
    if (index === 0) roles[index].push("栈底");
    if (index === stack.length - 1) roles[index].push("栈顶");
  }});
  if (BUG.swapOnReopen && reopened) {{
    roles.forEach(function (list) {{
      for (let i = 0; i < list.length; i++) {{
        list[i] = list[i] === "栈底" ? "栈顶" : "栈底";
      }}
    }});
  }}
  return roles;
}}
function render(snapshot) {{
  current = snapshot;
  const stack = Array.isArray(snapshot.stack) ? snapshot.stack : [];
  document.getElementById("stackLine").textContent = "栈：" + (stack.length ? stack.join("") : "空");
  document.getElementById("feedback").textContent = snapshot.last || "初始为空";
  if (!BUG.staleHint && !BUG.rejectHistory) setHint("");
  const view = document.getElementById("stackView");
  while (view.firstChild) view.removeChild(view.firstChild);
  if (!stack.length) {{
    const empty = document.createElement("div");
    empty.className = "empty-hint";
    empty.textContent = BUG.emptyQueueHint ? "（空队列）" : "空栈";
    view.appendChild(empty);
  }} else if (BUG.canvasOnly) {{
    const canvas = document.createElement("canvas");
    canvas.width = 200;
    canvas.height = 60;
    view.appendChild(canvas);
    const ctx = canvas.getContext("2d");
    ctx.fillRect(0, 0, 200, 60);
    ctx.fillText(stack.join(""), 10, 30);
  }} else {{
    const roles = rolesFor(stack);
    stack.forEach(function (value, index) {{
      const cell = document.createElement("div");
      cell.className = "cell";
      cell.setAttribute("role", "listitem");
      if (roles[index].indexOf("栈底") >= 0) cell.classList.add("is-bottom");
      if (roles[index].indexOf("栈顶") >= 0) cell.classList.add("is-top");
      const letter = document.createElement("span");
      letter.className = "letter";
      letter.textContent = value;
      const badges = document.createElement(BUG.layout === "inline" ? "span" : "div");
      badges.className = "badges";
      roles[index].forEach(function (role) {{
        const badge = document.createElement("span");
        badge.className = "badge" + (role === "栈底" ? " bottom" : " top");
        badge.textContent = role;
        badges.appendChild(badge);
      }});
      if (BUG.layout === "inline") {{
        cell.appendChild(letter);
        cell.appendChild(badges);
      }} else {{
        cell.appendChild(badges);
        cell.appendChild(letter);
      }}
      view.appendChild(cell);
    }});
  }}
}}
</script>"""


def _as_tuple(state, rejected):
    return (tuple(state["stack"]), tuple(state["inputs"]), state["index"], state["last"], rejected)


# 手算：每步 (栈, 成功历史, index, last, 拒绝类别)。拒绝不写历史、不改变栈与最后成功反馈。
HAND_PATHS = {
    "P": [
        ((), (), 0, "", None),
        ((), (), 0, "", "empty"),
    ],
    "ABCUP": [
        ((), (), 0, "", None),
        (("A",), ("A",), 1, "压入 A", None),
        (("A", "B"), ("A", "B"), 2, "压入 B", None),
        (("A", "B"), ("A", "B"), 2, "压入 B", "full"),
        (("A",), ("A",), 1, "压入 A", None),
        ((), ("A", "P"), 2, "弹出 A", None),
    ],
    "AAPP": [
        ((), (), 0, "", None),
        (("A",), ("A",), 1, "压入 A", None),
        (("A", "A"), ("A", "A"), 2, "压入 A", None),
        (("A",), ("A", "A", "P"), 3, "弹出 A", None),
        ((), ("A", "A", "P", "P"), 4, "弹出 A", None),
    ],
    "ABPUCP": [
        ((), (), 0, "", None),
        (("A",), ("A",), 1, "压入 A", None),
        (("A", "B"), ("A", "B"), 2, "压入 B", None),
        (("A",), ("A", "B", "P"), 3, "弹出 B", None),
        (("A", "B"), ("A", "B"), 2, "压入 B", None),
        (("A", "B"), ("A", "B"), 2, "压入 B", "full"),
        (("A",), ("A", "B", "P"), 3, "弹出 B", None),
    ],
    "AZCP": [
        ((), (), 0, "", None),
        (("A",), ("A",), 1, "压入 A", None),
        ((), (), 0, "", None),
        (("C",), ("C",), 1, "压入 C", None),
        ((), ("C", "P"), 2, "弹出 C", None),
    ],
    "CAP": [
        ((), (), 0, "", None),
        (("C",), ("C",), 1, "压入 C", None),
        (("C", "A"), ("C", "A"), 2, "压入 A", None),
        (("C",), ("C", "A", "P"), 3, "弹出 A", None),
    ],
    "BCUP": [
        ((), (), 0, "", None),
        (("B",), ("B",), 1, "压入 B", None),
        (("B", "C"), ("B", "C"), 2, "压入 C", None),
        (("B",), ("B",), 1, "压入 B", None),
        ((), ("B", "P"), 2, "弹出 B", None),
    ],
    "APU": [
        ((), (), 0, "", None),
        (("A",), ("A",), 1, "压入 A", None),
        ((), ("A", "P"), 2, "弹出 A", None),
        (("A",), ("A",), 1, "压入 A", None),
    ],
    "AUCP": [
        ((), (), 0, "", None),
        (("A",), ("A",), 1, "压入 A", None),
        ((), (), 0, "", None),
        (("C",), ("C",), 1, "压入 C", None),
        ((), ("C", "P"), 2, "弹出 C", None),
    ],
}


def test_stack_paths_and_restore_points_are_frozen():
    assert judge.WIDTHS == (360, 390, 768, 960)
    assert judge.CAPACITY == 2
    assert judge.STACK_PATHS == ("P", "ABCUP", "AAPP", "ABPUCP", "AZCP", "CAP", "BCUP", "APU", "AUCP")
    assert judge.STACK_RESTORE == {"ABCUP": 3, "ABPUCP": 3, "BCUP": 2}
    assert judge.STACK_IDS == {
        "A": "pushA", "B": "pushB", "C": "pushC", "P": "pop", "U": "back", "Z": "reset",
    }
    specs = judge.stack_specs()
    assert [item["name"] for item in specs] == list(judge.STACK_PATHS)
    for spec in specs:
        assert spec["path"] == spec["name"]
        assert spec["kind"] == "main"
        assert spec["ops"] == list(spec["path"])
        assert spec["restore_after"] == judge.STACK_RESTORE.get(spec["name"])


def test_hand_calculated_states_match_interpreter():
    for path, expected in HAND_PATHS.items():
        steps = judge.simulate_path(path)
        actual = [_as_tuple(item["state"], item["rejected"]) for item in steps]
        assert actual == expected[1:], path
        assert judge.initial_state() == {
            "stack": list(expected[0][0]),
            "inputs": list(expected[0][1]),
            "index": expected[0][2],
            "last": expected[0][3],
        }
    assert judge.initial_state() == {"stack": [], "inputs": [], "index": 0, "last": ""}


def test_rejection_keeps_stack_and_history_and_undo_removes_last_success():
    # ABCUP：满压 C 被拒仍 AB，撤销只退掉成功压入 B。
    state = judge.initial_state()
    for token in ("A", "B"):
        state, rejected = judge.apply_token(state, token)
        assert rejected is None
    rejected_state, rejected = judge.apply_token(state, "C")
    assert rejected == "full"
    assert rejected_state == state == {"stack": ["A", "B"], "inputs": ["A", "B"], "index": 2, "last": "压入 B"}
    state, rejected = judge.apply_token(rejected_state, "U")
    assert rejected is None and state["stack"] == ["A"] and state["inputs"] == ["A"]
    # ABPUCP：撤销弹出后栈满，再压 C 被拒。
    undone = judge.simulate_path("ABPUCP")[3]["state"]
    refused, rejection = judge.apply_token(undone, "C")
    assert rejection == "full" and refused == undone
    assert undone["stack"] == ["A", "B"] and undone["inputs"] == ["A", "B"]


def test_reset_clears_history_and_undo_allows_new_branch():
    steps = judge.simulate_path("AZCP")
    assert steps[0]["state"]["last"] == "压入 A"
    assert steps[1]["state"] == judge.initial_state()
    assert steps[2]["state"]["inputs"] == ["C"]
    branch = judge.simulate_path("AUCP")
    assert branch[1]["state"]["inputs"] == []
    assert branch[2]["state"]["inputs"] == ["C"]
    assert branch[3]["state"]["last"] == "弹出 C"


def test_empty_pop_does_not_enter_history():
    steps = judge.simulate_path("P")
    assert steps[0]["rejected"] == "empty"
    assert steps[0]["state"] == judge.initial_state()
    state, rejection = judge.apply_token(judge.initial_state(), "P")
    assert rejection == "empty" and state == judge.initial_state()


def test_roles_follow_position_for_duplicate_letters():
    assert judge.stack_roles([]) == []
    assert judge.stack_roles(["A"]) == [["栈底", "栈顶"]]
    assert judge.stack_roles(["C", "A"]) == [["栈底"], ["栈顶"]]
    assert judge.stack_roles(["A", "A"]) == [["栈底"], ["栈顶"]]
    # 相同字母只按位置标一次的错误结果不会被手算表接受。
    assert judge.stack_roles(["A", "A"]) != [["栈底", "栈顶"], []]


def test_expected_stack_line_and_hints():
    assert judge.expected_stack_line([]) == "栈：空"
    assert judge.expected_stack_line(["A"]) == "栈：A"
    assert judge.expected_stack_line(["A", "B"]) == "栈：AB"
    assert judge.expected_stack_line(["A", "A"]) == "栈：AA"
    assert judge.REJECTION_HINTS == {"empty": "栈空", "full": "栈满"}


def test_evidence_points_cover_initial_click_and_restore_in_order():
    specs = {spec["name"]: spec for spec in judge.stack_specs()}
    assert [key for key, _, _ in judge.stack_points(specs["ABCUP"], 360)] == [
        "ABCUP|360|0|initial",
        "ABCUP|360|1|click",
        "ABCUP|360|2|click",
        "ABCUP|360|3|click",
        "ABCUP|360|3|restore",
        "ABCUP|360|4|click",
        "ABCUP|360|5|click",
    ]
    assert [key for key, _, _ in judge.stack_points(specs["ABPUCP"], 390)] == [
        "ABPUCP|390|0|initial",
        "ABPUCP|390|1|click",
        "ABPUCP|390|2|click",
        "ABPUCP|390|3|click",
        "ABPUCP|390|3|restore",
        "ABPUCP|390|4|click",
        "ABPUCP|390|5|click",
        "ABPUCP|390|6|click",
    ]
    assert [key for key, _, _ in judge.stack_points(specs["BCUP"], 768)] == [
        "BCUP|768|0|initial",
        "BCUP|768|1|click",
        "BCUP|768|2|click",
        "BCUP|768|2|restore",
        "BCUP|768|3|click",
        "BCUP|768|4|click",
    ]
    assert [key for key, _, _ in judge.stack_points(specs["P"], 960)] == [
        "P|960|0|initial",
        "P|960|1|click",
    ]
    for spec in specs.values():
        for width in judge.WIDTHS:
            keys = [key for key, _, _ in judge.stack_points(spec, width)]
            assert keys[0] == f"{spec['name']}|{width}|0|initial"
            restore = spec["restore_after"]
            if restore is None:
                assert not any(key.endswith("|restore") for key in keys)
            else:
                assert keys.count(f"{spec['name']}|{width}|{restore}|restore") == 1


def test_frozen_fifo_table_matches_first_round():
    assert judge.FIFO_SPECS == (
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
    assert judge.FIFO_STATES == ("", "D", "DE", "E", "EF", "F")
    assert judge.STATE_TABLE == ((), ("D",), ("D", "E"), ("E",), ("E", "F"), ("F",))


def test_required_combination_denominator_is_fixed_184():
    required = judge.required_combinations()
    assert sum(required.values()) == 184
    assert judge.total_required_combinations() == 184
    for group in ("fifo_local", "fifo_shared"):
        count = sum(value for (name, _, _), value in required.items() if name == group)
        assert count == 56
    for group in ("stack_local", "stack_shared"):
        count = sum(value for (name, _, _), value in required.items() if name == group)
        assert count == 36
    assert len(required) == 184
    assert all(value == 1 for value in required.values())


def test_hand_table_is_not_derived_from_page_or_candidate():
    # 手工表只包含固定路径；任何未冻结路径均不在真值表内。
    assert set(HAND_PATHS) == set(judge.STACK_PATHS)
    assert "AA" not in HAND_PATHS and "ABC" not in HAND_PATHS
    assert json.loads(json.dumps(HAND_PATHS["ABCUP"][3], ensure_ascii=False)) == [
        ["A", "B"], ["A", "B"], 2, "压入 B", "full",
    ]


def _stack_measure(stack, *, reverse=False, missing_top=False, missing_bottom=False, width=360):
    pieces = []
    roles_by_index = judge.stack_roles(stack)
    for index, letter in enumerate(stack):
        left = 40 + index * 90
        top = 90
        pieces.append({"text": letter, "rect": {"left": left, "top": top, "width": 28, "height": 28}, "hit": "self"})
        for offset, role in enumerate(roles_by_index[index]):
            if reverse:
                role = "栈顶" if role == "栈底" else "栈底"
            if missing_top and role == "栈顶":
                continue
            if missing_bottom and role == "栈底":
                continue
            pieces.append({
                "text": role,
                "rect": {"left": left + 2 + offset * 30, "top": top - 24, "width": 26, "height": 16},
                "hit": "self",
            })
    controls = [
        {"id": value, "visible": True, "disabled": False, "hit": "self",
         "rect": {"left": 20 + index * 50, "top": 200, "width": 44, "height": 32}}
        for index, value in enumerate(judge.STACK_IDS.values())
    ]
    return {
        "viewport": {"width": width, "height": 720},
        "pieces": pieces,
        "controls": controls,
        "labels": [],
        "shapes": 0,
        "rootScrollWidth": width,
        "bodyScrollWidth": width,
    }


def test_stack_diagram_check_pure_positions_duplicates_and_markers():
    ids = dict(judge.STACK_IDS)
    issues, evidence = judge._stack_diagram_check(_stack_measure(["A", "A"]), ["A", "A"], ids)
    assert evidence["verdict"] == "pass", issues
    issues, evidence = judge._stack_diagram_check(_stack_measure(["A"]), ["A"], ids)
    assert evidence["verdict"] == "pass", issues
    issues, evidence = judge._stack_diagram_check(_stack_measure(["A", "B"], reverse=True), ["A", "B"], ids)
    assert evidence["verdict"] == "fail" and "角色标记位置不符" in evidence["reason"]
    issues, evidence = judge._stack_diagram_check(_stack_measure(["A", "A"], missing_top=True), ["A", "A"], ids)
    assert evidence["verdict"] == "fail"
    issues, evidence = judge._stack_diagram_check(_stack_measure(["A", "B"], missing_bottom=True), ["A", "B"], ids)
    assert evidence["verdict"] == "fail"
    # 多元素单条合并标记无法判定指向，归待核而不是通过。
    combined = _stack_measure(["A", "B"])
    combined["pieces"] = [piece for piece in combined["pieces"] if piece["text"] not in ("栈底", "栈顶")]
    combined["pieces"].append({
        "text": "栈底栈顶",
        "rect": {"left": 70, "top": 66, "width": 60, "height": 16},
        "hit": "self",
    })
    issues, evidence = judge._stack_diagram_check(combined, ["A", "B"], ids)
    assert evidence["verdict"] == "insufficient" and evidence["manual"] is True


def test_stack_text_checks_reject_empty_queue_and_stale_hints():
    initial = judge.initial_state()
    assert judge._stack_text_findings("栈：空\n空栈", initial, None) == []
    wrong = judge._stack_text_findings("栈：空\n（空队列）", initial, None)
    assert any("空队列" in reason for _, reason, _ in wrong)
    missing = judge._stack_text_findings("栈：空\n", initial, None)
    assert any("空栈" in reason for _, reason, _ in missing)
    ab_state = judge.simulate_path("ABCUP")[1]["state"]
    assert judge._stack_text_findings("栈：AB\n栈满，无法压入 C", ab_state, "full") == []
    stale_full = judge._stack_text_findings("栈：AB\n压入 B\n栈满", ab_state, None, "full")
    assert any("残留旧拒绝提示" in reason for _, reason, _ in stale_full)
    long_line = "栈：AB\n固定约定：栈满时不能再压入，当前操作已成功完成，最后反馈为压入 B。"
    assert judge._stack_text_findings(long_line, ab_state, None, "full") == []
    stale_empty = judge._stack_text_findings("栈：空\n空栈\n栈空", initial, None, "empty")
    assert any("残留旧拒绝提示" in reason for _, reason, _ in stale_empty)
    a_state = judge.simulate_path("A")[0]["state"]
    assert judge._stack_text_findings("栈：A\n压入 A", a_state, None) == []
    wrong_letter = judge._stack_text_findings("栈：A\n压入 B", a_state, None)
    assert any("反馈未说明" in reason for _, reason, _ in wrong_letter)
    assert judge._stack_text_findings("栈：空\n空栈\n栈空，无法弹出", initial, "empty") == []


def test_probe_role_labels_payload_default_and_whitelist(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["payload"] = json.loads(kwargs["input"].decode("utf-8"))
        return r1_judge.subprocess.CompletedProcess(cmd, 0, stdout=b'{"widths":{}}', stderr=b"")

    monkeypatch.setattr(r1_judge.subprocess, "run", fake_run)
    specs = [{"name": "P", "ops": ["P"], "restore_after": None}]
    ids = dict(judge.STACK_IDS)
    r1_judge._run_probe("<html></html>", ids, specs)
    assert "roles" not in captured["payload"]
    assert captured["payload"]["widths"] == list(judge.WIDTHS)
    r1_judge._run_probe("<html></html>", ids, specs, role_labels=("栈底", "栈顶"))
    assert captured["payload"]["roles"] == ["栈底", "栈顶"]
    r1_judge._run_probe("<html></html>", ids, specs, role_labels=["队首", "队尾"])
    assert captured["payload"]["roles"] == ["队首", "队尾"]
    for bad in (("左端", "右端"), ("栈底",), "栈底栈顶", ("栈底", 1)):
        with pytest.raises(ValueError):
            r1_judge._run_probe("<html></html>", ids, specs, role_labels=bad)


def test_stack_probe_error_mapping_and_missing_rows_are_insufficient():
    cases = [
        ({"code": "action_missing", "message": "动作超时"}, "insufficient", "动作未命中"),
        ({"code": "restore_timeout", "message": "恢复失败"}, "insufficient", "恢复证据缺失"),
        ({"code": "restore_state_missing"}, "insufficient", "缺少恢复后快照证据"),
        ({"code": "restore_mismatch"}, "fail", "恢复后快照不一致"),
        ({"code": "probe_error", "message": "被拒"}, "insufficient", "隔离图示探针不可用"),
    ]
    for error, verdict, fragment in cases:
        actual_verdict, reason = judge._stack_probe_error_issue(error)
        assert actual_verdict == verdict and fragment in reason, error
    specs = judge.stack_specs()
    probe = {"widths": {str(width): {"specs": {}}} for width in judge.WIDTHS}
    rows = judge._build_stack_rows(specs, probe, dict(judge.STACK_IDS))
    assert len(rows) == 36
    assert all(row["verdict"] == "insufficient" for row in rows)
    assert any("缺少该宽度图示观测" in row["reason"] for row in rows)


def test_stack_static_checks_and_invalid_ids_are_blank_rows():
    rows = judge.evaluate_stack('<img src="https://example.invalid/a.png">', dict(judge.STACK_IDS))
    assert len(rows) == 36 and all(row["verdict"] == "unsafe" for row in rows)
    rows = judge.evaluate_stack(
        '<p>无入口</p><script>fetch("https://example.invalid")</script>', dict(judge.STACK_IDS))
    assert len(rows) == 36 and all(row["verdict"] == "unsafe" for row in rows)
    rows = judge.evaluate_stack(stack_page(), {"A": "pushA"})
    assert len(rows) == 36
    assert all(row["verdict"] == "insufficient" and "操作映射" in row["reason"] for row in rows)


@requires_browser
def test_synthetic_stack_pages_pass_different_layouts():
    for layout in ("stacked", "inline"):
        rows = judge.evaluate_stack(stack_page(layout=layout), dict(judge.STACK_IDS))
        assert len(rows) == 36
        bad = [row for row in rows if row["verdict"] != "pass"]
        assert not bad, [(row["path"], row["width"], row["verdict"], row["reason"]) for row in bad[:5]]
        for row in rows:
            assert row["evidence_keys"] == [capture["key"] for capture in row["captures"]]
            assert all(capture["verdict"] == "pass" for capture in row["captures"])
            for capture in row["captures"]:
                if capture["key"].endswith("|restore"):
                    assert capture["restore_equal"] is True
        abcup = next(row for row in rows if row["spec"] == "ABCUP" and row["width"] == 360)
        assert abcup["actual_stack"] == []
        assert abcup["actual_inputs"] == ["A", "P"]
        assert abcup["actual_index"] == 2
        assert abcup["actual_last"] == "弹出 A"
        cap = next(row for row in rows if row["spec"] == "CAP" and row["width"] == 360)
        assert cap["actual_stack"] == ["C"] and cap["actual_last"] == "弹出 A"


@requires_browser
def test_stack_earliest_pop_is_rejected():
    rows = judge.evaluate_stack(stack_page(pop_earliest=True), dict(judge.STACK_IDS))
    cap = next(row for row in rows if row["spec"] == "CAP" and row["width"] == 360)
    assert cap["verdict"] == "fail"
    assert cap["steps"][2]["verdict"] == "fail"
    assert "栈行不符" in cap["steps"][2]["reason"] or "快照 stack" in cap["steps"][2]["reason"]
    abpucp = next(row for row in rows if row["spec"] == "ABPUCP" and row["width"] == 360)
    assert abpucp["verdict"] == "fail"
    assert abpucp["steps"][2]["verdict"] == "fail"


@requires_browser
def test_stack_rejection_writing_history_is_rejected():
    rows = judge.evaluate_stack(stack_page(reject_history=True), dict(judge.STACK_IDS))
    p_row = next(row for row in rows if row["spec"] == "P" and row["width"] == 360)
    assert p_row["verdict"] == "fail"
    assert p_row["steps"][0]["verdict"] == "fail"
    abcup = next(row for row in rows if row["spec"] == "ABCUP" and row["width"] == 360)
    assert abcup["verdict"] == "fail"
    step3 = next(capture for capture in abcup["captures"] if capture["key"] == "ABCUP|360|3|click")
    assert step3["verdict"] == "fail"
    assert "快照 inputs" in abcup["steps"][2]["reason"]


@requires_browser
def test_stack_duplicate_values_marked_once_is_rejected():
    rows = judge.evaluate_stack(stack_page(skip_duplicate_roles=True), dict(judge.STACK_IDS))
    aapp = next(row for row in rows if row["spec"] == "AAPP" and row["width"] == 360)
    assert aapp["verdict"] == "fail"
    step2 = aapp["steps"][1]
    assert step2["verdict"] == "fail"
    assert "栈底" in step2["reason"] or "栈顶" in step2["reason"] or "角色标记" in step2["reason"]
    positive = next(row for row in rows if row["spec"] == "CAP" and row["width"] == 360)
    assert positive["verdict"] == "pass"


@requires_browser
def test_stack_roles_swapped_only_after_reopen_is_rejected():
    rows = judge.evaluate_stack(stack_page(swap_on_reopen=True), dict(judge.STACK_IDS))
    abcup = next(row for row in rows if row["spec"] == "ABCUP" and row["width"] == 360)
    assert abcup["verdict"] == "fail"
    click3 = next(capture for capture in abcup["captures"] if capture["key"] == "ABCUP|360|3|click")
    assert click3["verdict"] == "pass"
    restore3 = next(capture for capture in abcup["captures"] if capture["key"] == "ABCUP|360|3|restore")
    assert restore3["verdict"] == "fail"
    assert "角色标记位置不符" in restore3["diagram"]["reason"]
    kap = next(row for row in rows if row["spec"] == "CAP" and row["width"] == 360)
    assert kap["verdict"] == "pass"


@requires_browser
def test_stack_empty_state_showing_empty_queue_is_rejected():
    rows = judge.evaluate_stack(stack_page(empty_queue_hint=True), dict(judge.STACK_IDS))
    p_row = next(row for row in rows if row["spec"] == "P" and row["width"] == 360)
    assert p_row["verdict"] == "fail"
    initial = next(capture for capture in p_row["captures"] if capture["key"] == "P|360|0|initial")
    assert initial["verdict"] == "fail"
    assert "空队列" in p_row["reason"] or "空栈" in p_row["reason"]


@requires_browser
def test_stack_undo_with_residual_branch_is_rejected():
    rows = judge.evaluate_stack(stack_page(residual_branch=True), dict(judge.STACK_IDS))
    a_ucp = next(row for row in rows if row["spec"] == "AUCP" and row["width"] == 360)
    assert a_ucp["verdict"] == "fail"
    assert a_ucp["steps"][2]["verdict"] == "fail"
    step3_capture = next(capture for capture in a_ucp["captures"] if capture["key"] == "AUCP|360|3|click")
    assert step3_capture["verdict"] == "fail"
    bcup = next(row for row in rows if row["spec"] == "BCUP" and row["width"] == 360)
    assert bcup["verdict"] == "fail"


@requires_browser
def test_stack_stale_rejection_hint_is_rejected():
    rows = judge.evaluate_stack(stack_page(stale_hint=True), dict(judge.STACK_IDS))
    abpucp = next(row for row in rows if row["spec"] == "ABPUCP" and row["width"] == 360)
    assert abpucp["verdict"] == "fail"
    step6 = abpucp["steps"][5]
    assert step6["verdict"] == "fail"
    assert "栈满" in step6["reason"] or "残留" in step6["reason"]
    # 重建会清除当前画面的临时拒绝提示，恢复后的步骤不受旧错误影响。
    abcup = next(row for row in rows if row["spec"] == "ABCUP" and row["width"] == 360)
    assert abcup["verdict"] == "pass"


@requires_browser
def test_stack_canvas_only_diagram_is_insufficient():
    rows = judge.evaluate_stack(stack_page(canvas_only=True), dict(judge.STACK_IDS))
    abcup = next(row for row in rows if row["spec"] == "ABCUP" and row["width"] == 360)
    assert abcup["verdict"] == "insufficient"
    assert abcup["manual"] is True
    assert any(
        "待人工" in (capture["diagram"].get("reason") or "")
        for capture in abcup["captures"] if isinstance(capture.get("diagram"), dict)
    )


@requires_browser
def test_fifo_lifo_and_r2_reversals_regression():
    import test_r1_judge as r1_tests
    ids = dict(judge.FIFO_IDS)
    rows = r1_judge.evaluate(r1_tests.synthetic_page(fifo_wrong=True), ids)
    first = next(row for row in rows if row["verdict"] == "fail")
    assert first["first_failure"]["path"] == "NNN"
    assert first["first_failure"]["step"] == 3
    combined = r1_judge.evaluate(
        r1_tests.synthetic_page(
            reverse_on_back=True,
            reverse_after_restore=True,
            reverse_after_finish=True,
        ),
        ids,
    )
    by_key = {(row["spec"], row["width"]): row for row in combined}
    for width in judge.WIDTHS:
        nnnb = by_key[("NNNB", width)]
        assert nnnb["verdict"] == "fail"
        assert nnnb["steps"][3]["verdict"] == "fail"
        assert "角色标记位置不符" in nnnb["steps"][3]["reason"]
        restore = by_key[("restore_nn", width)]
        assert restore["verdict"] == "fail" and restore["failure"]["step"] == 2
        restore_capture = next(
            capture for capture in restore["captures"]
            if capture["key"] == f"restore_nn|{width}|2|restore"
        )
        assert restore_capture["verdict"] == "fail"
        fb = by_key[("FB", width)]
        assert fb["verdict"] == "fail" and fb["failure"]["step"] == 2
        assert "角色标记位置不符" in fb["steps"][1]["reason"]


def _pass_diagram():
    return {"verdict": "pass", "reason": "", "manual": False, "cells": [], "markers": [], "controls": []}


def _fifo_visible(queue):
    return "队列：" + ("空" if not queue else "".join(queue))


def _fifo_row(name, path, kind, restore, width):
    points = list(judge.fifo_points(name, path, restore, width))
    steps = []
    index = 0
    for position, op in enumerate(path, 1):
        index = {"N": index + 1, "B": index - 1, "F": 5, "Z": 0}[op]
        queue = list(judge.FIFO_STATES[index])
        steps.append({
            "step": position,
            "op": op,
            "index": index,
            "expected_index": index,
            "queue": queue,
            "actual_queue": queue,
            "done": index == 5,
            "visible": _fifo_visible(queue),
            "verdict": "pass",
            "reason": "",
            "manual": False,
            "diagram": _pass_diagram(),
        })
    captures = []
    for key, state_index in points:
        queue = list(judge.FIFO_STATES[state_index])
        captures.append({
            "key": key,
            "verdict": "pass",
            "diagram": _pass_diagram(),
            "visible": _fifo_visible(queue),
            "actual_queue": queue,
            "actual_index": state_index,
            "done": state_index == 5,
        })
    final_index = points[-1][1]
    final_queue = list(judge.FIFO_STATES[final_index])
    return {
        "spec": name,
        "path": path,
        "kind": kind,
        "width": width,
        "step": len(path),
        "restore_after": restore,
        "verdict": "pass",
        "reason": "",
        "manual": False,
        "diagram": _pass_diagram(),
        "failure": None,
        "first_failure": None,
        "visible": _fifo_visible(final_queue),
        "actual_queue": final_queue,
        "actual_index": final_index,
        "done": final_index == 5,
        "steps": steps,
        "evidence_keys": [key for key, _ in points],
        "captures": captures,
    }


def _fifo_rows():
    return [
        _fifo_row(name, path, kind, restore, width)
        for name, path, kind, restore in judge.FIFO_SPECS
        for width in judge.WIDTHS
    ]


def _stack_row(spec, width):
    name = spec["name"]
    points = list(judge.stack_points(spec, width))
    steps = []
    for position, state in enumerate(spec["states"], 1):
        steps.append({
            "step": position,
            "op": spec["ops"][position - 1],
            "index": state["index"],
            "expected_index": state["index"],
            "stack": list(state["stack"]),
            "actual_stack": list(state["stack"]),
            "inputs": list(state["inputs"]),
            "actual_inputs": list(state["inputs"]),
            "last": state["last"],
            "actual_last": state["last"],
            "visible": judge.expected_stack_line(state["stack"]),
            "rejected": spec["rejected"][position - 1],
            "verdict": "pass",
            "reason": "",
            "manual": False,
            "diagram": _pass_diagram(),
        })
    captures = []
    for key, step, phase in points:
        state = judge.stack_state_for(spec, step)
        captures.append({
            "key": key,
            "verdict": "pass",
            "diagram": _pass_diagram(),
            "visible": judge.expected_stack_line(state["stack"]),
            "actual_stack": list(state["stack"]),
            "actual_inputs": list(state["inputs"]),
            "actual_index": state["index"],
            "actual_last": state["last"],
            "restore_equal": True if phase == "restore" else None,
            "rejected": None if phase in ("initial", "restore") else judge.stack_rejection_for(spec, step),
        })
    final = spec["final"]
    return {
        "spec": name,
        "path": spec["path"],
        "kind": spec["kind"],
        "width": width,
        "step": len(spec["ops"]),
        "restore_after": spec["restore_after"],
        "verdict": "pass",
        "reason": "",
        "manual": False,
        "diagram": _pass_diagram(),
        "failure": None,
        "first_failure": None,
        "stack": list(final["stack"]),
        "inputs": list(final["inputs"]),
        "last": final["last"],
        "actual_stack": list(final["stack"]),
        "actual_inputs": list(final["inputs"]),
        "actual_index": final["index"],
        "actual_last": final["last"],
        "visible": judge.expected_stack_line(final["stack"]),
        "steps": steps,
        "evidence_keys": [key for key, _, _ in points],
        "captures": captures,
    }


def _stack_rows():
    return [
        _stack_row(spec, width)
        for spec in judge.stack_specs()
        for width in judge.WIDTHS
    ]


DEFAULT_SIZE_CONFIG = {
    "fifo_local": (1000, 0, False),
    "fifo_shared": (501, 100, True),
    "stack_local": (800, 0, False),
    "stack_shared": (401, 100, True),
}


def _synthetic_layers(size_config=None):
    config = dict(DEFAULT_SIZE_CONFIG if size_config is None else size_config)
    layers, checks = {}, {}
    placeholder = judge.DISPLAY_PLACEHOLDER
    for group in judge.GROUPS:
        authored_len, helper_len, shared = config[group]
        if shared:
            authored = "A" * (authored_len - len(placeholder)) + placeholder
            helper = "H" * helper_len
            fragment = authored.replace(placeholder, helper)
        else:
            authored = "A" * authored_len
            helper = ""
            fragment = authored
        assembled = fragment + "<!--assembled-->"
        layers[group] = {
            "authored": judge.layer_meta(authored),
            "helper": judge.layer_meta(helper),
            "fragment": judge.layer_meta(fragment),
            "assembled": judge.layer_meta(assembled),
        }
        checks[group] = {
            "placeholder_count": authored.count(placeholder),
            "injection_exact": fragment == authored.replace(placeholder, helper),
            "authored_equals_fragment": authored == fragment,
            "helper_empty": helper == "",
        }
    return layers, checks


def _synthetic_manifest(layers=None):
    if layers is None:
        layers, _ = _synthetic_layers()
    return {
        "schema": "r3.v1",
        "baseline": judge.BASELINE,
        "groups": {
            group: {"version": "r3.v1/" + group, **layers[group]}
            for group in judge.GROUPS
        },
    }


def _synthetic_report(size_config=None):
    layers, checks = _synthetic_layers(size_config)
    obs_groups = {}
    sum_groups = {}
    verdicts = []
    for group in judge.GROUPS:
        if group.startswith("fifo"):
            rows = _fifo_rows()
        else:
            rows = _stack_rows()
        counts = {"pass": len(rows), "fail": 0, "insufficient": 0, "unsafe": 0}
        obs_groups[group] = {
            "version": "r3.v1/" + group,
            "baseline": judge.BASELINE,
            "layers": layers[group],
            "checks": checks[group],
            "rows": rows,
            "errors": [],
            "pending": [],
            "structural": [],
            "first_failure": None,
        }
        sum_groups[group] = {
            "rows": len(rows),
            "main_rows": sum(1 for row in rows if row.get("kind") == "main"),
            "counts": counts,
            "manual_rows": 0,
            "first_failure": None,
            "layers": layers[group],
            "checks": checks[group],
            "errors": [],
            "pending": [],
            "structural": [],
        }
        for row in rows:
            verdicts.append({
                "group": group,
                "spec": row.get("spec"),
                "path": row.get("path"),
                "kind": row.get("kind"),
                "width": row.get("width"),
                "step": row.get("step"),
                "verdict": row.get("verdict"),
                "reason": row.get("reason"),
                "failure": row.get("failure"),
                "first_failure": row.get("first_failure"),
            })
    summary = {
        "schema": "r3_summary.v1",
        "execution": "success",
        "source": {"sha256": "0" * 64, "bytes": 1},
        "manifest": None,
        "groups": sum_groups,
        "totals": {"pass": 184, "fail": 0, "insufficient": 0, "unsafe": 0},
        "errors": [],
        "pending": [],
        "structural_errors": [],
        "first_failure": None,
    }
    observations = {
        "schema": "r3_observations.v1",
        "execution": "success",
        "source": summary["source"],
        "manifest": None,
        "groups": obs_groups,
        "errors": [],
        "pending": [],
        "structural_errors": [],
    }
    manual = {
        "schema": "r3_manual_checklist.v1",
        "manual_required": [],
        "auto_rejected_diagram": [],
        "errors": [],
        "pending": [],
    }
    return {
        "execution": "success",
        "summary": summary,
        "observations": observations,
        "verdicts": verdicts,
        "manual": manual,
    }


def test_audit_full_valid_report_is_go_with_adoption():
    report = _synthetic_report()
    manifest = _synthetic_manifest()
    result = judge.audit(report, manifest)
    assert result["decision"] == "GO", (result["errors"], result["pending"])
    assert result["execution"] == "success"
    assert result["required"] == 184
    assert result["unique_required"] == 184
    assert result["counts"] == {"pass": 184}
    assert result["missing"] == [] and result["extra"] == [] and result["duplicates"] == []
    assert result["errors"] == [] and result["pending"] == []
    assert result["adoption"]["basis"] == "manifest"
    assert result["adoption"]["worth_extending"] is True
    assert result["adoption"]["fifo_shared_lt_local"] is True
    assert result["adoption"]["stack_shared_lt_local"] is True
    assert result["adoption"]["shared_plus_helper_lt_local"] is True


def test_audit_adoption_false_when_any_size_condition_fails():
    cases = []
    config = dict(DEFAULT_SIZE_CONFIG)
    config["fifo_shared"] = (1000, 100, True)
    cases.append(config)
    config = dict(DEFAULT_SIZE_CONFIG)
    config["stack_shared"] = (800, 100, True)
    cases.append(config)
    config = dict(DEFAULT_SIZE_CONFIG)
    config["fifo_shared"] = (501, 3000, True)
    config["stack_shared"] = (401, 3000, True)
    cases.append(config)
    for size_config in cases:
        report = _synthetic_report(size_config)
        manifest = _synthetic_manifest(_synthetic_layers(size_config)[0])
        result = judge.audit(report, manifest)
        assert result["decision"] == "GO", (result["errors"], result["pending"])
        assert result["adoption"]["worth_extending"] is False


@pytest.mark.parametrize("execution", ["failed", "unknown"])
def test_audit_execution_not_success_is_pending(execution):
    report = _synthetic_report()
    report["execution"] = execution
    report["summary"]["execution"] = execution
    report["observations"]["execution"] = execution
    result = judge.audit(report, _synthetic_manifest())
    assert result["execution"] == execution
    assert result["decision"] == "待核"
    assert any("执行" in item for item in result["pending"])


@pytest.mark.parametrize("field", ["authored", "helper", "fragment", "assembled"])
def test_audit_wrong_hash_is_no_go(field):
    report = _synthetic_report()
    manifest = _synthetic_manifest()
    manifest["groups"]["stack_shared"][field]["sha256"] = "f" * 64
    result = judge.audit(report, manifest)
    assert result["decision"] == "NO-GO"
    assert any("制品摘要冲突" in item for item in result["errors"])


def test_audit_wrong_bytes_is_no_go():
    report = _synthetic_report()
    manifest = _synthetic_manifest()
    manifest["groups"]["fifo_shared"]["authored"]["bytes"] += 1
    result = judge.audit(report, manifest)
    assert result["decision"] == "NO-GO"


def test_audit_same_count_substitution_is_pending():
    report = _synthetic_report()
    rows = report["observations"]["groups"]["stack_shared"]["rows"]
    rows[1] = copy.deepcopy(rows[0])
    result = judge.audit(report, _synthetic_manifest())
    assert result["decision"] == "待核"
    assert result["missing"] and result["duplicates"]
    assert any("必需用例集合不符" in item for item in result["pending"])
    assert result["required"] == 184


def test_audit_empty_table_is_pending_and_denominator_fixed():
    report = _synthetic_report()
    report["observations"]["groups"]["stack_local"]["rows"] = []
    result = judge.audit(report, _synthetic_manifest())
    assert result["decision"] == "待核"
    assert result["required"] == 184
    assert len(result["missing"]) == 36
    assert all(item[0] == "stack_local" for item in result["missing"])


def test_audit_extra_row_is_pending():
    report = _synthetic_report()
    extra = copy.deepcopy(report["observations"]["groups"]["fifo_local"]["rows"][0])
    extra["spec"] = "EXTRA"
    report["observations"]["groups"]["fifo_local"]["rows"].append(extra)
    result = judge.audit(report, _synthetic_manifest())
    assert result["decision"] == "待核"
    assert any("多余" in item or "未冻结" in item for item in result["pending"])


def test_audit_diagram_insufficient_is_pending():
    report = _synthetic_report()
    row = report["observations"]["groups"]["stack_local"]["rows"][0]
    row["verdict"] = "insufficient"
    row["reason"] = "待人工目检：图示缺少可解析元素文本"
    row["diagram"] = {"verdict": "insufficient", "reason": row["reason"], "manual": True}
    result = judge.audit(report, _synthetic_manifest())
    assert result["decision"] == "待核"
    assert any("图示" in item or "人工" in item for item in result["pending"])


def test_audit_manual_pending_is_pending():
    report = _synthetic_report()
    row = report["observations"]["groups"]["fifo_local"]["rows"][0]
    row["verdict"] = "insufficient"
    row["manual"] = True
    row["reason"] = "待人工核查"
    report["manual"]["manual_required"].append({
        "group": "fifo_local", "spec": row.get("spec"), "width": row.get("width"),
    })
    result = judge.audit(report, _synthetic_manifest())
    assert result["decision"] == "待核"
    assert result["manual_items"] == 1
    assert any("待人工" in item for item in result["pending"])


@pytest.mark.parametrize("where", ["step", "diagram", "capture"])
def test_audit_forged_pass_is_no_go(where):
    report = _synthetic_report()
    row = report["observations"]["groups"]["stack_shared"]["rows"][0]
    if where == "step":
        row["steps"][0]["verdict"] = "fail"
    elif where == "diagram":
        row["diagram"]["verdict"] = "fail"
    else:
        row["captures"][0]["diagram"]["verdict"] = "fail"
    result = judge.audit(report, _synthetic_manifest())
    assert result["decision"] == "NO-GO"
    assert any("伪造通过" in item for item in result["errors"])


def test_audit_forged_pass_with_manual_is_no_go():
    report = _synthetic_report()
    row = report["observations"]["groups"]["fifo_shared"]["rows"][0]
    row["manual"] = True
    result = judge.audit(report, _synthetic_manifest())
    assert result["decision"] == "NO-GO"
    assert any("伪造通过" in item and "人工" in item for item in result["errors"])


def test_audit_untrusted_manifest_is_pending():
    report = _synthetic_report()
    assert judge.audit(report, None)["decision"] == "待核"
    assert judge.audit(report, {})["decision"] == "待核"
    manifest = _synthetic_manifest()
    manifest["schema"] = "r3.v2"
    assert judge.audit(report, manifest)["decision"] == "待核"
    manifest = _synthetic_manifest()
    manifest["groups"].pop("stack_local")
    assert judge.audit(report, manifest)["decision"] == "待核"
    manifest = _synthetic_manifest()
    manifest["groups"]["extra_group"] = manifest["groups"]["fifo_local"]
    assert judge.audit(report, manifest)["decision"] == "待核"


def test_audit_manifest_conflicts_are_no_go():
    report = _synthetic_report()
    manifest = _synthetic_manifest()
    manifest["baseline"] = "0" * 40
    assert judge.audit(report, manifest)["decision"] == "NO-GO"
    manifest = _synthetic_manifest()
    manifest["groups"]["stack_shared"]["version"] = "r3.v1/other"
    result = judge.audit(report, manifest)
    assert result["decision"] == "NO-GO"
    assert any("版本冲突" in item for item in result["errors"])


def test_audit_observed_shared_helper_mismatch_is_no_go():
    report = _synthetic_report()
    layers = report["observations"]["groups"]["stack_shared"]["layers"]
    layers["helper"] = judge.layer_meta("OTHER()")
    manifest = _synthetic_manifest()
    manifest["groups"]["stack_shared"]["helper"] = layers["helper"]
    result = judge.audit(report, manifest)
    assert result["decision"] == "NO-GO"
    assert any("helper 不同字节" in item for item in result["errors"])


def test_audit_local_rewrite_is_no_go():
    report = _synthetic_report()
    layers = report["observations"]["groups"]["fifo_local"]["layers"]
    layers["fragment"] = judge.layer_meta("rewritten")
    manifest = _synthetic_manifest()
    manifest["groups"]["fifo_local"]["fragment"] = layers["fragment"]
    result = judge.audit(report, manifest)
    assert result["decision"] == "NO-GO"
    assert any("本地组须原样不改" in item for item in result["errors"])


def test_audit_summary_claim_does_not_override_rows():
    report = _synthetic_report()
    report["observations"]["groups"]["fifo_local"]["rows"][0]["verdict"] = "fail"
    result = judge.audit(report, _synthetic_manifest())
    assert result["decision"] == "NO-GO"
    assert "pass" not in result["pending"]


def _fake_product():
    placeholder = judge.DISPLAY_PLACEHOLDER
    return {
        "fifo_local": {"authored": "LF" * 60, "fragment": "LF" * 60, "helper": ""},
        "fifo_shared": {
            "authored": "SF" * 30 + placeholder,
            "fragment": ("SF" * 30 + placeholder).replace(placeholder, "HELPER()"),
            "helper": "HELPER()",
        },
        "stack_local": {"authored": "LS" * 60, "fragment": "LS" * 60, "helper": ""},
        "stack_shared": {
            "authored": "SS" * 30 + placeholder,
            "fragment": ("SS" * 30 + placeholder).replace(placeholder, "HELPER()"),
            "helper": "HELPER()",
        },
    }


def _manifest_from_product(product):
    groups = {}
    for group in judge.GROUPS:
        value = product[group]
        authored, fragment, helper = value["authored"], value["fragment"], value["helper"]
        assembled = fragment
        groups[group] = {
            "version": "r3.v1/" + group,
            "authored": judge.layer_meta(authored),
            "helper": judge.layer_meta(helper),
            "fragment": judge.layer_meta(fragment),
            "assembled": judge.layer_meta(assembled),
        }
    return {"schema": "r3.v1", "baseline": judge.BASELINE, "groups": groups}


def _entry_setup(monkeypatch, tmp_path, *, product=None, build_error=None, manifest=None,
                 manifest_raw=None, write_manifest=True, evaluate_error=None,
                 stack_error=None, out_exists=False, controls_override=None):
    import test_r3_compare as entry
    product_value = _fake_product() if product is None else product
    if manifest is None:
        manifest = _manifest_from_product(product_value)
    reply = tmp_path / "reply.json"
    reply.write_text(json.dumps({"html": "synthetic r3 source"}), encoding="utf-8")
    manifest_path = tmp_path / "manifest.json"
    if write_manifest:
        manifest_path.write_text(
            manifest_raw if manifest_raw is not None else json.dumps(manifest, ensure_ascii=False),
            encoding="utf-8",
        )
    out = tmp_path / "out"
    if out_exists:
        out.mkdir(parents=True)
        (out / "marker.txt").write_text("keep", encoding="utf-8")
    view_module = types.ModuleType("r3_view")

    def fake_build(raw):
        if build_error is not None:
            raise build_error
        return copy.deepcopy(product_value)

    view_module.build = fake_build
    monkeypatch.setitem(sys.modules, "r3_view", view_module)
    if controls_override is None:
        local = product_value.get("fifo_local") if isinstance(product_value, dict) else None
        controls_override = local.get("authored") if isinstance(local, dict) else ""
    r1_view_module = types.ModuleType("r1_view")
    r1_view_module.build = lambda raw: {"controls": controls_override}
    monkeypatch.setitem(sys.modules, "r1_view", r1_view_module)
    fifo_rows = _fifo_rows()
    stack_rows = _stack_rows()
    calls = {"evaluate": 0, "evaluate_stack": 0}

    def fake_evaluate(fragment, ids):
        calls["evaluate"] += 1
        if evaluate_error is not None:
            raise evaluate_error
        return copy.deepcopy(fifo_rows)

    def fake_evaluate_stack(fragment, ids):
        calls["evaluate_stack"] += 1
        if stack_error is not None:
            raise stack_error
        return copy.deepcopy(stack_rows)

    monkeypatch.setattr(r1_judge, "evaluate", fake_evaluate)
    monkeypatch.setattr(judge, "evaluate_stack", fake_evaluate_stack)
    monkeypatch.setenv("R3_COMPARE", "1")
    monkeypatch.setenv("R3_SOURCE", str(reply))
    monkeypatch.setenv("R3_OUT", str(out))
    monkeypatch.setenv(
        "R3_MANIFEST",
        str(manifest_path) if write_manifest else str(tmp_path / "missing-manifest.json"),
    )
    return {
        "entry": entry,
        "product": product_value,
        "manifest": manifest,
        "out": out,
        "reply": reply,
        "manifest_path": manifest_path,
        "calls": calls,
    }


def test_r3_compare_entry_full_valid_writes_reports_and_decision(monkeypatch, tmp_path, capsys):
    env = _entry_setup(monkeypatch, tmp_path)
    result = env["entry"].run_compare()
    assert result["decision"] == "GO", (result["errors"], result["pending"])
    assert result["counts"] == {"pass": 184}
    assert env["calls"]["evaluate"] == 2 and env["calls"]["evaluate_stack"] == 2
    out = env["out"]
    for name in ("summary.json", "observations.json", "verdicts.jsonl", "manual_checklist.json", "decision.json"):
        assert (out / name).is_file(), name
    lines = (out / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 184
    decision = json.loads((out / "decision.json").read_text(encoding="utf-8"))
    assert decision == result
    observations = json.loads((out / "observations.json").read_text(encoding="utf-8"))
    assert set(observations["groups"]) == set(judge.GROUPS)
    for group in judge.GROUPS:
        assert observations["groups"][group]["layers"]["helper"]
        assert len(observations["groups"][group]["rows"]) == (56 if group.startswith("fifo") else 36)
    assert '"decision": "GO"' in capsys.readouterr().out


def test_r3_compare_pytest_test_function_returns_none(monkeypatch, tmp_path):
    env = _entry_setup(monkeypatch, tmp_path)
    assert env["entry"].test_r3_compare_groups() is None
    decision = json.loads((env["out"] / "decision.json").read_text(encoding="utf-8"))
    assert decision["decision"] == "GO"


def test_r3_compare_entry_wrong_hash_is_no_go(monkeypatch, tmp_path):
    product = _fake_product()
    manifest = _manifest_from_product(product)
    manifest["groups"]["stack_shared"]["assembled"]["sha256"] = "0" * 64
    env = _entry_setup(monkeypatch, tmp_path, product=product, manifest=manifest)
    result = env["entry"].run_compare()
    assert result["decision"] == "NO-GO"
    assert any("制品摘要冲突" in item for item in result["errors"])


def test_r3_compare_entry_missing_manifest_is_pending(monkeypatch, tmp_path):
    env = _entry_setup(monkeypatch, tmp_path, write_manifest=False)
    result = env["entry"].run_compare()
    assert result["decision"] == "待核"
    assert any("R3_MANIFEST" in item or "冻结清单" in item for item in result["pending"])
    assert (env["out"] / "decision.json").is_file()


def test_r3_compare_entry_rejects_extra_rewrite(monkeypatch, tmp_path):
    product = _fake_product()
    product["fifo_shared"]["fragment"] += "<span>extra</span>"
    manifest = _manifest_from_product(product)
    env = _entry_setup(monkeypatch, tmp_path, product=product, manifest=manifest)
    result = env["entry"].run_compare()
    assert result["decision"] == "NO-GO"
    assert any("单一占位" in item or "注入改写" in item for item in result["errors"])


def test_r3_compare_entry_rejects_modified_local(monkeypatch, tmp_path):
    product = _fake_product()
    product["stack_local"]["fragment"] = product["stack_local"]["authored"] + "<!--x-->"
    manifest = _manifest_from_product(product)
    env = _entry_setup(monkeypatch, tmp_path, product=product, manifest=manifest)
    result = env["entry"].run_compare()
    assert result["decision"] == "NO-GO"
    assert any("本地组" in item for item in result["errors"])


def test_r3_compare_entry_rejects_fifo_local_not_controls(monkeypatch, tmp_path):
    product = _fake_product()
    product["fifo_local"]["authored"] += "x"
    product["fifo_local"]["fragment"] += "x"
    manifest = _manifest_from_product(product)
    env = _entry_setup(
        monkeypatch, tmp_path, product=product, manifest=manifest,
        controls_override="different-controls",
    )
    result = env["entry"].run_compare()
    assert result["decision"] == "NO-GO"
    assert any("controls" in item or "冻结原片段" in item for item in result["errors"])


def test_r3_compare_entry_rejects_shared_helper_mismatch(monkeypatch, tmp_path):
    product = _fake_product()
    product["stack_shared"]["helper"] = "OTHER()"
    product["stack_shared"]["fragment"] = product["stack_shared"]["authored"].replace(
        judge.DISPLAY_PLACEHOLDER, "OTHER()"
    )
    manifest = _manifest_from_product(product)
    env = _entry_setup(monkeypatch, tmp_path, product=product, manifest=manifest)
    result = env["entry"].run_compare()
    assert result["decision"] == "NO-GO"
    assert any("helper 不同字节" in item for item in result["errors"])


def test_r3_compare_entry_existing_output_rejected(monkeypatch, tmp_path):
    env = _entry_setup(monkeypatch, tmp_path, out_exists=True)
    with pytest.raises(FileExistsError):
        env["entry"].run_compare()
    assert (env["out"] / "marker.txt").read_text(encoding="utf-8") == "keep"
    assert not (env["out"] / "decision.json").exists()


def test_r3_compare_entry_evaluate_exception_writes_pending_and_raises(monkeypatch, tmp_path):
    env = _entry_setup(monkeypatch, tmp_path, evaluate_error=RuntimeError("模拟判据异常"))
    with pytest.raises(RuntimeError):
        env["entry"].run_compare()
    decision = json.loads((env["out"] / "decision.json").read_text(encoding="utf-8"))
    assert decision["execution"] == "failed"
    assert decision["decision"] == "待核"
    summary = json.loads((env["out"] / "summary.json").read_text(encoding="utf-8"))
    assert summary["execution"] == "failed"
    assert any("判据异常" in item or "模拟判据异常" in item for item in decision["pending"])


def test_r3_compare_entry_build_exception_writes_decision_and_raises(monkeypatch, tmp_path):
    env = _entry_setup(monkeypatch, tmp_path, build_error=ValueError("模拟构建异常"))
    with pytest.raises(ValueError):
        env["entry"].run_compare()
    decision = json.loads((env["out"] / "decision.json").read_text(encoding="utf-8"))
    assert decision["execution"] == "failed"
    assert decision["decision"] == "待核"
    summary = json.loads((env["out"] / "summary.json").read_text(encoding="utf-8"))
    assert summary["execution"] == "failed"
    assert all(summary["groups"][group]["rows"] == 0 for group in judge.GROUPS)


def test_r3_compare_source_decoding():
    import test_r3_compare as entry
    nested = json.dumps(json.dumps({"html": "<p>x</p>"}))
    assert entry._decode_source(nested) == "<p>x</p>"
    assert entry._decode_source('{"html": "<b>y</b>"}') == "<b>y</b>"
    for bad in ("", "not-json", "[1,2]"):
        with pytest.raises(ValueError):
            entry._decode_source(bad)


def test_r3_compare_entry_disabled_skip_and_bad_source(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    script = backend / "tests" / "test_r3_compare.py"
    env = dict(os.environ)
    env["R3_COMPARE"] = "0"
    env["R3_OUT"] = str(tmp_path / "out-disabled")
    proc = subprocess.run(
        [sys.executable, "-B", str(script)], cwd=str(backend), env=env,
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode != 0
    assert "仅 R3_COMPARE=1 时启用" in proc.stdout + proc.stderr
    assert not (tmp_path / "out-disabled").exists()
    env2 = dict(os.environ)
    env2["R3_COMPARE"] = "1"
    env2["R3_SOURCE"] = "not-json"
    env2["R3_MANIFEST"] = str(tmp_path / "no.json")
    env2["R3_OUT"] = str(tmp_path / "out-bad")
    proc2 = subprocess.run(
        [sys.executable, "-B", str(script)], cwd=str(backend), env=env2,
        capture_output=True, text=True, timeout=60,
    )
    assert proc2.returncode != 0
    assert "R3_SOURCE" in proc2.stdout + proc2.stderr
    assert not (tmp_path / "out-bad").exists()
    env3 = dict(os.environ)
    env3["R3_COMPARE"] = "0"
    env3["R3_OUT"] = str(tmp_path / "out-skip")
    proc3 = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q",
         "tests/test_r3_compare.py", "-rs"],
        cwd=str(backend), env=env3, capture_output=True, text=True, timeout=120,
    )
    assert proc3.returncode == 0
    assert "skipped" in proc3.stdout
    assert not (tmp_path / "out-skip").exists()
