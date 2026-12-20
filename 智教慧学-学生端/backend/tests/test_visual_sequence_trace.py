import copy
import json
import random
from collections import deque

import pytest

import app.services.visual_sequence_trace as sequence_module
from app.services.visual_sequence_trace import (
    MAX_INITIAL,
    MAX_ITEM_LENGTH,
    MAX_OBSERVED_ITEMS,
    MAX_SAFE_INT,
    MAX_STEPS,
    check_sequence,
    replay_sequence,
)


def frame(accepted, result, items):
    return {"accepted": accepted, "result": result, "items": list(items)}


def test_four_endpoint_combinations_and_interleaved_operations():
    spec = {
        "initial": ["A", "B"],
        "steps": [
            {"op": "insert", "end": "left", "value": "C"},
            {"op": "insert", "end": "right", "value": "D"},
            {"op": "peek", "end": "left"},
            {"op": "peek", "end": "right"},
            {"op": "remove", "end": "left"},
            {"op": "remove", "end": "right"},
            {"op": "remove", "end": "left"},
            {"op": "remove", "end": "right"},
            {"op": "peek", "end": "left"},
            {"op": "peek", "end": "right"},
            {"op": "reset"},
        ],
    }
    frames = replay_sequence(spec)
    assert frames == [
        frame(True, None, ["C", "A", "B"]),
        frame(True, None, ["C", "A", "B", "D"]),
        frame(True, "C", ["C", "A", "B", "D"]),
        frame(True, "D", ["C", "A", "B", "D"]),
        frame(True, "C", ["A", "B", "D"]),
        frame(True, "D", ["A", "B"]),
        frame(True, "A", ["B"]),
        frame(True, "B", []),
        frame(False, None, []),
        frame(False, None, []),
        frame(True, None, ["A", "B"]),
    ]
    assert all(set(item) == {"accepted", "result", "items"} for item in frames)


def test_empty_operations_reset_and_duplicate_elements():
    empty_spec = {
        "initial": [],
        "steps": [
            {"op": "remove", "end": "left"},
            {"op": "remove", "end": "right"},
            {"op": "peek", "end": "left"},
            {"op": "peek", "end": "right"},
            {"op": "insert", "end": "left", "value": "x"},
            {"op": "reset"},
        ],
    }
    assert replay_sequence(empty_spec) == [
        frame(False, None, []),
        frame(False, None, []),
        frame(False, None, []),
        frame(False, None, []),
        frame(True, None, ["x"]),
        frame(True, None, []),
    ]

    duplicate_spec = {
        "initial": ["x", 1, "x", 1],
        "steps": [
            {"op": "peek", "end": "left"},
            {"op": "peek", "end": "right"},
            {"op": "insert", "end": "left", "value": 1},
            {"op": "insert", "end": "right", "value": "x"},
            {"op": "remove", "end": "left"},
            {"op": "remove", "end": "right"},
            {"op": "reset"},
        ],
    }
    assert replay_sequence(duplicate_spec) == [
        frame(True, "x", ["x", 1, "x", 1]),
        frame(True, 1, ["x", 1, "x", 1]),
        frame(True, None, [1, "x", 1, "x", 1]),
        frame(True, None, [1, "x", 1, "x", 1, "x"]),
        frame(True, 1, ["x", 1, "x", 1, "x"]),
        frame(True, "x", ["x", 1, "x", 1]),
        frame(True, None, ["x", 1, "x", 1]),
    ]


def test_strings_integers_chinese_and_exact_limits():
    long_chinese = "中" * MAX_ITEM_LENGTH
    long_emoji = "😀" * MAX_ITEM_LENGTH
    spec = {
        "initial": [
            "",
            long_chinese,
            long_emoji,
            "  保留空白  ",
            -MAX_SAFE_INT,
            MAX_SAFE_INT,
            0,
            -1,
            0,
        ],
        "steps": [
            {"op": "insert", "end": "left", "value": "中文元素"},
            {"op": "peek", "end": "right"},
            {"op": "remove", "end": "left"},
        ],
    }
    spec["initial"].pop(0)
    frames = replay_sequence(spec)
    assert frames[0]["items"][0] == "中文元素"
    assert frames[0]["items"][1:] == spec["initial"]
    assert frames[1]["result"] == 0
    assert frames[2]["result"] == "中文元素"
    assert long_chinese in frames[2]["items"]
    assert long_emoji in frames[2]["items"]
    assert "  保留空白  " in frames[2]["items"]

    max_spec = {
        "initial": list(range(MAX_INITIAL)),
        "steps": [
            {"op": "insert", "end": "right", "value": index}
            for index in range(MAX_STEPS)
        ],
    }
    frames = replay_sequence(max_spec)
    assert len(frames) == MAX_STEPS
    assert len(frames[-1]["items"]) == MAX_OBSERVED_ITEMS
    assert check_sequence(max_spec, frames) == {"status": "agree", "differences": []}

    min_spec = {
        "initial": [],
        "steps": [{"op": "reset"}],
    }
    assert replay_sequence(min_spec) == [frame(True, None, [])]


@pytest.mark.parametrize(
    "spec",
    [
        None,
        [],
        "x",
        {},
        {"initial": []},
        {"steps": []},
        {"initial": [], "steps": [], "extra": 1},
        {"initial": "A", "steps": [{"op": "reset"}]},
        {"initial": [""], "steps": [{"op": "reset"}]},
        {"initial": ["x" * (MAX_ITEM_LENGTH + 1)], "steps": [{"op": "reset"}]},
        {"initial": [True], "steps": [{"op": "reset"}]},
        {"initial": [1.0], "steps": [{"op": "reset"}]},
        {"initial": [None], "steps": [{"op": "reset"}]},
        {"initial": [[]], "steps": [{"op": "reset"}]},
        {"initial": [MAX_SAFE_INT + 1], "steps": [{"op": "reset"}]},
        {"initial": [-MAX_SAFE_INT - 1], "steps": [{"op": "reset"}]},
        {"initial": list(range(MAX_INITIAL + 1)), "steps": [{"op": "reset"}]},
        {"initial": [], "steps": {}},
        {"initial": [], "steps": []},
        {"initial": [], "steps": [{"op": "reset"}] * (MAX_STEPS + 1)},
        {"initial": [], "steps": [None]},
        {"initial": [], "steps": [{}]},
        {"initial": [], "steps": [{"op": None}]},
        {"initial": [], "steps": [{"op": 1}]},
        {"initial": [], "steps": [{"op": "unknown"}]},
        {"initial": [], "steps": [{"op": "insert", "end": "left"}]},
        {"initial": [], "steps": [{"op": "insert", "value": "x"}]},
        {"initial": [], "steps": [{"op": "insert", "end": "left", "value": "x", "extra": 1}]},
        {"initial": [], "steps": [{"op": "insert", "end": "middle", "value": "x"}]},
        {"initial": [], "steps": [{"op": "insert", "end": 1, "value": "x"}]},
        {"initial": [], "steps": [{"op": "insert", "end": "left", "value": ""}]},
        {"initial": [], "steps": [{"op": "insert", "end": "left", "value": "x" * (MAX_ITEM_LENGTH + 1)}]},
        {"initial": [], "steps": [{"op": "insert", "end": "left", "value": True}]},
        {"initial": [], "steps": [{"op": "insert", "end": "left", "value": 1.0}]},
        {"initial": [], "steps": [{"op": "insert", "end": "left", "value": None}]},
        {"initial": [], "steps": [{"op": "insert", "end": "left", "value": MAX_SAFE_INT + 1}]},
        {"initial": [], "steps": [{"op": "remove"}]},
        {"initial": [], "steps": [{"op": "remove", "end": "left", "value": "x"}]},
        {"initial": [], "steps": [{"op": "remove", "end": "middle"}]},
        {"initial": [], "steps": [{"op": "peek"}]},
        {"initial": [], "steps": [{"op": "peek", "end": "left", "value": "x"}]},
        {"initial": [], "steps": [{"op": "peek", "end": None}]},
        {"initial": [], "steps": [{"op": "reset", "end": "left"}]},
        {"initial": [], "steps": [{"op": "reset", "value": "x"}]},
    ],
)
def test_invalid_spec_uses_fixed_error_without_leak(spec):
    sentinel = "敏感输入不应出现"
    if isinstance(spec, dict):
        raw = json.dumps(spec, ensure_ascii=False)
        assert sentinel not in raw
    with pytest.raises(ValueError) as caught:
        replay_sequence(spec)
    assert str(caught.value) == "invalid_spec"
    assert sentinel not in str(caught.value)


def test_invalid_spec_sentinel_value_not_echoed():
    sentinel = "秘密元素文本"
    spec = {
        "initial": [],
        "steps": [{"op": "insert", "end": "left", "value": sentinel * 30}],
    }
    with pytest.raises(ValueError) as caught:
        replay_sequence(spec)
    assert str(caught.value) == "invalid_spec"
    assert sentinel not in str(caught.value)


def test_strict_json_containers_reject_subclasses():
    class MyDict(dict):
        pass

    class MyList(list):
        pass

    base_spec = {"initial": [], "steps": [{"op": "reset"}]}
    with pytest.raises(ValueError) as caught:
        replay_sequence(MyDict(base_spec))
    assert str(caught.value) == "invalid_spec"
    with pytest.raises(ValueError) as caught:
        replay_sequence({"initial": MyList(), "steps": [{"op": "reset"}]})
    assert str(caught.value) == "invalid_spec"


def test_check_sequence_difference_order_and_one_per_field():
    spec = {
        "initial": ["A"],
        "steps": [
            {"op": "insert", "end": "right", "value": "B"},
            {"op": "remove", "end": "left"},
            {"op": "peek", "end": "right"},
        ],
    }
    expected = replay_sequence(spec)
    observations = copy.deepcopy(expected)
    observations[0]["accepted"] = False
    observations[0]["result"] = "wrong"
    observations[0]["items"] = ["X"]
    observations[1]["result"] = "Z"
    observations[1]["items"] = []
    observations[2]["accepted"] = False
    result = check_sequence(spec, observations)
    assert result == {
        "status": "conflict",
        "differences": [
            {"step": 1, "field": "accepted"},
            {"step": 1, "field": "result"},
            {"step": 1, "field": "items"},
            {"step": 2, "field": "result"},
            {"step": 2, "field": "items"},
            {"step": 3, "field": "accepted"},
        ],
    }
    assert all(set(item) == {"step", "field"} for item in result["differences"])


def test_logical_errors_are_differences_not_exceptions():
    spec = {
        "initial": [],
        "steps": [
            {"op": "remove", "end": "left"},
            {"op": "peek", "end": "right"},
        ],
    }
    observations = [
        frame(True, "X", ["X"]),
        frame(True, "Y", ["Y"]),
    ]
    assert check_sequence(spec, observations) == {
        "status": "conflict",
        "differences": [
            {"step": 1, "field": "accepted"},
            {"step": 1, "field": "result"},
            {"step": 1, "field": "items"},
            {"step": 2, "field": "accepted"},
            {"step": 2, "field": "result"},
            {"step": 2, "field": "items"},
        ],
    }


def test_wrong_endpoint_and_subsequent_state_drift():
    spec = {
        "initial": ["A", "B", "C"],
        "steps": [
            {"op": "remove", "end": "left"},
            {"op": "peek", "end": "left"},
            {"op": "insert", "end": "right", "value": "D"},
        ],
    }
    assert replay_sequence(spec) == [
        frame(True, "A", ["B", "C"]),
        frame(True, "B", ["B", "C"]),
        frame(True, None, ["B", "C", "D"]),
    ]
    drifted = [
        frame(True, "C", ["A", "B"]),
        frame(True, "A", ["A", "B"]),
        frame(True, None, ["A", "B", "D"]),
    ]
    assert check_sequence(spec, drifted) == {
        "status": "conflict",
        "differences": [
            {"step": 1, "field": "result"},
            {"step": 1, "field": "items"},
            {"step": 2, "field": "result"},
            {"step": 2, "field": "items"},
            {"step": 3, "field": "items"},
        ],
    }


def test_count_mismatch_reports_only_count_at_position_zero():
    spec = {
        "initial": ["A"],
        "steps": [
            {"op": "insert", "end": "right", "value": "B"},
            {"op": "remove", "end": "left"},
        ],
    }
    expected = replay_sequence(spec)
    for observations in (
        [],
        [expected[0]],
        [frame(False, "bad", ["bad"]), frame(False, "bad", ["bad"]), frame(False, "bad", ["bad"])],
    ):
        assert check_sequence(spec, observations) == {
            "status": "conflict",
            "differences": [{"step": 0, "field": "count"}],
        }

    with pytest.raises(ValueError) as caught:
        check_sequence(spec, [{"accepted": True, "result": None}])
    assert str(caught.value) == "invalid_observation"


@pytest.mark.parametrize(
    "observations",
    [
        None,
        {},
        "x",
        [None],
        [{}],
        [{"accepted": True, "result": None}],
        [{"accepted": True, "result": None, "items": [], "extra": 1}],
        [{"accepted": 1, "result": None, "items": []}],
        [{"accepted": "true", "result": None, "items": []}],
        [{"accepted": True, "result": "", "items": []}],
        [{"accepted": True, "result": "x" * (MAX_ITEM_LENGTH + 1), "items": []}],
        [{"accepted": True, "result": True, "items": []}],
        [{"accepted": True, "result": 1.0, "items": []}],
        [{"accepted": True, "result": MAX_SAFE_INT + 1, "items": []}],
        [{"accepted": True, "result": [], "items": []}],
        [{"accepted": True, "result": {}, "items": []}],
        [{"accepted": True, "result": None, "items": "x"}],
        [{"accepted": True, "result": None, "items": ()}],
        [{"accepted": True, "result": None, "items": [""]}],
        [{"accepted": True, "result": None, "items": [True]}],
        [{"accepted": True, "result": None, "items": [1.0]}],
        [{"accepted": True, "result": None, "items": [MAX_SAFE_INT + 1]}],
        [{"accepted": True, "result": None, "items": [None]}],
        [{"accepted": True, "result": None, "items": ["x"] * (MAX_OBSERVED_ITEMS + 1)}],
    ],
)
def test_invalid_observations_use_fixed_error_without_leak(observations):
    sentinel = "观测敏感值"
    spec = {"initial": [], "steps": [{"op": "reset"}]}
    with pytest.raises(ValueError) as caught:
        check_sequence(spec, observations)
    assert str(caught.value) == "invalid_observation"
    assert sentinel not in str(caught.value)


def test_observations_item_cap_boundary_and_oversize():
    spec = {
        "initial": list(range(MAX_INITIAL)),
        "steps": [
            {"op": "insert", "end": "right", "value": index}
            for index in range(MAX_STEPS)
        ],
    }
    expected = replay_sequence(spec)
    assert len(expected[-1]["items"]) == MAX_OBSERVED_ITEMS
    assert check_sequence(spec, expected) == {"status": "agree", "differences": []}

    too_long = copy.deepcopy(expected)
    too_long[-1]["items"].append(999)
    with pytest.raises(ValueError) as caught:
        check_sequence(spec, too_long)
    assert str(caught.value) == "invalid_observation"

    logical = copy.deepcopy(expected)
    logical[-1]["items"].pop()
    assert check_sequence(spec, logical) == {
        "status": "conflict",
        "differences": [{"step": MAX_STEPS, "field": "items"}],
    }


def test_history_frame_isolation_and_input_immutability():
    spec = {
        "initial": ["A", 1],
        "steps": [
            {"op": "insert", "end": "right", "value": "B"},
            {"op": "insert", "end": "left", "value": 2},
            {"op": "reset"},
        ],
    }
    spec_before = copy.deepcopy(spec)
    frames = replay_sequence(spec)
    assert spec == spec_before
    assert frames[0] is not frames[1]
    assert frames[0]["items"] is not frames[1]["items"]
    assert frames[0]["items"] is not spec["initial"]
    assert frames[2]["items"] is not spec["initial"]
    frames[0]["items"].append("mutated")
    assert frames[1]["items"] == [2, "A", 1, "B"]
    assert frames[2]["items"] == ["A", 1]
    assert spec["initial"] == ["A", 1]

    spec["initial"].append("later")
    fresh = replay_sequence(spec)
    assert fresh[2]["items"] == ["A", 1, "later"]
    assert frames[2]["items"] == ["A", 1]

    original_spec = {
        "initial": ["A"],
        "steps": [{"op": "insert", "end": "right", "value": "B"}],
    }
    observations = [frame(True, None, ["A", "B"])]
    spec_snapshot = copy.deepcopy(original_spec)
    obs_snapshot = copy.deepcopy(observations)
    result = check_sequence(original_spec, observations)
    assert result == {"status": "agree", "differences": []}
    assert original_spec == spec_snapshot
    assert observations == obs_snapshot


def test_desensitization_check_and_errors_do_not_echo_values():
    sentinel = "私密学生序列元素"
    spec = {
        "initial": [sentinel],
        "steps": [
            {"op": "insert", "end": "right", "value": sentinel + "2"},
            {"op": "peek", "end": "left"},
        ],
    }
    observations = replay_sequence(spec)
    observations[1]["result"] = sentinel + "diff"
    result = check_sequence(spec, observations)
    assert result["status"] == "conflict"
    encoded = json.dumps(result, ensure_ascii=False)
    assert sentinel not in encoded
    assert "field" in encoded

    bad_spec = {
        "initial": [sentinel],
        "steps": [{"op": "insert", "end": "right", "value": sentinel * 100}],
    }
    with pytest.raises(ValueError) as caught:
        replay_sequence(bad_spec)
    assert str(caught.value) == "invalid_spec"
    assert sentinel not in str(caught.value)

    bad_observation = [
        {"accepted": True, "result": sentinel, "items": [sentinel] * (MAX_OBSERVED_ITEMS + 1)}
    ]
    with pytest.raises(ValueError) as caught:
        check_sequence(
            {"initial": [], "steps": [{"op": "reset"}]},
            bad_observation,
        )
    assert str(caught.value) == "invalid_observation"
    assert sentinel not in str(caught.value)


def test_check_sequence_must_call_replay_sequence(monkeypatch):
    calls = []
    fake_frames = [frame(True, None, ["from-replay"])]

    def fake_replay(spec):
        calls.append(spec)
        return copy.deepcopy(fake_frames)

    monkeypatch.setattr(sequence_module, "replay_sequence", fake_replay)
    spec = {"initial": ["ignored"], "steps": [{"op": "reset"}]}
    observations = [frame(True, None, ["A"])]
    result = sequence_module.check_sequence(spec, observations)
    assert calls == [spec]
    assert result == {
        "status": "conflict",
        "differences": [{"step": 1, "field": "items"}],
    }


def independent_replay(spec):
    initial = list(spec["initial"])
    current = deque(initial)
    base = list(initial)
    frames = []
    for step in spec["steps"]:
        op = step["op"]
        accepted = True
        result = None
        if op == "insert":
            if step["end"] == "left":
                current.appendleft(step["value"])
            else:
                current.append(step["value"])
        elif op == "remove":
            if current:
                result = current.popleft() if step["end"] == "left" else current.pop()
            else:
                accepted = False
        elif op == "peek":
            if current:
                result = current[0] if step["end"] == "left" else current[-1]
            else:
                accepted = False
        else:
            current = deque(base)
        frames.append(
            {
                "accepted": accepted,
                "result": result,
                "items": list(current),
            }
        )
    return frames


def independent_check(frames, observations):
    if len(frames) != len(observations):
        return {
            "status": "conflict",
            "differences": [{"step": 0, "field": "count"}],
        }
    differences = []
    for index, (expected, observed) in enumerate(zip(frames, observations), 1):
        if expected["accepted"] is not observed["accepted"]:
            differences.append({"step": index, "field": "accepted"})
        expected_result = expected["result"]
        observed_result = observed["result"]
        if expected_result is None or observed_result is None:
            same_result = expected_result is None and observed_result is None
        else:
            same_result = (
                type(expected_result) is type(observed_result)
                and expected_result == observed_result
            )
        if not same_result:
            differences.append({"step": index, "field": "result"})
        if expected["items"] != observed["items"] or any(
            type(left) is not type(right)
            for left, right in zip(expected["items"], observed["items"])
        ):
            differences.append({"step": index, "field": "items"})
    return {
        "status": "conflict" if differences else "agree",
        "differences": differences,
    }


def test_randomized_trajectories_cross_checked_with_fixed_seed():
    rng = random.Random(20261220)
    pool = [
        "A",
        "B",
        "中",
        "😀",
        "  空白  ",
        0,
        1,
        -1,
        MAX_SAFE_INT,
        -MAX_SAFE_INT,
        "x" * MAX_ITEM_LENGTH,
    ]
    ops = ("insert", "remove", "peek", "reset")
    for _ in range(120):
        initial_length = rng.randint(0, 8)
        initial = [rng.choice(pool) for _ in range(initial_length)]
        steps = []
        for _ in range(rng.randint(1, 12)):
            op = rng.choice(ops)
            if op == "insert":
                steps.append(
                    {
                        "op": "insert",
                        "end": rng.choice(("left", "right")),
                        "value": rng.choice(pool),
                    }
                )
            elif op == "reset":
                steps.append({"op": "reset"})
            else:
                steps.append(
                    {
                        "op": op,
                        "end": rng.choice(("left", "right")),
                    }
                )
        spec = {"initial": initial, "steps": steps}
        expected = independent_replay(spec)
        frames = replay_sequence(spec)
        assert frames == expected

        observations = copy.deepcopy(expected)
        for observed in observations:
            if rng.random() < 0.45:
                field = rng.choice(("accepted", "result", "items"))
                if field == "accepted":
                    observed["accepted"] = not observed["accepted"]
                elif field == "result":
                    choices = [value for value in pool if value != observed["result"]]
                    observed["result"] = rng.choice([None] + choices)
                else:
                    if observed["items"] and rng.random() < 0.5:
                        if rng.random() < 0.5:
                            observed["items"].pop(rng.randrange(len(observed["items"])))
                        else:
                            observed["items"][0] = rng.choice(pool)
                    else:
                        observed["items"].append(rng.choice(pool))
        result = check_sequence(spec, observations)
        assert result == independent_check(expected, observations)
        assert result == independent_check(frames, observations)
        assert "status" in result and "differences" in result

        if len(observations) > 1:
            truncated = observations[:-1]
        else:
            truncated = observations + [copy.deepcopy(observations[0])]
        assert check_sequence(spec, truncated) == {
            "status": "conflict",
            "differences": [{"step": 0, "field": "count"}],
        }
