"""排序与查找：插入、交换、选择、归并、基数、堆和折半。"""
from __future__ import annotations

from app.services.learning_algorithms.common import merge_ordered, sift_down


def insertion_pass(values: list[int], passes: int) -> list[int]:
    result = list(values)
    for index in range(1, min(passes + 1, len(result))):
        key = result[index]
        position = index - 1
        while position >= 0 and result[position] > key:
            result[position + 1] = result[position]
            position -= 1
        result[position + 1] = key
    return result


def bubble_pass(values: list[int]) -> list[int]:
    result = list(values)
    for index in range(len(result) - 1):
        if result[index] > result[index + 1]:
            result[index], result[index + 1] = result[index + 1], result[index]
    return result


def selection_pass(values: list[int]) -> list[int]:
    result = list(values)
    index = min(range(len(result)), key=lambda item: result[item])
    result[0], result[index] = result[index], result[0]
    return result


def shell_pass(values: list[int], gap: int) -> list[int]:
    result = list(values)
    for index in range(gap, len(result)):
        key = result[index]
        position = index
        while position >= gap and result[position - gap] > key:
            result[position] = result[position - gap]
            position -= gap
        result[position] = key
    return result


def binary_insert_position(prefix: list[int], key: int) -> tuple[int, int]:
    """折半插入排序的插入位置（从 1 起）与比较次数。"""
    low, high = 0, len(prefix)
    comparisons = 0
    while low < high:
        middle = (low + high) // 2
        comparisons += 1
        if prefix[middle] < key:
            low = middle + 1
        else:
            high = middle
    return low + 1, comparisons


def build_max_heap(values: list[int]) -> list[int]:
    result = list(values)
    for root in range(len(result) // 2 - 1, -1, -1):
        sift_down(result, root, len(result) - 1)
    return result


def heap_sort_first_pass(values: list[int]) -> list[int]:
    result = build_max_heap(values)
    if len(result) > 1:
        result[0], result[-1] = result[-1], result[0]
        sift_down(result, 0, len(result) - 2)
    return result


def selection_sort_steps(values: list[int]) -> list[dict]:
    """简单选择排序：每趟在未排序区选最小元素，与未排序区首位交换。"""
    result = list(values)
    steps = [{"pass": 0, "values": list(result), "selected": None, "swapped": False}]
    for start in range(len(result) - 1):
        minimum = start
        for index in range(start + 1, len(result)):
            if result[index] < result[minimum]:
                minimum = index
        swapped = minimum != start
        if swapped:
            result[start], result[minimum] = result[minimum], result[start]
        steps.append({
            "pass": start + 1,
            "values": list(result),
            "selected": minimum,
            "swapped": swapped,
        })
    return steps


def heap_sort_steps(values: list[int]) -> list[dict]:
    result = build_max_heap(values)
    steps = [{"phase": "build", "values": list(result)}]
    for end in range(len(result) - 1, 0, -1):
        result[0], result[end] = result[end], result[0]
        sift_down(result, 0, end - 1)
        steps.append({"phase": "pass", "values": list(result)})
    return steps


def merge_sort_passes(values: list[int]) -> list[list[int]]:
    result = list(values)
    passes = []
    width = 1
    while width < len(result):
        merged: list[int] = []
        for start in range(0, len(result), 2 * width):
            merged.extend(merge_ordered(result[start:start + width],
                                        result[start + width:start + 2 * width]))
        result = merged
        passes.append(result.copy())
        width *= 2
    return passes


def merge_sort_trace(values: list[int]) -> list[dict]:
    """记录递归拆分和回溯合并，逐趟练习继续使用 merge_sort_passes。"""
    steps = [{"phase": "input", "array": list(values), "text": "从整个待排数组开始。"}]

    def visit(segment: list[int], start: int) -> list[int]:
        if len(segment) <= 1:
            return segment
        middle = len(segment) // 2
        left, right = segment[:middle], segment[middle:]
        scope = [start, start + len(segment) - 1]
        steps.append({"phase": "split", "range": scope, "array": segment, "left": left, "right": right,
                      "text": f"拆分下标 {scope[0]}～{scope[1]} 的子表。"})
        left = visit(left, start)
        right = visit(right, start + middle)
        ordered = merge_ordered(left, right)
        steps.append({"phase": "merge", "range": scope, "array": ordered, "left": left, "right": right,
                      "text": f"合并下标 {scope[0]}～{scope[1]} 范围内的两个有序子表。"})
        return ordered

    visit(list(values), 0)
    return steps


def radix_passes(values: list[int]) -> list[list[int]]:
    digits = max((len(str(abs(value))) for value in values), default=0)
    result = list(values)
    passes = []
    for place in range(digits):
        buckets = [[] for _ in range(10)]
        for value in result:
            buckets[(value // (10 ** place)) % 10].append(value)
        result = [value for bucket in buckets for value in bucket]
        passes.append(result.copy())
    return passes


def merge_steps(values: list[int]) -> list[dict]:
    return [{"pass": index + 1, "values": values}
            for index, values in enumerate(merge_sort_passes(values))]


def radix_steps(values: list[int]) -> list[dict]:
    return [{"pass": index + 1, "values": values}
            for index, values in enumerate(radix_passes(values))]


def quick_partition_once(values: list[int]) -> list[int]:
    """教材口径：首元素为枢轴，low/high 指针交替移动完成一趟划分。"""
    return quick_partition_trace(values)[-1]["array"]


def quick_partition_trace(values: list[int], *, pivot_index: int = 0,
                          scheme: str = "pit", detailed: bool = False) -> list[dict]:
    """第一趟划分；默认教材挖坑法（基准移到左端）。"""
    if pivot_index < 0 or pivot_index >= len(values):
        raise ValueError("pivot_index 超出数组范围")
    array = list(values)
    pivot = array[pivot_index]
    steps: list[dict] = []
    if scheme == "pit":
        if pivot_index != 0:
            array[0], array[pivot_index] = array[pivot_index], array[0]
            steps.append({"text": f"把基准 {pivot} 换到左端，数组={array}", "array": array.copy()})
        low, high = 0, len(array) - 1
        if detailed:
            def frame(label: str, text: str, hole: int | None) -> None:
                steps.append(dict(label=label, text=text, low=low, high=high, hole=hole,
                                  pivot=pivot, array=array.copy()))

            frame("保存枢轴", f"把枢轴 {pivot} 单独保存。左端成为空位，先从右端寻找能填左边的值。", low)
        while low < high:
            while low < high and array[high] >= pivot:
                if detailed:
                    frame("右指针继续左移", f"下标 {high} 的 {array[high]} ≥ 枢轴 {pivot}，留在右侧，high 左移。", low)
                high -= 1
            if low < high:
                if detailed:
                    frame("右指针停位", f"下标 {high} 的 {array[high]} < 枢轴 {pivot}，high 停在这里。", low)
                array[low] = array[high]
                if detailed:
                    frame("写回左侧", f"把 {array[low]} 填入下标 {low}，原来的下标 {high} 成为空位。", high)
                else:
                    steps.append({
                        "text": f"从右向左找到 {array[low]} < 基准 {pivot}，填入左坑 {low}，数组={array}",
                        "array": array.copy(), "low": low, "high": high,
                    })
                low += 1
            while low < high and array[low] <= pivot:
                if detailed:
                    frame("左指针继续右移", f"下标 {low} 的 {array[low]} ≤ 枢轴 {pivot}，留在左侧，low 右移。", high)
                low += 1
            if low < high:
                if detailed:
                    frame("左指针停位", f"下标 {low} 的 {array[low]} > 枢轴 {pivot}，low 停在这里。", high)
                array[high] = array[low]
                if detailed:
                    frame("写回右侧", f"把 {array[high]} 填入下标 {high}，原来的下标 {low} 成为空位。", low)
                else:
                    steps.append({
                        "text": f"从左向右找到 {array[high]} > 基准 {pivot}，填入右坑 {high}，数组={array}",
                        "array": array.copy(), "low": low, "high": high,
                    })
                high -= 1
        array[low] = pivot
        if detailed:
            frame("枢轴归位", f"low 和 high 在下标 {low} 相遇。把保存的 {pivot} 放回这里，两侧随后可分别排序。", None)
            steps[-1]["pivot_position"] = low
        else:
            steps.append({
                "text": f"基准 {pivot} 填入位置 {low}，第一趟划分完成，数组={array}",
                "array": array.copy(), "pivot_position": low,
            })
        return steps
    if scheme == "swap":
        low, high = 0, len(array) - 1
        if pivot_index != 0:
            array[0], array[pivot_index] = array[pivot_index], array[0]

        def frame(label: str, text: str) -> None:
            steps.append(dict(label=label, text=text, array=array.copy(),
                              low=low, high=high, pivot=pivot))

        frame("选定枢轴", f"将 {pivot} 作为左端枢轴。指针从两端开始，先从右向左找小于枢轴的值。")
        while low < high:
            start = high
            while low < high and array[high] >= pivot:
                high -= 1
            frame("右指针停位", f"high 从 {start} 移到 {high}，"
                  + ("遇到小于枢轴的值。" if low < high else "两指针相遇。"))
            start = low
            while low < high and array[low] <= pivot:
                low += 1
            if low < high:
                frame("左指针停位", f"low 从 {start} 移到 {low}，遇到大于枢轴的值。")
                array[low], array[high] = array[high], array[low]
                frame("交换两端", f"直接交换下标 {low} 与 {high} 的元素。")
        array[0], array[low] = array[low], array[0]
        frame("枢轴归位", f"在下标 {low} 相遇，交换左端枢轴和相遇位置的元素。")
        steps[-1]["pivot_position"] = low
        return steps
    if scheme == "lomuto":
        if pivot_index != len(array) - 1:
            array[pivot_index], array[-1] = array[-1], array[pivot_index]
            steps.append({"text": f"把基准 {pivot} 换到右端，数组={array}", "array": array.copy()})
        i = 0
        for j in range(len(array) - 1):
            if array[j] <= pivot:
                if i != j:
                    array[i], array[j] = array[j], array[i]
                    steps.append({
                        "text": f"{array[i]} ≤ 基准 {pivot}，与位置 {i} 交换，数组={array}",
                        "array": array.copy(), "low": i, "high": j,
                    })
                i += 1
        array[i], array[-1] = array[-1], array[i]
        steps.append({
            "text": f"基准 {pivot} 与位置 {i} 交换，第一趟划分完成，数组={array}",
            "array": array.copy(), "pivot_position": i,
        })
        return steps
    raise ValueError("partition_scheme 只支持 pit、swap 或 lomuto")


def binary_search_trace(values: list[int], target: int) -> list[dict]:
    """闭区间、mid 向下取整的折半查找；保留每次比较的 low/high/mid。"""
    if values != sorted(values):
        raise ValueError("折半查找需要非降序数组。")
    low, high = 0, len(values) - 1
    steps: list[dict] = []
    while low <= high:
        mid = (low + high) // 2
        value = values[mid]
        if value == target:
            relation = "等于目标，查找成功"
        elif value < target:
            relation = "小于目标，丢弃左半区"
        else:
            relation = "大于目标，丢弃右半区"
        steps.append({
            "number": len(steps) + 1, "low": low, "high": high, "mid": mid,
            "value": value, "found": value == target,
            "text": f"当前区间 [{low},{high}]，mid={mid}，比较 {value}：{relation}。",
        })
        if value == target:
            return steps
        if value < target:
            low = mid + 1
        else:
            high = mid - 1
    steps.append({
        "number": len(steps) + 1, "low": low, "high": high, "mid": None,
        "value": None, "found": False, "text": "区间为空，目标不在数组中。",
    })
    return steps
