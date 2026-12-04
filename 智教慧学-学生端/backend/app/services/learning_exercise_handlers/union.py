"""并查集练法：根结点、合并方向和父指针数组。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm != "union_find" or not steps:
        return None
    if form == "operation":
        index = max(1, (len(steps) + 1) // 2)
        frame = steps[index - 1]
        if str(frame["operation"]).startswith("find"):
            node = frame["node"]
            return {
                "prompt": f"{description}\nfind({node}) 的根结点是谁？",
                "expected": [str(frame["root"])], "field": "根结点", "form": form,
                "choices": [{"id": f"node-{item}", "label": str(item)}
                            for item in range(len(frame["parents"]))],
            }
        left, right = frame["left"], frame["right"]
        left_root, right_root = frame["left_root"], frame["right_root"]
        if left_root == right_root:
            expected = [f"同根 {left_root}"]
        else:
            small, large = sorted((left_root, right_root))
            expected = [f"{large}->{small}"]
        return {
            "prompt": f"{description}\nunion({left},{right}) 后哪个根挂到哪个根？同根填「同根 x」。",
            "expected": expected, "field": "合并方向", "form": form,
        }
    if form in ("state", "fault"):
        expected = tokens(steps[-1]["parents"])
        field = "父指针数组"
        if form == "state":
            return {
                "prompt": f"{description}\n操作结束后，按结点顺序填写父指针数组。",
                "expected": expected, "field": field, "form": form,
            }
        wrong = list(expected)
        tail = int(wrong[-1]) if wrong[-1].isdigit() else 0
        wrong[-1] = str(0 if tail != 0 else 1)
        return {
            "prompt": f"{description}\n有人记录的父指针数组为 {' '.join(wrong)}。请纠正。",
            "expected": expected, "alternative": wrong, "field": field, "form": form,
        }
    return None
