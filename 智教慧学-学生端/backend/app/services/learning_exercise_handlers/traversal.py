"""遍历对照练法：指定先序/中序/后序/层次序列。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_TREE_VARIANTS = {"preorder", "inorder", "postorder", "levelorder"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, case, steps, description, form = (
        ctx.arguments, ctx.case, ctx.steps, ctx.description, ctx.form
    )
    if arguments.algorithm != "tree_traversal" or arguments.tree_variant not in _TREE_VARIANTS:
        return None
    sequence = list(case.get(arguments.tree_variant) or ())
    if form == "order":
        raise ValueError("这个算例只核对指定遍历序列，不做步骤排序。")
    if form == "operation":
        index = max(1, (len(sequence) + 1) // 2)
        return {
            "prompt": f"{description}\n{arguments.tree_variant} 遍历的第 {index} 个节点是什么？",
            "expected": [str(sequence[index - 1])], "field": "遍历节点", "form": form,
            "choices": [{"id": f"node-{position}", "label": node}
                        for position, node in enumerate(sequence, 1)],
        }
    if form in ("state", "fault"):
        expected = tokens(sequence)
        if form == "state":
            return {
                "prompt": f"{description}\n按{arguments.tree_variant}遍历顺序填写完整序列。",
                "expected": expected, "field": "遍历序列", "form": form,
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
            "prompt": (f"{description}\n有人记录的{arguments.tree_variant}遍历序列为 "
                       f"{'、'.join(wrong)}。请纠正。"),
            "expected": expected, "alternative": wrong, "field": "遍历序列", "form": form,
        }
    return None
