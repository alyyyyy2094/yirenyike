"""通用步骤排序练法；遍历对照题明确拒绝。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext

_TREE_VARIANTS = {"preorder", "inorder", "postorder", "levelorder"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if form != "order":
        return None
    if arguments.algorithm == "tree_traversal" and arguments.tree_variant in _TREE_VARIANTS:
        raise ValueError("这个算例只核对指定遍历序列，不做步骤排序。")
    candidates = [(index, frame["text"]) for index, frame in enumerate(steps, 1) if frame.get("text")]
    selected = list(dict.fromkeys(label for _, label in candidates))[:4]
    if len(selected) < 3:
        raise ValueError("这个算例没有三条可排序的步骤。")
    rotation = selected[1:] + selected[:1]
    prompt = "按实际执行顺序填写编号（用空格分隔）。\n" + "\n".join(
        f"{index}. {label}" for index, label in enumerate(rotation, 1)
    )
    return {"prompt": f"{description}\n{prompt}", "expected": [str(rotation.index(label) + 1) for label in selected],
            "field": "执行顺序", "form": form}
