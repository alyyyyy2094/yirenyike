"""进阶练法：稀疏矩阵、多路归并、置换—选择和败者树。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_ADVANCED_ALGORITHMS = {
    "sparse_triple", "sparse_cross", "multiway_merge", "two_way_merge",
    "replacement_selection", "loser_tree",
}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm not in _ADVANCED_ALGORITHMS or not steps:
        return None
    if form == "operation":
        index = max(1, (len(steps) + 1) // 2)
        frame = steps[index - 1]
        if arguments.algorithm == "sparse_triple":
            field, expected = "三元组", [str(frame["entry"])]
            prompt = f"第 {index} 个非零元素的三元组是什么？"
        elif arguments.algorithm == "sparse_cross":
            field, expected = "挂接动作", [str(frame["action"])]
            prompt = f"第 {index} 个非零元素挂到哪一行/列链表？"
        elif arguments.algorithm in {"multiway_merge", "two_way_merge"}:
            field, expected = "来源路", [str(frame["source"])]
            prompt = f"第 {index} 步从第几路取元素？"
        elif arguments.algorithm == "replacement_selection":
            field, expected = "输出值", [str(frame.get("output"))]
            prompt = f"第 {index} 步输出哪个值？"
        else:
            field, expected = "比较次数", [str(frame.get("comparisons"))]
            prompt = f"第 {index} 步进行了多少次比较？"
        return {"prompt": f"{description}\n{prompt}", "expected": expected,
                "field": field, "form": form}
    if form in ("state", "fault"):
        frame = steps[-1]
        if arguments.algorithm == "sparse_triple":
            expected, field = [str(frame["entry"])], "三元组"
        elif arguments.algorithm == "sparse_cross":
            expected, field = tokens(frame["row_links"]), "行链表"
        elif arguments.algorithm in {"multiway_merge", "two_way_merge"}:
            expected, field = tokens(frame["output"]), "归并输出"
        elif arguments.algorithm == "replacement_selection":
            expected, field = tokens(frame["current_text"]), "当前归并段"
        else:
            expected, field = tokens(frame["winner_text"]), "当前冠军"
        if form == "state":
            return {
                "prompt": f"{description}\n操作结束后填写{field}。",
                "expected": expected, "field": field, "form": form,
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
            "prompt": f"{description}\n有人记录的{field}为 {'、'.join(wrong)}。请纠正。",
            "expected": expected, "alternative": wrong, "field": field, "form": form,
        }
    return None
