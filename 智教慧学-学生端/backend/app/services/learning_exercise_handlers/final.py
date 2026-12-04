"""结果型练法：哈夫曼解码、森林先序和 BFS 无权最短路。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_FINAL_ALGORITHMS = {"huffman_decode", "forest_traversal", "bfs_shortest"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, case, steps, description, form = (
        ctx.arguments, ctx.case, ctx.steps, ctx.description, ctx.form
    )
    if arguments.algorithm not in _FINAL_ALGORITHMS or not steps:
        return None
    if form == "operation":
        index = max(1, (len(steps) + 1) // 2)
        frame = steps[index - 1]
        if arguments.algorithm == "huffman_decode":
            field, expected = "当前编码", [str(frame["code"])]
            prompt = f"第 {index} 步匹配到的编码是什么？"
        elif arguments.algorithm == "forest_traversal":
            field, expected = "先序节点", [str(frame["node"])]
            prompt = f"先序遍历第 {index} 个访问哪个节点？"
        else:
            field, expected = "出队节点", [str(frame["active"])]
            prompt = f"第 {index} 步从队首取出哪个节点？"
        return {"prompt": f"{description}\n{prompt}", "expected": expected,
                "field": field, "form": form}
    if form in ("state", "fault"):
        if arguments.algorithm == "huffman_decode":
            expected = [str(case.get("decoded"))]
            field = "解码结果"
        elif arguments.algorithm == "forest_traversal":
            expected = tokens(case.get("preorder"))
            field = "先序序列"
        else:
            target = arguments.target_vertex or ""
            expected = [str((case.get("distances") or {}).get(target))]
            field = "最短距离"
        if form == "state":
            return {
                "prompt": f"{description}\n操作结束后填写{field}。",
                "expected": expected, "field": field, "form": form,
            }
        wrong = list(expected)
        if wrong and wrong[0] and wrong[0].lstrip("-").isdigit():
            wrong[0] = str(int(wrong[0]) + 1)
        elif wrong and len(wrong[0]) > 1:
            wrong[0] = wrong[0][:-1] + ("0" if wrong[0][-1] != "0" else "1")
        elif wrong:
            wrong[0] = "0" if wrong[0] != "0" else "1"
        return {
            "prompt": f"{description}\n有人记录的{field}为 {'、'.join(wrong)}。请纠正。",
            "expected": expected, "alternative": wrong, "field": field, "form": form,
        }
    return None
