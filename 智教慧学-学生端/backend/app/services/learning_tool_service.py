"""工作台 MCP 工具：检索公开教材索引，按确定性规则演算。"""
import re
import unicodedata
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.services.learning_example_algorithms import (
    bfs_trace,
    binary_search_trace,
    circular_queue_trace,
    huffman_trace,
    kmp_match_trace,
    queue_trace,
    quick_partition_trace,
    shortest_path_trace,
    stack_trace,
    tree_diagram_from_children,
    tree_traversal_sequences,
)
from app.services.learning_external_exercises import exercise_candidates
from app.services.learning_public_resources import public_exercise_collections
from app.services.learning_generalized_list import generalized_list_trace
from app.services.learning_graph_drawing import (
    critical_path_trace,
    dfs_trace,
    prim_trace,
    topological_trace,
)
from app.services.learning_method_support import (
    avl_steps,
    base_steps,
    double_hash_probe,
    expression_steps,
    heap_sort_steps,
    selection_sort_steps,
    huffman_codes,
    huffman_decode_steps,
    iterative_trace,
    loser_steps,
    merge_steps,
    multiway_steps,
    number_base_in_steps,
    quadratic_probe,
    radix_steps,
    rehash_probe,
    replacement_steps,
    sparse_steps,
    threaded_steps,
)
from app.services.learning_reference_search import search_references
from app.services.learning_trace_evidence import TreeChildren, inorder_trace
from app.services.learning_tree_insert import bplus_insert_trace, btree_insert_trace
from app.services.learning_union_find import union_find_trace


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReferenceInput(ToolInput):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    section_code: Annotated[str, StringConstraints(pattern=r"^\d{1,2}\.\d{1,2}$")] | None = None


class ExerciseInput(ToolInput):
    section_code: Annotated[str, StringConstraints(pattern=r"^\d{1,2}\.\d{1,2}$")]
    method: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] = ""


def find_exercise(args: ExerciseInput) -> dict:
    return {
        "exercises": exercise_candidates(args.section_code, args.method),
        "collections": public_exercise_collections(args.section_code),
    }


Vertex = Annotated[str, StringConstraints(pattern=r"^[A-Z\u3400-\u9fff]$")]
Weight = Annotated[int, Field(strict=True, ge=1, le=99)]


class ExampleInput(ToolInput):
    algorithm: Literal[
        "huffman", "bfs", "circular_queue", "tree_inorder", "tree_traversal",
        "stack", "queue", "linked_list", "kmp_next", "quick_partition", "binary_search", "shortest_path",
        "dfs", "prim", "topological", "critical_path", "heap_sort", "selection_sort",
        "merge_sort_full", "radix_sort_full",
        "hash_trace",
        "avl_rotate",
        "doubly_linked",
        "shell_sort",
        "binary_insert",
        "btree_insert",
        "bplus_insert",
        "tree_iterative",
        "bracket_match",
        "expression_eval",
        "number_base_out",
        "number_base_in",
        "sparse_triple",
        "sparse_cross",
        "generalized_list",
        "union_find",
        "multiway_merge",
        "two_way_merge",
        "replacement_selection",
        "loser_tree",
        "huffman_decode",
        "forest_traversal",
        "bfs_shortest",
    ]
    weights: Annotated[list[Weight], Field(min_length=3, max_length=6)] | None = None
    edges: Annotated[list[tuple[Vertex, Vertex]], Field(min_length=1, max_length=12)] | None = None
    neighbor_order: dict[Vertex, list[Vertex]] | None = Field(default=None, max_length=6)
    weighted_edges: Annotated[list[tuple[Vertex, Vertex, Weight]], Field(min_length=1, max_length=12)] | None = None
    start: Vertex | None = None
    target: Annotated[int, Field(strict=True, ge=-99, le=99)] | None = None
    target_vertex: Vertex | None = None
    path_method: Literal["dijkstra", "floyd", "bfs"] = "dijkstra"
    floyd_view: Literal["distance", "matrix"] | None = None
    base: Literal[2, 8, 16] | None = None
    payload: dict | None = None
    directed: bool = True
    capacity: Annotated[int, Field(strict=True, ge=2, le=9)] | None = None
    hash_method: Literal["chain", "quadratic", "double", "rehash"] | None = None
    tree_variant: Literal[
        "preorder", "inorder", "postorder", "levelorder",
        "preorder_iterative", "inorder_iterative", "postorder_iterative", "threaded_inorder",
    ] | None = None
    operations: list[int | str | None] | None = Field(default=None, max_length=12)
    stack_operations: list[str] | None = Field(default=None, max_length=12)
    list_values: list[Annotated[str, StringConstraints(min_length=1, max_length=120)]] | None = Field(
        default=None, min_length=1, max_length=12,
    )
    doubly_operation: Literal["insert_after", "delete"] | None = None
    doubly_target: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None
    doubly_new_value: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None
    text: str | None = Field(default=None, min_length=1, max_length=80)
    pattern: str | None = Field(default=None, min_length=1, max_length=80)
    values: list[Annotated[int, Field(strict=True, ge=-99, le=99)]] | None = Field(default=None, min_length=2, max_length=12)
    pivot_index: Annotated[int, Field(strict=True, ge=0, le=11)] = 0
    partition_scheme: Literal["pit", "swap", "lomuto"] = "pit"
    root: Vertex | None = None
    children: dict[Vertex, TreeChildren] | None = Field(default=None, max_length=8)
    mode: Literal["demonstrate", "practice"] = "demonstrate"
    prediction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None = None
    comparison: Literal["late_marking"] | None = None
    challenge: Literal["next_vertex", "queue_state", "discovery"] | None = None

    @field_validator("operations", mode="before")
    @classmethod
    def normalize_operations(cls, value):
        """接受模型常见的 enqueue:1 / dequeue 写法，统一为整数或 None。"""
        if value is None:
            return None
        if not isinstance(value, list):
            return value
        normalized = []
        for item in value:
            if item is None:
                normalized.append(None)
            elif isinstance(item, int) and not isinstance(item, bool):
                normalized.append(item)
            elif isinstance(item, str):
                text = item.strip().lower()
                if text in {"dequeue", "deque", "out", "null", "none", "出队", "空"}:
                    normalized.append(None)
                else:
                    text = text.removeprefix("enqueue:").removeprefix("enqueue=").removeprefix("in:").removeprefix("in=").strip()
                    try:
                        normalized.append(int(text))
                    except ValueError as exc:
                        raise ValueError("operations 只接受正整数或 dequeue/null") from exc
            else:
                normalized.append(item)
        return normalized

    @field_validator("stack_operations", mode="before")
    @classmethod
    def normalize_stack_operations(cls, value):
        """兼容 push A / push:A / 入栈 A 与 pop / 出栈。"""
        if value is None:
            return None
        if not isinstance(value, list):
            return value
        normalized = []
        for item in value:
            if isinstance(item, int) and not isinstance(item, bool):
                normalized.append(f"push:{item}")
                continue
            if not isinstance(item, str):
                normalized.append(item)
                continue
            text = item.strip().replace("：", ":").lower()
            if text in {"pop", "出栈", "退栈"}:
                normalized.append("pop")
            elif text.startswith(("push", "入栈")):
                label = text.removeprefix("push").removeprefix("入栈").lstrip(": =").strip()
                normalized.append(f"push:{label.upper()}" if label else "push:")
            else:
                normalized.append(item)
        return normalized


def find_reference(args: ReferenceInput) -> dict:
    return search_references(args.query, args.section_code or "")


def simulate_example(args: ExampleInput) -> dict:
    if args.neighbor_order is not None and args.algorithm != "bfs":
        raise ValueError("邻接点次序仅用于 BFS。")
    if args.prediction is not None and args.mode != "practice":
        raise ValueError("请先进入自测，再提交答案。")
    if args.comparison and (args.algorithm != "bfs" or args.mode != "demonstrate"):
        raise ValueError("延迟标记只用于 BFS 对照演示。")
    if args.challenge and (args.algorithm != "bfs" or args.mode != "practice"):
        raise ValueError("这类题只用于 BFS 自测。")
    if args.algorithm == "queue":
        if not args.operations:
            raise ValueError("普通队列需要操作序列 operations。")
        steps = queue_trace(args.operations)
        moves = "、".join("出队" if value is None else f"入队 {value}" for value in args.operations)
        base = {"algorithm": args.algorithm, "description": f"普通队列。操作：{moves}。"}
        if args.mode == "practice":
            base["question"] = "执行完所有操作后，队首是什么？如果队空，请填写“空”。"
            if args.prediction is None:
                return base
            front = steps[-1]["queue"]
            expected = str(front[0]) if front else "空"
            prediction = unicodedata.normalize("NFKC", args.prediction).strip()
            base["feedback"] = {
                "correct": prediction == expected or (not front and prediction in {"空队", "队空"}),
                "expected": expected,
            }
        return {**base, "steps": steps}
    if args.algorithm == "linked_list":
        if not args.list_values or args.mode != "demonstrate":
            raise ValueError("单链表演示需要节点序列 list_values。")
        return {
            "algorithm": args.algorithm, "description": "沿 next 指针从 head 访问到 NULL。",
            "steps": [{"text": f"访问 {value}，沿 next 继续。", "list_values": args.list_values, "active_index": index}
                      for index, value in enumerate(args.list_values)],
        }
    if args.algorithm == "kmp_next":
        if args.text is None or args.pattern is None or args.mode != "demonstrate":
            raise ValueError("KMP 匹配演示需要主串和模式串。")
        return {"algorithm": args.algorithm, "description": "按下标从 0 开始、next[0] = -1 的约定匹配。",
                **kmp_match_trace(args.text, args.pattern)}
    if args.algorithm == "stack":
        if args.stack_operations is None or any(
            value is not None for value in (
                args.weights, args.edges, args.start, args.capacity, args.operations,
                args.values, args.root, args.children,
            )
        ):
            raise ValueError("栈演算需要 stack_operations，格式为 push:A、push:B、pop。")
        steps = stack_trace(args.stack_operations)
        moves = "、".join(
            f"入栈 {item.split(':', 1)[1]}" if item.startswith("push:") else "出栈"
            for item in args.stack_operations
        )
        base = {"algorithm": args.algorithm, "description": f"栈操作：{moves}。栈顶在右。"}
        if args.mode == "demonstrate":
            return {**base, "steps": steps}
        base["question"] = "执行完这些操作后，栈顶是什么？如果栈为空，请填写“空”。"
        if args.prediction is None:
            return base
        top = steps[-1]["top"]
        prediction = unicodedata.normalize("NFKC", args.prediction).upper()
        expected = "空" if top is None else top
        correct = prediction in {"空", "空栈", "栈空"} if top is None else prediction == expected
        return {**base, "feedback": {"correct": correct, "expected": expected}, "steps": steps}
    if args.algorithm in {"btree_insert", "bplus_insert"}:
        if args.capacity is None or args.values is None:
            raise ValueError("B 树/B+ 树演算需要 capacity（阶数）和 values 关键字。")
        if args.algorithm == "btree_insert":
            steps = btree_insert_trace(args.capacity, args.values)
            label = "B 树"
        else:
            steps = bplus_insert_trace(args.capacity, args.values)
            label = "B+ 树"
        return {
            "algorithm": args.algorithm,
            "description": f"{label}，阶 {args.capacity}，依次插入 {args.values}；分裂时提升关键字。",
            "steps": steps,
        }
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
    if args.algorithm == "doubly_linked":
        if not args.list_values or args.doubly_operation is None or not args.doubly_target:
            raise ValueError("双向链表演算需要 list_values、doubly_operation 和 doubly_target。")
        nodes = list(args.list_values)
        target = args.doubly_target
        if target not in nodes:
            raise ValueError("目标节点不在链表中。")
        index = nodes.index(target)
        updates = []
        if args.doubly_operation == "insert_after":
            new_value = args.doubly_new_value
            if not new_value:
                raise ValueError("插入操作需要 doubly_new_value。")
            if new_value in nodes:
                raise ValueError("插入值已经在链表中。")
            following = nodes[index + 1] if index + 1 < len(nodes) else None
            updates = [f"{target}.next={new_value}", f"{new_value}.prev={target}"]
            if following is not None:
                updates += [f"{new_value}.next={following}", f"{following}.prev={new_value}"]
            else:
                updates.append(f"{new_value}.next=NULL")
            after = [*nodes[:index + 1], new_value, *nodes[index + 1:]]
            action = f"在 {target} 后插入 {new_value}"
        else:
            if len(nodes) < 2:
                raise ValueError("删除节点后链表不能为空。")
            previous = nodes[index - 1] if index > 0 else None
            following = nodes[index + 1] if index + 1 < len(nodes) else None
            if previous is not None and following is not None:
                updates = [f"{previous}.next={following}", f"{following}.prev={previous}"]
            elif previous is not None:
                updates = [f"{previous}.next=NULL"]
            else:
                updates = [f"{following}.prev=NULL"]
            after = [item for item in nodes if item != target]
            action = f"删除 {target}"
        steps = []
        for order, pointer in enumerate(updates, 1):
            steps.append({
                "pointer": pointer, "order": list(nodes), "text": f"第 {order} 步更新：{pointer}",
            })
        steps.append({
            "pointer": "完成", "order": after,
            "text": f"{action} 完成，当前链表：{'↔'.join(after)}。",
        })
        return {
            "algorithm": args.algorithm,
            "description": f"双向链表 {'↔'.join(nodes)}，{action}，注意 next 和 prev 都要更新。",
            "steps": steps,
        }
    if args.algorithm == "avl_rotate":
        if args.values is None:
            raise ValueError("AVL 演算需要 values 插入序列。")
        raw = avl_steps(args.values)
        steps = []
        for index, frame in enumerate(raw, 1):
            rotations = "、".join(frame["rotations"]) or "无"
            values = "、".join(map(str, frame["values"]))
            text = (f"插入 {frame['inserted']}：触发 {rotations} 旋转，中序 {values}。"
                    if frame["rotations"] else f"插入 {frame['inserted']}：无需旋转，中序 {values}。")
            steps.append({**frame, "rotation_label": rotations, "text": text})
        return {
            "algorithm": args.algorithm,
            "description": f"AVL 树依次插入 {args.values}，每次插入后检查平衡并旋转。",
            "steps": steps,
        }
    if args.algorithm == "hash_trace":
        if args.hash_method is None or args.capacity is None or args.values is None:
            raise ValueError("哈希表演算需要 hash_method、capacity 和 values。")
        capacity, keys = args.capacity, args.values
        if args.hash_method == "chain":
            buckets = [[] for _ in range(capacity)]
            steps = []
            for key in keys:
                index = key % capacity
                buckets[index].insert(0, str(key))
                slots = ["→".join(bucket) or "空" for bucket in buckets]
                steps.append({
                    "key": key, "index": index, "slots": slots,
                    "text": f"插入 {key}：{key} mod {capacity} = {index}，头插到该槽。",
                })
            description = f"链地址法，表长 {capacity}，依次插入 {keys}，同槽使用头插。"
        elif args.hash_method in {"quadratic", "double"}:
            paths = (quadratic_probe if args.hash_method == "quadratic" else double_hash_probe)(capacity, keys)
            occupied = {}
            steps = []
            for key, path in zip(keys, paths):
                index = path[-1]
                occupied[index] = key
                slots = [str(occupied[i]) if i in occupied else "空" for i in range(capacity)]
                if args.hash_method == "quadratic":
                    text = (f"插入 {key}：从 {key % capacity} 开始二次探测，路径 "
                            f"{'→'.join(map(str, path))}，写入下标 {index}。")
                else:
                    step = 1 + key % (capacity - 1)
                    text = (f"插入 {key}：首址 {key % capacity}，步长 {step}，路径 "
                            f"{'→'.join(map(str, path))}，写入下标 {index}。")
                steps.append({"key": key, "index": index, "path": path, "slots": slots, "text": text})
            label = "二次探测" if args.hash_method == "quadratic" else "双重散列"
            description = f"{label}，表长 {capacity}，依次插入 {keys}，空槽写「空」。"
        else:
            new_size, paths = rehash_probe(capacity, keys)
            occupied = {}
            steps = []
            for key, path in zip(keys, paths):
                index = path[-1]
                occupied[index] = key
                slots = [str(occupied[i]) if i in occupied else "空" for i in range(new_size)]
                steps.append({
                    "key": key, "index": index, "path": path, "new_size": new_size, "slots": slots,
                    "text": f"扩容到 {new_size}：重新插入 {key}，线性探测路径 "
                            f"{'→'.join(map(str, path))}，写入下标 {index}。",
                })
            description = f"再散列，原表长 {capacity}，扩容到 {new_size} 后重新插入 {keys}。"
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
        return {"algorithm": args.algorithm, "description": description, "steps": steps}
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
    if args.algorithm == "circular_queue":
        if args.capacity is None or args.operations is None or any(
            value is not None for value in (args.weights, args.edges, args.start, args.root, args.children)
        ):
            raise ValueError("请输入容量和操作序列，正整数表示入队，null 表示出队。")
        steps = circular_queue_trace(args.capacity, args.operations)
        moves = "、".join("出队" if value is None else f"入队 {value}" for value in args.operations)
        base = dict(algorithm=args.algorithm, description=f"容量 {args.capacity}。{moves}。")
        if args.mode == "demonstrate":
            return {**base, "steps": steps}
        base["question"] = f"执行第 {len(steps)} 步后，依次填写 front、rear、count。"
        if args.prediction is None:
            return base
        prediction = re.sub(r"[\s,、]+", ",", unicodedata.normalize("NFKC", args.prediction))
        expected = ",".join(str(steps[-1][field]) for field in ("front", "rear", "count"))
        return {**base, "feedback": {"correct": prediction == expected, "expected": expected}, "steps": steps}
    if args.algorithm == "tree_inorder":
        if args.root is None or args.children is None or any(
            value is not None for value in (args.weights, args.edges, args.start, args.capacity, args.operations)
        ):
            raise ValueError("中序遍历需要根节点与明确的左右孩子关系。")
        steps = inorder_trace(args.root, args.children)
        children = {name: (pair.left, pair.right) for name, pair in args.children.items()}
        return {
            "algorithm": args.algorithm,
            "description": f"根节点 {args.root}；中序顺序为左子树、根、右子树。",
            "diagram": tree_diagram_from_children(args.root, children),
            "steps": steps,
        }
    if args.algorithm == "bracket_match":
        if args.text is None:
            raise ValueError("括号匹配需要 text 字符串。")
        pairs = {")": "(", "]": "[", "}": "{"}
        stack: list[str] = []
        steps = []
        valid = True
        for index, char in enumerate(args.text, 1):
            if char in "([{":
                stack.append(char)
                action = f"左括号 {char} 入栈"
            elif char in pairs:
                if stack and stack[-1] == pairs[char]:
                    stack.pop()
                    action = f"右括号 {char} 与栈顶匹配，出栈"
                else:
                    valid = False
                    action = f"右括号 {char} 与栈顶不匹配"
            else:
                raise ValueError("括号串只能包含 ()[]{}。")
            steps.append({
                "char": char, "index": index, "action": action, "stack": list(stack),
                "text": f"第 {index} 个字符 {char}：{action}；栈：{'、'.join(stack) or '空'}。",
            })
        return {
            "algorithm": args.algorithm,
            "description": f"括号匹配，输入 {args.text}，左括号入栈，右括号与栈顶核对。",
            "valid": valid and not stack,
            "steps": steps,
        }
    if args.algorithm == "expression_eval":
        if args.text is None:
            raise ValueError("表达式求值需要 text 后缀表达式。")
        raw = expression_steps(args.text)
        steps = []
        for index, frame in enumerate(raw, 1):
            stack = "、".join(map(str, frame["stack"])) or "空"
            steps.append({**frame, "text": f"第 {index} 个 token {frame['token']} 后，栈：{stack}。"})
        result = raw[-1]["stack"][0] if raw and raw[-1]["stack"] else None
        return {
            "algorithm": args.algorithm,
            "description": f"后缀表达式 {args.text}，遇数字入栈，遇运算符弹出两个数计算。",
            "result": result,
            "steps": steps,
        }
    if args.algorithm in {"number_base_out", "number_base_in"}:
        if args.base not in (2, 8, 16):
            raise ValueError("进制转换需要 base ∈ {2, 8, 16}。")
        if args.algorithm == "number_base_out":
            if args.target is None:
                raise ValueError("十进制转其他进制需要 target 非负整数。")
            raw = base_steps(args.target, args.base)
            steps = []
            remainders = []
            for index, frame in enumerate(raw, 1):
                remainders.append(frame["remainder"])
                digits = "".join(format(value, "X") for value in reversed(remainders))
                steps.append({
                    **frame, "remainders": list(remainders),
                    "text": f"第 {index} 步：{frame['value'] * args.base + frame['remainder']} ÷ {args.base} "
                            f"= {frame['value']} 余 {frame['remainder']}；余数倒序 {digits or '0'}。",
                })
            result = "".join(format(value, "X") for value in reversed(remainders)) or "0"
            description = f"十进制 {args.target} 转 {args.base} 进制，除基取余，余数倒序。"
        else:
            if args.text is None:
                raise ValueError("其他进制转十进制需要 text 数字串。")
            raw = number_base_in_steps(args.text, args.base)
            steps = []
            total = 0
            for index, frame in enumerate(raw, 1):
                total += frame["contribution"]
                steps.append({
                    **frame, "total": total,
                    "text": f"第 {index} 位 {frame['digit']} × {args.base}^{frame['power']} "
                            f"= {frame['contribution']}；累计 {total}。",
                })
            result = total
            description = f"{args.base} 进制 {args.text} 转十进制，按位权展开求和。"
        return {"algorithm": args.algorithm, "description": description, "result": result, "steps": steps}
    if args.algorithm in {"sparse_triple", "sparse_cross"}:
        if args.payload is None or not isinstance(args.payload.get("entries"), list):
            raise ValueError("稀疏矩阵演算需要 payload.entries。")
        entries = [(int(row), int(col), int(value)) for row, col, value in args.payload["entries"]]
        if args.algorithm == "sparse_triple":
            raw = sparse_steps(entries)
            steps = []
            for index, frame in enumerate(raw, 1):
                steps.append({
                    **frame, "entry": f"({frame['row']},{frame['col']})={frame['value']}",
                    "text": f"第 {index} 个非零元素：行 {frame['row']}、列 {frame['col']}、值 {frame['value']}。",
                })
            return {
                "algorithm": args.algorithm,
                "description": f"稀疏矩阵三元组表，按行优先记录 {len(entries)} 个非零元素。",
                "steps": steps,
            }
        rows: dict[int, list[int]] = {}
        cols: dict[int, list[int]] = {}
        steps = []
        for index, (row, col, value) in enumerate(entries, 1):
            rows.setdefault(row, []).append(col)
            cols.setdefault(col, []).append(row)
            row_links = [f"{key}:{','.join(map(str, values))}" for key, values in sorted(rows.items())]
            col_links = [f"{key}:{','.join(map(str, values))}" for key, values in sorted(cols.items())]
            steps.append({
                "row": row, "col": col, "value": value,
                "row_links": row_links, "col_links": col_links,
                "action": f"挂到第 {row} 行链表和第 {col} 列链表",
                "text": (f"第 {index} 个非零元素 ({row},{col})={value}："
                         f"挂到第 {row} 行链表和第 {col} 列链表。"),
            })
        return {
            "algorithm": args.algorithm,
            "description": f"稀疏矩阵十字链表，{len(entries)} 个非零元素分别挂到行链表和列链表。",
            "steps": steps,
        }
    if args.algorithm == "generalized_list":
        if args.text is None or args.mode != "demonstrate":
            raise ValueError("广义表演示需要 text 和 demonstrate 模式。")
        return generalized_list_trace(args.text)
    if args.algorithm == "union_find":
        if args.payload is None:
            raise ValueError("并查集演算需要 payload.parents 和 payload.operations。")
        return union_find_trace(args.payload)
    if args.algorithm in {"multiway_merge", "two_way_merge"}:
        if args.payload is None or not isinstance(args.payload.get("lists"), list):
            raise ValueError("多路归并需要 payload.lists。")
        lists = [[int(value) for value in row] for row in args.payload["lists"]]
        if len(lists) < 2 or any(not row for row in lists):
            raise ValueError("多路归并至少需要两个非空有序表。")
        if args.algorithm == "two_way_merge" and len(lists) != 2:
            raise ValueError("二路归并需要恰好两个非空有序表。")
        remaining = [list(row) for row in lists]
        output: list[int] = []
        steps = []
        while any(remaining):
            candidates = [(row[0], index) for index, row in enumerate(remaining) if row]
            value, source = min(candidates)
            remaining[source].pop(0)
            output.append(value)
            steps.append({
                "value": value, "source": source + 1, "output": list(output),
                "remaining": [list(row) for row in remaining],
                "text": f"取第 {source + 1} 路队首 {value}，归并输出：{'、'.join(map(str, output))}。",
            })
        return {
            "algorithm": args.algorithm,
            "description": f"多路归并，{len(lists)} 路有序表逐次取最小队首。",
            "steps": steps,
        }
    if args.algorithm == "replacement_selection":
        if args.capacity is None or args.values is None:
            raise ValueError("置换—选择需要 capacity（内存）和 values。")
        raw = replacement_steps(args.capacity, args.values)
        steps = []
        for index, frame in enumerate(raw, 1):
            steps.append({
                **frame,
                "current_text": [str(value) for value in frame.get("current") or []],
                "text": (f"第 {index} 步：输出 {frame['output']}，当前归并段 "
                         f"{'、'.join(map(str, frame.get('current') or [])) or '空'}。"
                         if frame.get("phase") == "output" else
                         f"第 {index} 步：第 {frame.get('run')} 段结束。"
                         if frame.get("phase") == "run_end" else
                         f"第 {index} 步：共生成 {frame.get('run')} 个归并段。"),
            })
        return {
            "algorithm": args.algorithm,
            "description": f"置换—选择，内存 {args.capacity}，输入 {args.values}。",
            "steps": steps,
        }
    if args.algorithm == "loser_tree":
        if args.capacity is None:
            raise ValueError("败者树需要 capacity（叶子数，2 的幂）。")
        raw = loser_steps(args.capacity)
        steps = []
        for index, frame in enumerate(raw, 1):
            winner = frame.get("winner") or {}
            steps.append({
                **frame,
                "winner_text": [f"冠军 {winner.get('value')}（第 {winner.get('index') + 1} 叶）"]
                if winner else ["空"],
                "text": (f"第 {index} 步：冠军 {winner.get('value')}，"
                         f"比较次数 {frame.get('comparisons')}。"),
            })
        return {
            "algorithm": args.algorithm,
            "description": f"败者树，{args.capacity} 个叶子，记录建树和更新时的冠军与比较次数。",
            "steps": steps,
        }
    if args.algorithm == "huffman_decode":
        if args.values is None or args.text is None:
            raise ValueError("哈夫曼解码需要 values 权值和 text 编码串。")
        codes = huffman_codes(args.values)
        raw = huffman_decode_steps(codes, args.text)
        decoded = "".join(frame["char"] for frame in raw)
        steps = []
        for index, frame in enumerate(raw, 1):
            steps.append({**frame, "text": f"第 {index} 步读到编码 {frame['code']}，解出 {frame['char']}。"})
        return {
            "algorithm": args.algorithm,
            "description": f"哈夫曼解码，权值 {args.values}，编码串 {args.text}，逐段匹配码表。",
            "codes": codes, "encoded": args.text, "decoded": decoded, "steps": steps,
        }
    if args.algorithm == "forest_traversal":
        if args.payload is None or not isinstance(args.payload.get("children"), dict) or not args.payload.get("root"):
            raise ValueError("一般树遍历需要 payload.root 和 payload.children。")
        root = str(args.payload["root"])
        children = {str(key): [str(item) for item in value] for key, value in args.payload["children"].items()}
        preorder: list[str] = []
        stack = [root]
        while stack:
            node = stack.pop()
            preorder.append(node)
            stack.extend(reversed(children.get(node, [])))
        levelorder: list[str] = []
        queue = [root]
        while queue:
            node = queue.pop(0)
            levelorder.append(node)
            queue.extend(children.get(node, []))
        steps = []
        for index, node in enumerate(preorder, 1):
            steps.append({
                "node": node, "preorder": preorder[:index], "levelorder": levelorder,
                "text": f"第 {index} 步先序访问 {node}；当前先序序列：{'、'.join(preorder[:index])}。",
            })
        return {
            "algorithm": args.algorithm,
            "description": f"一般树/森林遍历，根 {root}，先序和层次序列均按从左到右。",
            "preorder": preorder, "levelorder": levelorder, "steps": steps,
        }
    if args.algorithm == "bfs_shortest":
        if not args.edges or not args.start or not args.target_vertex:
            raise ValueError("BFS 无权最短路需要 edges、start 和 target_vertex。")
        adjacency: dict[str, list[str]] = {}
        for left, right in args.edges:
            adjacency.setdefault(left, []).append(right)
            adjacency.setdefault(right, []).append(left)
        for values in adjacency.values():
            values.sort()
        distances = {args.start: 0}
        queue = [args.start]
        steps = []
        while queue:
            node = queue.pop(0)
            for neighbor in adjacency.get(node, []):
                if neighbor not in distances:
                    distances[neighbor] = distances[node] + 1
                    queue.append(neighbor)
            steps.append({
                "active": node, "queue": list(queue), "distances": dict(distances),
                "text": (f"从队首取出 {node}（距离 {distances[node]}），"
                         f"队列：{'、'.join(queue) or '空'}。"),
            })
        if args.target_vertex not in distances:
            raise ValueError("目标顶点不在连通分量中。")
        return {
            "algorithm": args.algorithm,
            "description": f"用 BFS 求无权图最短路径，起点 {args.start}，目标 {args.target_vertex}。",
            "distance": distances[args.target_vertex],
            "distances": distances,
            "steps": steps,
        }
    if args.algorithm == "tree_iterative":
        variants = {"preorder_iterative", "inorder_iterative", "postorder_iterative", "threaded_inorder"}
        if args.root is None or args.children is None or args.tree_variant not in variants:
            raise ValueError("非递归遍历需要 root、children 和对应的 tree_variant。")

        def tree_tuple(node: str | None):
            if node is None:
                return None
            pair = args.children.get(node, None)
            left, right = (pair.left, pair.right) if pair is not None else (None, None)
            return (node, tree_tuple(left), tree_tuple(right))

        tree = tree_tuple(args.root)
        diagram = tree_diagram_from_children(args.root, {
            name: (pair.left, pair.right) for name, pair in args.children.items()
        })
        if args.tree_variant == "threaded_inorder":
            raw = threaded_steps(tree)
            steps = [
                {
                    "node": frame["node"], "successor": frame["successor"],
                    "text": (f"访问 {frame['node']}，中序后继是 {frame['successor']}。"
                             if frame["successor"] is not None else f"访问 {frame['node']}，没有中序后继。"),
                }
                for frame in raw
            ]
            description = f"中序线索化，根节点 {args.root}，沿中序顺序写出每个节点的后继。"
        else:
            mode = args.tree_variant.removesuffix("_iterative")
            visited, snapshots = iterative_trace(tree, mode)
            steps = [
                {
                    "node": node, "visited": visited[:index],
                    "stack": [item[0] if isinstance(item, tuple) else item for item in stack],
                    "text": f"第 {index} 步访问 {node}，栈：{'、'.join(item[0] if isinstance(item, tuple) else str(item) for item in stack) or '空'}。",
                }
                for index, (node, stack) in enumerate(zip(visited, snapshots), 1)
            ]
            label = {"preorder": "先序", "inorder": "中序", "postorder": "后序"}[mode]
            description = f"{label}非递归遍历，根节点 {args.root}，用显式栈记录待访问节点。"
        return {
            "algorithm": args.algorithm,
            "description": description,
            "diagram": diagram,
            "steps": steps,
        }
    if args.algorithm == "tree_traversal":
        if args.root is None or args.children is None or any(
            value is not None for value in (args.weights, args.edges, args.start, args.capacity, args.operations)
        ):
            raise ValueError("先序/中序对照需要根节点与明确的左右孩子关系。")
        children = {name: (pair.left, pair.right) for name, pair in args.children.items()}
        data = tree_traversal_sequences(args.root, children)
        levelorder: list[str] = []
        queue = [args.root]
        while queue:
            node = queue.pop(0)
            levelorder.append(node)
            for child in children.get(node, (None, None)):
                if child is not None:
                    queue.append(child)
        return {
            "algorithm": args.algorithm,
            "description": f"根节点 {args.root}；先序、中序、后序和层次遍历。",
            **data,
            "levelorder": levelorder,
            "diagram": tree_diagram_from_children(args.root, children),
            "steps": [
                {"text": "先序：" + "、".join(data["preorder"])},
                {"text": "中序：" + "、".join(data["inorder"])},
                {"text": "后序：" + "、".join(data["postorder"])},
                {"text": "层次：" + "、".join(levelorder)},
            ],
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
    if args.algorithm == "shortest_path":
        if args.weighted_edges is None or args.start is None or any(
            value is not None for value in (args.weights, args.edges, args.capacity, args.operations,
                                             args.root, args.children, args.values)
        ):
            raise ValueError("最短路径需要带权边 weighted_edges 和起点 start，可选 target_vertex。")
        data = shortest_path_trace(
            args.weighted_edges, args.start, target=args.target_vertex,
            method=args.path_method, directed=args.directed,
        )
        method_name = {"dijkstra": "Dijkstra", "floyd": "Floyd", "bfs": "BFS"}[args.path_method]
        return {
            "algorithm": args.algorithm,
            "description": (
                f"{method_name}；{'有向' if args.directed else '无向'}图；起点 {args.start}。"
            ),
            "graph": {
                "nodes": data.get("nodes", []),
                "edges": [{"source": source, "target": target_vertex, "weight": weight}
                          for source, target_vertex, weight in args.weighted_edges],
                "start": args.start,
                "target": args.target_vertex,
                "directed": args.directed,
            },
            **data,
        }
    if args.algorithm in {"dfs", "prim", "topological", "critical_path"}:
        if args.mode != "demonstrate" or args.prediction is not None or args.comparison or args.challenge:
            raise ValueError("图算法目前只支持演示，不支持自测预测。")
        if args.algorithm == "dfs":
            if args.edges is None or args.start is None or any(
                value is not None for value in (args.weights, args.weighted_edges, args.values,
                                                 args.capacity, args.operations, args.root, args.children)
            ):
                raise ValueError("DFS 需要 edges 和 start，可选 directed。")
            data = dfs_trace(args.edges, args.start, directed=args.directed)
        elif args.algorithm == "prim":
            if args.weighted_edges is None or args.start is None or any(
                value is not None for value in (args.weights, args.edges, args.values,
                                                 args.capacity, args.operations, args.root, args.children)
            ):
                raise ValueError("Prim 需要带权边 weighted_edges 和起点 start。")
            data = prim_trace(args.weighted_edges, args.start)
        elif args.algorithm == "topological":
            if args.edges is None or any(
                value is not None for value in (args.weights, args.weighted_edges, args.values,
                                                 args.capacity, args.operations, args.root, args.children)
            ):
                raise ValueError("拓扑排序需要有向边 edges。")
            data = topological_trace(args.edges)
        else:
            if args.weighted_edges is None or any(
                value is not None for value in (args.weights, args.edges, args.values, args.start,
                                                 args.capacity, args.operations, args.root, args.children)
            ):
                raise ValueError("关键路径需要有向带权边 weighted_edges。")
            data = critical_path_trace(args.weighted_edges)
        return {"algorithm": args.algorithm, **data}
    if (args.capacity is not None or args.operations is not None or args.root is not None
            or args.children is not None or args.stack_operations is not None or args.values is not None
            or args.weighted_edges is not None):
        raise ValueError("容量/操作只用于循环队列，根/孩子只用于遍历，栈/数组/带权边只用于对应演算。")
    if args.algorithm == "huffman":
        if args.edges is not None or args.start is not None or args.weights is None:
            raise ValueError("哈夫曼演算需要 3 到 6 个正整数权值。")
        codes, steps = huffman_trace(args.weights)
        wpl = sum(weight * len(codes[chr(65 + i)]) for i, weight in enumerate(args.weights))
        question, expected = "字符 A 的编码是什么？", codes["A"]
        description = "、".join(f"{chr(65 + i)} = {w}" for i, w in enumerate(args.weights))
        base = {"algorithm": args.algorithm, "description": description}
    else:
        if args.weights is not None or args.edges is None or args.start is None:
            raise ValueError("BFS 演算需要无向边和起点。")
        edges = sorted({tuple(sorted((a, b))) for a, b in args.edges})
        vertices = sorted({v for edge in edges for v in edge} | {args.start})
        if any(a == b for a, b in edges) or len(vertices) > 6:
            raise ValueError("请使用最多 6 个顶点，边的两端不能是同一个顶点。")
        order, steps = bfs_trace(edges, args.start, late_marking=args.comparison == 'late_marking',
                                 neighbor_order=args.neighbor_order)
        question, expected = f"从 {args.start} 出发，访问顺序是什么？", "".join(order)
        if args.challenge == 'next_vertex':
            if len(order) < 3:
                raise ValueError("预测下一步需要从起点至少能访问 3 个顶点。")
            question = f"{'、'.join(order[:2])} 已依次出队，接下来哪个顶点出队？"
            expected = order[2]
        elif args.challenge == "queue_state":
            if len(steps) < 4 or len(steps[2]["queue"]) < 2:
                raise ValueError("队列题需要在处理第二个顶点后有至少两个待访问点。")
            question = f"{'、'.join(order[:2])} 已出队并处理完邻点。请从队首到队尾写出当前队列。"
            expected = "".join(steps[2]["queue"])
        elif args.challenge == "discovery":
            edge_set = set(edges)
            for before, after in zip(steps[1:], steps[2:]):
                current = after.get("active")
                repeated = [vertex for vertex in before["queue"][1:]
                            if tuple(sorted((current, vertex))) in edge_set]
                if repeated:
                    vertex = repeated[0]
                    question = f"{current} 出队前，{vertex} 已在队列中。处理 {current} 的邻点时，{vertex} 应再次入队吗？"
                    expected = "否"
                    break
            else:
                raise ValueError("入队标记题需要图中存在已经排队的公共邻点。")
        base = {"algorithm": args.algorithm, "description": f"起点：{args.start}；无向边："
                + "、".join(f"{a}–{b}" for a, b in edges),
                "graph": {"vertices": vertices, "edges": edges}}

    if args.mode == "practice":
        base["question"] = question
        if args.prediction is None:
            return base
        prediction = unicodedata.normalize("NFKC", args.prediction).upper()
        if args.algorithm == "bfs":
            prediction = re.sub(r"[\s,、→-]+", "", prediction)
        base["feedback"] = {"correct": prediction == expected,
                            "expected": " → ".join(expected) if args.algorithm == "bfs" else expected}
    if args.algorithm == "huffman":
        base["wpl"] = wpl
        base["codes"] = codes
    return {**base, "steps": steps}


TOOLS = {
    "find_reference": ("在数据结构公开资料目录中按主题与小节检索原站入口。", ReferenceInput, find_reference),
    "find_exercise": ("按小节和方法查找已核对来源的外部练习题型。", ExerciseInput, find_exercise),
    "simulate_example": ("分步演算图、树、栈、队列、链表、数组、哈夫曼和 KMP 匹配。", ExampleInput, simulate_example),
}
