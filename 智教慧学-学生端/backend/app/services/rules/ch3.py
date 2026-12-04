"""第3章 栈、队列与数组：3.1～3.5 小节与表达式/进制方法规则。"""
from __future__ import annotations

import random
from app.services.learning_verification_rules import VerificationInstance
from app.services.rules.common import _concept, _distinct, _index, _make, _seq


class _ExprNode:
    __slots__ = ("value", "left", "right")

    def __init__(self, value: str, left=None, right=None):
        self.value = value
        self.left = left
        self.right = right


def _expr_infix(node: _ExprNode) -> str:
    if node.left is None:
        return node.value
    return f"({_expr_infix(node.left)}{node.value}{_expr_infix(node.right)})"


def _expr_postfix(node: _ExprNode) -> str:
    if node.left is None:
        return node.value
    return f"{_expr_postfix(node.left)}{_expr_postfix(node.right)}{node.value}"


def _expr_preorder(node: _ExprNode) -> str:
    if node.left is None:
        return node.value
    return f"{node.value}{_expr_preorder(node.left)}{_expr_preorder(node.right)}"


def _random_expr(rng: random.Random, leaves: list[str]) -> _ExprNode:
    if len(leaves) == 1:
        return _ExprNode(leaves[0])
    split = rng.randint(1, len(leaves) - 1)
    return _ExprNode(rng.choice(["+", "-", "*"]),
                     _random_expr(rng, leaves[:split]), _random_expr(rng, leaves[split:]))


def _section_3_1(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"3.1:{seed}")
    values = rng.sample(range(1, 10), rng.randint(3, 5))
    operations = []
    stack = []
    for value in values:
        operations.append(("push", value))
        stack.append(value)
        if len(stack) > 1 and rng.random() < 0.4:
            operations.append(("pop", None))
            stack.pop()
    if not stack:
        operations.append(("push", rng.randint(1, 9)))
        stack.append(operations[-1][1])
    while len(stack) < 2:
        value = rng.choice([item for item in range(1, 10) if item not in stack])
        operations.append(("push", value))
        stack.append(value)
    if rng.random() < 0.5:
        correct = _seq(list(reversed(stack)))
        ask = "stack_sequence"
        question = "执行完后，从栈顶到栈底的元素序列是（ ）。"
        distractors = _distinct(correct, [
            _seq(stack), _seq(stack[:-1]), _seq(stack[1:]),
            _seq(list(reversed(stack))[1:] + [stack[-1]]), _seq(values),
        ], 3)
    else:
        correct = str(stack[-1])
        ask = "stack_top"
        question = "执行完后，栈顶元素是（ ）。"
        others = [str(item) for item in stack if item != stack[-1]] + [str(item) for item in values]
        distractors = _distinct(correct, others, 3)
    ops_text = "；".join(f"{index + 1}) 入栈 {value}" if action == "push" else f"{index + 1}) 出栈"
                            for index, (action, value) in enumerate(operations))
    description = f"顺序栈初始为空，依次执行：{ops_text}。{question}"
    return _make(
        "section.3.1.v1", "section.3.1", description, correct, distractors,
        f"按后进先出模拟，最终栈内容（栈底到栈顶）为 [{', '.join(str(v) for v in stack)}]。",
        "入栈先判满、出栈先判空；栈顶是最后入栈且未出栈的元素。",
        {"operations": operations, "stack": stack, "ask": ask}, difficulty, seed,
    )


def _section_3_2(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"3.2:{seed}")
    count = rng.randint(3, 5)
    leaves = [chr(ord("A") + index) for index in range(count)]
    tree = _random_expr(rng, leaves)
    infix = _expr_infix(tree)
    if infix.startswith("(") and infix.endswith(")"):
        infix = infix[1:-1]
    postfix = _expr_postfix(tree)
    ask = "postfix" if _index(f"3.2.ask:{seed}", 2) == 0 else "token"
    if ask == "token":
        position = rng.randint(1, len(postfix))
        correct = postfix[position - 1]
        distractors = _distinct(correct, list(postfix) + list(tree.value), 3)
        question = (
            f"中缀表达式 {infix} 转换为后缀表达式后，"
            f"第 {position} 个符号是（ ）。"
        )
        explanation = f"后缀表达式为 {postfix}，第 {position} 个符号是 {correct}。"
        instance = {"infix": infix, "postfix": postfix, "ask": ask, "position": position}
    else:
        correct = postfix
        distractors = _distinct(correct, [
            _expr_preorder(tree),
            _expr_postfix(_ExprNode(tree.value, tree.right, tree.left)),
            "".join(reversed(correct)),
        ], 3)
        question = f"中缀表达式 {infix} 对应的后缀表达式是（ ）。"
        explanation = f"按运算符优先级和括号把运算符移到操作数之后，得到 {correct}。"
        instance = {"infix": infix, "postfix": correct, "ask": ask}
    return _make(
        "section.3.2.v1", "section.3.2", question, correct, distractors, explanation,
        "遇到操作数直接输出，遇到运算符按优先级出栈；括号决定局部顺序。",
        instance, difficulty, seed,
    )


def _eval_expr(node: _ExprNode) -> int:
    if node.left is None:
        return int(node.value)
    left, right = _eval_expr(node.left), _eval_expr(node.right)
    if node.value == "+":
        return left + right
    if node.value == "-":
        return left - right
    return left * right


def _expression_eval_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"3.2.eval:{seed}")
    for _ in range(32):
        leaves = [str(rng.randint(1, 9)) for _ in range(rng.randint(3, 5))]
        tree = _random_expr(rng, leaves)
        value = _eval_expr(tree)
        if 0 <= value < 1000:
            break
    else:  # pragma: no cover - 固定种子的兜底，避免负数/过大结果
        raise ValueError("无法生成非负表达式")
    postfix = " ".join(_expr_postfix(tree))
    ask = "value" if _index(f"expr.ask:{seed}", 2) == 0 else "postfix"
    if ask == "postfix":
        correct = postfix
        distractors = _distinct(correct, [
            " ".join(_expr_preorder(tree)), " ".join(reversed(postfix.split())),
            " ".join(postfix.split()[1:] + postfix.split()[:1]),
        ], 3)
        question = f"中缀表达式 {_expr_infix(tree)} 对应的后缀表达式是（ ）。"
        explanation = f"按运算符优先级和括号转换为后缀表达式，得到 {correct}。"
    else:
        correct = str(value)
        distractors = _distinct(correct, [value + 1, value - 1, value + 2, value * 2], 3)
        question = f"后缀表达式 {postfix} 的值为（ ）。"
        explanation = "从左到右扫描后缀表达式：操作数入栈，遇运算符弹出两个操作数计算后把结果压回，最后栈顶即答案。"
    return _make(
        "section.3.2.expression_eval.v1", "section.3.2", question, correct, distractors,
        explanation, "先算靠前的运算符；减法和乘法注意两个操作数的先后顺序。",
        {"method": "expression_eval", "postfix": postfix, "value": value, "ask": ask},
        difficulty, seed,
    )


def _number_base_out_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"3.2.base-out:{seed}")
    value = rng.randint(10, 255)
    base, name, code = rng.choice([(2, "二进制", "b"), (8, "八进制", "o"), (16, "十六进制", "X")])
    result = format(value, code)
    others = [format(value + 1, code), format(value - 1, code)]
    others.extend(format(value, other) for other in ("b", "o", "X") if other != code)
    others.append(result[::-1])
    ask = "result" if _index(f"base-out.ask:{seed}", 2) == 0 else "digits"
    if ask == "digits":
        correct = str(len(result))
        distractors = _distinct(correct, [str(len(result) - 1), str(len(result) + 1),
                                          str(base), str(value % base + 1)], 3)
        question = f"十进制数 {value} 转换为{name}后，共有多少位数字？"
        explanation = f"{value} 的{name}表示为 {result}，共 {correct} 位。"
    else:
        correct = result
        distractors = _distinct(correct, others, 3)
        suffix = "（字母用大写）" if base == 16 else ""
        question = f"十进制数 {value} 转换为{name}{suffix}的结果是（ ）。"
        explanation = f"用 {value} 反复除以 {base} 取余数，再把余数逆序排列，得到 {correct}。"
    return _make(
        "section.3.2.number_base_out.v1", "section.3.2", question, correct, distractors,
        explanation, "除基取余、逆序排列；十六进制余数 10～15 写成 A～F。",
        {"method": "number_base_out", "value": value, "base": base,
         "result": result, "ask": ask},
        difficulty, seed,
    )


def _number_base_in_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"3.2.base-in:{seed}")
    value = rng.randint(10, 255)
    base, name, code = rng.choice([(2, "二进制", "b"), (8, "八进制", "o"), (16, "十六进制", "X")])
    text = format(value, code)
    ask = "value" if _index(f"base-in.ask:{seed}", 2) == 0 else "weight"
    if ask == "weight":
        correct = str(base ** (len(text) - 1))
        distractors = _distinct(correct, [str(base ** len(text)), str(base ** (len(text) - 2)),
                                          str(base), str(len(text))], 3)
        question = f"{name}数 {text} 的最高位（最左边一位）的位权是（ ）。"
        explanation = f"{name}数共 {len(text)} 位，最高位是第 {len(text) - 1} 位，位权为 {base}^{len(text) - 1}={correct}。"
    else:
        correct = str(value)
        distractors = _distinct(correct, [value + 1, value - 1, value + base, int(text[::-1], base)], 3)
        question = f"{name}数 {text} 对应的十进制数是（ ）。"
        explanation = f"按位权展开：从右往左第 k 位乘以 {base}^k，再求和，得到 {value}。"
    return _make(
        "section.3.2.number_base_in.v1", "section.3.2", question, correct, distractors,
        explanation, "从最低位开始编号 0，各位数字乘以基数的位权后相加。",
        {"method": "number_base_in", "value": value, "base": base,
         "text": text, "ask": ask},
        difficulty, seed,
    )


def _section_3_4(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("栈是后进先出结构", True),
        ("队列是先进先出结构", True),
        ("栈的插入和删除都在栈顶进行", True),
        ("队列在队尾插入、队头删除", True),
        ("栈和队列都是线性结构", True),
        ("递归调用通常使用栈", True),
        ("栈是先进先出结构", False),
        ("队列是后进先出结构", False),
        ("栈可以在任意位置插入", False),
        ("队列可以在队头插入", False),
        ("栈和队列都是非线性结构", False),
        ("广度优先搜索通常使用栈", False),
    ]
    return _concept(seed, "section.3.4", "section.3.4.v1", "栈与队列的比较", facts, difficulty)


def _section_3_5(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"3.5:{seed}")
    size = rng.randint(5, 7)
    adjacency = {index: [] for index in range(1, size + 1)}
    for node in range(2, size + 1):
        parent = rng.randint(1, node - 1)
        adjacency[parent].append(node)
        adjacency[node].append(parent)
    for neighbors in adjacency.values():
        neighbors.sort()
    method = rng.choice(["bfs", "dfs"])
    order = []
    if method == "bfs":
        from collections import deque
        queue = deque([1]); seen = {1}
        while queue:
            node = queue.popleft(); order.append(node)
            for neighbor in adjacency[node]:
                if neighbor not in seen:
                    seen.add(neighbor); queue.append(neighbor)
        method_text = "广度优先搜索（队列）"
    else:
        stack = [1]; seen = set()
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node); order.append(node)
            for neighbor in reversed(adjacency[node]):
                if neighbor not in seen:
                    stack.append(neighbor)
        method_text = "深度优先搜索（栈，按邻接点升序访问）"
    correct = " ".join(str(node) for node in order)
    distractors = _distinct(correct, [
        _seq(list(reversed(order))),
        _seq(sorted(order)),
        _seq([order[0]] + sorted(order[1:])),
        _seq(order[1:] + order[:1]),
        _seq(order[-1:] + order[:-1]),
    ], 3)
    edges = ", ".join(f"{a}-{b}" for a in adjacency for b in adjacency[a] if a < b)
    question = (
        f"无向图顶点 1～{size}，边为 {{{edges}}}，邻接点按编号升序访问。"
        f"从顶点 1 出发做{method_text}，访问序列是（ ）。"
    )
    return _make(
        "section.3.5.v1", "section.3.5", question, correct, distractors,
        f"按{method_text}模拟，得到 {correct}。",
        "BFS 用队列逐层扩展，DFS 用栈沿一条路走到底再回溯。",
        {"adjacency": adjacency, "method": method, "order": order}, difficulty, seed,
    )


def _bracket_match_instance(seed: str, difficulty: int) -> VerificationInstance:
    """括号匹配：栈模拟，明确是合法、右括号多余还是左括号未闭合。"""
    rng = random.Random(f"bracket:{seed}")
    length = rng.choice([6, 8, 10])
    sequence = "".join(rng.choice("()") for _ in range(length))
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
        correct = f"第 {extra_close} 个字符处右括号多余"
        distractors = ["合法", "左括号多余 1 个", "无法判断"]
        why = f"扫描到第 {extra_close} 个字符时栈为空，右括号没有可匹配的左括号。"
    elif stack:
        kind = "unclosed"
        correct = f"左括号多余 {len(stack)} 个"
        distractors = ["合法", "右括号多余", "无法判断"]
        why = f"扫描结束后仍有 {len(stack)} 个左括号未闭合。"
    else:
        kind = "valid"
        correct = "合法"
        distractors = ["右括号多余", "左括号多余 1 个", "无法判断"]
        why = "每个右括号都能与最近的未匹配左括号配对，结束时栈为空。"
    question = f"括号序列 {sequence} 的匹配结果是（ ）。"
    return _make(
        "section.3.2.bracket_match.v1", "section.3.2", question, correct, distractors,
        why, "遇左括号入栈；遇右括号时栈空则不合法，否则出栈；扫描结束栈必须为空。",
        {"method": "bracket_match", "sequence": sequence, "kind": kind,
         "extra_close": extra_close, "unclosed": len(stack)},
        difficulty, seed,
    )
