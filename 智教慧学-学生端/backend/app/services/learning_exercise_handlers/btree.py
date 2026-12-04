"""B 树/B+ 树练法：分裂提升关键字与叶子层。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_BTREE_ALGORITHMS = {"btree_insert", "bplus_insert"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm not in _BTREE_ALGORITHMS or not steps:
        return None
    if form == "operation":
        split_steps = [(index, frame) for index, frame in enumerate(steps, 1) if frame["splits"]]
        if split_steps:
            index, frame = split_steps[0]
        else:
            index = max(1, (len(steps) + 1) // 2)
            frame = steps[index - 1]
        expected = ["、".join(map(str, frame["splits"]))] if frame["splits"] else ["无"]
        return {
            "prompt": f"{description}\n第 {index} 次插入提升了哪个关键字？没有分裂请填「无」。",
            "expected": expected, "field": "分裂提升关键字", "form": form,
        }
    if form in ("state", "fault") and steps:
        frame = steps[-1]
        expected = tokens(frame["leaf_keys"])
        if form == "state":
            return {
                "prompt": f"{description}\n插入全部关键字后，按从左到右填写叶子层关键字。",
                "expected": expected, "field": "叶子层关键字", "form": form,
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
            "prompt": (f"{description}\n有人记录的叶子层关键字为 {'、'.join(wrong)}。"
                       "请按从左到右纠正。"),
            "expected": expected, "alternative": wrong, "field": "叶子层关键字", "form": form,
        }
    return None
