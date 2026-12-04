"""基础练法：括号匹配、表达式求值和进制转换。"""
from __future__ import annotations

from app.services.learning_exercise_handlers.common import ExerciseContext, tokens

_BASIC_ALGORITHMS = {"bracket_match", "expression_eval", "number_base_out", "number_base_in"}


def handle(ctx: ExerciseContext) -> dict | None:
    arguments, steps, description, form = ctx.arguments, ctx.steps, ctx.description, ctx.form
    if arguments.algorithm not in _BASIC_ALGORITHMS or not steps:
        return None
    if form == "operation":
        index = max(1, (len(steps) + 1) // 2)
        frame = steps[index - 1]
        if arguments.algorithm == "bracket_match":
            field, expected = "栈动作", [frame["action"]]
            prompt = f"第 {index} 个字符 {frame['char']} 应做什么？"
        elif arguments.algorithm == "expression_eval":
            field, expected = "当前 token", [frame["token"]]
            prompt = f"第 {index} 个 token 是什么？"
        elif arguments.algorithm == "number_base_out":
            field, expected = "本步余数", [str(frame["remainder"])]
            prompt = f"第 {index} 步的余数是多少？"
        else:
            field, expected = "本步贡献", [str(frame["contribution"])]
            prompt = f"第 {index} 位的位权贡献是多少？"
        return {"prompt": f"{description}\n{prompt}", "expected": expected,
                "field": field, "form": form}
    if form in ("state", "fault"):
        if arguments.algorithm == "bracket_match":
            expected = tokens(steps[-1]["stack"])
            field = "栈"
        elif arguments.algorithm == "expression_eval":
            expected = tokens(steps[-1]["stack"])
            field = "操作数栈"
        elif arguments.algorithm == "number_base_out":
            expected = ["".join(format(value, "X") for value in reversed(steps[-1]["remainders"])) or "0"]
            field = "进制结果"
        else:
            expected = [str(steps[-1]["total"])]
            field = "十进制值"
        if form == "state":
            return {
                "prompt": f"{description}\n操作完成后填写{field}。",
                "expected": expected, "field": field, "form": form,
            }
        wrong = list(expected)
        if wrong and len(wrong[0]) > 1:
            wrong[0] = wrong[0][:-1] + ("0" if wrong[0][-1] != "0" else "1")
        elif wrong:
            wrong[0] = "0" if wrong[0] != "0" else "1"
        return {
            "prompt": f"{description}\n有人记录的{field}为 {'、'.join(wrong)}。请纠正。",
            "expected": expected, "alternative": wrong, "field": field, "form": form,
        }
    return None
