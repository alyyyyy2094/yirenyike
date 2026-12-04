"""排序练法：堆排序阶段、归并趟次、基数位与数组快照。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_SORT_ALGORITHMS = {"heap_sort", "merge_sort_full", "radix_sort_full"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm not in _SORT_ALGORITHMS or not steps:
        return None
    if form == "operation":
        index = max(1, len(steps) // 2)
        frame = steps[index - 1]
        if arguments.algorithm == "heap_sort":
            field, expected = "阶段", [str(frame.get("phase_label") or "")]
            prompt = f"第 {index} 步处于哪个阶段？"
            choices = [{"id": "build", "label": "建堆"}, {"id": "pass", "label": "排序"}]
        elif arguments.algorithm == "merge_sort_full":
            field, expected = "归并趟次", [str(frame.get("pass_label") or "")]
            prompt = f"第 {index} 步是第几趟归并？"
            choices = [{"id": f"pass-{item['pass']}", "label": item["pass_label"]} for item in steps]
        else:
            field, expected = "基数位", [str(frame.get("digit_label") or "")]
            prompt = f"第 {index} 步按哪一位分配？"
            choices = [{"id": f"digit-{item['pass']}", "label": item["digit_label"]}
                       for item in steps if item.get("digit_label")]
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
