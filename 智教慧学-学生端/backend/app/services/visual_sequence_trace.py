"""W03-D 有序序列结构化操作轨迹独立复算。

只消费外部明确给出的结构化 spec 与 observations，不读取自然语言、题名、字段名、
DOM 或关键词，不执行任何程序，不访问模型、网络、数据库或文件系统。错误统一抛出
固定错误码 ValueError：
- invalid_spec：spec 结构、键、操作、端点、元素、长度或步骤数非法；
- invalid_observation：observations 帧结构、字段类型、元素或 items 数量非法。
所有返回值均为新对象，不修改或共享输入与各帧的可变引用。
"""
from __future__ import annotations

MAX_INITIAL = 128
MAX_STEPS = 128
MAX_ITEM_LENGTH = 128
MAX_OBSERVED_ITEMS = 256
MAX_SAFE_INT = 2**53 - 1
ERROR_SPEC = "invalid_spec"
ERROR_OBSERVATION = "invalid_observation"
ENDS = ("left", "right")


def _fail_spec() -> None:
    raise ValueError(ERROR_SPEC)


def _fail_observation() -> None:
    raise ValueError(ERROR_OBSERVATION)


def _is_element(value: object) -> bool:
    if type(value) is str:
        return 1 <= len(value) <= MAX_ITEM_LENGTH
    if type(value) is int:
        return -MAX_SAFE_INT <= value <= MAX_SAFE_INT
    return False


def _validate_element(value: object, fail: object) -> object:
    if not _is_element(value):
        fail()
    return value


def _parse_spec(spec: object) -> tuple[list[object], list[tuple[str, str | None, object | None]]]:
    if type(spec) is not dict:
        _fail_spec()
    if set(spec.keys()) != {"initial", "steps"}:
        _fail_spec()
    initial_raw = spec["initial"]
    steps_raw = spec["steps"]
    if type(initial_raw) is not list or not 0 <= len(initial_raw) <= MAX_INITIAL:
        _fail_spec()
    if type(steps_raw) is not list or not 1 <= len(steps_raw) <= MAX_STEPS:
        _fail_spec()
    initial = []
    for item in initial_raw:
        initial.append(_validate_element(item, _fail_spec))
    parsed_steps: list[tuple[str, str | None, object | None]] = []
    for step in steps_raw:
        if type(step) is not dict:
            _fail_spec()
        op = step.get("op")
        if type(op) is not str:
            _fail_spec()
        if op == "insert":
            if set(step.keys()) != {"op", "end", "value"}:
                _fail_spec()
            end = step["end"]
            if type(end) is not str or end not in ENDS:
                _fail_spec()
            value = _validate_element(step["value"], _fail_spec)
            parsed_steps.append(("insert", end, value))
        elif op in ("remove", "peek"):
            if set(step.keys()) != {"op", "end"}:
                _fail_spec()
            end = step["end"]
            if type(end) is not str or end not in ENDS:
                _fail_spec()
            parsed_steps.append((op, end, None))
        elif op == "reset":
            if set(step.keys()) != {"op"}:
                _fail_spec()
            parsed_steps.append(("reset", None, None))
        else:
            _fail_spec()
    return initial, parsed_steps


def replay_sequence(spec: object) -> list[dict[str, object]]:
    """仅根据 spec 计算每一步之后的独立完整帧。"""
    initial, steps = _parse_spec(spec)
    base = list(initial)
    current = list(initial)
    frames: list[dict[str, object]] = []
    for op, end, value in steps:
        accepted = True
        result: object | None = None
        if op == "insert":
            if end == "left":
                current.insert(0, value)
            else:
                current.append(value)
        elif op == "remove":
            if not current:
                accepted = False
            elif end == "left":
                result = current.pop(0)
            else:
                result = current.pop()
        elif op == "peek":
            if not current:
                accepted = False
            elif end == "left":
                result = current[0]
            else:
                result = current[-1]
        else:
            current = list(base)
        frames.append(
            {
                "accepted": accepted,
                "result": result,
                "items": list(current),
            }
        )
    return frames


def _validate_observations(observations: object) -> list[dict[str, object]]:
    if type(observations) is not list:
        _fail_observation()
    frames: list[dict[str, object]] = []
    for frame in observations:
        if type(frame) is not dict:
            _fail_observation()
        if set(frame.keys()) != {"accepted", "result", "items"}:
            _fail_observation()
        accepted = frame["accepted"]
        if type(accepted) is not bool:
            _fail_observation()
        result = frame["result"]
        if result is not None and not _is_element(result):
            _fail_observation()
        items = frame["items"]
        if type(items) is not list or len(items) > MAX_OBSERVED_ITEMS:
            _fail_observation()
        copied_items = []
        for item in items:
            copied_items.append(_validate_element(item, _fail_observation))
        frames.append(
            {
                "accepted": accepted,
                "result": result,
                "items": copied_items,
            }
        )
    return frames


def _same_result(expected: object, observed: object) -> bool:
    if expected is None or observed is None:
        return expected is None and observed is None
    return type(expected) is type(observed) and expected == observed


def _same_items(expected: list[object], observed: list[object]) -> bool:
    if len(expected) != len(observed):
        return False
    return all(
        type(left) is type(right) and left == right
        for left, right in zip(expected, observed)
    )


def check_sequence(spec: object, observations: object) -> dict[str, object]:
    """调用 replay_sequence 独立推演，再与观测帧逐项比较。"""
    expected_frames = replay_sequence(spec)
    observed_frames = _validate_observations(observations)
    if len(observed_frames) != len(expected_frames):
        return {
            "status": "conflict",
            "differences": [{"step": 0, "field": "count"}],
        }
    differences: list[dict[str, object]] = []
    for step, (expected, observed) in enumerate(
        zip(expected_frames, observed_frames), 1
    ):
        if expected["accepted"] is not observed["accepted"]:
            differences.append({"step": step, "field": "accepted"})
        if not _same_result(expected["result"], observed["result"]):
            differences.append({"step": step, "field": "result"})
        if not _same_items(expected["items"], observed["items"]):
            differences.append({"step": step, "field": "items"})
    return {
        "status": "conflict" if differences else "agree",
        "differences": differences,
    }
