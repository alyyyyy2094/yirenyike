"""散列练法：写入下标、槽位表和新表长。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_HASH_ALGORITHMS = {"hash_trace"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm not in _HASH_ALGORITHMS or not steps:
        return None
    if form == "operation":
        index = max(1, len(steps) // 2)
        frame = steps[index - 1]
        prompt = f"第 {index} 个关键字 {frame['key']} 写入哪个下标？"
        return {
            "prompt": f"{description}\n{prompt}", "expected": [str(frame["index"])],
            "field": "写入下标", "form": form,
            "choices": [{"id": f"slot-{position}", "label": str(position)}
                        for position in range(len(frame.get("slots") or ()))],
        }
    if form == "state":
        frame = steps[-1]
        if arguments.hash_method == "rehash":
            return {
                "prompt": f"{description}\n扩容后的新表长度是多少？",
                "expected": [str(frame["new_size"])], "field": "新表长度", "form": form,
            }
        return {
            "prompt": (f"{description}\n按槽位顺序填写当前哈希表，"
                       "空槽写「空」，同槽多个关键字用箭头连接。"),
            "expected": tokens(frame["slots"]), "field": "哈希表", "form": form,
        }
    if form == "fault":
        frame = steps[-1]
        if arguments.hash_method == "rehash":
            wrong = str(int(frame["new_size"]) + 1)
            return {
                "prompt": (f"{description}\n有人记录扩容后的新表长度为 {wrong}。请纠正。"),
                "expected": [str(frame["new_size"])], "alternative": [wrong],
                "field": "新表长度", "form": form,
            }
        expected = tokens(frame["slots"])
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
            wrong[0] = "空" if wrong[0] != "空" else "0"
        return {
            "prompt": (f"{description}\n有人记录的哈希表槽位为 {'、'.join(wrong)}。"
                       "请按槽位顺序纠正，空槽写「空」。"),
            "expected": expected, "alternative": wrong, "field": "哈希表", "form": form,
        }
    return None
