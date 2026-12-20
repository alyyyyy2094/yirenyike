import copy

import pytest

from app.services.visual_shared_resize import MAX_ABS_INT
from app.services.visual_state_transfer import transfer_shared

OLD_NAMES = {"cells": "a", "left": "l", "right": "r", "accepted": "ok", "removed": "out"}
NEW_NAMES = {"cells": "slots", "left": "top1", "right": "top2", "accepted": "done", "removed": "popped"}
CONTROLS = {
    "input": "#v",
    "push_left": "#pl",
    "push_right": "#pr",
    "pop_left": "#ol",
    "pop_right": "#orr",
    "reset": "#reset",
}
INCOMPATIBLE = {"status": "incompatible", "required": None, "snapshot": None}


def mapping(names, capacity, controls=None):
    spec = {"capacity": capacity}
    spec.update(CONTROLS if controls is None else controls)
    spec.update(names)
    return spec


def artifact(names, capacity, *, schema="shared.stack.v1", runtime_version="2", controls=None, extra=None):
    art = {
        "state_schema": schema,
        "runtime_version": runtime_version,
        "shared_stack": mapping(names, capacity, controls),
        "html": "<div>private</div>",
        "revision": 5,
        "last_seq": 9,
        "account": "synthetic-student",
    }
    if extra:
        art.update(extra)
    return art


def snapshot(names, left, right, capacity, accepted=True, removed=None):
    cells = [None] * capacity
    for index, value in enumerate(left):
        cells[index] = value
    for index, value in enumerate(right):
        cells[capacity - 1 - index] = value
    return {
        names["cells"]: cells,
        names["left"]: len(left) - 1,
        names["right"]: capacity - len(right),
        names["accepted"]: accepted,
        names["removed"]: removed,
    }


def pop_all_left(state, names):
    cells = state[names["cells"]]
    top = state[names["left"]]
    popped = []
    while top >= 0:
        popped.append(cells[top])
        top -= 1
    return popped


def pop_all_right(state, names):
    cells = state[names["cells"]]
    top = state[names["right"]]
    popped = []
    while top < len(cells):
        popped.append(cells[top])
        top += 1
    return popped


def assert_context_preserved(old, new, snap, before):
    assert old == before[0]
    assert new == before[1]
    assert snap == before[2]


def test_rename_fields_same_capacity():
    old = artifact(OLD_NAMES, 5)
    new = artifact(NEW_NAMES, 5)
    snap = snapshot(OLD_NAMES, [1, 2], [9], 5)
    before = (copy.deepcopy(old), copy.deepcopy(new), copy.deepcopy(snap))

    result = transfer_shared(old, new, snap)

    assert result == {
        "status": "ready",
        "required": 3,
        "snapshot": {
            NEW_NAMES["cells"]: [1, 2, None, None, 9],
            NEW_NAMES["left"]: 1,
            NEW_NAMES["right"]: 4,
            NEW_NAMES["accepted"]: True,
            NEW_NAMES["removed"]: None,
        },
    }
    assert set(result) == {"status", "required", "snapshot"}
    assert set(result["snapshot"]) == set(NEW_NAMES.values())
    assert_context_preserved(old, new, snap, before)


def test_cross_swapped_keys_preserve_semantics():
    old_names = {
        "cells": "left",
        "left": "cells",
        "right": "removed",
        "accepted": "right",
        "removed": "accepted",
    }
    new_names = {
        "cells": "removed",
        "left": "right",
        "right": "cells",
        "accepted": "accepted",
        "removed": "left",
    }
    old = artifact(old_names, 5)
    new = artifact(new_names, 6)
    snap = snapshot(old_names, [7, 8], [5], 5, accepted=False, removed=None)
    before = (copy.deepcopy(old), copy.deepcopy(new), copy.deepcopy(snap))

    result = transfer_shared(old, new, snap)

    assert result == {
        "status": "ready",
        "required": 3,
        "snapshot": {
            new_names["cells"]: [7, 8, None, None, None, 5],
            new_names["left"]: 1,
            new_names["right"]: 5,
            new_names["accepted"]: False,
            new_names["removed"]: None,
        },
    }
    assert_context_preserved(old, new, snap, before)


def test_expand_shrink_and_right_side_movement():
    old = artifact(OLD_NAMES, 5)
    snap = snapshot(OLD_NAMES, [1, 2], [3, 4], 5)

    expanded = transfer_shared(old, artifact(NEW_NAMES, 8), snap)
    assert expanded == {
        "status": "ready",
        "required": 4,
        "snapshot": {
            NEW_NAMES["cells"]: [1, 2, None, None, None, None, 4, 3],
            NEW_NAMES["left"]: 1,
            NEW_NAMES["right"]: 6,
            NEW_NAMES["accepted"]: True,
            NEW_NAMES["removed"]: None,
        },
    }
    shrunk = transfer_shared(old, artifact(NEW_NAMES, 4), snap)
    assert shrunk["status"] == "ready"
    assert shrunk["required"] == 4
    assert shrunk["snapshot"] == {
        NEW_NAMES["cells"]: [1, 2, 4, 3],
        NEW_NAMES["left"]: 1,
        NEW_NAMES["right"]: 2,
        NEW_NAMES["accepted"]: True,
        NEW_NAMES["removed"]: None,
    }
    blocked = transfer_shared(old, artifact(NEW_NAMES, 3), snap)
    assert blocked == {"status": "needs_choice", "required": 4, "snapshot": None}

    right_only = snapshot(OLD_NAMES, [], [10, 20], 6)
    right_expanded = transfer_shared(artifact(OLD_NAMES, 6), artifact(NEW_NAMES, 9), right_only)
    assert right_expanded["snapshot"][NEW_NAMES["cells"]] == [None] * 7 + [20, 10]
    assert right_expanded["snapshot"][NEW_NAMES["left"]] == -1
    assert right_expanded["snapshot"][NEW_NAMES["right"]] == 7
    assert pop_all_right(right_expanded["snapshot"], NEW_NAMES) == pop_all_right(right_only, OLD_NAMES)

    right_shrunk = transfer_shared(artifact(OLD_NAMES, 6), artifact(NEW_NAMES, 2), right_only)
    assert right_shrunk["snapshot"][NEW_NAMES["cells"]] == [20, 10]
    assert right_shrunk["snapshot"][NEW_NAMES["left"]] == -1
    assert right_shrunk["snapshot"][NEW_NAMES["right"]] == 0
    assert pop_all_right(right_shrunk["snapshot"], NEW_NAMES) == [20, 10]


def test_capacity_and_pointer_boundaries():
    empty_one = snapshot(OLD_NAMES, [], [], 1)
    expanded = transfer_shared(artifact(OLD_NAMES, 1), artifact(NEW_NAMES, 16), empty_one)
    assert expanded == {
        "status": "ready",
        "required": 0,
        "snapshot": {
            NEW_NAMES["cells"]: [None] * 16,
            NEW_NAMES["left"]: -1,
            NEW_NAMES["right"]: 16,
            NEW_NAMES["accepted"]: True,
            NEW_NAMES["removed"]: None,
        },
    }

    exact = snapshot(OLD_NAMES, [1], [2], 5)
    tight = transfer_shared(artifact(OLD_NAMES, 5), artifact(NEW_NAMES, 2), exact)
    assert tight["status"] == "ready"
    assert tight["required"] == 2
    assert tight["snapshot"][NEW_NAMES["cells"]] == [1, 2]
    assert tight["snapshot"][NEW_NAMES["left"]] == 0
    assert tight["snapshot"][NEW_NAMES["right"]] == 1
    assert transfer_shared(artifact(OLD_NAMES, 5), artifact(NEW_NAMES, 1), exact) == {
        "status": "needs_choice",
        "required": 2,
        "snapshot": None,
    }

    full16 = snapshot(OLD_NAMES, list(range(1, 9)), list(range(10, 18)), 16)
    same = transfer_shared(artifact(OLD_NAMES, 16), artifact(NEW_NAMES, 16), full16)
    assert same["status"] == "ready"
    assert same["required"] == 16
    assert same["snapshot"][NEW_NAMES["cells"]] == full16[OLD_NAMES["cells"]]
    assert same["snapshot"][NEW_NAMES["right"]] == 8
    assert transfer_shared(artifact(OLD_NAMES, 16), artifact(NEW_NAMES, 15), full16) == {
        "status": "needs_choice",
        "required": 16,
        "snapshot": None,
    }

    values = [0, -MAX_ABS_INT, MAX_ABS_INT, 1, 1, -7, 9]
    edge = snapshot(OLD_NAMES, values[:3], values[3:], 7)
    moved = transfer_shared(artifact(OLD_NAMES, 7), artifact(NEW_NAMES, 9), edge)
    assert moved["status"] == "ready"
    assert pop_all_left(moved["snapshot"], NEW_NAMES) == pop_all_left(edge, OLD_NAMES)
    assert pop_all_right(moved["snapshot"], NEW_NAMES) == pop_all_right(edge, OLD_NAMES)


@pytest.mark.parametrize("capacity", [1, 2, 5, 15, 16])
def test_all_capacities_round_trip_and_occupancy(capacity):
    left_count = min(1, capacity)
    right_count = min(1, capacity - left_count)
    left = [100 + i for i in range(left_count)]
    right = [-(i + 1) for i in range(right_count)]
    snap = snapshot(OLD_NAMES, left, right, capacity)
    required = left_count + right_count
    old = artifact(OLD_NAMES, capacity)

    for target in range(1, 17):
        result = transfer_shared(old, artifact(NEW_NAMES, target), snap)
        if required > target:
            assert result == {"status": "needs_choice", "required": required, "snapshot": None}
            continue
        assert result["status"] == "ready"
        assert result["required"] == required
        moved = result["snapshot"]
        assert set(moved) == set(NEW_NAMES.values())
        assert len(moved[NEW_NAMES["cells"]]) == target
        assert pop_all_left(moved, NEW_NAMES) == pop_all_left(snap, OLD_NAMES)
        assert pop_all_right(moved, NEW_NAMES) == pop_all_right(snap, OLD_NAMES)
        restored = transfer_shared(artifact(NEW_NAMES, target), old, moved)
        assert restored == {"status": "ready", "required": required, "snapshot": snap}


def test_reject_operation_preserves_flags_and_removed_value():
    old = artifact(OLD_NAMES, 4)
    new = artifact(NEW_NAMES, 6)

    rejected = snapshot(OLD_NAMES, [1], [2], 4, accepted=False, removed=None)
    result = transfer_shared(old, new, rejected)
    assert result["status"] == "ready"
    assert result["snapshot"][NEW_NAMES["accepted"]] is False
    assert result["snapshot"][NEW_NAMES["removed"]] is None

    popped = snapshot(OLD_NAMES, [1], [], 4, accepted=True, removed=MAX_ABS_INT)
    popped_result = transfer_shared(old, new, popped)
    assert popped_result["status"] == "ready"
    assert popped_result["snapshot"][NEW_NAMES["accepted"]] is True
    assert popped_result["snapshot"][NEW_NAMES["removed"]] == MAX_ABS_INT

    pushed = snapshot(OLD_NAMES, [1, 2], [], 4, accepted=True, removed=None)
    push_result = transfer_shared(old, new, pushed)
    assert push_result["snapshot"][NEW_NAMES["accepted"]] is True
    assert push_result["snapshot"][NEW_NAMES["removed"]] is None


@pytest.mark.parametrize(
    "accepted,removed",
    [
        (False, 0),
        (False, 1),
        (False, []),
        (False, False),
        (0, None),
        (1, None),
        ("true", None),
        (None, None),
        (True, True),
        (True, False),
        (True, 1.0),
        (True, "1"),
        (True, []),
        (True, {}),
        (True, MAX_ABS_INT + 1),
        (True, -MAX_ABS_INT - 1),
    ],
)
def test_invalid_accepted_and_removed_are_incompatible(accepted, removed):
    old = artifact(OLD_NAMES, 3)
    new = artifact(NEW_NAMES, 3)
    snap = snapshot(OLD_NAMES, [1], [], 3, accepted=accepted, removed=removed)
    before = (copy.deepcopy(old), copy.deepcopy(new), copy.deepcopy(snap))
    assert transfer_shared(old, new, snap) == INCOMPATIBLE
    assert_context_preserved(old, new, snap, before)


def test_cells_type_length_and_elements_are_strict():
    old = artifact(OLD_NAMES, 3)
    new = artifact(NEW_NAMES, 3)
    base = snapshot(OLD_NAMES, [1], [2], 3)

    def check(mutator):
        snap = copy.deepcopy(base)
        mutator(snap[OLD_NAMES["cells"]])
        before = (copy.deepcopy(old), copy.deepcopy(new), copy.deepcopy(snap))
        assert transfer_shared(old, new, snap) == INCOMPATIBLE
        assert_context_preserved(old, new, snap, before)

    for bad in (True, False, "1", 1.0, {}, [], MAX_ABS_INT + 1, -MAX_ABS_INT - 1):
        check(lambda cells, bad=bad: cells.__setitem__(1, bad))
    for replacement in (None, "1", [1, None], (1, None, 2), {1: None}, [1, None, 2, None], []):
        snap = copy.deepcopy(base)
        snap[OLD_NAMES["cells"]] = replacement
        assert transfer_shared(old, new, snap) == INCOMPATIBLE


def test_pointer_and_shape_errors_delegate_to_resize_validation():
    old = artifact(OLD_NAMES, 3)
    new = artifact(NEW_NAMES, 3)
    base = snapshot(OLD_NAMES, [1], [2], 3)

    for left_top, right_top in (
        (-2, 3),
        (0, 4),
        (1, 1),
        (2, 2),
        (-1, -1),
        (True, 3),
        (0, False),
        (0.0, 3),
        ("0", 3),
        (0, None),
    ):
        snap = copy.deepcopy(base)
        snap[OLD_NAMES["left"]] = left_top
        snap[OLD_NAMES["right"]] = right_top
        before = (copy.deepcopy(old), copy.deepcopy(new), copy.deepcopy(snap))
        assert transfer_shared(old, new, snap) == INCOMPATIBLE
        assert_context_preserved(old, new, snap, before)

    for cells in (
        [None, None, 2],
        [1, 2, 2],
        [1, None, None],
    ):
        snap = copy.deepcopy(base)
        snap[OLD_NAMES["cells"]] = cells
        assert transfer_shared(old, new, snap) == INCOMPATIBLE


def test_extra_missing_and_envelope_snapshots_are_incompatible():
    old = artifact(OLD_NAMES, 3)
    new = artifact(NEW_NAMES, 3)
    base = snapshot(OLD_NAMES, [1], [], 3)

    for extra_key in ("revision", "last_seq", "account", "html", "__proto__", 0, ""):
        snap = copy.deepcopy(base)
        snap[extra_key] = "leak" if isinstance(extra_key, str) else 1
        before = (copy.deepcopy(old), copy.deepcopy(new), copy.deepcopy(snap))
        assert transfer_shared(old, new, snap) == INCOMPATIBLE
        assert_context_preserved(old, new, snap, before)

    for field in OLD_NAMES:
        snap = copy.deepcopy(base)
        del snap[OLD_NAMES[field]]
        assert transfer_shared(old, new, snap) == INCOMPATIBLE

    envelope = {
        "schema": "shared.stack.v1",
        "revision": 2,
        "last_seq": 4,
        "snapshot": base,
    }
    for bad in (None, [], "snapshot", 1, envelope):
        assert transfer_shared(old, new, bad) == INCOMPATIBLE


@pytest.mark.parametrize("side", ["old", "new"])
def test_artifact_contract_mismatches_are_incompatible(side):
    snap = snapshot(OLD_NAMES, [1], [], 3)

    def pair(artifact_value):
        old = artifact(OLD_NAMES, 3)
        new = artifact(NEW_NAMES, 3)
        if side == "old":
            old = artifact_value(old)
        else:
            new = artifact_value(new)
        return old, new

    mutators = [
        lambda art: dict(art, state_schema="shared.stack.v2"),
        lambda art: dict(art, state_schema=None),
        lambda art: {k: v for k, v in art.items() if k != "state_schema"},
        lambda art: dict(art, runtime_version=2),
        lambda art: dict(art, runtime_version="1"),
        lambda art: dict(art, runtime_version="02"),
        lambda art: dict(art, runtime_version=None),
        lambda art: {k: v for k, v in art.items() if k != "runtime_version"},
        lambda art: {k: v for k, v in art.items() if k != "shared_stack"},
        lambda art: dict(art, shared_stack=None),
        lambda art: dict(art, shared_stack=[]),
        lambda art: None,
        lambda art: [],
        lambda art: {},
    ]
    for mutator in mutators:
        old, new = pair(mutator)
        before = (copy.deepcopy(old), copy.deepcopy(new), copy.deepcopy(snap))
        assert transfer_shared(old, new, snap) == INCOMPATIBLE
        assert_context_preserved(old, new, snap, before)


@pytest.mark.parametrize("side", ["old", "new"])
def test_mapping_capacity_and_state_names_are_validated(side):
    snap = snapshot(OLD_NAMES, [1], [], 3)

    def transfer_with(spec_mutator):
        old = artifact(OLD_NAMES, 3)
        new = artifact(NEW_NAMES, 3)
        target = old if side == "old" else new
        spec_mutator(target["shared_stack"])
        before = (copy.deepcopy(old), copy.deepcopy(new), copy.deepcopy(snap))
        assert transfer_shared(old, new, snap) == INCOMPATIBLE
        assert_context_preserved(old, new, snap, before)

    for capacity in (0, 17, -1, True, False, 1.0, "3", None):
        transfer_with(lambda spec, capacity=capacity: spec.__setitem__("capacity", capacity))

    for field in ("cells", "left", "right", "accepted", "removed"):
        transfer_with(lambda spec, field=field: spec.pop(field))
        for bad in ("", "1a", "a-b", "a b", "栈", "#a", "a" * 50, None, 1):
            transfer_with(lambda spec, field=field, bad=bad: spec.__setitem__(field, bad))

    transfer_with(lambda spec: spec.__setitem__("right", spec["left"]))
    transfer_with(lambda spec: spec.__setitem__("removed", spec["accepted"]))


def test_controls_are_not_part_of_state_transfer_validation():
    old = artifact(OLD_NAMES, 4, controls={})
    new = artifact(NEW_NAMES, 6, controls={"input": "bad", "reset": None})
    snap = snapshot(OLD_NAMES, [1], [2], 4)
    result = transfer_shared(old, new, snap)
    assert result["status"] == "ready"
    assert result["snapshot"][NEW_NAMES["cells"]] == [1, None, None, None, None, 2]
    assert result["snapshot"][NEW_NAMES["left"]] == 0
    assert result["snapshot"][NEW_NAMES["right"]] == 5

    old["shared_stack"]["extra"] = "ignored"
    assert transfer_shared(old, new, snap) == result


def test_no_envelope_or_artifact_metadata_is_carried():
    old = artifact(OLD_NAMES, 3, extra={"state": {"revision": 99}})
    new = artifact(NEW_NAMES, 4, extra={"state": {"last_seq": 12}, "account": "other"})
    snap = snapshot(OLD_NAMES, [1], [], 3)
    result = transfer_shared(old, new, snap)
    assert result["status"] == "ready"
    assert set(result["snapshot"]) == set(NEW_NAMES.values())
    serialized = repr(result["snapshot"])
    assert "private" not in serialized
    assert "revision" not in serialized
    assert "last_seq" not in serialized
    assert "synthetic-student" not in serialized


def test_alias_isolation_and_repeated_calls():
    old = artifact(OLD_NAMES, 5)
    new = artifact(NEW_NAMES, 7)
    snap = snapshot(OLD_NAMES, [1, 2], [3], 5)
    before = (copy.deepcopy(old), copy.deepcopy(new), copy.deepcopy(snap))

    first = transfer_shared(old, new, snap)
    second = transfer_shared(old, new, snap)

    assert first["snapshot"] is not snap
    assert first["snapshot"][NEW_NAMES["cells"]] is not snap[OLD_NAMES["cells"]]
    assert first["snapshot"] is not second["snapshot"]
    assert first["snapshot"][NEW_NAMES["cells"]] is not second["snapshot"][NEW_NAMES["cells"]]
    assert_context_preserved(old, new, snap, before)

    first["snapshot"][NEW_NAMES["cells"]][0] = "changed"
    first["snapshot"][NEW_NAMES["left"]] = 99
    first["snapshot"]["extra"] = True
    assert second["snapshot"][NEW_NAMES["cells"]] == [1, 2, None, None, None, None, 3]
    assert second["snapshot"][NEW_NAMES["left"]] == 1
    assert_context_preserved(old, new, snap, before)


def test_multiple_round_trips_with_renames_swaps_and_resizes():
    old_names = OLD_NAMES
    new_names = NEW_NAMES
    old = artifact(old_names, 6)
    new = artifact(new_names, 9)
    start = snapshot(old_names, [1, 2, 3], [4, 5], 6, accepted=True, removed=5)

    current = start
    for _ in range(3):
        forward = transfer_shared(old, new, current)
        assert forward["status"] == "ready"
        assert forward["required"] == 5
        assert forward["snapshot"][new_names["right"]] == 7
        assert pop_all_left(forward["snapshot"], new_names) == [3, 2, 1]
        assert pop_all_right(forward["snapshot"], new_names) == [5, 4]
        backward = transfer_shared(new, old, forward["snapshot"])
        assert backward == {"status": "ready", "required": 5, "snapshot": start}
        current = backward["snapshot"]

    rejected = snapshot(old_names, [1], [], 6, accepted=False, removed=None)
    for _ in range(2):
        forward = transfer_shared(old, new, rejected)
        assert forward["snapshot"][new_names["accepted"]] is False
        assert forward["snapshot"][new_names["removed"]] is None
        backward = transfer_shared(new, old, forward["snapshot"])
        assert backward["snapshot"] == rejected
