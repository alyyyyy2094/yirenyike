"""广义表练法：项类型、长度和深度。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm != "generalized_list" or not steps:
        return None
    final = steps[-1]
    if form == "operation":
        index = max(1, (len(steps) + 1) // 2)
        frame = steps[index - 1]
        return {
            "prompt": f"{description}\n第 {index} 项是原子还是子表？",
            "expected": [str(frame["kind"])], "field": "项类型", "form": form,
            "choices": [{"id": "atom", "label": "原子"}, {"id": "list", "label": "子表"}],
        }
    if form in ("state", "fault"):
        expected = [f"长度={final['length']}", f"深度={final['list_depth']}"]
        field = "长度和深度"
        if form == "state":
            return {
                "prompt": f"{description}\n填写顶层长度和最大深度，格式如 长度=2,深度=1。",
                "expected": expected, "field": field, "form": form,
            }
        wrong = [f"长度={final['length'] + 1}", expected[1]]
        if int(final["list_depth"]) > 1:
            wrong = [expected[0], f"深度={int(final['list_depth']) - 1}"]
        return {
            "prompt": f"{description}\n有人记录的{field}为 {'、'.join(wrong)}。请纠正。",
            "expected": expected, "alternative": wrong, "field": field, "form": form,
        }
    return None
