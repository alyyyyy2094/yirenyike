"""循环队列练法：边界操作、front/rear/count 与典型误区。"""
from __future__ import annotations

from app.services.learning_exercise_features import queue_boundaries, queue_misconception_state
from app.services.learning_exercise_handlers.common import ExerciseContext

_QUEUE_SKILLS = {
    "full_rejection": "queue.full",
    "empty_rejection": "queue.empty",
    "wraparound": "queue.circular_wrap",
    "insert_slot": "queue.circular_wrap",
}

_BOUNDARY_PRIORITY = ("full_rejection", "empty_rejection", "wraparound")


def _primary_boundary(boundaries: dict[str, int], default: int) -> int:
    """优先用失败操作，其次回绕；没有边界时退回指定默认步骤。"""
    return next((boundaries[form] for form in _BOUNDARY_PRIORITY if form in boundaries), default)


def _queue_skill(boundaries: dict[str, int], index: int) -> str:
    return next((_QUEUE_SKILLS[form] for form, step in boundaries.items()
                 if step == index and form in _QUEUE_SKILLS), "")


def _queue_candidate(form: str, expected: list[str], wrong: list[str]) -> str:
    if form == "full_rejection":
        return "queue.updates_when_full"
    if form == "empty_rejection":
        return "queue.updates_when_empty"
    if form == "wraparound":
        if expected[1] != wrong[1]:
            return "queue.rear_plus_one"
        if expected[0] != wrong[0]:
            return "queue.front_not_wrapped"
        if expected[2] != wrong[2]:
            return "queue.count_ignored"
    return ""


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if form == "state" and arguments.algorithm == "circular_queue" and steps and arguments.operations:
        boundaries = queue_boundaries(arguments.capacity, arguments.operations, steps)
        index = _primary_boundary(boundaries, len(steps) - 1)
        form_at = next((name for name, step in boundaries.items() if step == index), "")
        alternative = queue_misconception_state(arguments.capacity, steps, index, form_at)
        result = {
            "prompt": f"{description}\n用 count 判断队空与队满。填写第 {index + 1} 步后的 front、rear、count。",
            "expected": [str(steps[index][name]) for name in ("front", "rear", "count")],
            "field": "队列状态", "form": form,
        }
        if skill := _queue_skill(boundaries, index):
            result["skill_id"] = skill
        if alternative and all(name in alternative for name in ("front", "rear", "count")):
            wrong = [str(alternative[name]) for name in ("front", "rear", "count")]
            result["alternative"] = wrong
            if candidate := _queue_candidate(form_at, result["expected"], wrong):
                result["candidate_id"] = candidate
        return result
    if (form == "operation" and arguments.algorithm == "circular_queue" and arguments.operations
            and len(steps) == len(arguments.operations)):
        boundaries = queue_boundaries(arguments.capacity, arguments.operations, steps)
        index = _primary_boundary(boundaries, len(arguments.operations) - 1)
        expected = "出队" if arguments.operations[index] is None else "入队"
        return {
            "prompt": f"{description}\n执行第 {index + 1} 步时，这次操作是入队还是出队？",
            "expected": [expected], "field": "操作类型", "form": form,
            "choices": [{"id": "enqueue", "label": "入队"}, {"id": "dequeue", "label": "出队"}],
        }
    if form == "fault" and arguments.algorithm == "circular_queue" and steps and arguments.operations:
        boundaries = queue_boundaries(arguments.capacity, arguments.operations, steps)
        index = _primary_boundary(boundaries, len(steps) - 1)
        form_at = next((name for name, step in boundaries.items() if step == index), "")
        alternative = queue_misconception_state(arguments.capacity, steps, index, form_at)
        if alternative and all(name in alternative for name in ("front", "rear", "count")):
            expected = [str(steps[index][name]) for name in ("front", "rear", "count")]
            wrong = [str(alternative[name]) for name in ("front", "rear", "count")]
            result = {
                "prompt": (f"{description}\n有人在第 {index + 1} 步记录的状态为 "
                           f"front={wrong[0]}、rear={wrong[1]}、count={wrong[2]}。纠正该记录。"),
                "expected": expected, "alternative": wrong,
                "field": "队列状态", "form": form,
            }
            if skill := _queue_skill(boundaries, index):
                result["skill_id"] = skill
            if candidate := _queue_candidate(form_at, expected, wrong):
                result["candidate_id"] = candidate
            return result
    return None
