import copy

import pytest

from app.services.visual_shared_resize import (
    ERR_CAPACITY,
    ERR_CELLS,
    ERR_ELEMENT,
    ERR_GAP,
    ERR_HOLE,
    ERR_KEYS,
    ERR_POINTER,
    ERR_SNAPSHOT,
    MAX_ABS_INT,
    resize_shared,
)

ERROR_CODES = {
    ERR_CAPACITY,
    ERR_CELLS,
    ERR_ELEMENT,
    ERR_GAP,
    ERR_HOLE,
    ERR_KEYS,
    ERR_POINTER,
    ERR_SNAPSHOT,
}


def make_snapshot(left, right, capacity):
    cells = [None] * capacity
    for index, value in enumerate(left):
        cells[index] = value
    for index, value in enumerate(right):
        cells[capacity - 1 - index] = value
    return {
        "cells": cells,
        "left_top": len(left) - 1,
        "right_top": capacity - len(right),
    }


def assert_valid_element(value):
    if type(value) is str:
        assert 1 <= len(value) <= 128
    else:
        assert type(value) is int
        assert -MAX_ABS_INT <= value <= MAX_ABS_INT


def assert_valid_snapshot(snapshot):
    assert set(snapshot.keys()) == {"cells", "left_top", "right_top"}
    cells = snapshot["cells"]
    capacity = len(cells)
    assert type(cells) is list
    left_top = snapshot["left_top"]
    right_top = snapshot["right_top"]
    assert type(left_top) is int and type(right_top) is int
    assert -1 <= left_top < right_top <= capacity
    for index in range(0, left_top + 1):
        assert_valid_element(cells[index])
    for index in range(left_top + 1, right_top):
        assert cells[index] is None
    for index in range(right_top, capacity):
        assert_valid_element(cells[index])


def pop_all_left(snapshot):
    cells = list(snapshot["cells"])
    left_top = snapshot["left_top"]
    popped = []
    while left_top >= 0:
        popped.append(cells[left_top])
        left_top -= 1
    return popped


def pop_all_right(snapshot):
    cells = list(snapshot["cells"])
    right_top = snapshot["right_top"]
    capacity = len(cells)
    popped = []
    while right_top < capacity:
        popped.append(cells[right_top])
        right_top += 1
    return popped


def drain_interleaved(snapshot):
    cells = list(snapshot["cells"])
    capacity = len(cells)
    left_top = snapshot["left_top"]
    right_top = snapshot["right_top"]
    events = []
    turn = 0
    while left_top >= 0 or right_top < capacity:
        if turn % 2 == 0 and left_top >= 0:
            events.append(("left", cells[left_top]))
            left_top -= 1
        elif right_top < capacity:
            events.append(("right", cells[right_top]))
            right_top += 1
        elif left_top >= 0:
            events.append(("left", cells[left_top]))
            left_top -= 1
        turn += 1
    return events


def test_double_empty_equal_expand_and_shrink():
    snapshot = make_snapshot([], [], 3)
    assert snapshot == {"cells": [None, None, None], "left_top": -1, "right_top": 3}
    original = copy.deepcopy(snapshot)

    expanded = resize_shared(snapshot, 5)
    assert expanded == {
        "status": "ready",
        "required": 0,
        "snapshot": {"cells": [None] * 5, "left_top": -1, "right_top": 5},
    }
    equal = resize_shared(snapshot, 3)
    assert equal["status"] == "ready"
    assert equal["required"] == 0
    assert equal["snapshot"] == snapshot
    assert equal["snapshot"] is not snapshot
    assert equal["snapshot"]["cells"] is not snapshot["cells"]

    shrunk = resize_shared(snapshot, 1)
    assert shrunk == {
        "status": "ready",
        "required": 0,
        "snapshot": {"cells": [None], "left_top": -1, "right_top": 1},
    }
    assert snapshot == original


def test_single_side_full_left_and_right():
    left_full = make_snapshot([1, 2, 3], [], 3)
    assert left_full == {"cells": [1, 2, 3], "left_top": 2, "right_top": 3}
    expanded = resize_shared(left_full, 5)
    assert expanded == {
        "status": "ready",
        "required": 3,
        "snapshot": {"cells": [1, 2, 3, None, None], "left_top": 2, "right_top": 5},
    }
    assert resize_shared(left_full, 3)["snapshot"] == left_full
    insufficient = resize_shared(left_full, 2)
    assert insufficient == {
        "status": "needs_choice",
        "required": 3,
        "snapshot": left_full,
    }
    assert insufficient["snapshot"] is not left_full
    assert insufficient["snapshot"]["cells"] is not left_full["cells"]

    right_full = make_snapshot([], [1, 2, 3], 3)
    assert right_full == {"cells": [3, 2, 1], "left_top": -1, "right_top": 0}
    expanded_right = resize_shared(right_full, 5)
    assert expanded_right == {
        "status": "ready",
        "required": 3,
        "snapshot": {"cells": [None, None, 3, 2, 1], "left_top": -1, "right_top": 2},
    }
    assert resize_shared(right_full, 2)["status"] == "needs_choice"
    assert resize_shared(right_full, 3)["snapshot"] == right_full


def test_both_sides_full_and_shrink_to_occupied_capacity():
    both_full = make_snapshot([1, 2], [3, 4], 4)
    assert both_full == {"cells": [1, 2, 4, 3], "left_top": 1, "right_top": 2}
    assert resize_shared(both_full, 4)["snapshot"] == both_full
    assert resize_shared(both_full, 6) == {
        "status": "ready",
        "required": 4,
        "snapshot": {
            "cells": [1, 2, None, None, 4, 3],
            "left_top": 1,
            "right_top": 4,
        },
    }
    blocked = resize_shared(both_full, 3)
    assert blocked["status"] == "needs_choice"
    assert blocked["required"] == 4
    assert blocked["snapshot"] == both_full

    gapped = make_snapshot(["a"], ["b"], 5)
    assert gapped == {
        "cells": ["a", None, None, None, "b"],
        "left_top": 0,
        "right_top": 4,
    }
    exact = resize_shared(gapped, 2)
    assert exact == {
        "status": "ready",
        "required": 2,
        "snapshot": {"cells": ["a", "b"], "left_top": 0, "right_top": 1},
    }
    assert resize_shared(gapped, 1)["status"] == "needs_choice"


def test_right_side_moves_with_capacity():
    snapshot = make_snapshot([10, 20], [30, 40], 6)
    assert snapshot == {
        "cells": [10, 20, None, None, 40, 30],
        "left_top": 1,
        "right_top": 4,
    }
    expanded = resize_shared(snapshot, 9)
    assert expanded["snapshot"] == {
        "cells": [10, 20, None, None, None, None, None, 40, 30],
        "left_top": 1,
        "right_top": 7,
    }
    shrunk = resize_shared(snapshot, 4)
    assert shrunk["snapshot"] == {
        "cells": [10, 20, 40, 30],
        "left_top": 1,
        "right_top": 2,
    }
    assert pop_all_right(snapshot) == pop_all_right(expanded["snapshot"]) == [40, 30]
    assert pop_all_right(shrunk["snapshot"]) == [40, 30]
    assert pop_all_left(snapshot) == pop_all_left(shrunk["snapshot"]) == [20, 10]


def test_duplicates_and_safe_element_boundaries():
    values = [1, 1, "1", "x", "x", -1, MAX_ABS_INT, -MAX_ABS_INT, "字" * 128]
    left = values[:3]
    right = values[3:]
    capacity = len(values)
    snapshot = make_snapshot(left, right, capacity)
    for target in (capacity, capacity + 2):
        result = resize_shared(snapshot, target)
        assert result["status"] == "ready"
        assert result["required"] == capacity
        assert_valid_snapshot(result["snapshot"])
        assert pop_all_left(result["snapshot"]) == list(reversed(left))
        assert pop_all_right(result["snapshot"]) == list(reversed(right))
    assert resize_shared(snapshot, capacity - 1)["status"] == "needs_choice"


@pytest.mark.parametrize(
    "snapshot",
    [
        None,
        [],
        "snapshot",
        1,
        {"cells": [None], "left_top": -1},
        {"cells": [None], "left_top": -1, "right_top": 1, "extra": 0},
        {"cells": [None], "left_top": -1, "right_top": 1, 1: 2},
        {"cells": (None,), "left_top": -1, "right_top": 1},
        {"cells": "x", "left_top": -1, "right_top": 1},
        {"cells": [], "left_top": -1, "right_top": 0},
        {"cells": [None] * 4097, "left_top": -1, "right_top": 4097},
        {"cells": [None], "left_top": True, "right_top": 1},
        {"cells": [None], "left_top": -1, "right_top": False},
        {"cells": [None], "left_top": -1.0, "right_top": 1},
        {"cells": [None], "left_top": "-1", "right_top": 1},
        {"cells": [None], "left_top": -2, "right_top": 1},
        {"cells": [None], "left_top": 1, "right_top": 1},
        {"cells": [None], "left_top": -1, "right_top": -1},
        {"cells": [None], "left_top": -1, "right_top": 2},
        {"cells": [1, None], "left_top": 1, "right_top": 2},
        {"cells": [1, 2], "left_top": 1, "right_top": 1},
        {"cells": [1, 2, 3], "left_top": 2, "right_top": 2},
        {"cells": [1, None, None], "left_top": 1, "right_top": 3},
        {"cells": [None, None, 2], "left_top": -1, "right_top": 1},
        {"cells": [1, 2, None, 4], "left_top": 0, "right_top": 3},
        {"cells": [1, 2, None, 4], "left_top": -1, "right_top": 3},
        {"cells": [True], "left_top": 0, "right_top": 1},
        {"cells": [False], "left_top": -1, "right_top": 0},
        {"cells": [1.5], "left_top": 0, "right_top": 1},
        {"cells": [[]], "left_top": 0, "right_top": 1},
        {"cells": [{}], "left_top": -1, "right_top": 0},
        {"cells": [""], "left_top": 0, "right_top": 1},
        {"cells": ["x" * 129], "left_top": -1, "right_top": 0},
        {"cells": [MAX_ABS_INT + 1], "left_top": 0, "right_top": 1},
        {"cells": [-MAX_ABS_INT - 1], "left_top": -1, "right_top": 0},
        {"cells": [None], "left_top": 0, "right_top": 1},
        {"cells": [None], "left_top": -1, "right_top": 0},
    ],
)
def test_invalid_snapshots_raise_fixed_value_error(snapshot):
    with pytest.raises(ValueError) as caught:
        resize_shared(snapshot, 2)
    assert str(caught.value) in ERROR_CODES


@pytest.mark.parametrize(
    "capacity",
    [0, -1, 4097, True, False, 1.0, "3", None, "4096"],
)
def test_invalid_new_capacity_raises_fixed_value_error(capacity):
    snapshot = make_snapshot([1], [], 2)
    with pytest.raises(ValueError) as caught:
        resize_shared(snapshot, capacity)
    assert str(caught.value) == ERR_CAPACITY


def test_error_codes_do_not_echo_input_data():
    secret = "学生私密共享栈内容"
    snapshot = {
        "cells": [secret, 1.5],
        "left_top": 1,
        "right_top": 2,
    }
    with pytest.raises(ValueError) as caught:
        resize_shared(snapshot, 2)
    assert str(caught.value) in ERROR_CODES
    assert secret not in str(caught.value)
    assert "1.5" not in str(caught.value)

    bad_key_snapshot = {secret: None, "cells": [None], "left_top": -1}
    with pytest.raises(ValueError) as caught_key:
        resize_shared(bad_key_snapshot, 1)
    assert str(caught_key.value) in ERROR_CODES
    assert secret not in str(caught_key.value)

    bad_capacity_secret = "私密容量"
    with pytest.raises(ValueError) as caught_capacity:
        resize_shared(make_snapshot([], [], 1), bad_capacity_secret)
    assert str(caught_capacity.value) == ERR_CAPACITY
    assert bad_capacity_secret not in str(caught_capacity.value)


def test_capacity_boundary_4096_allowed():
    snapshot = make_snapshot(["node"], ["tail"], 4096)
    result = resize_shared(snapshot, 4096)
    assert result["status"] == "ready"
    assert result["required"] == 2
    assert_valid_snapshot(result["snapshot"])
    assert result["snapshot"]["left_top"] == 0
    assert result["snapshot"]["right_top"] == 4095


def test_alias_isolation_and_input_preservation():
    snapshot = make_snapshot([1, 2], [3], 5)
    before = copy.deepcopy(snapshot)

    first = resize_shared(snapshot, 5)
    second = resize_shared(snapshot, 5)
    expanded = resize_shared(snapshot, 8)
    blocked = resize_shared(snapshot, 2)

    assert snapshot == before
    for result in (first, second, expanded, blocked):
        assert result["snapshot"] is not snapshot
        assert result["snapshot"]["cells"] is not snapshot["cells"]
    assert first["snapshot"] is not second["snapshot"]
    assert first["snapshot"]["cells"] is not second["snapshot"]["cells"]
    assert expanded["snapshot"] is not first["snapshot"]
    assert blocked["snapshot"] == before
    assert expanded["snapshot"]["cells"] == [1, 2] + [None] * 5 + [3]

    first["snapshot"]["cells"][0] = "changed"
    first["snapshot"]["left_top"] = 99
    second["snapshot"]["cells"].append("extra")
    blocked["snapshot"]["cells"][0] = "changed"
    expanded["snapshot"]["cells"][0] = "changed"
    assert snapshot == before
    assert second["snapshot"]["cells"] == before["cells"] + ["extra"]
    assert blocked["snapshot"]["cells"] == ["changed", 2, None, None, 3]
    assert expanded["snapshot"]["cells"] == ["changed", 2] + [None] * 5 + [3]


def test_exhaustive_small_capacity_pop_equivalence_and_reversible():
    for capacity in range(1, 6):
        for left_count in range(capacity + 1):
            for right_count in range(capacity - left_count + 1):
                left = [f"L{i}" for i in range(left_count)]
                right = [-(i + 1) for i in range(right_count)]
                snapshot = make_snapshot(left, right, capacity)
                assert_valid_snapshot(snapshot)
                required = left_count + right_count
                before = copy.deepcopy(snapshot)

                for target in range(1, capacity + 4):
                    result = resize_shared(snapshot, target)
                    assert snapshot == before
                    assert set(result.keys()) == {"status", "required", "snapshot"}
                    assert result["required"] == required
                    assert result["snapshot"] is not snapshot
                    assert result["snapshot"]["cells"] is not snapshot["cells"]

                    if required > target:
                        assert result["status"] == "needs_choice"
                        assert result["snapshot"] == snapshot
                        continue

                    assert result["status"] == "ready"
                    resized = result["snapshot"]
                    assert_valid_snapshot(resized)
                    assert len(resized["cells"]) == target
                    assert resized["left_top"] == left_count - 1
                    assert resized["right_top"] == target - right_count
                    assert pop_all_left(resized) == pop_all_left(snapshot)
                    assert pop_all_right(resized) == pop_all_right(snapshot)
                    assert drain_interleaved(resized) == drain_interleaved(snapshot)
                    assert pop_all_left(resized) == list(reversed(left))
                    assert pop_all_right(resized) == list(reversed(right))

                    restored = resize_shared(resized, capacity)
                    assert restored["status"] == "ready"
                    assert restored["required"] == required
                    assert restored["snapshot"] == snapshot
                    assert restored["snapshot"] is not resized

                    for other in range(1, capacity + 4):
                        expected = resize_shared(snapshot, other)
                        actual = resize_shared(resized, other)
                        assert actual["status"] == expected["status"]
                        assert actual["required"] == expected["required"]
                        if expected["status"] == "needs_choice":
                            assert actual["snapshot"] == resized
                            assert expected["snapshot"] == snapshot
                        else:
                            assert actual["snapshot"] == expected["snapshot"]
