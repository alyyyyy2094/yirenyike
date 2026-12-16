"""排序与折半查找算例：希尔、折半插入、堆/选择/归并/基数、快排划分和折半查找。"""
from __future__ import annotations

from app.services.learning_algorithms.sort import (
    binary_search_trace,
    bubble_sort_steps,
    heap_sort_steps,
    insertion_sort_steps,
    merge_sort_trace,
    merge_steps,
    quick_partition_trace,
    quick_sort_trace,
    radix_steps,
    selection_sort_steps,
)


def handle(args) -> dict | None:
    if args.algorithm in {"bubble_sort", "insertion_sort"}:
        if args.values is None:
            raise ValueError("排序演算需要 values 数组，长度 2～12。")
        if args.algorithm == "bubble_sort":
            steps = bubble_sort_steps(args.values)
            description = f"冒泡排序，初始数组 {args.values}，每趟把较大的元素下沉到末尾。"
        else:
            steps = insertion_sort_steps(args.values)
            description = f"直接插入排序，初始数组 {args.values}，逐个插入到左侧有序区。"
        return {"algorithm": args.algorithm, "description": description, "steps": steps}
    if args.algorithm in {"shell_sort", "binary_insert"}:
        if args.values is None:
            raise ValueError("排序演算需要 values 数组，长度 2～12。")
        values = list(args.values)
        steps = []
        if args.algorithm == "shell_sort":
            gap = len(values) // 2
            steps.append({"gap": len(values), "values": list(values), "text": f"初始数组：{'、'.join(map(str, values))}。"})
            while gap > 0:
                for index in range(gap, len(values)):
                    current = values[index]
                    position = index
                    while position >= gap and values[position - gap] > current:
                        values[position] = values[position - gap]
                        position -= gap
                    values[position] = current
                steps.append({
                    "gap": gap, "values": list(values),
                    "text": f"增量 {gap} 的组内插入排序后：{'、'.join(map(str, values))}。",
                })
                gap //= 2
            description = f"希尔排序，初始数组 {args.values}，按增量折半分组做插入排序。"
        else:
            for index in range(1, len(values)):
                key = values[index]
                low, high = 0, index
                while low < high:
                    mid = (low + high) // 2
                    if key < values[mid]:
                        high = mid
                    else:
                        low = mid + 1
                position = low
                values.pop(index)
                values.insert(position, key)
                steps.append({
                    "key": key, "position": position, "low": 0, "high": index, "values": list(values),
                    "text": f"插入 {key}：折半找到位置 {position}，数组变为 {'、'.join(map(str, values))}。",
                })
            description = f"折半插入排序，初始数组 {args.values}，逐个元素折半查找插入位置。"
        return {"algorithm": args.algorithm, "description": description, "steps": steps}
    if args.algorithm in {"heap_sort", "selection_sort", "merge_sort_full", "radix_sort_full"}:
        if args.values is None:
            raise ValueError("排序演算需要 values 数组，长度 2～12。")
        if args.algorithm == "selection_sort":
            raw = selection_sort_steps(args.values)
            steps = []
            for frame in raw:
                values = "、".join(map(str, frame["values"]))
                if frame["pass"] == 0:
                    text = f"初始数组：{values}"
                elif frame["swapped"]:
                    text = f"第 {frame['pass']} 趟选最小元素后交换：{values}"
                else:
                    text = f"第 {frame['pass']} 趟最小值已在首位，无需交换：{values}"
                steps.append({**frame, "pass_label": f"第{frame['pass']}趟", "text": text})
            description = f"简单选择排序，初始数组 {args.values}，每趟在未排序区选最小元素放到首位。"
        elif args.algorithm == "heap_sort":
            raw = heap_sort_steps(args.values)
            steps = []
            for index, frame in enumerate(raw):
                label = "建堆" if frame.get("phase") == "build" else "排序"
                values = "、".join(map(str, frame["values"]))
                text = f"建大根堆：{values}" if index == 0 else f"第 {index} 趟取堆顶并调整：{values}"
                steps.append({**frame, "phase_label": label, "text": text})
            description = f"堆排序，初始数组 {args.values}，先建大根堆，再逐趟取堆顶。"
        elif args.algorithm == "merge_sort_full":
            raw = merge_steps(args.values)
            steps = [
                {**frame, "pass_label": f"第{frame['pass']}趟",
                 "text": f"第 {frame['pass']} 趟归并：{'、'.join(map(str, frame['values']))}"}
                for frame in raw
            ]
            description = f"完整二路归并排序，初始数组 {args.values}，从长度 1 开始逐趟合并。"
        else:
            raw = radix_steps(args.values)
            digits = ("个位", "十位", "百位")
            steps = []
            for frame in raw:
                digit = digits[frame["pass"] - 1] if frame["pass"] <= len(digits) else f"第{frame['pass']}位"
                values = "、".join(map(str, frame["values"]))
                steps.append({
                    **frame, "pass_label": f"第{frame['pass']}趟", "digit_label": digit,
                    "text": f"第 {frame['pass']} 趟按{digit}分配收集：{values}",
                })
            description = f"基数排序，初始数组 {args.values}，从低位到高位逐趟分配和收集。"
        result = {"algorithm": args.algorithm, "description": description, "steps": steps}
        if args.algorithm == "merge_sort_full" and args.mode == "demonstrate":
            result["process_steps"] = merge_sort_trace(args.values)
            result["description"] = f"完整二路归并排序，初始数组 {args.values}，先递归拆分，再逐层合并。"
        return result
    if args.algorithm == "quick_sort":
        if args.values is None or any(
            value is not None for value in (
                args.weights, args.edges, args.weighted_edges, args.start, args.target,
                args.target_vertex, args.capacity, args.operations, args.stack_operations,
                args.root, args.children,
            )
        ):
            raise ValueError("完整快速排序需要 values 数组。")
        if args.mode != "demonstrate":
            raise ValueError("完整快速排序目前只支持演示。")
        frames = quick_sort_trace(args.values)
        return {
            "algorithm": args.algorithm,
            "description": f"完整快速排序，初始数组 {args.values}，首元素为枢轴，递归处理左右区间。",
            "steps": [{**frame, "text": frame["note"]} for frame in frames],
            "frames": frames,
        }
    if args.algorithm == "quick_partition":
        if args.values is None or any(
            value is not None for value in (
                args.weights, args.edges, args.start, args.capacity, args.operations,
                args.stack_operations, args.root, args.children,
            )
        ):
            raise ValueError("快速排序划分需要 values 数组，可选 pivot_index 与 partition_scheme。")
        steps = quick_partition_trace(
            args.values, pivot_index=args.pivot_index, scheme=args.partition_scheme,
        )
        scheme_label = {"pit": "挖坑法", "swap": "双指针交换法（右指针先扫）", "lomuto": "Lomuto 划分"}
        return {
            "algorithm": args.algorithm,
            "description": f"数组 {args.values}，以第 {args.pivot_index + 1} 个元素 "
                           f"{args.values[args.pivot_index]} 为基准，采用{scheme_label[args.partition_scheme]}。",
            "steps": steps,
        }
    if args.algorithm == "binary_search":
        if args.values is None or args.target is None or any(
            value is not None for value in (args.weights, args.edges, args.weighted_edges, args.start,
                                             args.capacity, args.operations, args.root, args.children)
        ):
            raise ValueError("折半查找需要有序数组 values 和目标值 target。")
        steps = binary_search_trace(args.values, args.target)
        return {
            "algorithm": args.algorithm,
            "description": f"有序数组 {args.values}；闭区间、mid 向下取整，目标 {args.target}。",
            "target": args.target,
            "found": any(step.get("found") for step in steps),
            "steps": steps,
        }
    return None
