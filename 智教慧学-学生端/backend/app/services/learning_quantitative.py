"""通用教学复算，输入为有限的算术式或同单位观测值。"""
from __future__ import annotations

import ast
from fractions import Fraction
from operator import add, mul, sub, truediv
import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.services.learning_expressions import compare_expressions, parse_number

_ARITHMETIC = {ast.Add: add, ast.Sub: sub, ast.Mult: mul, ast.Div: truediv}
NumericText = Annotated[str, Field(min_length=1, max_length=26)]
UnitText = Annotated[str, Field(min_length=1, max_length=24, pattern=r"^[^\r\n]*$")]
_LINEAR_UNITS = {
    "m": ("长度", Fraction(1)), "cm": ("长度", Fraction(1, 100)),
    "mm": ("长度", Fraction(1, 1000)), "km": ("长度", Fraction(1000)),
    "s": ("时间", Fraction(1)), "ms": ("时间", Fraction(1, 1000)),
    "min": ("时间", Fraction(60)), "h": ("时间", Fraction(3600)),
    "kg": ("质量", Fraction(1)), "g": ("质量", Fraction(1, 1000)), "mg": ("质量", Fraction(1, 1000000)),
    "L": ("体积", Fraction(1)), "mL": ("体积", Fraction(1, 1000)),
}
_UNIT_CONVERSIONS = {
    **{unit: (*conversion, Fraction(0)) for unit, conversion in _LINEAR_UNITS.items()},
    "°C": ("温度", Fraction(1), Fraction(0)),
    "℃": ("温度", Fraction(1), Fraction(0)),
    "°F": ("温度", Fraction(5, 9), Fraction(-160, 9)),
    "K": ("温度", Fraction(1), Fraction(-5463, 20)),
}


class QuantitativeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    expression: str | None = Field(default=None, max_length=160)
    comparison: str | None = Field(default=None, max_length=160)
    observations: list[NumericText] | None = Field(default=None, min_length=1, max_length=80)
    observation_units: list[UnitText] | None = Field(default=None, min_length=1, max_length=80)
    unit: str = Field(default="", max_length=24, pattern=r"^[^\r\n]*$")
    variable: str | None = Field(default=None, pattern=r"^[A-Za-z]$")
    excluded: list[NumericText] = Field(default_factory=list, max_length=8)


def _bounded(value: Fraction) -> Fraction:
    if value.numerator.bit_length() > 180 or value.denominator.bit_length() > 180:
        raise ValueError("这个式子的中间值超过复算范围，请分步核对。")
    return value


def _expression(text: str) -> Fraction:
    source = text.strip().replace("×", "*").replace("÷", "/").replace("−", "-")
    if not source or not re.fullmatch(r"[0-9.\s()+*/-]+", source):
        raise ValueError("目前可复算数字、括号和加减乘除。")
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError:
        raise ValueError("算式不完整，请检查括号和运算符。") from None
    if sum(1 for _ in ast.walk(tree)) > 64:
        raise ValueError("算式太长，请拆成几步。")

    def calculate(node) -> Fraction:
        if isinstance(node, ast.Constant):
            return parse_number(ast.get_source_segment(source, node) or "")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = calculate(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and type(node.op) in _ARITHMETIC:
            left, right = calculate(node.left), calculate(node.right)
            if isinstance(node.op, ast.Div) and right == 0:
                raise ValueError("除数为零，算式在这一步没有定义。")
            return _bounded(_ARITHMETIC[type(node.op)](left, right))
        raise ValueError("目前可复算数字、括号和加减乘除。")

    return calculate(tree.body)


def analyze(args: QuantitativeInput) -> dict:
    if args.observation_units is not None and (
        args.observations is None or len(args.observation_units) != len(args.observations)
    ):
        raise ValueError("请为每条观测提供一个对应单位。")
    if args.variable:
        if not args.expression or not args.comparison or args.observations is not None:
            raise ValueError("请给出左右两个含指定变量的式子和已排除的取值。")
        return compare_expressions(args.expression, args.comparison, args.variable, args.excluded)
    if args.excluded:
        raise ValueError("核对定义域时请给出变量。")
    if args.expression and args.observations is None:
        actual = _expression(args.expression)
        comparison = _expression(args.comparison) if args.comparison is not None else None
        return {
            "kind": "arithmetic", "exact": str(actual), "unit": args.unit,
            "equal": (actual == comparison) if comparison is not None else None,
            "summary": f"算式的精确值是 {actual}。"
                       + (f" 对照算式等于 {comparison}。" if comparison is not None else ""),
        }
    if args.observations is None or args.expression is not None or args.comparison is not None:
        raise ValueError("请提供待复算的算式，或一列已经统一单位的观测值。")
    values = [parse_number(row.strip()) for row in args.observations]
    unit = args.unit.strip()
    if args.observation_units is not None:
        original_units = [entry.strip() for entry in args.observation_units]
        if not unit and len(set(original_units)) == 1:
            unit = original_units[0]
        if not unit or not all(original_units):
            raise ValueError("请给每条观测标出单位，并指定汇总单位。")
        values = [_converted(value, original, unit) for value, original in zip(values, original_units)]
    mean = sum(values) / len(values)
    suffix = f" {unit}" if unit else ""
    lowest, highest = min(values), max(values)
    return {
        "kind": "table", "count": len(values), "unit": unit,
        "minimum": str(lowest), "maximum": str(highest), "mean": str(mean),
        "summary": f"共有 {len(values)} 条同单位观测值，最小值 {float(lowest):.10g}{suffix}，"
                   f"最大值 {float(highest):.10g}{suffix}，算术平均值约为 {float(mean):.10g}{suffix}。",
    }


def _converted(value: Fraction, original: str, target: str) -> Fraction:
    if original == target:
        return value
    origin_rule = _UNIT_CONVERSIONS.get(original)
    target_rule = _UNIT_CONVERSIONS.get(target)
    if origin_rule is None or target_rule is None:
        raise ValueError("这个单位组合暂时无法换算，请给出统一单位后的观测值。")
    origin_dimension, origin_scale, origin_offset = origin_rule
    target_dimension, target_scale, target_offset = target_rule
    if origin_dimension != target_dimension:
        raise ValueError("两种单位测量的量不同，不能汇总。")
    return (value * origin_scale + origin_offset - target_offset) / target_scale
