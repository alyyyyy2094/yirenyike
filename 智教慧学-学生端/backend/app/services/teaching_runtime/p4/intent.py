"""跨轮演示条件和等待输入的边界。"""
from __future__ import annotations

import re
from typing import Any


PROCESS_REQUEST = re.compile(r"流程(?:演示)?图|拆分.{0,16}合并|分治流程|递归(?:拆分|过程)|完整(?:的)?演示")
_CHANGE_PRESENTATION = re.compile(
    r"(?:换|改)(?:成|用)?(?:一?种|个)?(?:演示|展示|呈现)(?:方法|方式|形式)|换个(?:画法|表现形式)|换一种(?:图|画法)"
)
_TABLE_PRESENTATION = re.compile(r"(?:换成|改用|改成|用|看|以)\s*(?:逐趟)?表格|表格(?:展示|演示)")
LONGER_ARRAY = re.compile(r"(?:更长(?:一些|一点)?|长(?:一些|一点|点)|多(?:一些|一点|点)元素)|数组.{0,5}太短")
_PROCEED_WITH = re.compile(
    r"^(?:(?:能不能|可以|给我|帮我|请|改成|改用|换成|先|再|来个|来一个|完整的)\s*)*"
    r"(?:讲解|讲一下|讲讲|解释|演示|演算|出题|画.{0,8}图|流程(?:演示)?图)"
)
_STOP_PRACTICE = re.compile(r"^(?:先)?(?:不练了|不做了|不答了|退出|跳过|结束(?:这次)?练习)[，,。；;\s]*")


def presentation_request(message: str) -> str:
    if _TABLE_PRESENTATION.search(message):
        return "table"
    if _CHANGE_PRESENTATION.search(message):
        return "alternate"
    return ""


def resumed_request(answer: str) -> str | None:
    """明确请求下一动作时，松开普通带练的等待；保留原句供路由。"""
    answer = answer.strip()
    remainder = _STOP_PRACTICE.sub("", answer)
    if remainder != answer or _PROCEED_WITH.match(answer):
        return remainder
    return None


def demo_discrepancy(expected: dict[str, Any], name: str, arguments: dict, data: dict | None) -> list[str]:
    """可验证的演示要求与实际执行必须一致，才允许发布工具产物。"""
    if not expected:
        return []
    if name == "demonstrate_method":
        required = expected.get("method")
        differences = ["method"] if required and (data or arguments).get("method") != required else []
        if expected.get("recursive_merge"):
            differences.append("process_steps")
        return differences
    if name != "simulate_example":
        return []
    differences = [key for key, value in expected.get("parameters", {}).items() if arguments.get(key) != value]
    if expected.get("algorithm") and (data or arguments).get("algorithm") != expected["algorithm"]:
        differences.append("algorithm")
    actual_method = data.get("method") if data is not None else arguments.get("path_method", "dijkstra")
    if expected.get("method") in {"dijkstra", "floyd"} and actual_method != expected["method"]:
        differences.append("method")
    if expected.get("min_values", 0) > len(arguments.get("values") or []):
        differences.append("array_length")
    if data is not None and expected.get("recursive_merge") and not {"split", "merge"} <= {
        step.get("phase") for step in data.get("process_steps", []) if isinstance(step, dict)
    }:
        differences.append("process_steps")
    return differences
