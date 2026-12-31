"""R3 独立判据自测：先冻结栈题手算真值，不依赖展示实现或隔离浏览器。"""
from __future__ import annotations

import json

import pytest

import r3_judge as judge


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
    assert [key for key, _ in judge.stack_points(specs["ABCUP"], 360)] == [
        "ABCUP|360|0|initial",
        "ABCUP|360|1|click",
        "ABCUP|360|2|click",
        "ABCUP|360|3|click",
        "ABCUP|360|3|restore",
        "ABCUP|360|4|click",
        "ABCUP|360|5|click",
    ]
    assert [key for key, _ in judge.stack_points(specs["ABPUCP"], 390)] == [
        "ABPUCP|390|0|initial",
        "ABPUCP|390|1|click",
        "ABPUCP|390|2|click",
        "ABPUCP|390|3|click",
        "ABPUCP|390|3|restore",
        "ABPUCP|390|4|click",
        "ABPUCP|390|5|click",
        "ABPUCP|390|6|click",
    ]
    assert [key for key, _ in judge.stack_points(specs["BCUP"], 768)] == [
        "BCUP|768|0|initial",
        "BCUP|768|1|click",
        "BCUP|768|2|click",
        "BCUP|768|2|restore",
        "BCUP|768|3|click",
        "BCUP|768|4|click",
    ]
    assert [key for key, _ in judge.stack_points(specs["P"], 960)] == [
        "P|960|0|initial",
        "P|960|1|click",
    ]
    for spec in specs.values():
        for width in judge.WIDTHS:
            keys = [key for key, _ in judge.stack_points(spec, width)]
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
