"""快排帧级检查点的共享入口：P3 与 P4 共用同一套题面和判分。

只做确定性复算：题面、正确答案、选项与作答后的完整一趟划分都由
``quick_partition`` 演算得到，不调用模型，也不写正式判分或掌握度。

放在中立位置而不是 ``p4`` 下，是因为 P3 回退路径同样需要提供这个检查点；
``pilot`` 等 P4 模块一律在函数内延迟导入，避免包初始化时的循环依赖。
"""
from __future__ import annotations

import re
from typing import Any

# 学生明确要求“先别告诉、让自己猜”的意图；与 P4 入口保持同一份正则。
GUESS_CHECKPOINT = re.compile(r"让我猜|猜一次|先猜|先别告诉|别告诉|不要告诉|我想自己")
QUICK_SORT = re.compile(r"快排|快速排序")

_CHECKPOINT_FIELDS = frozenset({
    "high_stop", "high_value", "left_fill", "left_stop", "left_value",
    "pivot_index", "partition",
})


def field_for(message: str) -> str:
    """从学生原话选择要预测的决策节点；未指明时保持首问的 low 停位值。"""
    text = message or ""
    if re.search(r"划分后|划分完|完整数组|最终数组|结果数组|排列成", text):
        return "partition"
    if re.search(r"枢轴.*下标|枢轴.*位置|归位.*下标|落在.*下标|pivot_position", text, re.I):
        return "pivot_index"
    if re.search(r"左坑.*写回|写回.*左坑|填入.*左坑", text):
        return "left_fill"
    if re.search(r"(?:high|右指针)\s*(?:停|停留).*?(?:值|元素)|(?:小于|小于等于)枢轴的值", text, re.I):
        return "high_value"
    if re.search(r"(?:high|右指针)\s*(?:首次)?\s*(?:停|停留)|右指针停在", text, re.I):
        return "high_stop"
    if re.search(r"(?:low|左指针)\s*(?:首次)?\s*(?:停|停留).*下标|左指针停.*下标", text, re.I):
        return "left_stop"
    return "left_value"


def looks_like_quick_sort_guess(message: str) -> bool:
    """是否是在快排演示中要求先猜一次的请求。"""
    text = message or ""
    return bool(GUESS_CHECKPOINT.search(text) and QUICK_SORT.search(text))


def parse_quick_partition(message: str):
    """解析快排题面；无法识别时返回 None，输入冲突时抛出 ValueError。"""
    from app.services.teaching_runtime.p4 import pilot

    return pilot.parse_prompt("quick_partition", message)


def build_checkpoint(arguments: dict[str, Any], *,
                     field: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """按已校验参数生成检查点与完整一趟演算结果。"""
    from app.services.learning_tool_service import ExampleInput, simulate_example
    from app.services.teaching_runtime.p4 import pilot

    args = {
        "algorithm": "quick_partition",
        "values": list(arguments["values"]),
        "pivot_index": int(arguments.get("pivot_index", 0)),
        "partition_scheme": arguments.get("partition_scheme") or "pit",
    }
    ExampleInput.model_validate(args)
    problem = pilot.Partition(values=args["values"], pivot_index=args["pivot_index"])
    chosen = field if field in _CHECKPOINT_FIELDS else "left_value"
    question = pilot.Question(problem=problem, field=chosen)
    expected = pilot.expected(question)
    data = simulate_example(ExampleInput.model_validate({**args, "mode": "demonstrate"}))
    options = pilot.checkpoint_options(question)
    checkpoint = {
        "version": 1,
        "field": chosen,
        "expected": list(expected),
        "parameters": args,
        "options": options,
        "prompt": question.prompt() + "\n\n回答前不显示后面的帧；作答后展示完整一趟划分。",
    }
    return checkpoint, data


def grade_checkpoint(checkpoint: dict[str, Any], raw: str) -> dict[str, Any] | None:
    """复算学生作答。

    返回 None 表示作答无法识别（应重新提示）；检查点结构失效时抛出
    ``KeyError``/``TypeError``/``ValueError``，由调用方按版本过期处理。
    """
    from app.services.learning_tool_service import ExampleInput, simulate_example
    from app.services.teaching_runtime.p4 import pilot

    parameters = dict(checkpoint["parameters"])
    question = pilot.Question(
        problem=pilot.Partition(
            values=parameters["values"], pivot_index=parameters.get("pivot_index", 0),
        ),
        field=checkpoint.get("field") or "left_value",
    )
    expected = tuple(str(item) for item in checkpoint["expected"])
    text = str(raw or "").strip()
    parsed = pilot.parse_answer(question, text) if text else None
    if parsed is None:
        return None
    args = {
        **parameters,
        "algorithm": "quick_partition",
        "partition_scheme": parameters.get("partition_scheme") or "pit",
        "mode": "demonstrate",
    }
    data = simulate_example(ExampleInput.model_validate(args))
    return {
        "parsed": parsed,
        "expected": expected,
        "correct": parsed == expected,
        "data": data,
        "parameters": parameters,
    }


__all__ = [
    "GUESS_CHECKPOINT",
    "QUICK_SORT",
    "build_checkpoint",
    "field_for",
    "grade_checkpoint",
    "looks_like_quick_sort_guess",
    "parse_quick_partition",
]
