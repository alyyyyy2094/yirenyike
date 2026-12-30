"""R1-J 原题冻结测试：先手算 FIFO，不接触候选、V 源码、回执或历史答案。"""
import r1_judge as judge


HAND_MAIN = {
    "N": (1, ["D"], False),
    "NN": (2, ["D", "E"], False),
    "NNN": (3, ["E"], False),
    "NNNN": (4, ["E", "F"], False),
    "NNNNN": (5, ["F"], True),
    "NNNB": (2, ["D", "E"], False),
    "NF": (5, ["F"], True),
    "FB": (4, ["E", "F"], False),
    "NNZ": (0, [], False),
}


def test_independent_fifo_states_match_hand_calculation():
    assert judge.STATE_TABLE == (
        (),
        ("D",),
        ("D", "E"),
        ("E",),
        ("E", "F"),
        ("F",),
    )
    assert judge.STEP_ACTIONS == {
        1: ("enqueue", "D"),
        2: ("enqueue", "E"),
        3: ("dequeue", "D"),
        4: ("enqueue", "F"),
        5: ("dequeue", "E"),
    }


def test_main_paths_match_hand_calculation():
    assert judge.MAIN_PATHS == (
        "N", "NN", "NNN", "NNNN", "NNNNN", "NNNB", "NF", "FB", "NNZ",
    )
    for path, (index, queue, done) in HAND_MAIN.items():
        states = judge.simulate_path(path)
        assert states[-1] == {"index": index, "queue": queue, "done": done}, path


def test_prefix_restore_and_continuation_hand_calculation():
    assert judge.simulate_path("NNNBN")[-1] == {"index": 3, "queue": ["E"], "done": False}
    assert judge.simulate_path("NNZN")[-1] == {"index": 1, "queue": ["D"], "done": False}
    assert judge.simulate_path("F")[-1] == {"index": 5, "queue": ["F"], "done": True}
    assert judge.simulate_path("NN")[-1] == {"index": 2, "queue": ["D", "E"], "done": False}
    for name, path, kind, restore_after in judge.ALL_SPECS:
        if kind == "main":
            assert restore_after == (2 if len(path) >= 3 else None)


def test_main_table_has_36_unique_combinations_and_four_widths():
    combos = {
        (path, width)
        for name, path, kind, _ in judge.ALL_SPECS
        if kind == "main"
        for width in judge.WIDTHS
    }
    assert judge.WIDTHS == (360, 390, 768, 960)
    assert len(combos) == 36
    assert len({path for path, _ in combos}) == 9
