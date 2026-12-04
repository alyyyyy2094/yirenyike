"""插入类排序练法：希尔增量和折半插入位置。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_INSERT_SORT_ALGORITHMS = {"shell_sort", "binary_insert"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm not in _INSERT_SORT_ALGORITHMS or not steps:
        return None
    if form == "operation":
        index = max(1, (len(steps) + 1) // 2)
        frame = steps[index - 1]
        if arguments.algorithm == "shell_sort":
            field = "增量"
            expected = [str(frame["gap"])]
            prompt = f"第 {index} 步使用的增量是多少？"
            choices = [{"id": f"gap-{gap}", "label": str(gap)}
                       for gap in dict.fromkeys(item["gap"] for item in steps)]
        else:
            field = "插入位置"
            expected = [str(frame["position"])]
            prompt = f"第 {index} 个元素 {frame['key']} 应插入哪个下标？"
            choices = [{"id": f"position-{position}", "label": str(position)}
                       for position in range(len(frame["values"]))]
        return {"prompt": f"{description}\n{prompt}", "expected": expected,
                "field": field, "form": form, "choices": choices}
    if form in ("state", "fault") and steps:
        index = len(steps) // 2 if form == "state" else len(steps)
        frame = steps[index - 1]
        expected = tokens(frame["values"])
        if form == "state":
            return {
                "prompt": f"{description}\n第 {index} 步后，按数组顺序填写当前数组。",
                "expected": expected, "field": "数组", "form": form,
            }
        wrong = list(expected)
        for left in range(len(wrong)):
            for right in range(left + 1, len(wrong)):
                if wrong[left] != wrong[right]:
                    wrong[left], wrong[right] = wrong[right], wrong[left]
                    break
            else:
                continue
            break
        else:
            wrong[0] = "0" if wrong[0] != "0" else "1"
        return {
            "prompt": (f"{description}\n有人在第 {index} 步记录的数组为 "
                       f"{'、'.join(wrong)}。请纠正该记录。"),
            "expected": expected, "alternative": wrong, "field": "数组", "form": form,
        }
    return None
