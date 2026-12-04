"""AVL 练法：旋转类型与中序序列。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_AVL_ALGORITHMS = {"avl_rotate"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm not in _AVL_ALGORITHMS or not steps:
        return None
    if form == "operation":
        index = max(1, len(steps) // 2)
        frame = steps[index - 1]
        return {
            "prompt": f"{description}\n第 {index} 次插入触发了哪种旋转？",
            "expected": [str(frame.get("rotation_label") or "无")], "field": "旋转类型", "form": form,
            "choices": [{"id": "LL", "label": "LL"}, {"id": "RR", "label": "RR"},
                        {"id": "LR", "label": "LR"}, {"id": "RL", "label": "RL"},
                        {"id": "none", "label": "无"}],
        }
    if form in ("state", "fault") and steps:
        index = len(steps) // 2 if form == "state" else len(steps)
        frame = steps[index - 1]
        expected = tokens(frame["values"])
        if form == "state":
            return {
                "prompt": f"{description}\n第 {index} 次插入后的中序序列是什么？",
                "expected": expected, "field": "中序序列", "form": form,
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
            "prompt": (f"{description}\n有人在第 {index} 次插入后记录的中序序列为 "
                       f"{'、'.join(wrong)}。请纠正。"),
            "expected": expected, "alternative": wrong, "field": "中序序列", "form": form,
        }
    return None
