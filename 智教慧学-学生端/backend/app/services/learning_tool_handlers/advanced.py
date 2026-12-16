"""进阶算例：稀疏矩阵、广义表、并查集、多路归并、置换—选择和败者树。"""
from __future__ import annotations

import math

from app.services.learning_algorithms.external import loser_steps, replacement_steps
from app.services.learning_algorithms.sparse import generalized_list_trace, sparse_steps
from app.services.learning_union_find import union_find_trace


def handle(args) -> dict | None:
    if args.algorithm == "complexity_growth":
        sizes = [int(value) for value in (args.values or [])]
        if not sizes or any(size < 2 or size > 99 for size in sizes):
            raise ValueError("复杂度对照需要 2～99 之间的输入规模 values，如 [8,16,32]。")
        classes = [
            ("log₂ n", "O(log n)", lambda n: round(math.log2(n), 4)),
            ("n", "O(n)", lambda n: n),
            ("n log₂ n", "O(n log n)", lambda n: round(n * math.log2(n), 4)),
            ("n²", "O(n²)", lambda n: n * n),
        ]
        steps = []
        for size in sizes:
            counts = [{"name": name, "order": order, "count": fn(size)} for name, order, fn in classes]
            steps.append({
                "n": size,
                "counts": counts,
                "text": f"n={size}：" + "，".join(f"{item['order']}≈{item['count']}" for item in counts) + "。",
            })
        return {
            "algorithm": args.algorithm,
            "description": "比较 O(log n)、O(n)、O(n log n)、O(n²) 在给定规模下的理论增长量；"
                           "log 以 2 为底，数值是量级估算，不是耗时。",
            "steps": steps,
        }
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
    return None
