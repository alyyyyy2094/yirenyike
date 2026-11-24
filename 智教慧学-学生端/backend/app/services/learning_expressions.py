"""有限单变量有理式的精确核对，保留约分前的定义域。"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from fractions import Fraction
from math import isqrt
import re

Polynomial = dict[int, Fraction]
_ONE = {0: Fraction(1)}
_NUMBER = re.compile(r"[+-]?[0-9]{1,12}(?:\.[0-9]{1,10}|/[0-9]{1,12})?")


def parse_number(text: str) -> Fraction:
    if not _NUMBER.fullmatch(text):
        raise ValueError("请输入整数、小数或分数。")
    try:
        return Fraction(text)
    except ZeroDivisionError:
        raise ValueError("分母不能为零。") from None


def _add(left: Polynomial, right: Polynomial, sign: int = 1) -> Polynomial:
    result = left.copy()
    for degree, coefficient in right.items():
        result[degree] = _bounded(result.get(degree, Fraction(0)) + sign * coefficient, degree)
    return {degree: value for degree, value in result.items() if value}


def _bounded(value: Fraction, degree: int) -> Fraction:
    if degree > 8 or value.numerator.bit_length() > 180 or value.denominator.bit_length() > 180:
        raise ValueError("式子的次数或系数超出核对范围，请分步检查。")
    return value


def _multiply(left: Polynomial, right: Polynomial) -> Polynomial:
    result: Polynomial = {}
    for left_degree, left_value in left.items():
        for right_degree, right_value in right.items():
            degree = left_degree + right_degree
            value = result.get(degree, Fraction(0)) + left_value * right_value
            result[degree] = _bounded(value, degree)
    return {degree: value for degree, value in result.items() if value}


def _zeros(polynomial: Polynomial) -> set[Fraction]:
    if not polynomial:
        raise ValueError("除式恒为零，请检查原式。")
    degree = max(polynomial)
    constant = polynomial.get(0, Fraction(0))
    linear = polynomial.get(1, Fraction(0))
    if degree == 0:
        return set()
    if degree == 1:
        return {-constant / linear}
    if degree != 2:
        raise ValueError("暂不能确定三次或更高次分母的全部零点。")
    quadratic = polynomial[2]
    discriminant = linear**2 - 4 * quadratic * constant
    if discriminant < 0:
        return set()
    numerator, denominator = isqrt(discriminant.numerator), isqrt(discriminant.denominator)
    if numerator**2 != discriminant.numerator or denominator**2 != discriminant.denominator:
        raise ValueError("分母有无理数零点，需补充定义域证明。")
    root = Fraction(numerator, denominator)
    return {(-linear + root) / (2 * quadratic), (-linear - root) / (2 * quadratic)}


@dataclass(frozen=True)
class RationalExpression:
    numerator: Polynomial
    denominator: Polynomial
    excluded: frozenset[Fraction] = frozenset()


def _read(text: str, variable: str) -> RationalExpression:
    source = text.strip().translate(str.maketrans({"×": "*", "÷": "/", "−": "-"})).replace("^", "**")
    if not re.fullmatch(rf"[0-9.\s()+*/{re.escape(variable)}-]+", source):
        raise ValueError("请输入数字、指定变量、括号和四则运算。")
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError:
        raise ValueError("请检查变量式的括号与运算符。") from None
    if sum(1 for _ in ast.walk(tree)) > 64:
        raise ValueError("变量式太长，请分步检查。")

    def visit(node) -> RationalExpression:
        if isinstance(node, ast.Constant):
            value = parse_number(ast.get_source_segment(source, node) or "")
            return RationalExpression({0: value} if value else {}, _ONE)
        if isinstance(node, ast.Name) and node.id == variable:
            return RationalExpression({1: Fraction(1)}, _ONE)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = visit(node.operand)
            numerator = _add({}, value.numerator, -1) if isinstance(node.op, ast.USub) else value.numerator
            return RationalExpression(numerator, value.denominator, value.excluded)
        if not isinstance(node, ast.BinOp):
            raise ValueError("仅支持单变量的有理式。")
        left, right = visit(node.left), visit(node.right)
        excluded = left.excluded | right.excluded
        if isinstance(node.op, (ast.Add, ast.Sub)):
            numerator = _add(
                _multiply(left.numerator, right.denominator), _multiply(right.numerator, left.denominator),
                -1 if isinstance(node.op, ast.Sub) else 1,
            )
            return RationalExpression(numerator, _multiply(left.denominator, right.denominator), excluded)
        if isinstance(node.op, ast.Mult):
            return RationalExpression(_multiply(left.numerator, right.numerator),
                                      _multiply(left.denominator, right.denominator), excluded)
        if isinstance(node.op, ast.Div):
            return RationalExpression(_multiply(left.numerator, right.denominator),
                                      _multiply(left.denominator, right.numerator),
                                      excluded | _zeros(right.numerator))
        if isinstance(node.op, ast.Pow) and isinstance(node.right, ast.Constant):
            power = node.right.value
            if type(power) is int and 0 <= power <= 8:
                numerator, denominator = _ONE, _ONE
                for _ in range(power):
                    numerator = _multiply(numerator, left.numerator)
                    denominator = _multiply(denominator, left.denominator)
                return RationalExpression(numerator, denominator, left.excluded)
        raise ValueError("仅支持四则运算和 0 到 8 的整数次幂。")

    return visit(tree.body)


def compare_expressions(left_text: str, right_text: str, variable: str, excluded: list[str]) -> dict:
    left, right = _read(left_text, variable), _read(right_text, variable)
    conditions = {parse_number(value.strip()) for value in excluded}
    left_domain, right_domain = left.excluded | conditions, right.excluded | conditions
    same_formula = _multiply(left.numerator, right.denominator) == _multiply(right.numerator, left.denominator)
    equal = same_formula and left_domain == right_domain
    excluded_values = [str(value) for value in sorted(left_domain | right_domain)]
    scope = f"共同定义域需排除 {variable} = {', '.join(excluded_values)}。" if excluded_values else ""
    if equal:
        summary = "在给定条件下，两式等价。"
    elif same_formula:
        summary = "两式在共同定义域内取值相同，两侧原式的定义域有差异。"
    else:
        summary = "两式经交叉相乘后得到不同多项式。"
    return {"kind": "expression", "equal": equal, "same_on_common_domain": same_formula,
            "excluded_left": [str(value) for value in sorted(left_domain)],
            "excluded_right": [str(value) for value in sorted(right_domain)],
            "summary": summary + scope}
