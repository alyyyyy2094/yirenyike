"""全章节 44 个小节的确定性验证规则（2026-11-08）。

每个小节一条规则族：`section.<code>.v1`。规则只生成单选题，答案由程序
模拟/计算或审核事实卡确定；不调用模型，不为单道样例题手写固定题包。
3.3/5.6/7.2 继续使用既有三条专业规则，不在本模块重复。
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass
from app.services.learning_diagrams import binary_tree_diagram
from app.services.learning_example_algorithms import huffman_trace, linear_probe_trace

from app.services.learning_verification_rules import VerificationInstance, _optionize, _sig

COMPLEXITIES = ("O(1)", "O(log n)", "O(n)", "O(n log n)", "O(n^2)")


def _index(seed: str, size: int) -> int:
    if size <= 0:
        return 0
    return int(hashlib.sha256(seed.encode("utf-8")).hexdigest(), 16) % size


def _seed_variant(seed: str, size: int = 2) -> int:
    """优先用生成器种子末尾的序号轮流选择问法，避免同批变式全落一种形状。

    非 `...:<序号>` 形式的种子仍回退到稳定哈希，保证可复现。
    """
    if size <= 0:
        return 0
    try:
        return int(seed.rsplit(":", 1)[-1]) % size
    except (TypeError, ValueError):
        return _index(seed, size)


def _seq(values) -> str:
    return " ".join(str(value) for value in values)


def _distinct(correct, candidates, count=3) -> list[str]:
    """从候选干扰项中取 count 个与正确答案不同的文本。"""
    result: list[str] = []
    correct_text = str(correct)
    for value in candidates:
        text = str(value)
        if text != correct_text and text not in result:
            result.append(text)
        if len(result) >= count:
            break
    fill = [str(index) for index in range(0, 60)]
    while len(result) < count:
        for value in fill:
            if value != correct_text and value not in result:
                result.append(value)
                break
    return result


def _make(rule_id: str, capability_id: str, question: str, correct, distractors,
          explanation: str, hint: str, instance: dict, difficulty: int = 2,
          seed: str = "") -> VerificationInstance:
    rng = random.Random(f"{rule_id}:{seed}:options")
    options, answer = _optionize(str(correct), [str(item) for item in distractors], rng)
    signature = _sig({"rule": rule_id, "instance": instance})
    return VerificationInstance(
        rule_id=rule_id,
        rule_version="v1",
        capability_id=capability_id,
        signature=signature,
        description=question,
        options=options,
        answer=answer,
        explanation=explanation,
        hint=hint,
        difficulty=difficulty,
        source={
            "kind": "verified_variant",
            "rule_id": rule_id,
            "rule_version": "v1",
            "instance": instance,
        },
    )


def _concept(seed: str, capability_id: str, rule_id: str, topic: str,
             facts: list[tuple[str, bool]], difficulty: int = 2, method: str = "") -> VerificationInstance:
    """审核事实卡：随机问“正确/错误”的一项，其余三项取相反真假值。"""
    rng = random.Random(f"{rule_id}:{seed}:concept")
    ask_correct = rng.random() < 0.5
    target_pool = [item for item in facts if item[1] == ask_correct]
    other_pool = [item for item in facts if item[1] != ask_correct]
    if not target_pool or len(other_pool) < 3:
        raise ValueError(f"{rule_id} 事实卡真假项不足")
    target = target_pool[_index(seed, len(target_pool))][0]
    rng.shuffle(other_pool)
    distractors = _distinct(target, [text for text, _ in other_pool], 3)
    question = f"以下关于{topic}的说法中，{'正确' if ask_correct else '错误'}的是（ ）。"
    instance = {"topic": topic, "ask": "correct" if ask_correct else "wrong", "target": target}
    if method:
        instance["method"] = method
    return _make(
        rule_id, capability_id, question, target, distractors,
        f"教材口径：{target}",
        "回到教材定义逐项判断，注意绝对化表述。",
        instance,
        difficulty, seed,
    )


# ---------- 第1章 绪论 ----------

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


# ---------- 第2章 线性表 ----------

def _section_2_1(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"2.1:{seed}")
    values = rng.sample(range(10, 90), rng.randint(4, 6))
    insert_at = rng.randint(1, len(values) + 1)
    insert_value = rng.choice([value for value in range(10, 100) if value not in values])
    delete_at = rng.randint(1, len(values) + 1)
    after_insert = values[:insert_at - 1] + [insert_value] + values[insert_at - 1:]
    result = after_insert[:delete_at - 1] + after_insert[delete_at:]
    ask = "final" if _index(f"2.1.ask:{seed}", 2) == 0 else "after_insert"
    if ask == "after_insert":
        correct = _seq(after_insert)
        distractors = _distinct(correct, [
            _seq(result), _seq(values), _seq(after_insert[1:] + after_insert[:1]),
            _seq(list(reversed(after_insert))),
        ], 3)
        question = (
            f"线性表初始为 [{', '.join(str(v) for v in values)}]（位置从 1 开始）。"
            f"先在第 {insert_at} 个位置插入 {insert_value}。仅完成插入后，线性表是（ ）。"
        )
        explanation = f"插入后第 {insert_at} 个位置是 {insert_value}，其后元素依次后移。"
    else:
        correct = _seq(result)
        wrong_insert = values[:insert_at] + [insert_value] + values[insert_at:]
        wrong_insert = wrong_insert[:delete_at - 1] + wrong_insert[delete_at:]
        distractors = _distinct(correct, [
            _seq(wrong_insert), _seq(values), _seq(after_insert), _seq(list(reversed(result))),
        ], 3)
        question = (
            f"线性表初始为 [{', '.join(str(v) for v in values)}]（位置从 1 开始）。"
            f"先在第 {insert_at} 个位置插入 {insert_value}，再删除第 {delete_at} 个元素。"
            f"操作后的线性表是（ ）。"
        )
        explanation = f"先插入得到 [{', '.join(str(v) for v in after_insert)}]，再删除第 {delete_at} 个元素。"
    return _make(
        "section.2.1.v1", "section.2.1", question, correct, distractors, explanation,
        "插入后元素整体后移，删除后元素整体前移。",
        {"values": values, "insert_at": insert_at, "insert_value": insert_value,
         "delete_at": delete_at, "result": result, "after_insert": after_insert, "ask": ask},
        difficulty, seed,
    )


def _section_2_2(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"2.2:{seed}")
    length = rng.randint(8, 16)
    operation = rng.choice(["insert", "delete"])
    position = rng.randint(1, length)
    if operation == "insert":
        correct = length - position + 1
        question = (
            f"顺序表长度为 {length}，在第 {position} 个位置插入一个元素（位置从 1 开始），"
            f"需要向后移动多少个元素？"
        )
        why = f"插入位置及之后的 {length - position + 1} 个元素都要后移。"
    else:
        correct = length - position
        question = (
            f"顺序表长度为 {length}，删除第 {position} 个元素（位置从 1 开始），"
            f"需要向前移动多少个元素？"
        )
        why = f"删除位置之后的 {length - position} 个元素都要前移。"
    distractors = _distinct(correct, [correct - 1, correct + 1, length, position], 3)
    return _make(
        "section.2.2.v1", "section.2.2", question, correct, distractors,
        why, "插入移动 n-i+1 个，删除移动 n-i 个（i 从 1 开始）。",
        {"length": length, "operation": operation, "position": position, "answer": correct},
        difficulty, seed,
    )


def _section_2_3(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"2.3:{seed}")
    values = rng.sample(range(1, 50), rng.randint(4, 6))
    method = rng.choice(["head", "tail"])
    if method == "head":
        result = list(reversed(values))
        method_text = "头插法"
    else:
        result = list(values)
        method_text = "尾插法"
    ask = "list" if _index(f"2.3.ask:{seed}", 2) == 0 else "head"
    if ask == "head":
        correct = str(result[0])
        distractors = _distinct(correct, [str(value) for value in result[1:]] +
                                [str(values[0]), "头结点"], 3)
        question = (
            f"依次把 {', '.join(str(v) for v in values)} 用{method_text}插入带头结点的单链表。"
            "从表头到表尾的第一个数据结点值是什么？"
        )
        explanation = f"{method_text}得到的序列为 {' '.join(map(str, result))}，第一个数据结点是 {correct}。"
        instance = {"values": values, "method": method, "result": result, "ask": ask}
    else:
        correct = _seq(result)
        swap_first = list(result)
        if len(swap_first) > 1:
            swap_first[0], swap_first[1] = swap_first[1], swap_first[0]
        distractors = _distinct(correct, [
            _seq(list(reversed(result))), _seq(values), _seq(result[1:] + result[:1]),
            _seq(swap_first), _seq(result[-1:] + result[:-1]),
        ], 3)
        question = (
            f"依次把 {', '.join(str(v) for v in values)} 用{method_text}插入带头结点的单链表，"
            f"从表头到表尾的结点序列是（ ）。"
        )
        explanation = f"头插法会逆序，尾插法保持输入顺序；本题为{method_text}。"
        instance = {"values": values, "method": method, "result": result, "ask": ask}
    return _make(
        "section.2.3.v1", "section.2.3", question, correct, distractors, explanation,
        "头插法每次插在头结点之后，尾插法需要维护尾指针。",
        instance, difficulty, seed,
    )


def _section_2_4(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"2.4:{seed}")
    values = rng.sample(range(1, 60), rng.randint(4, 6))
    operation = rng.choice(["insert_after", "delete"])
    target = rng.choice(values)
    new_value = None
    if operation == "insert_after":
        new_value = rng.choice([value for value in range(1, 80) if value not in values])
        index = values.index(target)
        result = values[:index + 1] + [new_value] + values[index + 1:]
        question = (
            f"双链表当前结点依次为 [{', '.join(str(v) for v in values)}]。"
            f"在值为 {target} 的结点之后插入 {new_value}，从头到尾的结点序列是（ ）。"
        )
        why = f"在 {target} 之后插入 {new_value}，其余顺序不变。"
    else:
        index = values.index(target)
        result = values[:index] + values[index + 1:]
        question = (
            f"双链表当前结点依次为 [{', '.join(str(v) for v in values)}]。"
            f"删除值为 {target} 的结点，从头到尾的结点序列是（ ）。"
        )
        why = f"删除 {target} 后，其前驱直接指向后继。"
    correct = _seq(result)
    swap_first = list(result)
    if len(swap_first) > 1:
        swap_first[0], swap_first[1] = swap_first[1], swap_first[0]
    distractors = _distinct(correct, [
        _seq(values), _seq(list(reversed(result))), _seq(result[1:] + result[:1]),
        _seq(swap_first),
    ], 3)
    return _make(
        "section.2.4.v1", "section.2.4", question, correct, distractors,
        why, "双链表插入/删除要同时维护前驱和后继指针，但元素顺序不变。",
        {"values": values, "operation": operation, "target": target,
         "new_value": new_value, "result": result}, difficulty, seed,
    )


def _section_2_5(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"2.5:{seed}")
    values = rng.sample(range(1, 60), rng.randint(4, 7))
    index = rng.randrange(len(values))
    predecessor = values[index - 1]
    successor = values[(index + 1) % len(values)]
    current = values[index]
    ask = "predecessor" if _index(f"2.5.ask:{seed}", 2) == 0 else "successor"
    if ask == "successor":
        correct = str(successor)
        distractors = _distinct(correct, [str(value) for value in values if value != successor], 3)
        question = (
            f"循环单链表的结点依次为 [{', '.join(str(v) for v in values)}]（最后一个结点的 next 指向第一个）。"
            f"指针 p 指向值为 {current} 的结点，p 的后继结点值是（ ）。"
        )
        explanation = f"循环链表中 {current} 的后继是 {successor}；尾结点的后继是首结点。"
    else:
        correct = str(predecessor)
        distractors = _distinct(correct, [str(value) for value in values if value != predecessor], 3)
        question = (
            f"循环单链表的结点依次为 [{', '.join(str(v) for v in values)}]（最后一个结点的 next 指向第一个）。"
            f"指针 p 指向值为 {current} 的结点，p 的前驱结点值是（ ）。"
        )
        explanation = f"循环链表中 {current} 的前驱是 {predecessor}；首结点的前驱是尾结点。"
    return _make(
        "section.2.5.v1", "section.2.5", question, correct, distractors, explanation,
        "循环链表没有 NULL 结尾，首尾相连。",
        {"values": values, "index": index, "predecessor": predecessor,
         "successor": successor, "ask": ask}, difficulty, seed,
    )


def _section_2_6(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"2.6:{seed}")
    size = rng.randint(4, 6)
    values = rng.sample(range(1, 60), size)
    order = list(range(size))
    rng.shuffle(order)
    next_map = {}
    for position, node_index in enumerate(order):
        next_map[node_index] = -1 if position == size - 1 else order[position + 1]
    start = order[0]
    traversal = []
    cursor = start
    while cursor != -1:
        traversal.append(values[cursor])
        cursor = next_map[cursor]
    ask = "traversal" if _index(f"2.6.ask:{seed}", 2) == 0 else "kth"
    if ask == "kth":
        position = rng.randint(1, len(traversal))
        correct = str(traversal[position - 1])
        distractors = _distinct(correct, [str(value) for value in traversal if str(value) != correct] +
                                [str(values[0]), "无"], 3)
        question = (
            f"静态链表数组元素为 {', '.join(f'[{i}]={values[i]}' for i in range(size))}，"
            f"{', '.join(f'next[{index}]={next_map[index]}' for index in range(size))}，next 为 -1 表示结束。"
            f"从下标 {start} 出发，遍历到的第 {position} 个结点值是（ ）。"
        )
        explanation = f"沿 next 依次读取，第 {position} 个是 {correct}。"
        instance = {"values": values, "next": next_map, "start": start,
                    "traversal": traversal, "ask": ask, "position": position}
    else:
        correct = _seq(traversal)
        distractors = _distinct(correct, [
            _seq(list(reversed(traversal))), _seq(values), _seq(traversal[1:] + traversal[:1]),
        ], 3)
        mapping = ", ".join(f"next[{index}]={next_map[index]}" for index in range(size))
        question = (
            f"静态链表数组元素为 {', '.join(f'[{i}]={values[i]}' for i in range(size))}，"
            f"{mapping}，next 为 -1 表示结束。从下标 {start} 出发的遍历序列是（ ）。"
        )
        explanation = "沿着 next 下标逐个读取，直到 -1。"
        instance = {"values": values, "next": next_map, "start": start,
                    "traversal": traversal, "ask": ask}
    return _make(
        "section.2.6.v1", "section.2.6", question, correct, distractors, explanation,
        "静态链表用数组下标代替指针。",
        instance, difficulty, seed,
    )


def _section_2_7(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("顺序表支持随机存取", True),
        ("链表插入通常不需要移动大量元素", True),
        ("顺序表存储密度高", True),
        ("链表需要额外的指针空间", True),
        ("顺序表必须占用连续存储空间", True),
        ("链表按位置访问需要从头遍历", True),
        ("链表支持随机存取", False),
        ("顺序表插入通常不需要移动元素", False),
        ("链表存储密度高于顺序表", False),
        ("顺序表必须使用链式存储", False),
        ("链表必须占用连续存储空间", False),
        ("顺序表按位置访问需要 O(n)", False),
    ]
    return _concept(seed, "section.2.7", "section.2.7.v1", "顺序表与链表的比较", facts, difficulty)


def _section_2_8(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"2.8:{seed}")
    left = sorted(rng.sample(range(1, 40), rng.randint(3, 5)))
    right = sorted(rng.sample(range(1, 40), rng.randint(3, 5)))
    merged = []
    i = j = comparisons = 0
    while i < len(left) and j < len(right):
        comparisons += 1
        if left[i] <= right[j]:
            merged.append(left[i]); i += 1
        else:
            merged.append(right[j]); j += 1
    merged.extend(left[i:]); merged.extend(right[j:])
    ask = rng.choice(["merged", "comparisons"])
    if ask == "merged":
        correct = _seq(merged)
        question = (
            f"两个有序表 A=[{', '.join(str(v) for v in left)}]，B=[{', '.join(str(v) for v in right)}]。"
            f"按顺序表合并算法得到的归并结果是（ ）。"
        )
        distractors = _distinct(correct, [
            _seq(left + right), _seq(right + left), _seq(list(reversed(merged))),
            _seq(merged[1:] + merged[:1]), _seq(merged[-1:] + merged[:-1]),
        ], 3)
        why = "每次取两表当前较小者，最后接上剩余部分。"
    else:
        correct = comparisons
        question = (
            f"两个有序表 A=[{', '.join(str(v) for v in left)}]，B=[{', '.join(str(v) for v in right)}]。"
            f"按顺序表合并算法，归并过程中元素比较次数是（ ）。"
        )
        distractors = _distinct(correct, [comparisons - 1, comparisons + 1, len(left) + len(right)], 3)
        why = f"逐项比较直到其中一个表耗尽，共比较 {comparisons} 次。"
    return _make(
        "section.2.8.v1", "section.2.8", question, correct, distractors,
        why, "合并两个有序表时，比较次数不超过两表长度之和。",
        {"left": left, "right": right, "merged": merged, "comparisons": comparisons, "ask": ask},
        difficulty, seed,
    )


# ---------- 第3章 栈和队列 ----------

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


# ---------- 第4章 串、数组和广义表 ----------

def _kmp_next(pattern: str) -> list[int]:
    m = len(pattern)
    nxt = [0] * (m + 1)
    if m == 0:
        return []
    nxt[1] = 0
    j, k = 1, 0
    while j < m:
        if k == 0 or pattern[j - 1] == pattern[k - 1]:
            j += 1; k += 1; nxt[j] = k
        else:
            k = nxt[k]
    return nxt[1:m + 1]


def _section_4_1(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"4.1:{seed}")
    length = rng.randint(3, 6)
    pattern = "".join(rng.choice("ABC") for _ in range(length))
    if len(set(pattern)) == length and length > 3:
        pattern = pattern[:2] + pattern[0] + pattern[2:]
    nxt = _kmp_next(pattern)
    ask = "array" if _index(f"4.1.ask:{seed}", 2) == 0 else "entry"
    if ask == "entry":
        position = rng.randint(2, length)
        correct = str(nxt[position - 1])
        distractors = _distinct(correct, [str(value) for value in nxt if str(value) != correct] +
                                [str(max(nxt)), "无定义"], 3)
        question = (
            f"模式串 P='{pattern}'，按教材口径（下标从 1 起，next[1]=0）。"
            f"next[{position}] 的值是（ ）。"
        )
        explanation = f"P[1..{position - 1}] 的最长相等前后缀长度加 1，得到 next[{position}]={correct}。"
        instance = {"pattern": pattern, "next": nxt, "ask": ask, "position": position}
    else:
        correct = _seq(nxt)
        failure = [0] + [1] * (length - 1)
        shift = [0] + list(range(1, length))
        zeros = [0] * length
        lengths_without_offset = [0] + [value - 1 for value in nxt[1:]]
        distractors = _distinct(correct, [
            _seq(lengths_without_offset), _seq(failure), _seq(shift), _seq(zeros), _seq(list(reversed(nxt))),
        ], 3)
        question = (
            f"模式串 P='{pattern}'，按教材口径（下标从 1 起，next[1]=0）的 next 数组是（ ）。"
        )
        explanation = f"按 next 数组递推计算，得到 {correct}。"
        instance = {"pattern": pattern, "next": nxt, "ask": ask}
    return _make(
        "section.4.1.v1", "section.4.1", question, correct, distractors, explanation,
        "next[j] 表示 P[1..j-1] 的最长相等前后缀长度加 1；next[1]=0。",
        instance, difficulty, seed,
    )


def _section_4_2(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"4.2:{seed}")
    n = rng.randint(4, 8)
    ask = "index" if _seed_variant(seed, 2) == 0 else "inverse"
    if ask == "inverse":
        index = rng.randrange(1, n * (n + 1) // 2)
        row = 0
        while index >= (row + 1) * (row + 2) // 2:
            row += 1
        column = index - row * (row + 1) // 2
        correct = f"a[{row}][{column}]"
        distractors = _distinct(correct, [
            f"a[{column}][{row}]", f"a[{row + 1}][{column}]",
            f"a[{row}][{column + 1}]", f"a[{n - 1}][{n - 1}]",
        ], 3)
        question = (
            f"一个 {n}×{n} 的对称矩阵采用下三角压缩存储（按行优先，a[0][0] 存于 S[0]）。"
            f"S[{index}] 对应下三角元素（ ）。"
        )
        explanation = f"前 {row} 行共 {row * (row + 1) // 2} 个元素，余下 {column} 个落在第 {row} 行，所以是 a[{row}][{column}]。"
        instance = {"n": n, "index": index, "row": row, "column": column, "ask": ask}
    else:
        i = rng.randint(2, n - 1)
        j = rng.randint(0, i)
        correct = str(i * (i + 1) // 2 + j)
        candidates = [
            i * (i - 1) // 2 + j,
            j * (j + 1) // 2 + i,
            i * n + j,
            i * (i + 1) // 2 + i,
        ]
        distractors = _distinct(correct, [str(value) for value in candidates], 3)
        question = (
            f"一个 {n}×{n} 的对称矩阵采用下三角压缩存储（按行优先，a[0][0] 存于 S[0]）。"
            f"a[{i}][{j}]（i≥j）的存放位置是（ ）。"
        )
        explanation = "前 i 行共 1+2+...+i = i(i+1)/2 个元素，第 i 行第 j 列再加 j。"
        instance = {"n": n, "i": i, "j": j, "index": int(correct), "ask": ask}
    return _make(
        "section.4.2.v1", "section.4.2", question, correct, distractors, explanation,
        "下三角按行优先：先数完前 i 行，再数本行前面的 j 个元素；反查时先定位行号。",
        instance, difficulty, seed,
    )


def _sparse_matrix_entries(rng: random.Random, rows: int, cols: int, count: int) -> list[tuple[int, int, int]]:
    positions = rng.sample([(row, col) for row in range(rows) for col in range(cols)], count)
    return sorted((row, col, rng.randint(1, 9)) for row, col in positions)


def _sparse_triple_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"4.2.triple:{seed}")
    rows, cols = rng.randint(4, 7), rng.randint(4, 7)
    entries = _sparse_matrix_entries(rng, rows, cols, rng.randint(3, 5))
    mode = "transpose" if _index(seed, 2) else "row"
    if mode == "transpose":
        table = sorted((col, row, value) for row, col, value in entries)
        label = "转置后"
        why = "转置后行列互换，再按行优先（原列号优先）排序。"
    else:
        table = entries
        label = "按行优先"
        why = "三元组表通常按行优先、同一行按列号递增排列。"
    ask = "entry" if _index(f"sparse.ask:{seed}", 2) == 0 else "count"
    if ask == "count":
        correct = str(len(table))
        distractors = _distinct(correct, [str(len(table) - 1), str(len(table) + 1),
                                          str(rows), str(cols)], 3)
        question = (
            f"一个 {rows}×{cols} 的稀疏矩阵，非零元（行,列,值）为 "
            f"{', '.join(f'({r},{c},{v})' for r, c, v in entries)}。"
            f"{label}三元组表共有多少个非零元三元组？"
        )
        explanation = f"三元组表只存非零元，共 {len(table)} 个；转置不改变非零元个数。"
        instance = {"method": "sparse_triple", "mode": mode, "rows": rows, "cols": cols,
                    "entries": entries, "table": table, "ask": ask}
    else:
        index = rng.randrange(len(table))
        row, col, value = table[index]
        correct = f"({row},{col},{value})"
        others = [
            f"({col},{row},{value})",
            f"({row},{col},{value + 1})",
            f"({table[-1][0]},{table[-1][1]},{table[-1][2]})",
            f"({table[0][0]},{table[0][1]},{table[0][2]})",
        ]
        distractors = _distinct(correct, others, 3)
        question = (
            f"一个 {rows}×{cols} 的稀疏矩阵，非零元（行,列,值）为 "
            f"{', '.join(f'({r},{c},{v})' for r, c, v in entries)}。"
            f"{label}三元组表的第 {index + 1} 个三元组是（ ）。"
        )
        explanation = why + f" 第 {index + 1} 个是 {correct}。"
        instance = {"method": "sparse_triple", "mode": mode, "rows": rows, "cols": cols,
                    "entries": entries, "table": table, "index": index, "ask": ask}
    return _make(
        "section.4.2.sparse_triple.v1", "section.4.2", question, correct, distractors, explanation,
        "三元组按行优先排序；转置时交换行列后重新按行优先排序。",
        instance, difficulty, seed,
    )


def _sparse_cross_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"4.2.cross:{seed}")
    rows, cols = rng.randint(4, 7), rng.randint(4, 7)
    entries = _sparse_matrix_entries(rng, rows, cols, rng.randint(3, 5))
    ask = "chains" if _seed_variant(seed, 2) == 0 else "count"
    row, col, _ = rng.choice(entries)
    if ask == "count":
        correct = str(len(entries))
        distractors = _distinct(correct, [str(len(entries) - 1), str(len(entries) + 1),
                                          str(rows), str(cols)], 3)
        question = (
            f"一个 {rows}×{cols} 的稀疏矩阵采用十字链表存储，非零元为 "
            f"{', '.join(f'({r},{c})' for r, c, _ in entries)}。"
            "十字链表中共有多少个非零元结点？"
        )
        explanation = f"每个非零元对应一个十字链表结点，共 {len(entries)} 个。"
        instance = {"method": "sparse_cross", "rows": rows, "cols": cols,
                    "entries": entries, "ask": ask}
    else:
        correct = f"第 {row} 行链表和第 {col} 列链表"
        others = [
            f"第 {col} 行链表和第 {row} 列链表",
            f"第 {row} 行链表和第 {row} 列链表",
            f"第 {col} 行链表和第 {col} 列链表",
            "只属于行链表，不属于列链表",
        ]
        distractors = _distinct(correct, others, 3)
        question = (
            f"一个 {rows}×{cols} 的稀疏矩阵采用十字链表存储。非零元结点 ({row},{col}) "
            "同时链接在哪两条链上？"
        )
        explanation = f"十字链表的每个非零元结点同时属于第 {row} 行链表和第 {col} 列链表。"
        instance = {"method": "sparse_cross", "rows": rows, "cols": cols,
                    "entries": entries, "row": row, "col": col, "ask": ask}
    return _make(
        "section.4.2.sparse_cross.v1", "section.4.2", question, correct, distractors, explanation,
        "行指针沿同一行向右，列指针沿同一列向下；同一结点被两条链共享。",
        instance, difficulty, seed,
    )


def _gen_glist(rng: random.Random, depth: int = 0) -> tuple[str, int, int]:
    """返回 (文本, 深度, 长度)。原子深度 0、长度 1；空表深度 1、长度 0。"""
    if depth >= 2 or rng.random() < 0.45:
        return rng.choice("abcdef"), 0, 1
    count = rng.randint(1, 3)
    parts = []
    max_depth = 0
    for _ in range(count):
        text, child_depth, _ = _gen_glist(rng, depth + 1)
        parts.append(text)
        max_depth = max(max_depth, child_depth)
    return f"({','.join(parts)})", max_depth + 1, count


def _section_4_3(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"4.3:{seed}")
    text, glist_depth, glist_length = _gen_glist(rng)
    ask = rng.choice(["depth", "length"])
    if ask == "depth":
        correct = glist_depth
        question = f"广义表 L={text} 的深度是（ ）。"
        why = f"按最外层括号逐层计数，深度为 {glist_depth}。"
        distractors = _distinct(correct, [correct - 1, correct + 1, glist_length], 3)
    else:
        correct = glist_length
        question = f"广义表 L={text} 的长度（最外层元素个数）是（ ）。"
        why = f"最外层逗号分隔的元素共有 {glist_length} 个。"
        distractors = _distinct(correct, [correct - 1, correct + 1, glist_depth], 3)
    return _make(
        "section.4.3.v1", "section.4.3", question, correct, distractors,
        why, "深度看括号嵌套层数，长度只看最外层元素个数。",
        {"text": text, "depth": glist_depth, "length": glist_length, "ask": ask},
        difficulty, seed,
    )


# ---------- 第5章 树和二叉树 ----------

def _random_tree(rng: random.Random, size: int) -> dict[int, list[int]]:
    children = {index: [] for index in range(1, size + 1)}
    for node in range(2, size + 1):
        children[rng.randint(1, node - 1)].append(node)
    return children


def _tree_height(children: dict[int, list[int]], node: int = 1) -> int:
    if not children[node]:
        return 1
    return 1 + max(_tree_height(children, child) for child in children[node])


def _section_5_1(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.1:{seed}")
    size = rng.randint(6, 9)
    children = _random_tree(rng, size)
    leaves = [node for node in children if not children[node]]
    degrees = {node: len(children[node]) for node in children}
    height = _tree_height(children)
    ask = rng.choice(["leaves", "degree", "height"])
    if ask == "leaves":
        correct = len(leaves)
        question = f"一棵树的结点 1～{size}，父子关系为 {_tree_edges(children)}。叶结点个数是（ ）。"
        distractors = _distinct(correct, [correct - 1, correct + 1, size], 3)
        why = f"没有孩子的结点是 {', '.join(map(str, leaves))}，共 {correct} 个。"
    elif ask == "degree":
        correct = max(degrees.values())
        question = f"一棵树的结点 1～{size}，父子关系为 {_tree_edges(children)}。树的度是（ ）。"
        distractors = _distinct(correct, [correct - 1, correct + 1, size - 1], 3)
        why = f"各结点度的最大值为 {correct}。"
    else:
        correct = height
        question = f"一棵树的结点 1～{size}，父子关系为 {_tree_edges(children)}。树的高度是（ ）。"
        distractors = _distinct(correct, [correct - 1, correct + 1, size], 3)
        why = f"从根到最深叶结点的层数为 {correct}。"
    return _make(
        "section.5.1.v1", "section.5.1", question, correct, distractors,
        why, "叶结点无孩子；树的度是最大结点度；高度是最大层数。",
        {"children": children, "leaves": leaves, "height": height, "ask": ask},
        difficulty, seed,
    )


def _tree_edges(children: dict[int, list[int]]) -> str:
    parts = []
    for parent, kids in children.items():
        for child in kids:
            parts.append(f"{parent}-{child}")
    return "{" + ", ".join(parts) + "}"


def _section_5_2(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.2:{seed}")
    kind = _index(seed, 6)
    if kind == 0:
        n2 = rng.randint(5, 20)
        correct = n2 + 1
        question = f"一棵二叉树中有 {n2} 个度为 2 的结点，叶子结点个数是（ ）。"
        why = "二叉树性质：n0 = n2 + 1。"
        distractors = _distinct(correct, [n2, n2 + 2, 2 * n2], 3)
        instance = {"kind": "n0", "n2": n2}
    elif kind == 1:
        n = rng.randint(20, 200)
        correct = math.ceil(math.log2(n + 1))
        question = f"一棵有 {n} 个结点的完全二叉树，高度是（ ）。"
        why = "完全二叉树高度为 ⌈log2(n+1)⌉。"
        distractors = _distinct(correct, [correct - 1, correct + 1, math.floor(math.log2(n))], 3)
        instance = {"kind": "height", "n": n}
    elif kind == 2:
        level = rng.randint(3, 6)
        correct = 2 ** (level - 1)
        question = f"二叉树第 {level} 层最多有多少个结点？"
        why = "第 i 层最多 2^(i-1) 个结点。"
        distractors = _distinct(correct, [2 ** level, 2 ** (level - 2), 2 ** level - 1], 3)
        instance = {"kind": "level", "level": level}
    elif kind == 3:
        height = rng.randint(4, 7)
        correct = 2 ** height - 1
        question = f"高度为 {height} 的满二叉树共有多少个结点？"
        why = "高度 h 的满二叉树结点数为 2^h - 1。"
        distractors = _distinct(correct, [2 ** height, 2 ** (height - 1), 2 * height - 1], 3)
        instance = {"kind": "full", "height": height}
    elif kind == 4:
        n = rng.randint(20, 100)
        index = rng.randint(2, n)
        correct = index // 2
        question = f"完全二叉树按层编号（根为 1），编号 {index} 的结点的双亲编号是（ ）。"
        why = "完全二叉树中结点 i 的双亲为 ⌊i/2⌋。"
        distractors = _distinct(correct, [index - 1, index + 1, index // 2 + 1], 3)
        instance = {"kind": "parent", "index": index}
    else:
        index = rng.randint(1, 40)
        side = rng.choice(["left", "right"])
        correct = 2 * index if side == "left" else 2 * index + 1
        label = "左孩子" if side == "left" else "右孩子"
        question = f"完全二叉树按层编号（根为 1），编号 {index} 的结点的{label}编号是（ ）。"
        why = "结点 i 的左孩子为 2i，右孩子为 2i+1。"
        distractors = _distinct(correct, [2 * index, 2 * index + 1, index + 1], 3)
        instance = {"kind": "child", "index": index, "side": side}
    return _make(
        "section.5.2.v1", "section.5.2", question, correct, distractors,
        why, "熟记 n0=n2+1、第 i 层最多 2^(i-1)、高度 ⌈log2(n+1)⌉、孩子 2i/2i+1。",
        instance, difficulty, seed,
    )


class _BinNode:
    __slots__ = ("value", "left", "right")

    def __init__(self, value):
        self.value = value
        self.left = None
        self.right = None


def _build_bin(values: list[int], rng: random.Random) -> _BinNode | None:
    if not values:
        return None
    index = rng.randrange(len(values))
    node = _BinNode(values[index])
    node.left = _build_bin(values[:index], rng)
    node.right = _build_bin(values[index + 1:], rng)
    return node


def _preorder(node):
    if node is None:
        return []
    return [node.value] + _preorder(node.left) + _preorder(node.right)


def _inorder(node):
    if node is None:
        return []
    return _inorder(node.left) + [node.value] + _inorder(node.right)


def _postorder(node):
    if node is None:
        return []
    return _postorder(node.left) + _postorder(node.right) + [node.value]


def _levelorder(node):
    if node is None:
        return []
    result, queue = [], [node]
    while queue:
        current = queue.pop(0)
        result.append(current.value)
        if current.left is not None:
            queue.append(current.left)
        if current.right is not None:
            queue.append(current.right)
    return result


def _tree_text(node) -> str:
    if node is None:
        return "空"
    if node.left is None and node.right is None:
        return str(node.value)
    return f"{node.value}({_tree_text(node.left)},{_tree_text(node.right)})"


def _section_5_3(seed: str, difficulty: int, mode: str | None = None, *,
                 method: str = "", rule_id: str = "section.5.3.v1") -> VerificationInstance:
    rng = random.Random(f"5.3:{seed}")
    values = rng.sample(range(10, 99), rng.randint(5, 8))
    tree = _build_bin(values, rng)
    modes = {"pre": _preorder(tree), "in": _inorder(tree), "post": _postorder(tree)}
    if mode == "level":
        modes["level"] = _levelorder(tree)
    mode = mode or rng.choice(["pre", "in", "post"])
    labels = {"pre": "先序", "in": "中序", "post": "后序", "level": "层次"}
    # 方法级目标在“完整遍历序列”和“第 k 个访问结点”之间换形状；
    # 小节级仍保留完整序列，避免同节同时出现无法比较的局部问题。
    ask = "kth" if method and _index(f"5.3.ask:{seed}", 2) == 0 else "full"
    tree_text = _tree_text(tree)
    if ask == "kth":
        kth = rng.randrange(1, len(modes[mode]) + 1)
        correct = str(modes[mode][kth - 1])
        distractors = _distinct(correct, [str(value) for value in modes[mode] if str(value) != correct] + ["空"], 3)
        question = (
            f"二叉树的结构为 {tree_text}（括号内依次为左、右子树，空子树记为“空”）。"
            f"按{labels[mode]}遍历，第 {kth} 个被访问的结点是（ ）。"
        )
        explanation = f"{labels[mode]}序列为 {_seq(modes[mode])}，第 {kth} 个是 {correct}。"
    else:
        correct = _seq(modes[mode])
        others = [_seq(value) for key, value in modes.items() if key != mode]
        distractors = _distinct(correct, others + [
            _seq(list(reversed(modes[mode]))), _seq(sorted(values)), _seq(values[1:] + values[:1]),
        ], 3)
        question = (
            f"二叉树的结构为 {tree_text}（括号内依次为左、右子树，空子树记为“空”）。"
            f"{labels[mode]}遍历序列是（ ）。"
        )
        explanation = f"按{labels[mode]}遍历规则访问，得到 {correct}。"
    instance = {"values": values, "tree": tree_text, "mode": mode,
                "pre": modes["pre"], "in": modes["in"], "post": modes["post"]}
    if mode == "level":
        instance["level"] = modes["level"]
    if ask == "kth":
        instance["ask"] = "kth"
        instance["kth"] = kth
    elif method:
        instance["ask"] = "full"
    if method:
        instance["method"] = method
    hint = ("层次：逐层从左到右；先序：根左右；中序：左根右；后序：左右根。"
            if mode == "level" else "先序：根左右；中序：左根右；后序：左右根。")
    return _make(
        rule_id, "section.5.3", question, correct, distractors, explanation, hint,
        instance, difficulty, seed,
    )


def _iterative_traversal_trace(node, mode: str) -> tuple[list[int], list[list[int]]]:
    """返回访问序列，以及每次访问后栈中从栈底到栈顶的结点值。"""
    visited: list[int] = []
    snapshots: list[list[int]] = []
    if mode == "preorder":
        stack = [node] if node is not None else []
        while stack:
            current = stack.pop()
            visited.append(current.value)
            snapshots.append([item.value for item in stack])
            if current.right is not None:
                stack.append(current.right)
            if current.left is not None:
                stack.append(current.left)
        return visited, snapshots
    if mode == "postorder":
        stack: list[_BinNode] = []
        current = node
        last = None
        while current is not None or stack:
            while current is not None:
                stack.append(current)
                current = current.left
            current = stack[-1]
            if current.right is not None and current.right is not last:
                current = current.right
                continue
            stack.pop()
            visited.append(current.value)
            snapshots.append([item.value for item in stack])
            last = current
            current = None
        return visited, snapshots
    stack: list[_BinNode] = []
    current = node
    while current is not None or stack:
        while current is not None:
            stack.append(current)
            current = current.left
        current = stack.pop()
        visited.append(current.value)
        snapshots.append([item.value for item in stack])
        current = current.right
    return visited, snapshots


def _iterative_traversal_instance(seed: str, difficulty: int, mode: str) -> VerificationInstance:
    rng = random.Random(f"5.3.{mode}:{seed}")
    values = rng.sample(range(10, 99), rng.randint(5, 8))
    tree = _build_bin(values, rng)
    visited, snapshots = _iterative_traversal_trace(tree, mode)
    candidates = [index for index, stack in enumerate(snapshots) if stack]
    step = rng.choice(candidates) if candidates else len(snapshots) - 1
    stack = snapshots[step]
    labels = {"inorder": "中序", "preorder": "先序", "postorder": "后序"}
    label = labels[mode]
    process = {
        "inorder": "左子树优先：沿左孩子一路入栈，弹出访问后转向右子树",
        "preorder": "根左右：访问结点后先压右孩子、再压左孩子",
        "postorder": "左右根：先沿左孩子入栈，右子树访问完后再弹出访问根",
    }[mode]
    ask = "stack" if _index(f"iter.ask:{seed}", 2) == 0 else "next"
    if ask == "next":
        next_index = step + 1
        correct = str(visited[next_index]) if next_index < len(visited) else "遍历结束"
        others = [str(value) for value in visited if str(value) != correct] + ["遍历结束", "空"]
        distractors = _distinct(correct, others, 3)
        question = (
            f"二叉树的结构为 {_tree_text(tree)}（括号内依次为左、右子树，空子树记为“空”）。"
            f"使用显式栈进行非递归{label}遍历（{process}）。访问到第 {step + 1} 个结点"
            f"（值为 {visited[step]}）后，下一个被访问的结点是（ ）。"
        )
        explanation = f"按{label}非递归过程执行，访问 {visited[step]} 后下一个访问 {correct}。"
        instance = {"method": f"{mode}_iterative", "mode": mode, "tree": _tree_text(tree),
                    "values": values, "visited": visited, "step": step + 1,
                    "stack": stack, "ask": ask}
    else:
        correct = _seq(stack) if stack else "空"
        others = [_seq(item) for item in snapshots if item and item != stack]
        distractors = _distinct(correct, others + ["空", _seq(visited), _seq(list(reversed(stack)))], 3)
        question = (
            f"二叉树的结构为 {_tree_text(tree)}（括号内依次为左、右子树，空子树记为“空”）。"
            f"使用显式栈进行非递归{label}遍历（{process}）。访问到第 {step + 1} 个结点"
            f"（值为 {visited[step]}）后，栈中从栈底到栈顶的结点值是（ ）。"
        )
        explanation = f"按{label}非递归过程执行，访问 {visited[step]} 后栈中从栈底到栈顶为 {correct}。"
        instance = {"method": f"{mode}_iterative", "mode": mode, "tree": _tree_text(tree),
                    "values": values, "visited": visited, "step": step + 1,
                    "stack": stack, "ask": ask}
    rule_id = f"section.5.3.{mode}_iterative.v1"
    return _make(
        rule_id, "section.5.3", question, correct, distractors, explanation,
        "非递归遍历要区分“入栈顺序”和“访问顺序”；栈中保存的是尚未访问完的结点。",
        instance, difficulty, seed,
    )


def _inorder_iterative_instance(seed: str, difficulty: int) -> VerificationInstance:
    return _iterative_traversal_instance(seed, difficulty, "inorder")


def _preorder_iterative_instance(seed: str, difficulty: int) -> VerificationInstance:
    return _iterative_traversal_instance(seed, difficulty, "preorder")


def _postorder_iterative_instance(seed: str, difficulty: int) -> VerificationInstance:
    return _iterative_traversal_instance(seed, difficulty, "postorder")


def _threaded_inorder_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.3.threaded:{seed}")
    values = rng.sample(range(10, 99), rng.randint(5, 8))
    tree = _build_bin(values, rng)
    sequence = _inorder(tree)
    index = rng.randrange(1, len(sequence) - 1)
    node, successor, predecessor = sequence[index], sequence[index + 1], sequence[index - 1]
    ask = "successor" if _index(f"threaded.ask:{seed}", 2) == 0 else "predecessor"
    if ask == "predecessor":
        correct = str(predecessor)
        others = [successor, sequence[-1], sequence[0],
                  tree.value if tree is not None else "无"]
        question = (
            f"二叉树的结构为 {_tree_text(tree)}（括号内依次为左、右子树，空子树记为“空”）。"
            f"对该树进行中序线索化（空左指针指向前驱、空右指针指向后继）。"
            f"结点 {node} 的中序前驱是（ ）。"
        )
        explanation = f"中序序列为 {_seq(sequence)}，结点 {node} 的前一个结点是 {predecessor}。"
    else:
        correct = str(successor)
        others = [predecessor, tree.value if tree is not None else "无",
                  sequence[-1], sequence[0]]
        question = (
            f"二叉树的结构为 {_tree_text(tree)}（括号内依次为左、右子树，空子树记为“空”）。"
            f"对该树进行中序线索化（空左指针指向前驱、空右指针指向后继）。"
            f"结点 {node} 的中序后继是（ ）。"
        )
        explanation = f"中序序列为 {_seq(sequence)}，结点 {node} 的下一个结点是 {successor}。"
    distractors = _distinct(correct, others, 3)
    return _make(
        "section.5.3.threaded_inorder.v1", "section.5.3", question, correct, distractors,
        explanation,
        "先写出中序序列；中序后继/前驱就是序列中紧邻当前结点的结点。",
        {"method": "threaded_inorder", "values": values, "tree": _tree_text(tree),
         "sequence": sequence, "node": node, "successor": successor,
         "predecessor": predecessor, "ask": ask},
        difficulty, seed,
    )


def _section_5_4(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.4:{seed}")
    n = rng.randint(5, 12)
    ask = rng.choice(["nulls", "threads"])
    if ask == "nulls":
        correct = n + 1
        question = f"一棵有 {n} 个结点的二叉树采用二叉链表存储，空指针域的个数是（ ）。"
        why = "n 个结点共有 2n 个指针域，其中 n-1 条指向孩子，空指针域为 2n-(n-1)=n+1。"
    else:
        correct = n + 1
        question = f"一棵有 {n} 个结点的二叉树进行中序线索化，线索（thread）的条数是（ ）。"
        why = "中序线索化把 n+1 个空指针域改为指向前驱/后继的线索。"
    distractors = _distinct(correct, [n, n - 1, 2 * n], 3)
    return _make(
        "section.5.4.v1", "section.5.4", question, correct, distractors,
        why, "二叉链表有 2n 个指针域，n-1 个指向孩子，其余 n+1 个为空。",
        {"n": n, "ask": ask}, difficulty, seed,
    )


def _section_5_5(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.5:{seed}")
    size = rng.randint(6, 8)
    parents = {index: rng.randint(1, index - 1) for index in range(2, size + 1)}
    children = {index: [] for index in range(1, size + 1)}
    for node, parent in parents.items():
        children[parent].append(node)
    for kids in children.values():
        kids.sort()
    node = rng.randint(1, size)
    ask = rng.choice(["left", "right"])
    kids = children[node]
    if ask == "left":
        correct = f"结点 {kids[0]}" if kids else "无"
        question = f"一般树中结点 {node} 的孩子依次为 {', '.join(map(str, kids)) or '无'}。用左孩子右兄弟表示法转换后，结点 {node} 的左孩子是（ ）。"
        why = "左孩子指向一般树的第一个孩子。"
        others = [f"结点 {index}" for index in range(1, size + 1) if index != node]
        distractors = _distinct(correct, others + ["无", f"结点 {parents.get(node, '无')}"], 3)
    else:
        if node in parents and parents[node] in children:
            ordered = children[parents[node]]
            index = ordered.index(node)
            next_sibling = ordered[index + 1] if index + 1 < len(ordered) else None
        else:
            next_sibling = None
        correct = f"结点 {next_sibling}" if next_sibling else "无"
        question = f"一般树中结点 {node} 的父结点为 {parents.get(node, '无')}。用左孩子右兄弟表示法转换后，结点 {node} 的右孩子（下一个兄弟）是（ ）。"
        why = "右孩子指向一般树中的下一个兄弟。"
        others = [f"结点 {index}" for index in range(1, size + 1) if index != node]
        distractors = _distinct(correct, others + ["无", f"结点 {parents.get(node, '无')}"], 3)
    return _make(
        "section.5.5.v1", "section.5.5", question, correct, distractors,
        why, "左孩子=第一个孩子；右孩子=下一个兄弟。",
        {"parents": parents, "children": children, "node": node, "ask": ask}, difficulty, seed,
    )


def _section_5_7(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.7:{seed}")
    size = rng.randint(5, 8)
    parent = list(range(size))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    operations = []
    for _ in range(rng.randint(4, 7)):
        a, b = rng.sample(range(size), 2)
        ra, rb = find(a), find(b)
        operations.append((a, b))
        if ra != rb:
            parent[rb] = ra
    target = rng.randrange(size)
    correct = find(target)
    sets = len({find(index) for index in range(size)})
    ask = rng.choice(["root", "sets"])
    if ask == "root":
        correct = find(target)
        question = (
            f"并查集有 {size} 个元素（编号 0～{size - 1}），初始各自成集。"
            f"依次执行 union{operations} 后，元素 {target} 所在集合的根是（ ）。"
        )
        why = f"按父指针向上找根并压缩路径，元素 {target} 的根为 {correct}。"
        distractors = _distinct(correct, [index for index in range(size) if index != correct], 3)
    else:
        correct = sets
        question = (
            f"并查集有 {size} 个元素（编号 0～{size - 1}），初始各自成集。"
            f"依次执行 union{operations} 后，集合个数是（ ）。"
        )
        why = f"每次有效 union 减少一个集合，最终有 {sets} 个集合。"
        distractors = _distinct(correct, [correct - 1, correct + 1, size], 3)
    return _make(
        "section.5.7.v1", "section.5.7", question, correct, distractors,
        why, "union 只合并不同集合；find 沿父指针找根。",
        {"size": size, "operations": operations, "ask": ask, "sets": sets, "target": target},
        difficulty, seed,
    )


# ---------- 第6章 图 ----------

def _random_graph(rng: random.Random, size: int, extra: int = 2) -> list[tuple[int, int]]:
    edges = []
    for node in range(2, size + 1):
        edges.append((rng.randint(1, node - 1), node))
    candidates = [(a, b) for a in range(1, size + 1) for b in range(a + 1, size + 1)
                  if (a, b) not in edges]
    rng.shuffle(candidates)
    edges.extend(candidates[:extra])
    return sorted(set(edges))


def _section_6_1(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.1:{seed}")
    size = rng.randint(5, 7)
    edges = _random_graph(rng, size, rng.randint(1, 3))
    ask = _index(seed, 3)
    vertex = None
    if ask == 0:
        correct = 2 * len(edges)
        question = f"无向图有顶点 1～{size}，边为 {{{', '.join(f'{a}-{b}' for a, b in edges)}}}。所有顶点度数之和是（ ）。"
        why = "握手定理：度数之和等于边数的 2 倍。"
        distractors = _distinct(correct, [len(edges), 2 * len(edges) + 2, size], 3)
    elif ask == 1:
        vertex = rng.randint(1, size)
        degree = sum(1 for a, b in edges if a == vertex or b == vertex)
        correct = degree
        question = f"无向图有顶点 1～{size}，边为 {{{', '.join(f'{a}-{b}' for a, b in edges)}}}。顶点 {vertex} 的度是（ ）。"
        why = f"与顶点 {vertex} 相连的边有 {degree} 条。"
        distractors = _distinct(correct, [degree - 1, degree + 1, size - 1], 3)
    else:
        correct = len(edges)
        question = f"无向图有顶点 1～{size}，边为 {{{', '.join(f'{a}-{b}' for a, b in edges)}}}。边数是（ ）。"
        why = f"边集共有 {len(edges)} 条边。"
        distractors = _distinct(correct, [size - 1, correct + 1, 2 * correct], 3)
    return _make(
        "section.6.1.v1", "section.6.1", question, correct, distractors,
        why, "无向图度数之和=2E；注意重边和自环的约定。",
        {"size": size, "edges": edges, "ask": ask, "vertex": vertex}, difficulty, seed,
    )


def _section_6_2(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.2:{seed}")
    size = rng.randint(5, 7)
    edges = _random_graph(rng, size, rng.randint(1, 3))
    ask = _index(seed, 3)
    vertex = None
    if ask == 0:
        correct = 2 * len(edges)
        question = f"无向图有 {size} 个顶点、{len(edges)} 条边，采用邻接矩阵存储。矩阵中非零元素个数是（ ）。"
        why = "无向图每条边在邻接矩阵中对称出现两次。"
        distractors = _distinct(correct, [len(edges), size * size, 2 * len(edges) + 2], 3)
    elif ask == 1:
        correct = size * size
        question = f"无向图有 {size} 个顶点，采用邻接矩阵存储。矩阵元素总数是（ ）。"
        why = "邻接矩阵是 n×n 的二维数组。"
        distractors = _distinct(correct, [size * (size - 1), size * size - 1, 2 * len(edges)], 3)
    else:
        vertex = rng.randint(1, size)
        correct = sum(1 for a, b in edges if a == vertex or b == vertex)
        question = f"无向图有顶点 1～{size}，边为 {{{', '.join(f'{a}-{b}' for a, b in edges)}}}。邻接表中顶点 {vertex} 的表结点个数是（ ）。"
        why = f"邻接表每个相邻顶点对应一个表结点，顶点 {vertex} 有 {correct} 个。"
        distractors = _distinct(correct, [correct - 1, correct + 1, size - 1], 3)
    return _make(
        "section.6.2.v1", "section.6.2", question, correct, distractors,
        why, "邻接矩阵空间 O(n^2)，无向图非零元 2E；邻接表表结点数等于度数。",
        {"size": size, "edges": edges, "ask": ask, "vertex": vertex}, difficulty, seed,
    )


def _section_6_3(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.3:{seed}")
    size = rng.randint(5, 7)
    edges = _random_graph(rng, size, rng.randint(1, 2))
    adjacency = {index: [] for index in range(1, size + 1)}
    for a, b in edges:
        adjacency[a].append(b); adjacency[b].append(a)
    for neighbors in adjacency.values():
        neighbors.sort()
    method = rng.choice(["bfs", "dfs"])
    if method == "bfs":
        from collections import deque
        queue = deque([1]); seen = {1}; order = []
        while queue:
            node = queue.popleft(); order.append(node)
            for neighbor in adjacency[node]:
                if neighbor not in seen:
                    seen.add(neighbor); queue.append(neighbor)
        method_text = "广度优先搜索（队列）"
    else:
        stack = [1]; seen = set(); order = []
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node); order.append(node)
            for neighbor in reversed(adjacency[node]):
                if neighbor not in seen:
                    stack.append(neighbor)
        method_text = "深度优先搜索（栈，邻接点升序）"
    correct = " ".join(str(node) for node in order)
    distractors = _distinct(correct, [
        _seq(list(reversed(order))),
        _seq(sorted(order)),
        _seq([order[0]] + sorted(order[1:])),
        _seq(order[1:] + order[:1]),
        _seq(order[-1:] + order[:-1]),
    ], 3)
    question = (
        f"无向图顶点 1～{size}，边为 {{{', '.join(f'{a}-{b}' for a, b in edges)}}}，"
        f"邻接点按编号升序访问。从顶点 1 出发做{method_text}，遍历序列是（ ）。"
    )
    return _make(
        "section.6.3.v1", "section.6.3", question, correct, distractors,
        f"按{method_text}模拟，得到 {correct}。",
        "BFS 用队列逐层访问；DFS 用栈/递归优先深入。",
        {"size": size, "edges": edges, "method": method, "order": order}, difficulty, seed,
    )


def _section_6_4(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.4:{seed}")
    size = rng.randint(5, 6)
    edges = []
    used_weights = set()
    for node in range(2, size + 1):
        parent = rng.randint(1, node - 1)
        weight = rng.choice([value for value in range(1, 30) if value not in used_weights])
        used_weights.add(weight)
        edges.append((parent, node, weight))
    for _ in range(rng.randint(2, 4)):
        a, b = rng.sample(range(1, size + 1), 2)
        if a > b:
            a, b = b, a
        if any((x, y) == (a, b) for x, y, _ in edges):
            continue
        weight = rng.choice([value for value in range(1, 30) if value not in used_weights])
        used_weights.add(weight)
        edges.append((a, b, weight))
    parent = list(range(size + 1))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    total = 0
    selected = []
    for a, b, weight in sorted(edges, key=lambda item: item[2]):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra; total += weight; selected.append((a, b, weight))
    edge_text = "，".join(f"{a}-{b}({weight})" for a, b, weight in edges)
    ask = "total" if _index(f"6.4.ask:{seed}", 2) == 0 else "first"
    if ask == "first":
        a, b, weight = selected[0]
        correct = f"{a}-{b}({weight})"
        distractors = _distinct(correct, [
            f"{x}-{y}({w})" for x, y, w in edges if (x, y, w) != selected[0]
        ] + [f"总权值 {total}"], 3)
        question = (
            f"无向带权图顶点 1～{size}，边为 {{{edge_text}}}。"
            "按 Kruskal 算法（每次选当前最小且不成回路的边）建最小生成树，第一条被选入的边是（ ）。"
        )
        explanation = f"全局最小的边 {correct} 加入后不会成回路，因此第一条选它。"
    else:
        correct = str(total)
        all_weight = sum(weight for _, _, weight in edges)
        distractors = _distinct(correct, [total - 1, total + 1, all_weight,
                                          min(weight for _, _, weight in edges) * (size - 1)], 3)
        question = f"无向带权图顶点 1～{size}，边为 {{{edge_text}}}。最小生成树的权值和是（ ）。"
        explanation = f"按 Kruskal/Prim 选择 {size - 1} 条不构成回路的最小边，总权值为 {correct}。"
    return _make(
        "section.6.4.v1", "section.6.4", question, correct, distractors, explanation,
        "每次选当前最小且不成回路的边，直到选够 n-1 条。",
        {"size": size, "edges": edges, "selected": selected,
         "total": total, "ask": ask}, difficulty, seed,
    )


def _section_6_5(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.5:{seed}")
    size = rng.randint(5, 6)
    edges = []
    for node in range(2, size + 1):
        parent = rng.randint(1, node - 1)
        edges.append((parent, node, rng.randint(1, 15)))
    for _ in range(rng.randint(2, 4)):
        a, b = rng.sample(range(1, size + 1), 2)
        if a > b:
            a, b = b, a
        if any((x, y) == (a, b) for x, y, _ in edges):
            continue
        edges.append((a, b, rng.randint(1, 15)))
    graph = {index: [] for index in range(1, size + 1)}
    for a, b, weight in edges:
        graph[a].append((b, weight)); graph[b].append((a, weight))
    distance = {index: float("inf") for index in range(1, size + 1)}
    distance[1] = 0
    parent = {1: None}
    visited = set()
    order = []
    while len(visited) < size:
        node = min((index for index in range(1, size + 1) if index not in visited), key=lambda item: distance[item])
        visited.add(node)
        order.append(node)
        for neighbor, weight in graph[node]:
            if distance[node] + weight < distance[neighbor]:
                distance[neighbor] = distance[node] + weight
                parent[neighbor] = node
    target = size
    edge_text = "，".join(f"{a}-{b}({weight})" for a, b, weight in edges)
    path = []
    node = target
    while node is not None:
        path.append(node)
        node = parent.get(node)
    path.reverse()
    ask = "distance" if _index(f"6.5.ask:{seed}", 2) == 0 else "path"
    if ask == "path":
        correct = " → ".join(map(str, path))
        distractors = _distinct(correct, [
            " → ".join(map(str, reversed(path))),
            " → ".join(map(str, order)),
            f"1 → {target}",
            " → ".join(map(str, sorted(path))),
        ], 3)
        question = (
            f"无向带权图顶点 1～{size}，边为 {{{edge_text}}}。"
            f"从顶点 1 到顶点 {target} 的最短路径（按前驱链还原）是（ ）。"
        )
        explanation = f"Dijkstra 记录前驱后，从 {target} 回溯并反转，得到 {correct}。"
    else:
        correct = str(int(distance[target]))
        direct = next((weight for a, b, weight in edges if (a, b) == (1, target) or (b, a) == (1, target)), None)
        distractors = _distinct(correct, [int(distance[target]) - 1, int(distance[target]) + 1,
                                          direct if direct is not None else int(distance[target]) + 2,
                                          sum(w for _, _, w in edges)], 3)
        question = f"无向带权图顶点 1～{size}，边为 {{{edge_text}}}。从顶点 1 到顶点 {target} 的最短路径长度是（ ）。"
        explanation = f"按 Dijkstra 逐步松弛，顶点 {target} 的最短距离为 {correct}。"
    return _make(
        "section.6.5.v1", "section.6.5", question, correct, distractors, explanation,
        "每次选当前距离最小的未访问顶点，松弛其邻边。",
        {"size": size, "edges": edges, "target": target, "distance": distance,
         "parent": parent, "order": order, "path": path, "ask": ask}, difficulty, seed,
    )


def _topological_orders(size: int, edges: list[tuple[int, int]], limit: int = 50) -> list[list[int]]:
    from itertools import permutations
    result = []
    for order in permutations(range(1, size + 1)):
        position = {node: index for index, node in enumerate(order)}
        if all(position[a] < position[b] for a, b in edges):
            result.append(list(order))
            if len(result) >= limit:
                break
    return result


def _section_6_6(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.6:{seed}")
    size = rng.randint(5, 6)
    base = list(range(1, size + 1))
    rng.shuffle(base)
    edges = []
    for index in range(size - 1):
        edges.append((base[index], base[index + 1]))
    for _ in range(rng.randint(2, 4)):
        i, j = sorted(rng.sample(range(size), 2))
        edge = (base[i], base[j])
        if edge not in edges:
            edges.append(edge)
    valid = _topological_orders(size, edges)
    correct_order = valid[0] if valid else base
    correct = " ".join(map(str, correct_order))

    def _valid_topological(candidate: list[int]) -> bool:
        position = {node: index for index, node in enumerate(candidate)}
        return all(position[a] < position[b] for a, b in edges)

    invalid: list[str] = []
    for _ in range(500):
        candidate = list(correct_order)
        rng.shuffle(candidate)
        text = " ".join(map(str, candidate))
        if text != correct and text not in invalid and not _valid_topological(candidate):
            invalid.append(text)
        if len(invalid) >= 3:
            break
    ask = "order" if _index(f"6.6.ask:{seed}", 2) == 0 else "ends"
    if ask == "ends":
        correct = f"首 {correct_order[0]}，尾 {correct_order[-1]}"
        distractors = _distinct(correct, [
            f"首 {correct_order[-1]}，尾 {correct_order[0]}",
            f"首 {correct_order[0]}，尾 {correct_order[0]}",
            f"首 {correct_order[-1]}，尾 {correct_order[-1]}",
        ] + [f"首 {order[0]}，尾 {order[-1]}" for order in valid[1:3]], 3)
        question = (
            f"有向无环图顶点 1～{size}，边为 {{{', '.join(f'{a}->{b}' for a, b in edges)}}}。"
            "按入度为 0 逐步删除顶点的拓扑排序中，序列的首、尾顶点分别是（ ）。"
        )
        explanation = f"按入度为 0 逐步删除顶点，可得到 {correct}。"
    else:
        distractors = _distinct(correct, invalid, 3)
        question = f"有向无环图顶点 1～{size}，边为 {{{', '.join(f'{a}->{b}' for a, b in edges)}}}。以下哪个是合法拓扑序列？"
        explanation = f"按入度为 0 逐步删除顶点，可得到 {correct}。"
    return _make(
        "section.6.6.v1", "section.6.6", question, correct, distractors, explanation,
        "拓扑序列中每条有向边都从序列前面指向后面。",
        {"size": size, "edges": edges, "order": correct_order, "ask": ask}, difficulty, seed,
    )


# ---------- 第7章 查找 ----------

def _critical_path_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.6.critical:{seed}")
    size = rng.randint(5, 6)
    edges: list[tuple[int, int, int]] = [
        (node, node + 1, rng.randint(2, 9)) for node in range(1, size)
    ]
    for _ in range(rng.randint(1, 3)):
        left, right = sorted(rng.sample(range(1, size + 1), 2))
        if right - left >= 2 and all((a, b) != (left, right) for a, b, _ in edges):
            edges.append((left, right, rng.randint(2, 9)))
    outgoing: dict[int, list[tuple[int, int]]] = {node: [] for node in range(1, size + 1)}
    for left, right, weight in edges:
        outgoing[left].append((right, weight))
    earliest = {node: 0 for node in range(1, size + 1)}
    for node in range(1, size + 1):
        for right, weight in outgoing[node]:
            earliest[right] = max(earliest[right], earliest[node] + weight)
    project = max(earliest.values())
    latest = {node: project for node in range(1, size + 1)}
    for node in range(size, 0, -1):
        for right, weight in outgoing[node]:
            latest[node] = min(latest[node], latest[right] - weight)
    critical = [(left, right) for left, right, weight in edges
                if earliest[left] + weight == latest[right]]
    ask = "length" if _index(seed, 2) == 0 else "latest"
    target = None
    if ask == "length":
        correct = project
        question = (
            f"AOE 网有事件 1～{size}，边表示活动、权表示持续时间："
            f"{', '.join(f'{a}->{b}({w})' for a, b, w in edges)}。"
            "按源点最早发生时间为 0、汇点最迟发生时间等于工程总工期计算，"
            "关键路径长度（工程最短完成时间）是（ ）。"
        )
        why = f"按拓扑顺序求最早发生时间，汇点最大值为 {project}。"
        distractors = _distinct(correct, [correct - 1, correct + 1, sum(w for _, _, w in edges)], 3)
    else:
        target = rng.randint(2, size - 1)
        correct = latest[target]
        question = (
            f"AOE 网有事件 1～{size}，边表示活动、权表示持续时间："
            f"{', '.join(f'{a}->{b}({w})' for a, b, w in edges)}。"
            "已知工程总工期为关键路径长度，事件 "
            f"{target} 的最迟发生时间是（ ）。"
        )
        why = f"工程总工期为 {project}，逆拓扑求最迟发生时间得到 vl({target})={latest[target]}。"
        distractors = _distinct(correct, [earliest[target], project, project - 1, correct + 1], 3)
    return _make(
        "section.6.6.critical_path.v1", "section.6.6", question, correct, distractors,
        why, "最早发生时间正向取最大，最迟发生时间逆向取最小；关键活动满足 e(i)=l(i)。",
        {"method": "critical_path", "size": size, "edges": edges, "ask": ask,
         "earliest": earliest, "latest": latest, "project": project, "critical": critical,
         "target": target},
        difficulty, seed,
    )


def _section_7_1(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.1:{seed}")
    n = rng.choice([9, 11, 13, 15, 17, 19])
    ask = rng.choice(["success", "fail"])
    if ask == "success":
        correct = (n + 1) // 2
        question = f"长度为 {n} 的顺序表采用顺序查找，查找成功时的平均查找长度是（ ）。"
        why = "成功 ASL = (1+2+...+n)/n = (n+1)/2。"
    else:
        correct = n
        question = f"长度为 {n} 的顺序表采用顺序查找，查找失败时的平均查找长度是（ ）。"
        why = "失败时要比较 n 次才能确定不存在。"
    distractors = _distinct(correct, [correct - 1, correct + 1, n, (n + 1) // 2], 3)
    return _make(
        "section.7.1.v1", "section.7.1", question, correct, distractors,
        why, "顺序查找成功 ASL=(n+1)/2，失败 ASL=n。",
        {"n": n, "ask": ask}, difficulty, seed,
    )


def _section_7_3(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.3:{seed}")
    ask = "comparisons" if rng.randrange(2) == 0 else "root"
    keys = rng.sample(range(10, 99), rng.randint(5, 7))
    tree = None
    class Node:
        __slots__ = ("key", "left", "right")
        def __init__(self, key):
            self.key = key; self.left = None; self.right = None
    for key in keys:
        if tree is None:
            tree = Node(key); continue
        node = tree
        while True:
            if key < node.key:
                if node.left is None:
                    node.left = Node(key); break
                node = node.left
            else:
                if node.right is None:
                    node.right = Node(key); break
                node = node.right
    target = rng.choice(keys)
    comparisons = 0
    node = tree
    while node is not None:
        comparisons += 1
        if target == node.key:
            break
        node = node.left if target < node.key else node.right
    if ask == "root":
        correct = str(tree.key)
        distractors = _distinct(correct, [str(value) for value in keys if str(value) != correct], 3)
        question = (
            f"按顺序 [{', '.join(str(k) for k in keys)}] 插入二叉排序树（不旋转）。"
            "该树的根结点关键字是（ ）。"
        )
        explanation = f"第一个插入的 {correct} 成为根结点，后续关键字按左小右大插入。"
    else:
        correct = str(comparisons)
        distractors = _distinct(correct, [str(comparisons - 1), str(comparisons + 1), str(len(keys))], 3)
        question = (
            f"按顺序 [{', '.join(str(k) for k in keys)}] 插入二叉排序树（不旋转），"
            f"查找关键字 {target} 需要比较多少次？"
        )
        explanation = f"从根开始按大小关系比较，找到 {target} 共比较 {correct} 次。"
    return _make(
        "section.7.3.v1", "section.7.3", question, correct, distractors, explanation,
        "二叉排序树左小右大；比较次数等于查找路径上的结点数。",
        {"keys": keys, "target": target, "comparisons": comparisons, "ask": ask}, difficulty, seed,
    )


def _avl_rotate_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.3.avl:{seed}")
    low = rng.randint(10, 40)
    middle = low + rng.randint(5, 20)
    high = middle + rng.randint(5, 20)
    mode = rng.choice(["LL", "RR", "LR", "RL"])
    if mode == "LL":
        order, rotation = [high, middle, low], "LL 型：对最低失衡结点右旋"
    elif mode == "RR":
        order, rotation = [low, middle, high], "RR 型：对最低失衡结点左旋"
    elif mode == "LR":
        order, rotation = [high, low, middle], "LR 型：先左旋后右旋"
    else:
        order, rotation = [low, high, middle], "RL 型：先右旋后左旋"
    ask = "rotation" if _seed_variant(seed, 2) == 0 else "root"
    if ask == "root":
        correct = str(middle)
        distractors = _distinct(correct, [str(low), str(high), str(low + high), str(high - low)], 3)
        question = (
            f"向空 AVL 树依次插入 {', '.join(map(str, order))} 后出现失衡。"
            "完成平衡旋转后，新的根结点关键字是（ ）。"
        )
        explanation = f"三个关键字中大小为中间的 {middle} 会成为旋转后的根；{rotation}。"
        instance = {"method": "avl_rotate", "mode": mode, "order": order,
                    "rotation": rotation, "ask": ask}
    else:
        correct = rotation
        options = [
            "LL 型：对最低失衡结点右旋",
            "RR 型：对最低失衡结点左旋",
            "LR 型：先左旋后右旋",
            "RL 型：先右旋后左旋",
        ]
        distractors = [item for item in options if item != correct]
        question = (
            f"向空 AVL 树依次插入 {', '.join(map(str, order))} 后出现失衡。"
            "最低失衡结点及其旋转方式是（ ）。"
        )
        explanation = f"插入顺序构成 {mode} 型失衡；{correct}。"
        instance = {"method": "avl_rotate", "mode": mode, "order": order,
                    "rotation": rotation, "ask": ask}
    return _make(
        "section.7.3.avl_rotate.v1", "section.7.3", question, correct, distractors, explanation,
        "看最低失衡结点到新插入结点的路径：左左右、右右左、左右、右左分别对应 LL/RR/LR/RL。",
        instance, difficulty, seed,
    )


def _btree_order_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.3.btree:{seed}")
    order = rng.choice([3, 4, 5, 6])
    ask = rng.choice(["max_keys", "min_keys", "max_children", "min_children"])
    if ask == "max_keys":
        correct = order - 1
        question = f"一棵 {order} 阶 B 树中，非根结点最多包含多少个关键字？"
        why = f"m 阶 B 树每个结点最多 m-1 个关键字。"
    elif ask == "min_keys":
        correct = math.ceil(order / 2) - 1
        question = f"一棵 {order} 阶 B 树中，非根结点最少包含多少个关键字？"
        why = f"非根结点至少有 ⌈m/2⌉ 个孩子，即 ⌈m/2⌉-1 个关键字。"
    elif ask == "max_children":
        correct = order
        question = f"一棵 {order} 阶 B 树中，一个结点最多有多少个孩子？"
        why = "m 阶 B 树每个结点最多 m 个孩子。"
    else:
        correct = math.ceil(order / 2)
        question = f"一棵 {order} 阶 B 树中，非根结点最少有多少个孩子？"
        why = "非根结点至少有 ⌈m/2⌉ 个孩子。"
    distractors = _distinct(correct, [correct - 1, correct + 1, order - 1, order], 3)
    return _make(
        "section.7.3.btree_order.v1", "section.7.3", question, correct, distractors,
        why, "记牢 m 阶 B 树的关键字范围与孩子数范围，根结点例外。",
        {"method": "btree_order", "order": order, "ask": ask},
        difficulty, seed,
    )


def _bplus_order_instance(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("B+ 树的所有关键字都出现在叶子结点", True),
        ("B+ 树的非叶结点只作索引，不保存记录的完整数据", True),
        ("B+ 树的叶子结点按关键字大小链接，支持顺序遍历", True),
        ("B+ 树的叶子结点都在同一层", True),
        ("B+ 树的非叶结点也直接存储完整记录", False),
        ("B+ 树的叶子结点之间没有链接", False),
        ("B+ 树不支持范围查询", False),
        ("B+ 树的高度一定比同阶 B 树高", False),
    ]
    return _concept(seed, "section.7.3", "section.7.3.bplus_order.v1",
                    "B+ 树结构", facts, difficulty, method="bplus_order")


def _section_7_4(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.4:{seed}")
    size = rng.choice([7, 11, 13])
    keys = rng.sample(range(10, 90), rng.randint(4, min(6, size - 1)))
    trace = linear_probe_trace(size, keys)
    collisions = sum(len(path) - 1 for path in trace)
    ask = rng.choice(["collisions", "index"])
    target = None
    if ask == "collisions":
        correct = collisions
        question = (
            f"哈希表长度 {size}，散列函数 H(key)=key mod {size}，用线性探测法解决冲突。"
            f"依次插入 {', '.join(map(str, keys))}，发生的冲突次数是（ ）。"
        )
        why = f"逐项插入并线性探测，共发生 {collisions} 次冲突。"
        distractors = _distinct(correct, [correct - 1, correct + 1, len(keys)], 3)
    else:
        target = rng.choice(keys)
        index = trace[keys.index(target)][-1]
        correct = index
        question = (
            f"哈希表长度 {size}，散列函数 H(key)=key mod {size}，用线性探测法解决冲突。"
            f"依次插入 {', '.join(map(str, keys))} 后，关键字 {target} 的存储下标是（ ）。"
        )
        why = f"从 H({target})={target % size} 开始线性探测，最终落在下标 {index}。"
        distractors = _distinct(correct, [target % size, (correct + 1) % size, (correct - 1) % size], 3)
    return _make(
        "section.7.4.v1", "section.7.4", question, correct, distractors,
        why, "H(key)=key mod m；线性探测冲突后看下一个位置，到表尾回绕。",
        {"size": size, "keys": keys, "ask": ask, "collisions": collisions, "target": target},
        difficulty, seed,
    )


def _hash_chain_buckets(size: int, keys: list[int]) -> list[list[int]]:
    """链地址法；新结点插入到对应链表头部。"""
    buckets: list[list[int]] = [[] for _ in range(size)]
    for key in keys:
        buckets[key % size].insert(0, key)
    return buckets


def _hash_chain_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.4.chain:{seed}")
    size = rng.choice([7, 11, 13])
    keys = rng.sample(range(10, 90), rng.randint(4, min(6, size - 1)))
    buckets = _hash_chain_buckets(size, keys)
    index = max(range(size), key=lambda item: (len(buckets[item]), -item))
    bucket = buckets[index]
    ask = "chain" if _index(f"chain.ask:{seed}", 2) == 0 else "longest"
    if ask == "longest":
        correct = str(len(bucket))
        distractors = _distinct(correct, [str(len(bucket) - 1), str(len(bucket) + 1),
                                          str(len(keys)), str(size)], 3)
        question = (
            f"哈希表长度 {size}，H(key)=key mod {size}，采用链地址法，新结点头插。"
            f"依次插入 {', '.join(map(str, keys))} 后，最长链的长度是（ ）。"
        )
        explanation = f"下标 {index} 的链最长，包含 {correct} 个关键字。"
        instance = {"method": "hash_chain", "size": size, "keys": keys,
                    "buckets": buckets, "index": index, "result": bucket, "ask": ask}
    else:
        correct = " -> ".join(map(str, bucket))
        others = [
            " -> ".join(map(str, reversed(bucket))),
            " -> ".join(map(str, sorted(bucket))),
            " -> ".join(map(str, keys)),
            " -> ".join(map(str, next((item for item in buckets if item != bucket and item), []))),
        ]
        distractors = _distinct(correct, others, 3)
        question = (
            f"哈希表长度 {size}，H(key)=key mod {size}，采用链地址法（拉链法），"
            f"新结点插入到对应链表的头部。依次插入 {', '.join(map(str, keys))} 后，"
            f"下标 {index} 的链表中关键字顺序是（ ）。"
        )
        explanation = f"关键字按 H(key) 进入同一条链；头插法使后插入的结点排在前面，得到 {correct}。"
        instance = {"method": "hash_chain", "size": size, "keys": keys,
                    "buckets": buckets, "index": index, "result": bucket, "ask": ask}
    return _make(
        "section.7.4.hash_chain.v1", "section.7.4", question, correct, distractors, explanation,
        "先算桶下标，再按插入顺序头插；链地址法的同义词是拉链法。",
        instance, difficulty, seed,
    )


def _quadratic_probe_trace(size: int, keys: list[int]) -> list[list[int]]:
    """二次探测 H_i=(H(key)+i^2) mod size；返回每个关键字的探测路径。"""
    occupied: set[int] = set()
    trace: list[list[int]] = []
    for key in keys:
        base = key % size
        path: list[int] = []
        for step in range(size):
            index = (base + step * step) % size
            path.append(index)
            if index not in occupied:
                break
        else:
            raise ValueError("二次探测没有得到空位")
        occupied.add(path[-1])
        trace.append(path)
    return trace


def _hash_quadratic_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.4.quadratic:{seed}")
    for _ in range(32):
        size = rng.choice([11, 13, 17])
        keys = rng.sample(range(10, 90), rng.randint(3, min(5, size - 1)))
        try:
            trace = _quadratic_probe_trace(size, keys)
            break
        except ValueError:
            continue
    else:  # pragma: no cover - 固定种子的兜底
        raise ValueError("无法生成二次探测实例")
    target_index = max(range(len(keys)), key=lambda item: len(trace[item]))
    target = keys[target_index]
    path = trace[target_index]
    ask = "index" if _index(f"quadratic.ask:{seed}", 2) == 0 else "probes"
    if ask == "probes":
        correct = str(len(path))
        distractors = _distinct(correct, [str(len(path) - 1), str(len(path) + 1),
                                          str(size), str(len(keys))], 3)
        question = (
            f"哈希表长度 {size}，H(key)=key mod {size}，二次探测 H_i(key)="
            f"(H(key)+i²) mod {size}（i=0,1,2,...）。依次插入 {', '.join(map(str, keys))} 后，"
            f"关键字 {target} 共探测了多少个位置（含第一次）？"
        )
        explanation = f"{target} 的探测路径为 {path}，共 {correct} 个位置。"
        instance = {"method": "hash_quadratic", "size": size, "keys": keys,
                    "target": target, "path": path, "ask": ask}
    else:
        correct = str(path[-1])
        distractors = _distinct(correct, [
            target % size, (target % size + 1) % size, (target % size + 4) % size,
            (path[-1] + 1) % size,
        ], 3)
        question = (
            f"哈希表长度 {size}，H(key)=key mod {size}，二次探测 H_i(key)="
            f"(H(key)+i²) mod {size}（i=0,1,2,...）。依次插入 {', '.join(map(str, keys))} 后，"
            f"关键字 {target} 的存储下标是（ ）。"
        )
        explanation = f"从 H({target})={target % size} 开始，冲突后依次尝试 +1²、+2²，最终落在下标 {path[-1]}。"
        instance = {"method": "hash_quadratic", "size": size, "keys": keys,
                    "target": target, "path": path, "ask": ask}
    return _make(
        "section.7.4.hash_quadratic.v1", "section.7.4", question, correct, distractors, explanation,
        "二次探测每次增加 i 的平方，不是每次加 1；注意对表长取模。",
        instance, difficulty, seed,
    )


def _double_hash_trace(size: int, keys: list[int]) -> list[list[int]]:
    """双重散列 H_i=(H1+i*H2) mod size，H2=1+key mod (size-1)。"""
    occupied: set[int] = set()
    trace: list[list[int]] = []
    for key in keys:
        first = key % size
        step = 1 + key % (size - 1)
        path: list[int] = []
        for index in range(size):
            slot = (first + index * step) % size
            path.append(slot)
            if slot not in occupied:
                break
        else:
            raise ValueError("双重散列没有得到空位")
        occupied.add(path[-1])
        trace.append(path)
    return trace


def _hash_double_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.4.double:{seed}")
    for _ in range(32):
        size = rng.choice([11, 13, 17])
        keys = rng.sample(range(10, 90), rng.randint(3, min(5, size - 1)))
        try:
            trace = _double_hash_trace(size, keys)
            break
        except ValueError:
            continue
    else:  # pragma: no cover - 固定种子的兜底
        raise ValueError("无法生成双重散列实例")
    target_index = max(range(len(keys)), key=lambda item: len(trace[item]))
    target = keys[target_index]
    path = trace[target_index]
    step = 1 + target % (size - 1)
    ask = "index" if _index(f"double.ask:{seed}", 2) == 0 else "probes"
    if ask == "probes":
        correct = str(len(path))
        distractors = _distinct(correct, [str(len(path) - 1), str(len(path) + 1),
                                          str(size), str(len(keys))], 3)
        question = (
            f"哈希表长度 {size}，H1(key)=key mod {size}，H2(key)=1+key mod {size - 1}，"
            f"双重散列 H_i(key)=(H1+i·H2) mod {size}。依次插入 "
            f"{', '.join(map(str, keys))} 后，关键字 {target} 共探测了多少个位置（含第一次）？"
        )
        explanation = f"{target} 的探测路径为 {path}，共 {correct} 个位置。"
        instance = {"method": "hash_double", "size": size, "keys": keys,
                    "target": target, "path": path, "ask": ask}
    else:
        correct = str(path[-1])
        distractors = _distinct(correct, [
            target % size, (target % size + step) % size,
            (target % size + 1) % size, (path[-1] + 1) % size,
        ], 3)
        question = (
            f"哈希表长度 {size}，H1(key)=key mod {size}，H2(key)=1+key mod {size - 1}，"
            f"双重散列 H_i(key)=(H1+i·H2) mod {size}。依次插入 "
            f"{', '.join(map(str, keys))} 后，关键字 {target} 的存储下标是（ ）。"
        )
        explanation = f"H1({target})={target % size}，H2({target})={step}，逐次加 {step} 并对 {size} 取模，最终落在下标 {path[-1]}。"
        instance = {"method": "hash_double", "size": size, "keys": keys,
                    "target": target, "path": path, "ask": ask}
    return _make(
        "section.7.4.hash_double.v1", "section.7.4", question, correct, distractors, explanation,
        "双重散列的第二散列函数决定步长；步长与表长互素时能覆盖更多位置。",
        instance, difficulty, seed,
    )


def _next_prime(value: int) -> int:
    candidate = max(2, value)
    while True:
        if all(candidate % divisor for divisor in range(2, math.isqrt(candidate) + 1)):
            return candidate
        candidate += 1


def _hash_rehash_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.4.rehash:{seed}")
    size = rng.choice([7, 11, 13])
    existing_count = max(1, int(size * 0.7))
    new_size = _next_prime(2 * size + 1)
    keys = rng.sample(range(10, 90), existing_count + 1)
    existing, new_key = keys[:-1], keys[-1]
    trace = linear_probe_trace(new_size, keys)
    new_index = trace[-1][-1]
    old_index = new_key % size
    base = new_key % new_size
    ask = "index" if _index(f"rehash.ask:{seed}", 2) == 0 else "size"
    if ask == "size":
        correct = str(new_size)
        distractors = _distinct(correct, [str(size), str(2 * size), str(new_size + 2),
                                          str(_next_prime(new_size + 1))], 3)
        question = (
            f"哈希表初始长度 {size}，装填因子阈值 0.7，当前已有 {len(existing)} 个关键字；"
            f"再插入 {new_key} 会触发再散列。新表长取大于 {2 * size} 的最小素数，"
            "新表长是多少？"
        )
        explanation = f"大于 {2 * size} 的最小素数是 {new_size}。"
        instance = {"method": "hash_rehash", "size": size, "new_size": new_size,
                    "existing": existing, "new_key": new_key, "keys": keys,
                    "new_index": new_index, "ask": ask}
    else:
        correct = str(new_index)
        distractors = _distinct(correct, [
            old_index, base, (base + 1) % new_size, (new_index + 1) % new_size,
        ], 3)
        question = (
            f"哈希表初始长度 {size}，装填因子阈值 0.7。当前已按 H(key)=key mod {size}、"
            f"线性探测依次插入 {', '.join(map(str, existing))}；接着插入 {new_key} 会触发再散列。"
            f"新表长取大于 {2 * size} 的最小素数 {new_size}，按原顺序把所有关键字"
            f"（含 {new_key}）用 H(key)=key mod {new_size} 和线性探测重新插入。"
            f"关键字 {new_key} 的新下标是（ ）。"
        )
        explanation = f"再散列后表长 {new_size}；按原顺序重插并线性探测，{new_key} 最终落在下标 {new_index}。"
        instance = {"method": "hash_rehash", "size": size, "new_size": new_size,
                    "existing": existing, "new_key": new_key, "keys": keys,
                    "new_index": new_index, "ask": ask}
    return _make(
        "section.7.4.hash_rehash.v1", "section.7.4", question, correct, distractors, explanation,
        "再散列要换表长并重新计算全部关键字；旧下标不能直接沿用。",
        instance, difficulty, seed,
    )


def _section_7_5(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("有序数组可以使用折半查找", True),
        ("哈希表平均查找时间接近 O(1)", True),
        ("二叉排序树的中序遍历序列有序", True),
        ("AVL 树是平衡的二叉排序树", True),
        ("B+ 树的关键字通常集中在叶子结点", True),
        ("平衡二叉树的查找时间复杂度为 O(log n)", True),
        ("哈希表查找不会发生冲突", False),
        ("二叉排序树查找最坏一定是 O(log n)", False),
        ("有序数组插入元素平均需要 O(1)", False),
        ("AVL 树不要求左右子树高度平衡", False),
        ("B+ 树只在根结点存储全部关键字", False),
        ("哈希表适合范围查询", False),
    ]
    return _concept(seed, "section.7.5", "section.7.5.v1", "查找结构小结", facts, difficulty)


# ---------- 第8章 排序 ----------

def _section_8_1(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("稳定排序保持相等元素的相对次序", True),
        ("快速排序最坏时间复杂度为 O(n^2)", True),
        ("归并排序是稳定排序", True),
        ("冒泡排序是稳定排序", True),
        ("直接插入排序是稳定排序", True),
        ("基数排序是稳定排序", True),
        ("堆排序是稳定排序", False),
        ("简单选择排序是稳定排序", False),
        ("希尔排序是稳定排序", False),
        ("快速排序是稳定排序", False),
        ("归并排序最坏时间复杂度为 O(n^2)", False),
        ("冒泡排序最坏时间复杂度为 O(n)", False),
    ]
    return _concept(seed, "section.8.1", "section.8.1.v1", "排序的基本概念", facts, difficulty)


def _insertion_pass(values: list[int], passes: int) -> list[int]:
    result = list(values)
    for index in range(1, min(passes + 1, len(result))):
        key = result[index]
        position = index - 1
        while position >= 0 and result[position] > key:
            result[position + 1] = result[position]
            position -= 1
        result[position + 1] = key
    return result


def _section_8_2(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.2:{seed}")
    values = rng.sample(range(10, 99), rng.randint(6, 8))
    mode = "pass" if _index(f"8.2.mode:{seed}", 2) == 0 else "final"
    if mode == "final":
        result = sorted(values)
        correct = _seq(result)
        distractors = _distinct(correct, [
            _seq(_insertion_pass(values, len(values) - 2)),
            _seq(values), _seq(list(reversed(values))),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做直接插入排序，"
            "完整排序结束后的序列是（ ）。"
        )
        explanation = f"逐趟把当前元素插入前面已排序部分，最终得到 {correct}。"
        instance = {"values": values, "mode": mode, "result": result}
    else:
        passes = rng.randint(2, len(values) - 2)
        result = _insertion_pass(values, passes)
        correct = _seq(result)
        distractors = _distinct(correct, [
            _seq(_insertion_pass(values, passes - 1)),
            _seq(_insertion_pass(values, passes + 1)),
            _seq(values), _seq(sorted(values)), _seq(list(reversed(values))),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做直接插入排序，"
            f"第 {passes} 趟（从第 2 个元素开始计）结束后的序列是（ ）。"
        )
        explanation = f"前 {passes + 1} 个元素已局部有序，其余保持原序。"
        instance = {"values": values, "passes": passes, "mode": mode, "result": result}
    return _make(
        "section.8.2.v1", "section.8.2", question, correct, distractors, explanation,
        "每趟把当前元素插入前面已排序部分的正确位置。",
        instance, difficulty, seed,
    )


def _bubble_pass(values: list[int]) -> list[int]:
    result = list(values)
    for index in range(len(result) - 1):
        if result[index] > result[index + 1]:
            result[index], result[index + 1] = result[index + 1], result[index]
    return result


def _section_8_3(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.3:{seed}")
    values = rng.sample(range(10, 99), rng.randint(6, 8))
    mode = "pass" if _index(f"8.3.mode:{seed}", 2) == 0 else "final"
    if mode == "final":
        result = sorted(values)
        correct = _seq(result)
        distractors = _distinct(correct, [
            _seq(_bubble_pass(values)), _seq(values), _seq(list(reversed(values))),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做冒泡排序（从前往后比较相邻元素，"
            "大的向后交换），完整排序结束后的序列是（ ）。"
        )
        explanation = "每一趟把当前未排序部分的最大值冒泡到末尾，最终得到有序序列。"
        instance = {"values": values, "mode": mode, "result": result}
    else:
        result = _bubble_pass(values)
        correct = _seq(result)
        second = _bubble_pass(result)
        distractors = _distinct(correct, [
            _seq(values), _seq(second), _seq(sorted(values)),
            _seq(list(reversed(values))), _seq(values[1:] + values[:1]),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做一趟冒泡排序（从前往后比较相邻元素，"
            f"大的向后交换），一趟结束后的序列是（ ）。"
        )
        explanation = "每趟把当前未排序部分的最大值冒泡到末尾。"
        instance = {"values": values, "mode": mode, "result": result}
    return _make(
        "section.8.3.v1", "section.8.3", question, correct, distractors, explanation,
        "相邻比较，逆序则交换；一趟至少确定一个最大元素的位置。",
        instance, difficulty, seed,
    )


def _selection_pass(values: list[int]) -> list[int]:
    result = list(values)
    index = min(range(len(result)), key=lambda item: result[item])
    result[0], result[index] = result[index], result[0]
    return result


def _section_8_4(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.4:{seed}")
    values = rng.sample(range(10, 99), rng.randint(6, 8))
    mode = "pass" if _index(f"8.4.mode:{seed}", 2) == 0 else "final"
    if mode == "final":
        result = sorted(values)
        correct = _seq(result)
        distractors = _distinct(correct, [
            _seq(_selection_pass(values)), _seq(values), _seq(list(reversed(values))),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做简单选择排序（每趟选最小元素放到未排序区首位），"
            "完整排序结束后的序列是（ ）。"
        )
        explanation = "每趟在未排序区选最小元素，已排序区逐步扩大，最终得到有序序列。"
        instance = {"values": values, "mode": mode, "result": result}
    else:
        result = _selection_pass(values)
        correct = _seq(result)
        second = _selection_pass(result[1:])
        second = [result[0]] + second
        distractors = _distinct(correct, [
            _seq(values), _seq(second), _seq(sorted(values)),
            _seq(list(reversed(values))), _seq(values[1:] + values[:1]),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做一趟简单选择排序（每趟选最小元素放到未排序区首位），"
            f"一趟结束后的序列是（ ）。"
        )
        explanation = "第一趟在全体元素中选最小者与第一个元素交换。"
        instance = {"values": values, "mode": mode, "result": result}
    return _make(
        "section.8.4.v1", "section.8.4", question, correct, distractors, explanation,
        "选择排序每趟只交换一次，已排序区逐步扩大。",
        instance, difficulty, seed,
    )


def _sift_down(values: list[int], root: int, end: int) -> None:
    """大顶堆向下调整；end 为当前堆的最后一个下标。"""
    while 2 * root + 1 <= end:
        child = 2 * root + 1
        if child + 1 <= end and values[child] < values[child + 1]:
            child += 1
        if values[root] >= values[child]:
            return
        values[root], values[child] = values[child], values[root]
        root = child


def _build_max_heap(values: list[int]) -> list[int]:
    result = list(values)
    for root in range(len(result) // 2 - 1, -1, -1):
        _sift_down(result, root, len(result) - 1)
    return result


def _heap_sort_first_pass(values: list[int]) -> list[int]:
    result = _build_max_heap(values)
    result[0], result[-1] = result[-1], result[0]
    _sift_down(result, 0, len(result) - 2)
    return result


def _heap_sort_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.4.heap:{seed}")
    values = rng.sample(range(10, 99), rng.randint(6, 8))
    mode = "build" if _index(seed, 2) == 0 else "first"
    if mode == "build":
        result = _build_max_heap(values)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 按“从最后一个非叶结点开始向下调整”的方法"
            f"建成大顶堆，建堆后的序列是（ ）。"
        )
        explanation = f"从最后一个非叶结点起依次向下调整，得到 {_seq(result)}。"
        candidates = [values, sorted(values), sorted(values, reverse=True)]
    else:
        heap = _build_max_heap(values)
        result = _heap_sort_first_pass(values)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 建成大顶堆后，第一趟把堆顶与末尾元素交换，"
            f"再对前 {len(values) - 1} 个元素向下调整；这一趟结束后的整个序列是（ ）。"
        )
        explanation = f"交换后最大值 {heap[0]} 落在末尾，再调整剩余部分，得到 {_seq(result)}。"
        candidates = [heap, values, sorted(values), sorted(values, reverse=True)]
    distractors = _distinct(_seq(result), [_seq(item) for item in candidates], 3)
    return _make(
        "section.8.4.heap_sort.v1", "section.8.4", question, _seq(result), distractors,
        explanation,
        "建堆从最后一个非叶结点开始向下调整；每趟排序把堆顶与末尾交换，再调整剩余堆。",
        {"method": "heap_sort", "mode": mode, "values": values, "result": result},
        difficulty, seed,
    )


def _section_8_5(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.5:{seed}")
    left = sorted(rng.sample(range(1, 50), rng.randint(3, 5)))
    right = sorted(rng.sample(range(1, 50), rng.randint(3, 5)))
    merged = []
    i = j = comparisons = 0
    while i < len(left) and j < len(right):
        comparisons += 1
        if left[i] <= right[j]:
            merged.append(left[i]); i += 1
        else:
            merged.append(right[j]); j += 1
    merged.extend(left[i:]); merged.extend(right[j:])
    ask = "merged" if _index(f"8.5.ask:{seed}", 2) == 0 else "comparisons"
    if ask == "comparisons":
        correct = str(comparisons)
        distractors = _distinct(correct, [str(comparisons - 1), str(comparisons + 1),
                                          str(len(left) + len(right))], 3)
        question = (
            f"归并排序的某一趟需要合并两个有序段 A=[{', '.join(map(str, left))}] 和 "
            f"B=[{', '.join(map(str, right))}]。按顺序表合并算法，共需要比较多少次？"
        )
        explanation = f"逐项取较小者，共比较 {comparisons} 次。"
        instance = {"left": left, "right": right, "merged": merged,
                    "comparisons": comparisons, "ask": ask}
    else:
        correct = _seq(merged)
        distractors = _distinct(correct, [
            _seq(left + right), _seq(list(reversed(merged))), _seq(merged[1:] + merged[:1]),
        ], 3)
        question = (
            f"归并排序的某一趟需要合并两个有序段 A=[{', '.join(map(str, left))}] 和 "
            f"B=[{', '.join(map(str, right))}]，合并结果是（ ）。"
        )
        explanation = f"逐项取较小者，共比较 {comparisons} 次，得到 {correct}。"
        instance = {"left": left, "right": right, "merged": merged,
                    "comparisons": comparisons, "ask": ask}
    return _make(
        "section.8.5.v1", "section.8.5", question, correct, distractors, explanation,
        "归并两个有序段时，每次取两段当前较小者，最后接上剩余部分。",
        instance, difficulty, seed,
    )


def _merge_ordered(left: list[int], right: list[int]) -> list[int]:
    merged = []
    i = j = 0
    while i < len(left) and j < len(right):
        if left[i] <= right[j]:
            merged.append(left[i]); i += 1
        else:
            merged.append(right[j]); j += 1
    merged.extend(left[i:])
    merged.extend(right[j:])
    return merged


def _merge_sort_passes(values: list[int]) -> list[list[int]]:
    result = list(values)
    passes: list[list[int]] = []
    width = 1
    while width < len(result):
        merged: list[int] = []
        for start in range(0, len(result), 2 * width):
            merged.extend(_merge_ordered(result[start:start + width],
                                         result[start + width:start + 2 * width]))
        result = merged
        passes.append(result.copy())
        width *= 2
    return passes


def _merge_sort_full_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.5.full:{seed}")
    values = rng.sample(range(10, 99), rng.randint(6, 9))
    passes = _merge_sort_passes(values)
    mode = "pass" if _index(f"merge.mode:{seed}", 2) == 0 else "final"
    if mode == "final":
        result = sorted(values)
        pass_index = len(passes)
        correct = _seq(result)
        distractors = _distinct(correct, [
            _seq(passes[-1]), _seq(values), _seq(list(reversed(result))),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做自底向上的二路归并排序"
            f"（第 1 趟相邻两个长度为 1 的段合并，第 2 趟长度为 2，依此类推）。"
            "完整排序结束后的序列是（ ）。"
        )
        explanation = f"逐趟合并相邻有序段，最终得到 {correct}。"
        instance = {"method": "merge_sort_full", "values": values, "passes": passes,
                    "mode": mode, "pass_index": pass_index, "result": result}
    else:
        pass_index = rng.randint(1, len(passes))
        result = passes[pass_index - 1]
        correct = _seq(result)
        previous = passes[pass_index - 2] if pass_index > 1 else values
        distractors = _distinct(correct, [
            _seq(previous), _seq(values), _seq(sorted(values)), _seq(list(reversed(result))),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做自底向上的二路归并排序"
            f"（第 1 趟相邻两个长度为 1 的段合并，第 2 趟长度为 2，依此类推）。"
            f"第 {pass_index} 趟结束后的序列是（ ）。"
        )
        explanation = f"逐趟合并相邻有序段，第 {pass_index} 趟后得到 {correct}。"
        instance = {"method": "merge_sort_full", "values": values, "passes": passes,
                    "mode": mode, "pass_index": pass_index, "result": result}
    return _make(
        "section.8.5.merge_sort.v1", "section.8.5", question, correct, distractors, explanation,
        "每趟把相邻两个有序段合并成一个更长的有序段；最后不足一段的直接保留。",
        instance, difficulty, seed,
    )


def _multiway_merge_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.5.multiway:{seed}")
    ways = rng.choice([3, 4])
    lists = []
    used: set[int] = set()
    for _ in range(ways):
        values = []
        target = rng.randint(2, 4)
        while len(values) < target:
            value = rng.randint(10, 99)
            if value not in used:
                used.add(value)
                values.append(value)
        lists.append(sorted(values))
    merged = sorted(value for values in lists for value in values)
    first = merged[:3]
    last = merged[-3:]
    listed = "；".join(f"L{index + 1}=[{', '.join(map(str, values))}]"
                       for index, values in enumerate(lists))
    ask = "first" if _index(f"multiway.ask:{seed}", 2) == 0 else "last"
    if ask == "last":
        correct = _seq(last)
        distractors = _distinct(correct, [
            _seq(first), _seq(last[::-1]), _seq(merged[-4:-1]),
            _seq([values[-1] for values in lists]),
        ], 3)
        question = (
            f"对 {ways} 个有序表 {listed} 做 {ways} 路归并（每轮从各表当前最小元素中取最小者）。"
            "归并结果的最后 3 个关键字是（ ）。"
        )
        explanation = f"归并完整结果后，最后 3 个关键字为 {correct}。"
    else:
        correct = _seq(first)
        distractors = _distinct(correct, [
            _seq([values[0] for values in lists]),
            _seq(first[::-1]),
            _seq(merged[1:4]),
            _seq([values[-1] for values in lists]),
        ], 3)
        question = (
            f"对 {ways} 个有序表 {listed} 做 {ways} 路归并（每轮从各表当前最小元素中取最小者）。"
            "归并结果的前 3 个关键字是（ ）。"
        )
        explanation = f"各表当前最小元素中依次取最小，前 3 个为 {correct}。"
    return _make(
        "section.8.5.multiway_merge.v1", "section.8.5", question, correct, distractors, explanation,
        "多路归并每轮比较各有序表的当前首元素；取走一个后只推进对应表的指针。",
        {"method": "multiway_merge", "ways": ways, "lists": lists,
         "merged": merged, "first": first, "last": last, "ask": ask},
        difficulty, seed,
    )


def _section_8_6(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.6:{seed}")
    values = rng.sample(range(10, 100), rng.randint(5, 6))
    mode = "first_pass" if _index(f"8.6.mode:{seed}", 2) == 0 else "final"
    if mode == "final":
        result = sorted(values)
        correct = _seq(result)
        first = sorted(values, key=lambda value: (value % 10, values.index(value)))
        distractors = _distinct(correct, [
            _seq(first), _seq(values), _seq(list(reversed(values))),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 进行基数排序（十进制，低位优先），"
            "完整排序结束后的序列是（ ）。"
        )
        explanation = "先按个位稳定排序，再按十位收集，最终得到有序序列。"
    else:
        result = sorted(values, key=lambda value: (value % 10, values.index(value)))
        correct = _seq(result)
        tens = _seq(sorted(values, key=lambda value: (value // 10, value % 10)))
        distractors = _distinct(correct, [_seq(values), tens, _seq(list(reversed(values)))], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 进行基数排序，第一趟按个位分配—收集后的序列是（ ）。"
        )
        explanation = "基数排序第一趟按最低位（个位）稳定分配到 0～9 号桶，再按桶序收集。"
    return _make(
        "section.8.6.v1", "section.8.6", question, correct, distractors, explanation,
        "低位优先：先按个位稳定排序，再按十位，依此类推。",
        {"values": values, "mode": mode, "result": result}, difficulty, seed,
    )


def _radix_passes(values: list[int]) -> list[list[int]]:
    digits = max(len(str(abs(value))) for value in values)
    result = list(values)
    passes: list[list[int]] = []
    for place in range(digits):
        buckets: list[list[int]] = [[] for _ in range(10)]
        divisor = 10 ** place
        for value in result:
            buckets[(value // divisor) % 10].append(value)
        result = [value for bucket in buckets for value in bucket]
        passes.append(result.copy())
    return passes


def _radix_sort_full_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.6.full:{seed}")
    values = rng.sample(range(100, 999), rng.randint(5, 7))
    passes = _radix_passes(values)
    mode = "pass" if _index(f"radix.mode:{seed}", 2) == 0 else "final"
    if mode == "final":
        result = sorted(values)
        pass_index = len(passes)
        correct = _seq(result)
        distractors = _distinct(correct, [
            _seq(passes[-1]), _seq(values), _seq(list(reversed(result))),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做低位优先的基数排序，"
            "完整排序结束后的序列是（ ）。"
        )
        explanation = "低位优先逐趟稳定分配—收集，最终得到有序序列。"
        instance = {"method": "radix_sort_full", "values": values, "passes": passes,
                    "mode": mode, "pass_index": pass_index, "result": result}
    else:
        pass_index = rng.randint(2, len(passes))
        result = passes[pass_index - 1]
        correct = _seq(result)
        previous = passes[pass_index - 2] if pass_index > 1 else values
        distractors = _distinct(correct, [
            _seq(previous), _seq(values), _seq(sorted(values)), _seq(list(reversed(result))),
        ], 3)
        place = ("个位", "十位", "百位")[pass_index - 1]
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做低位优先的基数排序，"
            f"第 {pass_index} 趟按{place}分配—收集后的序列是（ ）。"
        )
        explanation = f"低位优先逐趟稳定分配—收集，第 {pass_index} 趟（{place}）后得到 {correct}。"
        instance = {"method": "radix_sort_full", "values": values, "passes": passes,
                    "mode": mode, "pass_index": pass_index, "result": result}
    return _make(
        "section.8.6.radix_sort.v1", "section.8.6", question, correct, distractors, explanation,
        "每趟按当前位稳定分配到 0～9 号桶，再按桶号顺序收集；低位先排，高位后影响结果。",
        instance, difficulty, seed,
    )


def _section_8_7(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.7:{seed}")
    records = rng.choice([200, 300, 400, 500, 600, 800, 1000])
    memory = rng.choice([20, 25, 40, 50, 100])
    ways = rng.choice([2, 3, 4])
    runs = math.ceil(records / memory)
    passes = 0 if runs <= 1 else math.ceil(math.log(runs, ways))
    ask = rng.choice(["runs", "passes"])
    if ask == "runs":
        correct = runs
        question = (
            f"外部排序待排序记录 {records} 个，内存最多容纳 {memory} 个记录，"
            f"采用 {ways} 路归并。初始归并段个数是（ ）。"
        )
        why = f"每段最多 {memory} 个记录，共需 ⌈{records}/{memory}⌉={runs} 段。"
        distractors = _distinct(correct, [correct - 1, correct + 1, memory], 3)
    else:
        correct = passes
        question = (
            f"外部排序得到 {runs} 个初始归并段，采用 {ways} 路归并，"
            f"至少需要多少趟归并才能得到完整有序文件？"
        )
        why = f"每趟把段数缩小为原来的 1/{ways}，⌈log_{ways}({runs})⌉={passes} 趟。"
        distractors = _distinct(correct, [correct - 1, correct + 1, runs], 3)
    return _make(
        "section.8.7.v1", "section.8.7", question, correct, distractors,
        why, "初始段数=⌈N/M⌉；归并趟数=⌈log_k(段数)⌉。",
        {"records": records, "memory": memory, "ways": ways, "runs": runs, "passes": passes, "ask": ask},
        difficulty, seed,
    )


def _replacement_selection_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.7.replacement:{seed}")
    memory = rng.choice([100, 150, 200, 250, 300, 400, 500, 800])
    records = rng.choice([1000, 2000, 4000, 5000, 8000, 10000])
    average = 2 * memory
    runs = math.ceil(records / average)
    ask = "average" if _index(f"replacement.ask:{seed}", 2) == 0 else "runs"
    if ask == "runs":
        correct = str(runs)
        distractors = _distinct(correct, [str(runs - 1), str(runs + 1),
                                          str(math.ceil(records / memory)),
                                          str(math.ceil(records / (3 * memory)))], 3)
        question = (
            f"外部排序使用置换—选择生成初始归并段，内存容量为 {memory} 个记录，"
            f"待排序记录 {records} 个。随机输入下预计生成多少个初始归并段？"
        )
        explanation = f"平均段长约为 2×{memory}={average}，所以约需 ⌈{records}/{average}⌉={runs} 段。"
    else:
        correct = str(average)
        distractors = _distinct(correct, [str(memory), str(memory // 2),
                                          str(3 * memory), str(memory + 10)], 3)
        question = (
            f"外部排序使用置换—选择生成初始归并段，内存容量为 {memory} 个记录。"
            "对随机输入，一个初始归并段的平均长度约为（ ）个记录。"
        )
        explanation = "置换—选择利用内存中的有序堆，随机输入下平均段长约为内存容量的 2 倍。"
    return _make(
        "section.8.7.replacement_selection.v1", "section.8.7", question, correct, distractors,
        explanation, "置换—选择不是简单按内存大小分段；它边输出边补充，平均可生成约 2 倍内存长度的段。",
        {"method": "replacement_selection", "memory": memory, "records": records,
         "average": average, "runs": runs, "ask": ask},
        difficulty, seed,
    )


def _loser_tree_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"8.7.loser:{seed}")
    leaves = rng.choice([4, 8, 16, 32, 64, 128])
    comparisons = int(math.log2(leaves))
    ask = "comparisons" if _index(f"loser.ask:{seed}", 2) == 0 else "internal"
    if ask == "internal":
        correct = str(leaves - 1)
        distractors = _distinct(correct, [str(leaves), str(leaves + 1),
                                          str(2 * leaves - 1), str(comparisons)], 3)
        question = f"用败者树对 {leaves} 个归并段做多路归并，败者树共有多少个内部结点？"
        explanation = f"{leaves} 个叶子的满二叉树有 {leaves - 1} 个内部结点。"
    else:
        correct = str(comparisons)
        distractors = _distinct(correct, [str(comparisons - 1), str(comparisons + 1),
                                          str(leaves - 1), str(leaves)], 3)
        question = (
            f"用败者树对 {leaves} 个归并段做多路归并。输出当前最小记录后，"
            "沿冠军路径更新败者树，最多需要比较多少次？"
        )
        explanation = f"败者树高度为 ⌈log2({leaves})⌉={correct}，更新只需沿冠军路径比较。"
    return _make(
        "section.8.7.loser_tree.v1", "section.8.7", question, correct, distractors, explanation,
        "败者树把比较过的败者留在内部结点，更新时只重走冠军路径，复杂度 O(log k)。",
        {"method": "loser_tree", "leaves": leaves, "comparisons": comparisons, "ask": ask},
        difficulty, seed,
    )


_SORT_SCENARIOS = (
    ("要求稳定，最坏时间复杂度 O(n log n)，允许 O(n) 额外空间", "归并排序"),
    ("要求原地排序，平均时间复杂度 O(n log n)，不要求稳定", "快速排序"),
    ("要求原地排序，最坏时间复杂度 O(n log n)，不要求稳定", "堆排序"),
    ("序列基本有序，要求稳定，希望比较次数尽量少", "直接插入排序"),
    ("关键字是固定位数的整数，要求稳定且时间复杂度 O(d(n+r))", "基数排序"),
    ("要求稳定，最坏 O(n log n)，且需要外部排序场景下的多路合并", "归并排序"),
    ("数据量很小，要求稳定且实现简单", "直接插入排序"),
    ("要求平均 O(n log n)，希望划分过程原地进行，不要求稳定", "快速排序"),
)


_STABLE_SORTS = {"归并排序": True, "快速排序": False, "堆排序": False,
                 "直接插入排序": True, "基数排序": True}


def _section_8_8(seed: str, difficulty: int) -> VerificationInstance:
    scenario, answer = _SORT_SCENARIOS[_index(seed, len(_SORT_SCENARIOS))]
    options = ["归并排序", "快速排序", "堆排序", "直接插入排序", "基数排序"]
    ask = "algorithm" if _index(f"8.8.ask:{seed}", 2) == 0 else "stability"
    if ask == "stability":
        stable = _STABLE_SORTS[answer]
        correct = "稳定" if stable else "不稳定"
        distractors = _distinct(correct, ["稳定", "不稳定", "取决于实现", "无法判断"], 3)
        question = f"给定条件：{scenario}。最适合的排序算法 {answer} 是否稳定？"
        explanation = f"该条件对应 {answer}；它在教材口径下是{'稳定' if stable else '不稳定'}排序。"
    else:
        correct = answer
        distractors = _distinct(correct, [item for item in options if item != correct], 3)
        question = f"给定条件：{scenario}。最适合的排序算法是（ ）。"
        explanation = f"该条件对应 {answer} 的典型适用场景。"
    return _make(
        "section.8.8.v1", "section.8.8", question, correct, distractors, explanation,
        "从稳定性、时间复杂度、额外空间和数据类型四个维度选型。",
        {"scenario": scenario, "answer": answer, "ask": ask}, difficulty, seed,
    )


def _doubly_pointer_instance(seed: str, difficulty: int, method: str) -> VerificationInstance:
    """题面要求选出每一步涉及的全部指针；联合题不能只答对其中一步。"""
    rng = random.Random(f"{method}:{seed}")
    ask = "pointers" if rng.randrange(2) == 0 else "sequence"
    nodes = rng.sample(list("ABCDEFGH"), rng.randint(4, 7))
    instructions, updates, wrong = [], [], []
    order = nodes.copy()
    if method != "doubly_delete":
        offset = rng.randrange(1, len(order))
        left, right = order[offset - 1:offset + 1]
        instructions.append(f"把新结点 X 插到 {left} 和 {right} 之间")
        updates.append(f"{left}.next=X，X.prev={left}，X.next={right}，{right}.prev=X")
        wrong.append(f"{left}.next=X，X.prev={right}，X.next={left}，{right}.prev=X")
        order.insert(offset, "X")
    if method != "doubly_insert":
        offset = rng.choice([i for i in range(1, len(order) - 1) if order[i] != "X"])
        left, removed, right = order[offset - 1:offset + 2]
        instructions.append(f"删除结点 {removed}")
        updates.append(f"{left}.next={right}，{right}.prev={left}")
        wrong.append(f"{left}.next={right}，{right}.prev={removed}")
    if ask == "sequence":
        correct = " → ".join(order)
        swapped = order[:]
        if len(swapped) > 1:
            swapped[0], swapped[1] = swapped[1], swapped[0]
        distractors = _distinct(correct, [
            " → ".join(reversed(order)), " → ".join(nodes), " → ".join(swapped),
            " → ".join(order[-1:] + order[:-1]),
        ], 3)
        question = (
            f"双链表从头到尾为 {' → '.join(nodes)}。{'，然后'.join(instructions)}。"
            "操作完成后，prev（前驱）和 next（后继）指针更新后的结点顺序是（ ）。"
        )
        explanation = f"插入和删除只改变局部 prev/next 指针，最终结点顺序为 {correct}。"
        instance = {"nodes": nodes, "operations": instructions, "method": method,
                    "order": order, "ask": ask}
    else:
        correct = "；".join(updates)
        if len(updates) == 2:
            distractors = ["；".join(pair) for pair in (
                [wrong[0], updates[1]], [updates[0], wrong[1]], wrong,
            )]
        else:
            fields = updates[0].split("，")
            distractors = [wrong[0], "，".join(fields[:-1]),
                           "，".join(field.replace(".prev", ".next") if ".prev" in field else
                                    field.replace(".next", ".prev") for field in fields)]
        question = (
            f"双链表从头到尾为 {' → '.join(nodes)}。{'，然后'.join(instructions)}。"
            "按操作顺序，哪些 prev（前驱）和 next（后继）指针应更新、各指向哪里？不考虑被删除结点自身的清理。"
        )
        explanation = f"每一步都要让相邻结点的两个方向互相对应：{correct}。"
        instance = {"nodes": nodes, "operations": instructions, "method": method,
                    "order": order, "ask": ask}
    rule_id = f"section.2.4.{method}.v1"
    return _make(
        rule_id, "section.2.4", question, correct, distractors, explanation,
        "先找操作位置两侧的邻居，再分别写出向前和向后的连接。",
        instance, difficulty, seed,
    )


def _floyd_matrix_instance(seed: str, difficulty: int) -> VerificationInstance:
    """同一轮旧矩阵分别考完整两轮矩阵，或指定轮次的一个更新格。"""
    rng = random.Random(f"floyd:{seed}")
    ab, ac, cb = rng.randint(12, 22), rng.randint(1, 5), rng.randint(1, 5)
    ba = rng.randint(1, 5)
    bc = rng.choice([math.inf, rng.randint(ba + ac + 1, ba + ac + 9)])
    ca = rng.choice([math.inf, rng.randint(1, 10)])
    initial = [[0, ab, ac], [ba, 0, bc], [ca, cb, 0]]
    distances = initial
    rounds = []
    for k in range(3):
        distances = [[min(distances[i][j], distances[i][k] + distances[k][j])
                      for j in range(3)] for i in range(3)]
        rounds.append(distances)

    def cell(value):
        return "∞" if value == math.inf else str(value)

    def matrix(rows):
        return " / ".join(" ".join(cell(value) for value in row) for row in rows)

    def plain(rows):
        return [[None if value == math.inf else value for value in row] for row in rows]

    start = matrix(initial)
    mode = "first_final" if _index(f"floyd.mode:{seed}", 2) == 0 else "cell"
    if mode == "cell":
        round_index = rng.randrange(3)
        row, column = rng.randrange(3), rng.randrange(3)
        middle = "ABC"[round_index]
        correct = cell(rounds[round_index][row][column])
        others = [cell(rounds[round_index][r][c]) for r in range(3) for c in range(3)
                  if (r, c) != (row, column)]
        distractors = _distinct(correct, [
            cell(initial[row][column]), cell(rounds[-1][row][column]), *others,
        ], 3)
        question = (
            "有向带权图按 A、B、C 排列，初始距离矩阵各行为 "
            f"{start}（/ 分行，∞ 表示无直接边）。按 A、B、C 为中间点执行 Floyd："
            f"本题只核对 {middle} 这一轮；A 这一轮及全部三轮后的完整矩阵仍按同一规则复算。"
            f"仅完成 {middle} 这一轮后，D[{row}][{column}] 是多少？"
        )
        explanation = (
            f"经 {middle} 松弛后，D[{row}][{column}] 更新为 {correct}。"
            "Floyd 每轮只基于上一轮矩阵，不读取本轮已更新的其他格。"
        )
    else:
        first, final = matrix(rounds[0]), matrix(rounds[-1])
        correct = f"{first}；{final}"
        distractors = [f"{start}；{final}", f"{first}；{first}", f"{final}；{final}"]
        question = (
            "有向带权图按 A、B、C 排列，初始距离矩阵各行为 "
            f"{start}（/ 分行，∞ 表示无直接边）。按 A、B、C 为中间点执行 Floyd："
            "仅完成 A 这一轮后及全部三轮结束后的距离矩阵，分别是什么？"
        )
        explanation = (
            f"每轮比较旧距离与经本轮中间点的两段距离之和。经 A 后为 {first}；"
            f"继续经 B、C 后为 {final}。"
        )
    return _make(
        "section.6.5.floyd.v1", "section.6.5", question, correct, distractors, explanation,
        "整轮都使用上轮矩阵，逐格比较 D[i,j] 和 D[i,k]+D[k,j]，无穷大表示当前不可达。",
        {"initial": start, "intermediates": ["A", "B", "C"], "method": "floyd",
         "mode": mode, "rounds": [plain(rows) for rows in rounds],
         **({"round": round_index, "row": row, "column": column} if mode == "cell" else {})},
        difficulty, seed,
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


def _binary_number_instance(seed: str, difficulty: int) -> VerificationInstance:
    """完全二叉树的编号：联合关系或单独高度/孩子。"""
    rng = random.Random(f"binary-number:{seed}")
    n = rng.randint(10, 30)
    k = rng.randint(1, n)
    height = math.ceil(math.log2(n + 1))
    parent = k // 2 if k > 1 else None
    left = 2 * k if 2 * k <= n else None
    right = 2 * k + 1 if 2 * k + 1 <= n else None

    def label(value):
        return "无" if value is None else str(value)

    ask = "height" if _index(f"binary-number.ask:{seed}", 2) == 0 else "relations"
    if ask == "height":
        correct = str(height)
        distractors = _distinct(correct, [str(height - 1), str(height + 1), str(n), str(math.ceil(math.log2(n)))], 3)
        question = f"一棵有 {n} 个结点的完全二叉树按层编号（根为 1），该树的高度是（ ）。"
        explanation = f"完全二叉树高度为 ⌈log2(n+1)⌉=⌈log2({n + 1})⌉={height}。"
        instance = {"method": "binary_number", "n": n, "height": height, "ask": ask}
    else:
        correct = f"双亲 {label(parent)}，左孩子 {label(left)}，右孩子 {label(right)}"
        distractors = _distinct(correct, [
            f"双亲 {label(parent)}，左孩子 {label(right)}，右孩子 {label(left)}",
            f"双亲 {label(k - 1 if k > 1 else None)}，左孩子 {label(left)}，右孩子 {label(right)}",
            f"双亲 {label(parent)}，左孩子 {label(2 * k + 2 if 2 * k + 2 <= n else None)}，右孩子 {label(right)}",
        ], 3)
        question = (
            f"一棵有 {n} 个结点的完全二叉树按层编号（根为 1）。"
            f"编号 {k} 的结点的双亲、左孩子、右孩子编号分别是什么？"
        )
        explanation = "结点 k 的双亲为 ⌊k/2⌋，孩子为 2k/2k+1，超出 n 的记为无。"
        instance = {"method": "binary_number", "n": n, "k": k, "height": height,
                    "parent": parent, "left": left, "right": right, "ask": ask}
    return _make(
        "section.5.2.binary_number.v1", "section.5.2", question, correct, distractors,
        explanation, "先用 n 判断孩子是否存在，再套用双亲 ⌊k/2⌋、左孩子 2k、右孩子 2k+1。",
        instance, difficulty, seed,
    )


def _partition_once(values: list[int]) -> list[int]:
    """教材口径：首元素为枢轴，low/high 指针交替移动完成一趟划分。"""
    result = list(values)
    pivot = result[0]
    low, high = 0, len(result) - 1
    while low < high:
        while low < high and result[high] >= pivot:
            high -= 1
        result[low] = result[high]
        while low < high and result[low] <= pivot:
            low += 1
        result[high] = result[low]
    result[low] = pivot
    return result


def _quick_partition_instance(seed: str, difficulty: int) -> VerificationInstance:
    """快速排序第一次划分：固定首元素枢轴和 low/high 指针口径。"""
    rng = random.Random(f"quick-partition:{seed}")
    values = rng.sample(range(10, 99), rng.randint(6, 8))
    result = _partition_once(values)
    correct = _seq(result)
    distractors = _distinct(correct, [
        _seq(values), _seq(sorted(values)), _seq(_bubble_pass(values)),
        _seq(list(reversed(values))), _seq(_partition_once(list(reversed(values)))),
    ], 3)
    question = (
        f"对序列 [{', '.join(map(str, values))}] 以第一个元素 {values[0]} 为枢轴，"
        "按 low/high 指针交替移动做一趟快速排序划分，划分后的序列是（ ）。"
    )
    return _make(
        "section.8.3.quick_partition.v1", "section.8.3", question, correct, distractors,
        f"枢轴 {values[0]} 归位后，左侧都不大于它、右侧都不小于它，得到 {correct}。",
        "先保存枢轴；high 从右向左找小于枢轴的元素填到 low，low 从左向右找大于枢轴的元素填到 high，最后放回枢轴。",
        {"method": "quick_partition", "values": values, "pivot": values[0], "result": result},
        difficulty, seed,
    )


def _prim_instance(seed: str, difficulty: int) -> VerificationInstance:
    """Prim：从顶点 1 出发，按最小边依次扩张，答案包含选边顺序和总权值。"""
    rng = random.Random(f"prim:{seed}")
    size = rng.randint(5, 6)
    used_weights: set[int] = set()
    edges: list[tuple[int, int, int]] = []

    def new_weight():
        value = rng.choice([item for item in range(1, 40) if item not in used_weights])
        used_weights.add(value)
        return value

    for node in range(2, size + 1):
        edges.append((rng.randint(1, node - 1), node, new_weight()))
    for _ in range(rng.randint(2, 4)):
        a, b = rng.sample(range(1, size + 1), 2)
        if a > b:
            a, b = b, a
        if any((x, y) == (a, b) for x, y, _ in edges):
            continue
        edges.append((a, b, new_weight()))
    graph = {index: [] for index in range(1, size + 1)}
    for a, b, weight in edges:
        graph[a].append((b, weight))
        graph[b].append((a, weight))
    visited = {1}
    selected: list[tuple[int, int, int]] = []
    while len(visited) < size:
        candidates = [(weight, a, b) for a in visited for b, weight in graph[a] if b not in visited]
        weight, a, b = min(candidates)
        visited.add(b)
        selected.append((a, b, weight))
    total = sum(weight for _, _, weight in selected)

    def edge_text(rows):
        return "，".join(f"{a}-{b}({weight})" for a, b, weight in rows)

    mode = "edges_total" if _index(f"prim.mode:{seed}", 2) == 0 else "prefix_total"
    if mode == "prefix_total":
        steps = rng.randint(1, len(selected))
        prefix = selected[:steps]
        prefix_total = sum(weight for _, _, weight in prefix)
        correct = prefix_total
        distractors = _distinct(correct, [
            total, prefix_total - 1, prefix_total + 1,
            sum(weight for _, _, weight in selected[:max(1, steps - 1)]),
        ], 3)
        question = (
            f"无向带权图顶点 1～{size}，边为 {{{edge_text(edges)}}}。从顶点 1 出发，"
            "按 Prim 算法（每次选连接已选集合与未选集合的最小边；权重互不相同）"
            f"完成前 {steps} 条选边后，累计权值和是（ ）。"
        )
        explanation = (
            f"从顶点 1 开始，每轮加入连接已选集合的最小边；前 {steps} 条为 "
            f"{edge_text(prefix)}，累计权值 {prefix_total}。"
        )
    else:
        correct = f"{edge_text(selected)}；总权值 {total}"
        parent = list(range(size + 1))

        def find(value):
            while parent[value] != value:
                parent[value] = parent[parent[value]]
                value = parent[value]
            return value

        kruskal = []
        for a, b, weight in sorted(edges, key=lambda item: (item[2], item[0], item[1])):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra
                kruskal.append((a, b, weight))
        distractors = _distinct(correct, [
            f"{edge_text(kruskal)}；总权值 {total}",
            f"总权值 {total}",
            f"{edge_text(list(reversed(selected)))}；总权值 {total}",
        ], 3)
        question = (
            f"无向带权图顶点 1～{size}，边为 {{{edge_text(edges)}}}。从顶点 1 出发，"
            "按 Prim 算法（每次选连接已选集合与未选集合的最小边；权重互不相同）"
            "依次选入的边及总权值是（ ）。"
        )
        explanation = (
            f"从顶点 1 开始，每轮加入连接已选集合的最小边，选入 {edge_text(selected)}，总权值 {total}。"
        )
    return _make(
        "section.6.4.prim.v1", "section.6.4", question, correct, distractors, explanation,
        "维护已选顶点集合；每轮在跨集合的边中选权值最小的一条，直到加入 n-1 条边。",
        {"method": "prim", "start": 1, "edges": edges, "selected": selected, "total": total,
         "mode": mode, **({"steps": steps, "prefix_total": prefix_total} if mode == "prefix_total" else {})},
        difficulty, seed,
    )


def _shell_pass(values: list[int], gap: int) -> list[int]:
    result = list(values)
    for index in range(gap, len(result)):
        key = result[index]
        position = index
        while position >= gap and result[position - gap] > key:
            result[position] = result[position - gap]
            position -= gap
        result[position] = key
    return result


def _shell_sort_instance(seed: str, difficulty: int) -> VerificationInstance:
    """希尔排序：指定第一趟增量，或核验完整排序结果。"""
    rng = random.Random(f"shell-sort:{seed}")
    values = rng.sample(range(10, 99), rng.randint(6, 8))
    gap = len(values) // 2
    mode = "pass" if _index(f"shell.mode:{seed}", 2) == 0 else "final"
    if mode == "final":
        result = sorted(values)
        correct = _seq(result)
        distractors = _distinct(correct, [
            _seq(_shell_pass(values, gap)), _seq(values), _seq(list(reversed(values))),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做希尔排序（增量依次折半），"
            "完整排序结束后的序列是（ ）。"
        )
        explanation = "按增量分组做插入排序，并逐步缩小增量，最终得到有序序列。"
        instance = {"method": "shell_sort", "values": values, "gap": gap, "mode": mode, "result": result}
    else:
        result = _shell_pass(values, gap)
        correct = _seq(result)
        distractors = _distinct(correct, [
            _seq(_insertion_pass(values, len(values) - 2)),
            _seq(values), _seq(sorted(values)), _seq(_shell_pass(values, max(1, gap - 1))),
        ], 3)
        question = (
            f"对序列 [{', '.join(map(str, values))}] 做希尔排序，第一趟增量 d={gap}，"
            "完成这一趟后的序列是（ ）。"
        )
        explanation = f"按增量 {gap} 分成若干组分别做插入排序，得到 {correct}。"
        instance = {"method": "shell_sort", "values": values, "gap": gap, "mode": mode, "result": result}
    return _make(
        "section.8.2.shell_sort.v1", "section.8.2", question, correct, distractors, explanation,
        "从第 d+1 个元素开始，以 d 为间隔向前比较并移动；每组的相对顺序保持稳定。",
        instance, difficulty, seed,
    )


def _binary_insert_instance(seed: str, difficulty: int) -> VerificationInstance:
    """折半插入排序：核验折半查找得到的插入位置和比较次数，而不是最终序列。"""
    rng = random.Random(f"binary-insert:{seed}")
    count = rng.randint(4, 6)
    prefix = sorted(rng.sample(range(1, 60), count))
    key = rng.choice([value for value in range(1, 70) if value not in prefix])
    low, high = 0, len(prefix)
    comparisons = 0
    while low < high:
        middle = (low + high) // 2
        comparisons += 1
        if prefix[middle] < key:
            low = middle + 1
        else:
            high = middle
    position = low + 1
    ask = "both" if _index(f"binary-insert.ask:{seed}", 2) == 0 else "comparisons"
    if ask == "comparisons":
        correct = str(comparisons)
        distractors = _distinct(correct, [str(comparisons - 1), str(comparisons + 1),
                                          str(len(prefix)), str(position)], 3)
        question = (
            f"有序序列 [{', '.join(map(str, prefix))}]，用折半插入排序插入元素 {key}。"
            "折半查找确定插入位置时共比较多少次？"
        )
        explanation = f"折半查找在 {comparisons} 次比较后确定插入位置为 {position}。"
        instance = {"method": "binary_insert", "prefix": prefix, "key": key,
                    "position": position, "comparisons": comparisons, "ask": ask}
    else:
        correct = f"插入位置 {position}，比较 {comparisons} 次"
        distractors = _distinct(correct, [
            f"插入位置 {position}，比较 {comparisons + 1} 次",
            f"插入位置 {position + 1}，比较 {comparisons} 次",
            f"插入位置 {position}，比较 {comparisons - 1} 次",
            f"插入位置 {position - 1 if position > 1 else position + 1}，比较 {comparisons} 次",
        ], 3)
        question = (
            f"有序序列 [{', '.join(map(str, prefix))}]，用折半插入排序插入元素 {key}。"
            "插入位置（第一个大于 key 的位置，从 1 开始）和比较次数分别是（ ）。"
        )
        explanation = f"折半查找在 {comparisons} 次比较后确定插入位置为 {position}。"
        instance = {"method": "binary_insert", "prefix": prefix, "key": key,
                    "position": position, "comparisons": comparisons, "ask": ask}
    return _make(
        "section.8.2.binary_insert.v1", "section.8.2", question, correct, distractors, explanation,
        "用 low/high 维护有序区，比较中点与 key；key 小于中点时 high=mid，否则 low=mid+1。",
        instance, difficulty, seed,
    )


def _huffman_codes(weights: list[int]) -> dict[str, str]:
    return huffman_trace(weights)[0]


def _huffman_code_instance(seed: str, difficulty: int) -> VerificationInstance:
    """给定树填写多个编码；同一结构换字符、换权重都不能算新变式。"""
    rng = random.Random(f"huffman-code:{seed}")
    count = rng.randint(4, 8)
    weights = rng.sample(range(1, 70), count)
    chars = [chr(ord("A") + index) for index in range(count)]
    codes = _huffman_codes(weights)
    ask = "random" if _index(f"huffman-code.ask:{seed}", 2) == 0 else "longest"
    if ask == "longest":
        targets = tuple(sorted(sorted(chars, key=lambda char: (-len(codes[char]), char))[:3]))
    else:
        targets = tuple(sorted(rng.sample(chars, 3)))
    rule = "tree.huffman_wpl.huffman_code.v2"
    answer_fields = targets
    answer = ",".join(codes[char] for char in targets)
    if ask == "longest":
        description = (
            f"根据图中的哈夫曼树，从根走到叶子，写出编码最长的 3 个字符 "
            f"{'、'.join(targets)} 的编码。左 0，右 1。"
        )
    else:
        description = f"根据图中的哈夫曼树，从根走到叶子，分别写出字符 {'、'.join(targets)} 的编码。左 0，右 1。"
    explanation = "从根开始逐边读出 0 或 1：" + "；".join(
        f"{char} 的路径是 {' → '.join(codes[char])}，编码为 {codes[char]}" for char in targets) + "。"
    return VerificationInstance(
        rule_id=rule, rule_version="v2", capability_id="tree.huffman_wpl",
        signature=_sig({"rule": rule, "leaf_paths": sorted(codes.values())}),
        description=description,
        options={}, answer=answer,
        explanation=explanation,
        hint="每个字符从根重新出发，沿途每走一条边就记一位，到它自己的叶子时停下。",
        difficulty=difficulty,
        source={"kind": "verified_variant", "rule_id": rule, "rule_version": "v2",
                "instance": {"method": "huffman_code", "weights": dict(zip(chars, weights)),
                             "codes": codes, "targets": list(targets), "ask": ask}},
        answer_fields=answer_fields, diagram=binary_tree_diagram(codes),
    )


def _huffman_decode_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"huffman-decode:{seed}")
    count = rng.randint(3, 5)
    weights = rng.sample(range(1, 70), count)
    chars = [chr(ord("A") + index) for index in range(count)]
    codes = _huffman_codes(weights)
    text = "".join(rng.choice(chars) for _ in range(rng.randint(6, 10)))
    encoded = "".join(codes[char] for char in text)
    correct = text
    others = [
        text[::-1],
        text[1:] + text[:1],
        next((text[:index] + other + text[index + 1:] for index, other in enumerate(chars) if other != text[0]),
             text),
    ]
    distractors = _distinct(correct, others, 3)
    code_text = "，".join(f"{char}={codes[char]}" for char in sorted(codes))
    ask = "text" if _index(f"huffman-decode.ask:{seed}", 2) == 0 else "length"
    if ask == "length":
        correct = str(len(encoded))
        distractors = _distinct(correct, [str(len(encoded) - 1), str(len(encoded) + 1),
                                          str(len(text)), str(len(codes))], 3)
        question = f"已知哈夫曼编码 {code_text}。编码串 {encoded} 共有多少位？"
        explanation = f"编码串 {encoded} 逐位计数，共 {len(encoded)} 位。"
        instance = {"method": "huffman_decode", "weights": dict(zip(chars, weights)),
                    "codes": codes, "encoded": encoded, "text": text, "ask": ask}
    else:
        question = f"已知哈夫曼编码 {code_text}。编码串 {encoded} 解码为（ ）。"
        explanation = f"按前缀码逐位匹配，编码串 {encoded} 对应字符序列 {correct}。"
        instance = {"method": "huffman_decode", "weights": dict(zip(chars, weights)),
                    "codes": codes, "encoded": encoded, "text": text, "ask": ask}
    return _make(
        "tree.huffman_wpl.huffman_decode.v1", "tree.huffman_wpl", question,
        correct, distractors, explanation,
        "从编码串开头逐位读取，匹配到一个完整码字就输出字符，再继续读下一位。",
        instance, difficulty, seed,
    )


def _huffman_optimality_instance(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("哈夫曼算法每次合并当前权值最小的两棵树，使带权路径长度最小", True),
        ("哈夫曼树中权值较大的叶子通常离根较近", True),
        ("哈夫曼编码是一种前缀码", True),
        ("给定权值可能存在多棵结构不同但 WPL 相同的哈夫曼树", True),
        ("哈夫曼树一定是唯一的", False),
        ("权值最小的叶子一定直接挂在根结点下", False),
        ("哈夫曼编码对每个字符都是唯一的", False),
        ("哈夫曼树的所有叶子都在同一层", False),
    ]
    return _concept(seed, "tree.huffman_wpl", "tree.huffman_wpl.optimality.v1",
                    "哈夫曼树最优性", facts, difficulty, method="huffman_optimality")


def huffman_worked_example(seed: str) -> dict:
    """三叶树独立于四叶起的题库，因此不会提前曝光任何验证变式。"""
    rng = random.Random(f"huffman-worked-example:{seed}")
    codes = _huffman_codes(rng.sample(range(1, 16), 3))
    return {"diagram": binary_tree_diagram(codes), "paths": dict(sorted(codes.items()))}


def _floyd_each_instance(seed: str, difficulty: int) -> VerificationInstance:
    """Floyd 逐轮：一次核验 A、B、C 三个中间点各自完成后的矩阵。"""
    rng = random.Random(f"floyd-each:{seed}")
    size = 3
    initial = [[0 if row == column else math.inf for column in range(size)]
               for row in range(size)]
    for row in range(size - 1):
        initial[row][row + 1] = rng.randint(1, 9)
    for _ in range(rng.randint(1, 3)):
        row, column = rng.sample(range(size), 2)
        initial[row][column] = rng.randint(1, 9)

    def matrix(rows):
        return " / ".join(" ".join("∞" if value == math.inf else str(value)
                                   for value in row) for row in rows)

    distances = [row[:] for row in initial]
    rounds = []
    for middle in range(size):
        distances = [[min(distances[row][column],
                          distances[row][middle] + distances[middle][column])
                      for column in range(size)] for row in range(size)]
        rounds.append([row[:] for row in distances])
    start = matrix(initial)
    mode = "all_rounds" if _index(f"floyd-each.mode:{seed}", 2) == 0 else "single_round"
    if mode == "single_round":
        round_index = rng.randrange(3)
        middle = "ABC"[round_index]
        correct = matrix(rounds[round_index])
        distractors = _distinct(correct, [
            start, matrix(rounds[-1]),
            *(matrix(rows) for index, rows in enumerate(rounds) if index != round_index),
        ], 3)
        question = (
            "有向带权图按 A、B、C 排列，初始距离矩阵各行为 "
            f"{start}（/ 分行，∞ 表示无直接边）。按 A、B、C 依次作为中间点执行 Floyd："
            f"仅完成 {middle} 这一轮后的距离矩阵是什么？"
        )
        explanation = (
            f"每一轮都基于上一轮矩阵，逐格比较 D[i,j] 与 D[i,k]+D[k,j]；"
            f"经 {middle} 后得到 {correct}。"
        )
    else:
        correct = "；".join(matrix(rows) for rows in rounds)
        distractors = [
            f"{matrix(rounds[0])}；{matrix(rounds[-1])}",
            f"{start}；{start}；{start}",
            f"{matrix(rounds[-1])}；{matrix(rounds[-1])}；{matrix(rounds[-1])}",
        ]
        question = (
            "有向带权图按 A、B、C 排列，初始距离矩阵各行为 "
            f"{start}（/ 分行，∞ 表示无直接边）。按 A、B、C 依次作为中间点执行 Floyd，"
            "逐轮松弛后的三个矩阵分别是什么？"
        )
        explanation = "每一轮都基于上一轮矩阵，逐格比较 D[i,j] 与 D[i,k]+D[k,j]；三个矩阵按 A、B、C 顺序给出。"
    return _make(
        "section.6.5.floyd_each.v1", "section.6.5", question, correct, distractors, explanation,
        "不要在原矩阵上连续覆盖；每轮保存一份新矩阵，再用它进入下一轮。",
        {"method": "floyd_each", "initial": start, "mode": mode,
         "rounds": [[[None if value == math.inf else value for value in row] for row in matrix_rows]
                    for matrix_rows in rounds],
         **({"round": round_index} if mode == "single_round" else {})},
        difficulty, seed,
    )


def _doubly_generator(method: str):
    return lambda seed, difficulty: _doubly_pointer_instance(seed, difficulty, method)


def _traversal_generator(method: str):
    mode = {"preorder": "pre", "inorder": "in", "postorder": "post", "levelorder": "level"}[method]
    rule_id = f"section.5.3.{method}.v1"
    return lambda seed, difficulty: _section_5_3(
        seed, difficulty, mode, method=method, rule_id=rule_id,
    )


METHOD_RULES = {
    "floyd": ("section.6.5.floyd.v1", _floyd_matrix_instance),
    "floyd_each": ("section.6.5.floyd_each.v1", _floyd_each_instance),
    "preorder": ("section.5.3.preorder.v1", _traversal_generator("preorder")),
    "inorder": ("section.5.3.inorder.v1", _traversal_generator("inorder")),
    "postorder": ("section.5.3.postorder.v1", _traversal_generator("postorder")),
    "levelorder": ("section.5.3.levelorder.v1", _traversal_generator("levelorder")),
    "bracket_match": ("section.3.2.bracket_match.v1", _bracket_match_instance),
    "binary_number": ("section.5.2.binary_number.v1", _binary_number_instance),
    "quick_partition": ("section.8.3.quick_partition.v1", _quick_partition_instance),
    "prim": ("section.6.4.prim.v1", _prim_instance),
    "shell_sort": ("section.8.2.shell_sort.v1", _shell_sort_instance),
    "binary_insert": ("section.8.2.binary_insert.v1", _binary_insert_instance),
    "heap_sort": ("section.8.4.heap_sort.v1", _heap_sort_instance),
    "expression_eval": ("section.3.2.expression_eval.v1", _expression_eval_instance),
    "number_base_out": ("section.3.2.number_base_out.v1", _number_base_out_instance),
    "number_base_in": ("section.3.2.number_base_in.v1", _number_base_in_instance),
    "hash_chain": ("section.7.4.hash_chain.v1", _hash_chain_instance),
    "hash_quadratic": ("section.7.4.hash_quadratic.v1", _hash_quadratic_instance),
    "hash_double": ("section.7.4.hash_double.v1", _hash_double_instance),
    "hash_rehash": ("section.7.4.hash_rehash.v1", _hash_rehash_instance),
    "inorder_iterative": ("section.5.3.inorder_iterative.v1", _inorder_iterative_instance),
    "preorder_iterative": ("section.5.3.preorder_iterative.v1", _preorder_iterative_instance),
    "huffman_decode": ("tree.huffman_wpl.huffman_decode.v1", _huffman_decode_instance),
    "merge_sort_full": ("section.8.5.merge_sort.v1", _merge_sort_full_instance),
    "radix_sort_full": ("section.8.6.radix_sort.v1", _radix_sort_full_instance),
    "traversal_space": ("section.1.5.traversal_space.v1", _traversal_space_instance),
    "sparse_triple": ("section.4.2.sparse_triple.v1", _sparse_triple_instance),
    "sparse_cross": ("section.4.2.sparse_cross.v1", _sparse_cross_instance),
    "threaded_inorder": ("section.5.3.threaded_inorder.v1", _threaded_inorder_instance),
    "postorder_iterative": ("section.5.3.postorder_iterative.v1", _postorder_iterative_instance),
    "huffman_optimality": ("tree.huffman_wpl.optimality.v1", _huffman_optimality_instance),
    "critical_path": ("section.6.6.critical_path.v1", _critical_path_instance),
    "avl_rotate": ("section.7.3.avl_rotate.v1", _avl_rotate_instance),
    "btree_order": ("section.7.3.btree_order.v1", _btree_order_instance),
    "bplus_order": ("section.7.3.bplus_order.v1", _bplus_order_instance),
    "multiway_merge": ("section.8.5.multiway_merge.v1", _multiway_merge_instance),
    "replacement_selection": ("section.8.7.replacement_selection.v1", _replacement_selection_instance),
    "loser_tree": ("section.8.7.loser_tree.v1", _loser_tree_instance),
    "huffman_code": ("tree.huffman_wpl.huffman_code.v2", _huffman_code_instance),
    **{method: (f"section.2.4.{method}.v1", _doubly_generator(method))
       for method in ("doubly_insert", "doubly_delete", "doubly_links")},
}


SECTION_RULES: dict[str, tuple[str, str, callable]] = {
    "section.1.1": ("section.1.1.v1", "v1", _section_1_1),
    "section.1.2": ("section.1.2.v1", "v1", _section_1_2),
    "section.1.3": ("section.1.3.v1", "v1", _section_1_3),
    "section.1.4": ("section.1.4.v1", "v1", _section_1_4),
    "section.1.5": ("section.1.5.v1", "v1", _section_1_5),
    "section.2.1": ("section.2.1.v1", "v1", _section_2_1),
    "section.2.2": ("section.2.2.v1", "v1", _section_2_2),
    "section.2.3": ("section.2.3.v1", "v1", _section_2_3),
    "section.2.4": ("section.2.4.v1", "v1", _section_2_4),
    "section.2.5": ("section.2.5.v1", "v1", _section_2_5),
    "section.2.6": ("section.2.6.v1", "v1", _section_2_6),
    "section.2.7": ("section.2.7.v1", "v1", _section_2_7),
    "section.2.8": ("section.2.8.v1", "v1", _section_2_8),
    "section.3.1": ("section.3.1.v1", "v1", _section_3_1),
    "section.3.2": ("section.3.2.v1", "v1", _section_3_2),
    "section.3.4": ("section.3.4.v1", "v1", _section_3_4),
    "section.3.5": ("section.3.5.v1", "v1", _section_3_5),
    "section.4.1": ("section.4.1.v1", "v1", _section_4_1),
    "section.4.2": ("section.4.2.v1", "v1", _section_4_2),
    "section.4.3": ("section.4.3.v1", "v1", _section_4_3),
    "section.5.1": ("section.5.1.v1", "v1", _section_5_1),
    "section.5.2": ("section.5.2.v1", "v1", _section_5_2),
    "section.5.3": ("section.5.3.v1", "v1", _section_5_3),
    "section.5.4": ("section.5.4.v1", "v1", _section_5_4),
    "section.5.5": ("section.5.5.v1", "v1", _section_5_5),
    "section.5.7": ("section.5.7.v1", "v1", _section_5_7),
    "section.6.1": ("section.6.1.v1", "v1", _section_6_1),
    "section.6.2": ("section.6.2.v1", "v1", _section_6_2),
    "section.6.3": ("section.6.3.v1", "v1", _section_6_3),
    "section.6.4": ("section.6.4.v1", "v1", _section_6_4),
    "section.6.5": ("section.6.5.v1", "v1", _section_6_5),
    "section.6.6": ("section.6.6.v1", "v1", _section_6_6),
    "section.7.1": ("section.7.1.v1", "v1", _section_7_1),
    "section.7.3": ("section.7.3.v1", "v1", _section_7_3),
    "section.7.4": ("section.7.4.v1", "v1", _section_7_4),
    "section.7.5": ("section.7.5.v1", "v1", _section_7_5),
    "section.8.1": ("section.8.1.v1", "v1", _section_8_1),
    "section.8.2": ("section.8.2.v1", "v1", _section_8_2),
    "section.8.3": ("section.8.3.v1", "v1", _section_8_3),
    "section.8.4": ("section.8.4.v1", "v1", _section_8_4),
    "section.8.5": ("section.8.5.v1", "v1", _section_8_5),
    "section.8.6": ("section.8.6.v1", "v1", _section_8_6),
    "section.8.7": ("section.8.7.v1", "v1", _section_8_7),
    "section.8.8": ("section.8.8.v1", "v1", _section_8_8),
}
