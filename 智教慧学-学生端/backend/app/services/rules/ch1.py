"""第1章 绪论：1.1～1.5 小节规则。"""
from __future__ import annotations

import random
from app.services.learning_verification_rules import VerificationInstance
from app.services.rules.common import _concept, _distinct, _index, _make


COMPLEXITIES = ("O(1)", "O(log n)", "O(n)", "O(n log n)", "O(n^2)")


_TIME_TEMPLATES = (
    ("x = 1", "O(1)", "只执行常数次赋值。"),
    ("for i in range(n):\n    x += 1", "O(n)", "单层循环执行 n 次。"),
    ("for i in range(n):\n    for j in range(n):\n        x += 1", "O(n^2)", "两层各 n 次的嵌套循环。"),
    ("while n > 1:\n    n //= 2", "O(log n)", "每次规模减半。"),
    ("for i in range(n):\n    for j in range(10):\n        x += 1", "O(n)", "内层是常数 10，总共 10n 次。"),
    ("for i in range(n):\n    j = 1\n    while j < n:\n        j *= 2", "O(n log n)", "外层 n 次，内层 log n 次。"),
    ("for i in range(n):\n    for j in range(i):\n        x += 1", "O(n^2)", "总次数约 n(n-1)/2，仍为平方级。"),
    ("for i in range(n):\n    x += 1\nfor j in range(n):\n    y += 1", "O(n)", "两段顺序的线性循环，相加仍为 O(n)。"),
)


_GROWTH_FACTORS = {
    "O(1)": "基本不变", "O(log n)": "只多一两次比较", "O(n)": "约 2 倍",
    "O(n log n)": "略多于 2 倍", "O(n^2)": "约 4 倍",
}


_SPACE_TEMPLATES = (
    ("a = [0] * n", "O(n)", "辅助数组长度为 n。"),
    ("matrix = [[0] * n for _ in range(n)]", "O(n^2)", "n×n 的辅助矩阵。"),
    ("def f(n):\n    return 1 if n <= 1 else n * f(n - 1)", "O(n)", "递归深度为 n。"),
    ("def f(n):\n    return 1 if n <= 1 else f(n // 2)", "O(log n)", "每次递归规模减半。"),
    ("a = 1\nb = 2\nc = a + b", "O(1)", "只使用常数个变量。"),
    ("x = [0] * n\ny = [0] * n", "O(n)", "两个长度为 n 的辅助数组，仍为线性。"),
    ("def f(n):\n    a = [0] * n\n    return 1 if n <= 1 else f(n - 1)", "O(n)", "递归深度 n，每层一个长度 n 的数组，峰值仍为 O(n)。"),
    ("a = [0] * 10", "O(1)", "数组长度是常数 10。"),
)


def _section_1_1(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("数据是描述客观事物的符号集合", True),
        ("数据元素是数据的基本单位", True),
        ("数据项是数据的最小单位", True),
        ("数据结构包括逻辑结构和存储结构", True),
        ("逻辑结构描述数据元素之间的逻辑关系", True),
        ("存储结构是数据在计算机中的表示", True),
        ("数据就是数值", False),
        ("数据元素是不可再分的最小单位", False),
        ("数据项由多个数据元素组成", False),
        ("数据结构只研究数据的存储", False),
        ("逻辑结构依赖具体计算机", False),
        ("存储结构只包括顺序存储", False),
    ]
    return _concept(seed, "section.1.1", "section.1.1.v1", "数据结构的基本概念", facts, difficulty)


def _section_1_2(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("线性结构属于逻辑结构", True),
        ("树形结构属于逻辑结构", True),
        ("图形结构属于逻辑结构", True),
        ("顺序存储属于存储结构", True),
        ("链式存储属于存储结构", True),
        ("同一逻辑结构可以有多种存储结构", True),
        ("树形结构属于存储结构", False),
        ("链式存储属于逻辑结构", False),
        ("逻辑结构与计算机有关", False),
        ("线性结构只能采用顺序存储", False),
        ("索引存储属于逻辑结构", False),
        ("存储结构就是逻辑结构", False),
    ]
    return _concept(seed, "section.1.2", "section.1.2.v1", "逻辑结构与存储结构", facts, difficulty)


def _section_1_3(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("算法具有有穷性", True),
        ("算法具有确定性", True),
        ("算法具有可行性", True),
        ("算法可以有零个输入", True),
        ("算法必须有一个或多个输出", True),
        ("算法描述的操作必须能由基本运算实现", True),
        ("算法必须有至少一个输入", False),
        ("算法可以没有输出", False),
        ("算法就是程序", False),
        ("算法的时间复杂度由编译器决定", False),
        ("算法可以不满足有穷性", False),
        ("算法不需要确定性", False),
    ]
    return _concept(seed, "section.1.3", "section.1.3.v1", "算法及其特性", facts, difficulty)


def _section_1_4(seed: str, difficulty: int) -> VerificationInstance:
    code, complexity, why = _TIME_TEMPLATES[_index(seed, len(_TIME_TEMPLATES))]
    ask = "complexity" if _index(f"1.4.ask:{seed}", 2) == 0 else "growth"
    if ask == "growth":
        correct = _GROWTH_FACTORS[complexity]
        distractors = _distinct(correct, [
            item for item in _GROWTH_FACTORS.values() if item != correct
        ], 3)
        question = (
            "以下代码段的时间复杂度为 "
            f"{complexity}。当输入规模 n 翻倍时，运行时间大约怎样变化？\n```python\n{code}\n```"
        )
        explanation = f"该代码为 {complexity}，所以 {why} n 翻倍时{correct}。"
    else:
        correct = complexity
        distractors = _distinct(correct, [item for item in COMPLEXITIES if item != correct], 3)
        question = f"以下代码段的时间复杂度是（ ）。\n```python\n{code}\n```"
        explanation = why
    return _make(
        "section.1.4.v1", "section.1.4", question, correct, distractors,
        explanation, "只保留最高阶项，忽略常数因子。",
        {"code": code, "answer": complexity, "ask": ask}, difficulty, seed,
    )


def _section_1_5(seed: str, difficulty: int) -> VerificationInstance:
    code, complexity, why = _SPACE_TEMPLATES[_index(seed, len(_SPACE_TEMPLATES))]
    choices = ("O(1)", "O(log n)", "O(n)", "O(n^2)")
    ask = "complexity" if _index(f"1.5.ask:{seed}", 2) == 0 else "growth"
    if ask == "growth":
        correct = _GROWTH_FACTORS[complexity]
        distractors = _distinct(correct, [
            item for item in _GROWTH_FACTORS.values() if item != correct
        ], 3)
        question = (
            "以下代码段的额外空间复杂度为 "
            f"{complexity}。当输入规模 n 翻倍时，额外空间大约怎样变化？\n```python\n{code}\n```"
        )
        explanation = f"该代码额外空间为 {complexity}，所以 {why} n 翻倍时{correct}。"
    else:
        correct = complexity
        distractors = _distinct(correct, [item for item in choices if item != correct], 3)
        question = f"以下代码段的额外空间复杂度是（ ）。\n```python\n{code}\n```"
        explanation = why
    return _make(
        "section.1.5.v1", "section.1.5", question, correct, distractors,
        explanation, "只看额外辅助空间，不计输入本身。",
        {"code": code, "answer": complexity, "ask": ask}, difficulty, seed,
    )


def _traversal_space_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"1.5.traversal:{seed}")
    mode = rng.choice(["graph_bfs", "graph_dfs", "tree_recursive"])
    ask = "complexity" if _index(f"1.5.traversal.ask:{seed}", 2) == 0 else "structure"
    if mode == "tree_recursive":
        height = rng.randint(4, 9)
        n = rng.randint(height, 2 * height)
        complexity = "O(h)"
        structure = "递归调用栈"
        question = (
            f"一棵高度为 h={height} 的二叉树（共 {n} 个结点）用递归实现先序遍历。"
            "不计输入树本身，递归调用栈占用的辅助空间复杂度是（ ）。"
        )
        why = "递归每深入一层保存一个栈帧，最大深度为树高 h，因此额外空间为 O(h)，最坏 O(n)。"
        instance = {"method": "traversal_space", "mode": mode, "height": height, "n": n}
    else:
        n = rng.randint(50, 500)
        algorithm = "BFS" if mode == "graph_bfs" else "DFS"
        structure = "队列" if mode == "graph_bfs" else "栈"
        complexity = "O(n)"
        question = (
            f"含 n={n} 个顶点的图采用邻接表存储，使用{algorithm}遍历。"
            f"不计邻接表本身，visited 标记和{structure}占用的辅助空间复杂度是（ ）。"
        )
        why = f"visited 需要 O(n)，{structure}最多保存 O(n) 个顶点，合计 O(n)。"
        instance = {"method": "traversal_space", "mode": mode, "n": n}
    if ask == "structure":
        correct = f"{structure}和 visited 标记"
        distractors = _distinct(correct, [
            "只有输入邻接表", "只有 visited 标记", "哈希表和双向链表", "排序后的关键字数组",
        ], 3)
        question = (
            (f"一棵高度为 h={height} 的二叉树用递归实现先序遍历。" if mode == "tree_recursive" else
             f"含 n={n} 个顶点的图采用邻接表存储，使用{'BFS' if mode == 'graph_bfs' else 'DFS'}遍历。")
            + "不计输入本身，下列哪组辅助结构会随遍历占用额外空间？"
        )
        explanation = f"本题需要 {correct}；{why}"
    else:
        correct = complexity
        distractors = _distinct(correct, [item for item in ("O(1)", "O(log n)", "O(n)", "O(n^2)")
                                          if item != correct], 3)
        explanation = why
    instance["ask"] = ask
    return _make(
        "section.1.5.traversal_space.v1", "section.1.5", question, correct, distractors,
        explanation, "先看是否随顶点数/树高线性增长；递归栈按最大深度计，BFS 队列按同时入队数计。",
        instance, difficulty, seed,
    )
