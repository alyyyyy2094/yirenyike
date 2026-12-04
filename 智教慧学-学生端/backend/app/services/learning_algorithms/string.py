"""串与表达式：KMP、后缀表达式、表达式树和括号匹配。"""
from __future__ import annotations

import random


def kmp_next(pattern: str) -> list[int]:
    """严蔚敏口径的 next 数组（下标从 1 起，next[1]=0）。"""
    m = len(pattern)
    nxt = [0] * (m + 1)
    if m == 0:
        return []
    nxt[1] = 0
    j, k = 1, 0
    while j < m:
        if k == 0 or pattern[j - 1] == pattern[k - 1]:
            j += 1
            k += 1
            nxt[j] = k
        else:
            k = nxt[k]
    return nxt[1:m + 1]


def zero_based_kmp_next(pattern: str) -> list[int]:
    return [index - 1 for index in kmp_next(pattern)]


def kmp_match_trace(text: str, pattern: str) -> dict:
    next_values = zero_based_kmp_next(pattern)
    steps = []
    i = j = 0
    while i < len(text) and j < len(pattern):
        frame = dict(text_index=i, pattern_index=j, offset=i - j)
        if text[i] == pattern[j]:
            frame["text"] = f"位置 {i} 与模式串位置 {j} 相同，两个指针后移。"
            i += 1
            j += 1
        else:
            fallback = next_values[j]
            if fallback >= 0:
                frame["text"] = f"失配，按 next[{j}] = {fallback} 回退模式串。"
                j = fallback
            else:
                frame["text"] = "模式串首字符失配，主串指针后移一格。"
                i += 1
        steps.append(frame)
    found = i - j if j == len(pattern) else None
    steps.append(dict(
        text=f"从下标 {found} 开始匹配成功。" if found is not None else "已检查完主串，没有找到匹配。",
        text_index=None, pattern_index=None, offset=found if found is not None else i - j,
    ))
    return dict(text=text, pattern=pattern, next=next_values, found_index=found, steps=steps)


def evaluate_postfix(text: str) -> int:
    tokens = text.split()
    if len(tokens) == 1 and len(tokens[0]) > 1:
        tokens = list(tokens[0])
    stack: list[int] = []
    for token in tokens:
        if token in ("+", "-", "*"):
            right, left = stack.pop(), stack.pop()
            stack.append(left + right if token == "+" else left - right if token == "-" else left * right)
        else:
            stack.append(int(token))
    if len(stack) != 1:
        raise ValueError("后缀表达式不完整")
    return stack[0]


def expression_steps(text: str) -> list[dict]:
    tokens = text.split()
    if len(tokens) == 1 and len(tokens[0]) > 1:
        tokens = list(tokens[0])
    stack: list[int] = []
    steps = []
    for token in tokens:
        if token in ("+", "-", "*"):
            right, left = stack.pop(), stack.pop()
            value = left + right if token == "+" else left - right if token == "-" else left * right
            stack.append(value)
            steps.append({"token": token, "stack": list(stack)})
        else:
            stack.append(int(token))
            steps.append({"token": token, "stack": list(stack)})
    return steps


class ExprNode:
    __slots__ = ("value", "left", "right")

    def __init__(self, value: str, left=None, right=None):
        self.value = value
        self.left = left
        self.right = right


def expr_infix(node: ExprNode) -> str:
    if node.left is None:
        return node.value
    return f"({expr_infix(node.left)}{node.value}{expr_infix(node.right)})"


def expr_postfix(node: ExprNode) -> str:
    if node.left is None:
        return node.value
    return f"{expr_postfix(node.left)}{expr_postfix(node.right)}{node.value}"


def expr_preorder(node: ExprNode) -> str:
    if node.left is None:
        return node.value
    return f"{node.value}{expr_preorder(node.left)}{expr_preorder(node.right)}"


def random_expr(rng: random.Random, leaves: list[str]) -> ExprNode:
    if len(leaves) == 1:
        return ExprNode(leaves[0])
    split = rng.randint(1, len(leaves) - 1)
    return ExprNode(rng.choice(["+", "-", "*"]),
                    random_expr(rng, leaves[:split]), random_expr(rng, leaves[split:]))


def eval_expr(node: ExprNode) -> int:
    if node.left is None:
        return int(node.value)
    left, right = eval_expr(node.left), eval_expr(node.right)
    if node.value == "+":
        return left + right
    if node.value == "-":
        return left - right
    return left * right


def bracket_match(sequence: str) -> dict:
    """栈模拟括号匹配；返回是否合法、多余右括号位置与未闭合左括号数。"""
    stack: list[int] = []
    extra_close = None
    for position, char in enumerate(sequence, 1):
        if char == "(":
            stack.append(position)
        elif stack:
            stack.pop()
        else:
            extra_close = position
            break
    if extra_close is not None:
        kind = "extra_close"
    elif stack:
        kind = "unclosed"
    else:
        kind = "valid"
    return {"kind": kind, "extra_close": extra_close, "unclosed": len(stack)}
