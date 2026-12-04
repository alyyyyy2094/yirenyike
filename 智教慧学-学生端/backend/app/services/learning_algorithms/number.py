"""进制转换：只支持 2/8/16 进制与非负整数。"""
from __future__ import annotations


def format_base(value: int, base: int) -> str:
    if value < 0 or base not in (2, 8, 16):
        raise ValueError("只支持非负整数转 2/8/16 进制")
    return format(value, {2: "b", 8: "o", 16: "X"}[base])


def parse_base(text: str, base: int) -> int:
    if base not in (2, 8, 16):
        raise ValueError("只支持 2/8/16 进制")
    return int(text, base)


def base_steps(value: int, base: int) -> list[dict]:
    if value < 0 or base not in (2, 8, 16):
        raise ValueError("只支持非负整数转 2/8/16 进制")
    steps = []
    current = value
    while current:
        current, remainder = divmod(current, base)
        steps.append({"value": current, "remainder": remainder})
    return steps or [{"value": 0, "remainder": 0}]


def number_base_in_steps(text: str, base: int) -> list[dict]:
    if base not in (2, 8, 16):
        raise ValueError("只支持 2/8/16 进制")
    digits = text.strip().upper()
    if not digits:
        raise ValueError("进制串不能为空")
    steps = []
    for offset, char in enumerate(digits):
        power = len(digits) - offset - 1
        digit = int(char, base)
        steps.append({"digit": char, "power": power, "contribution": digit * (base ** power)})
    return steps
