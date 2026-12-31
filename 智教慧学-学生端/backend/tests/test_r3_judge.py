"""R3 独立判据自测：先冻结栈题手算真值，不依赖展示实现或隔离浏览器。"""
from __future__ import annotations

import json
import os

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
    stale_full = judge._stack_text_findings("栈：AB\n压入 B\n栈满", ab_state, None)
    assert any("残留旧拒绝提示" in reason for _, reason, _ in stale_full)
    stale_empty = judge._stack_text_findings("栈：空\n空栈\n栈空", initial, None)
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
