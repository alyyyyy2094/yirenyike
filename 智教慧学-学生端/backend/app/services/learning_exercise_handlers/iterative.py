"""非递归遍历与线索化练法。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_ITERATIVE_ALGORITHMS = {"tree_iterative"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm not in _ITERATIVE_ALGORITHMS or not steps:
        return None
    if arguments.tree_variant == "threaded_inorder":
        sequence = [str(frame["node"]) for frame in steps]
        if form == "operation":
            index = max(1, (len(steps) + 1) // 2)
            frame = steps[index - 1]
            expected = [str(frame["successor"])] if frame["successor"] is not None else ["无"]
            return {
                "prompt": f"{description}\n{frame['node']} 的中序后继是谁？没有后继请填「无」。",
                "expected": expected, "field": "中序后继", "form": form,
            }
        if form in ("state", "fault"):
            expected = tokens(sequence)
            if form == "state":
                return {
                    "prompt": f"{description}\n按中序顺序填写全部节点。",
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
                "prompt": (f"{description}\n有人记录的中序序列为 {'、'.join(wrong)}。"
                           "请按中序顺序纠正。"),
                "expected": expected, "alternative": wrong, "field": "中序序列", "form": form,
            }
    else:
        if form == "operation":
            index = max(1, (len(steps) + 1) // 2)
            frame = steps[index - 1]
            return {
                "prompt": f"{description}\n第 {index} 步访问哪个节点？",
                "expected": [str(frame["node"])], "field": "访问节点", "form": form,
                "choices": [{"id": f"node-{position}", "label": str(frame["node"])}
                            for position, frame in enumerate(steps, 1)],
            }
        if form in ("state", "fault"):
            index = max(1, (len(steps) + 1) // 2)
            frame = steps[index - 1]
            expected = tokens(frame["visited"])
            if form == "state":
                return {
                    "prompt": f"{description}\n第 {index} 步后，按访问顺序填写已访问节点。",
                    "expected": expected, "field": "已访问序列", "form": form,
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
                "prompt": (f"{description}\n有人记录第 {index} 步后的已访问序列为 "
                           f"{'、'.join(wrong)}。请纠正。"),
                "expected": expected, "alternative": wrong, "field": "已访问序列", "form": form,
            }
    return None
