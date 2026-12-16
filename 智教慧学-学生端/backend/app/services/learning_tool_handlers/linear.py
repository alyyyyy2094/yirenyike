"""线性结构算例：普通队列、栈、链表、循环队列和双链表。"""
from __future__ import annotations

import re
import unicodedata

from app.services.learning_algorithms.queue import (
    circular_queue_trace,
    queue_trace,
    stack_trace,
)
from app.services.learning_algorithms.sequential import sequential_list_trace


def handle(args) -> dict | None:
    if args.algorithm == "sequential_list":
        if not args.values or not args.list_operations:
            raise ValueError(
                "顺序表演示需要初始 values 和 list_operations，"
                "如 insert:2:25、delete:3、append:9、get:1（位置从 1 起）。"
            )
        steps = sequential_list_trace(args.values, args.list_operations)
        return {
            "algorithm": args.algorithm,
            "description": f"顺序表，初始 {args.values}，按 0 开始的下标连续存放。",
            "steps": steps,
        }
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
    return None
