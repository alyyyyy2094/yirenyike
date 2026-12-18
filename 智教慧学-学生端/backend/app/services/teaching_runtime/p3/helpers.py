"""P3 工具参数缺失检查与提示文案。"""
from __future__ import annotations

from typing import Any


def missing_fields(kind: str, arguments: dict[str, Any]) -> list[str]:
    required = {
        "read_learning_evidence": ["section_uid"],
        "read_visible_source": ["section_uid"],
        "find_reference": ["query"],
        "find_exercise": ["section_code"],
        "list_resumable_runs": [],
        "simulate_example": ["algorithm"],
        "compare_trace": ["algorithm"],
    }.get(kind, [])
    missing = [key for key in required if not arguments.get(key)]
    if kind in {"simulate_example", "compare_trace"} and not missing:
        algorithm = arguments.get("algorithm")
        if algorithm == "huffman" and not arguments.get("weights"):
            missing.append("weights")
        elif algorithm == "bfs" and (not arguments.get("edges") or not arguments.get("start")):
            missing.append("edges" if not arguments.get("edges") else "start")
        elif algorithm == "circular_queue" and (
            arguments.get("capacity") is None or arguments.get("operations") is None
        ):
            missing.append("capacity" if arguments.get("capacity") is None else "operations")
        elif algorithm == "stack" and not arguments.get("stack_operations"):
            missing.append("stack_operations")
        elif algorithm == "quick_partition" and not arguments.get("values"):
            missing.append("values")
        elif algorithm in {"tree_inorder", "tree_traversal"} and (
            not arguments.get("root") or not arguments.get("children")
        ):
            missing.append("root" if not arguments.get("root") else "children")
        elif algorithm == "binary_search" and (
            not arguments.get("values") or arguments.get("target") is None
        ):
            missing.append("values" if not arguments.get("values") else "target")
        elif algorithm == "sequential_list" and (
            not arguments.get("values") or not arguments.get("list_operations")
        ):
            missing.append("values" if not arguments.get("values") else "list_operations")
        elif algorithm == "complexity_growth" and not arguments.get("values"):
            missing.append("values")
        elif algorithm == "kruskal" and not arguments.get("weighted_edges"):
            missing.append("weighted_edges")
        elif algorithm == "bst" and not arguments.get("values"):
            missing.append("values")
        elif algorithm == "shortest_path" and (
            not arguments.get("weighted_edges") or not arguments.get("start")
        ):
            missing.append("weighted_edges" if not arguments.get("weighted_edges") else "start")
        if kind == "compare_trace" and not arguments.get("checkpoints"):
            missing.append("checkpoints")
    return missing


def answer_basis_payload(decision: dict[str, Any]) -> dict[str, str] | None:
    basis = decision.get("answer_basis")
    if not isinstance(basis, dict) or basis.get("mode") not in {
        "graph_verified", "unregistered_relation_general_knowledge", "no_basis",
    }:
        return None
    return {"mode": str(basis.get("mode")), "note": str(basis.get("note") or "")[:240]}


def missing_prompt(missing: list[str]) -> str:
    names = {
        "section_uid": "小节稳定 UID（例如 6.3 节点）",
        "query": "检索关键词",
        "section_code": "小节编号（例如 6.3）",
        "algorithm": "演算类型（huffman、bfs、circular_queue、tree_inorder、tree_traversal、stack、quick_partition、binary_search、shortest_path）",
        "weights": "3～6 个正整数权值，例如 [5,7,10]",
        "edges": "无向边表，例如 [[\"A\",\"B\"],[\"B\",\"C\"]]",
        "weighted_edges": "带权边表，例如 [[\"A\",\"B\",2],[\"B\",\"D\",4]]",
        "start": "起点字母",
        "target": "折半查找目标值",
        "target_vertex": "最短路径终点字母（可选）",
        "capacity": "循环队列容量",
        "operations": "操作序列，正整数入队、null 出队",
        "stack_operations": '栈操作序列，如 ["push:A","push:B","pop"]',
        "values": "有序/待划分数组，如 [5,3,8,4,2]",
        "list_operations": "顺序表操作，如 insert:2:25、delete:3、append:9、get:1",
        "root": "二叉树根节点",
        "children": "每个节点的左右孩子，如 {\"A\":{\"left\":\"B\",\"right\":\"C\"}}",
        "checkpoints": "学生已记录的检查点，如 [{\"step\":3,\"queue\":[\"D\"]}]",
    }
    return "请补充" + "、".join(names.get(key, key) for key in missing) + "。"
