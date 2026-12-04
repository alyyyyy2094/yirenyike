"""兜底算例：哈夫曼建树与 BFS 演示/自测，并承接跨算法字段校验。"""
from __future__ import annotations

import re
import unicodedata

from app.services.learning_algorithms.graph import bfs_trace
from app.services.learning_algorithms.huffman import huffman_trace


def handle(args) -> dict | None:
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
