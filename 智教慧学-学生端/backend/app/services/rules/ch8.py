"""第8章 排序：8.1～8.8 小节与插入/交换/选择/归并/基数方法规则。"""
from __future__ import annotations

import math
import random
from app.services.learning_verification_rules import VerificationInstance
from app.services.rules.common import _concept, _distinct, _index, _make, _seq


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
