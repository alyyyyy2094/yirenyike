"""双链表练法：指针更新顺序和链表顺序。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_DOUBLY_ALGORITHMS = {"doubly_linked"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm not in _DOUBLY_ALGORITHMS or not steps:
        return None
    if form == "operation":
        pointers = [frame["pointer"] for frame in steps if frame.get("pointer") != "完成"]
        index = max(1, len(pointers) // 2 + 1)
        frame = steps[index - 1]
        return {
            "prompt": f"{description}\n第 {index} 步应更新哪个指针？",
            "expected": [str(frame["pointer"])], "field": "指针更新", "form": form,
            "choices": [{"id": f"pointer-{position}", "label": pointer}
                        for position, pointer in enumerate(pointers, 1)],
        }
    if form in ("state", "fault") and steps:
        frame = steps[-1]
        expected = tokens(frame["order"])
        if form == "state":
            return {
                "prompt": f"{description}\n操作完成后，按从前到后的顺序填写链表。",
                "expected": expected, "field": "链表顺序", "form": form,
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
            wrong[0] = "X" if wrong[0] != "X" else "Y"
        return {
            "prompt": (f"{description}\n有人记录的链表顺序为 {'↔'.join(wrong)}。"
                       "请按从前到后纠正。"),
            "expected": expected, "alternative": wrong, "field": "链表顺序", "form": form,
        }
    return None
