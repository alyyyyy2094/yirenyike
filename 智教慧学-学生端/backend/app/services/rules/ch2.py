"""第2章 线性表：2.1～2.8 小节与双向链表方法规则。"""
from __future__ import annotations

import random
from app.services.learning_algorithms.linked_list import doubly_delete, doubly_insert
from app.services.learning_verification_rules import VerificationInstance
from app.services.rules.common import _concept, _distinct, _index, _make, _seq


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


def _doubly_pointer_instance(seed: str, difficulty: int, method: str) -> VerificationInstance:
    """题面要求选出每一步涉及的全部指针；联合题不能只答对其中一步。"""
    rng = random.Random(f"{method}:{seed}")
    ask = "pointers" if rng.randrange(2) == 0 else "sequence"
    nodes = rng.sample(list("ABCDEFGH"), rng.randint(4, 7))
    instructions, updates, wrong = [], [], []
    order = nodes.copy()
    if method != "doubly_delete":
        offset = rng.randrange(1, len(order))
        step = doubly_insert(order, offset)
        instructions.append(f"把新结点 X 插到 {step['left']} 和 {step['right']} 之间")
        updates.append(step["updates"])
        wrong.append(step["wrong"])
        order = step["order"]
    if method != "doubly_insert":
        offset = rng.choice([i for i in range(1, len(order) - 1) if order[i] != "X"])
        step = doubly_delete(order, offset)
        instructions.append(f"删除结点 {step['removed']}")
        updates.append(step["updates"])
        wrong.append(step["wrong"])
        # 旧题面只要求核对指针，删除后的结点顺序仍沿用操作前的对象列表；
        # 保持这一展示口径，避免改变既有正确答案和变式签名。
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


def _doubly_generator(method: str):
    return lambda seed, difficulty: _doubly_pointer_instance(seed, difficulty, method)
