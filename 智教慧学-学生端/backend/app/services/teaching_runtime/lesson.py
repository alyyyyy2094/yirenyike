"""从已公开的终态演算生成可丢弃的布局，不改变持久化回合和正式作答。"""
from __future__ import annotations

import logging
import re

from app.services.learning_algorithms.graph import bfs_trace, dfs_trace
from app.services.learning_algorithms.sort import quick_partition_trace
from app.services.learning_tool_service import ExampleInput

logger = logging.getLogger(__name__)


def _partition(args: ExampleInput, data: dict) -> dict | None:
    if not args.values or args.partition_scheme != "pit":
        return None
    values, pivot = args.values, args.pivot_index
    trace = quick_partition_trace(values, pivot_index=pivot, detailed=True)
    if data["steps"] != quick_partition_trace(values, pivot_index=pivot):
        return None
    # 以原下标标识元素。教材算法的空位仍保留旧数值，不能拿值反查实体。
    slots = list(range(len(values)))
    slots[0], slots[pivot] = slots[pivot], slots[0]
    slots[0] = None
    hole = 0
    frames = []
    for row in trace:
        if "hole" not in row:
            continue
        target = row["hole"]
        if target != hole:
            slots[hole] = pivot if target is None else slots[target]
            if target is not None:
                slots[target] = None
            hole = target
        if any(v is not None and values[v] != row["array"][i] for i, v in enumerate(slots)):
            return None
        frames.append({"slots": slots.copy(), "lo": row["low"], "hi": row["high"],
                       "label": row["label"], "note": row["text"]})
    return {"kind": "partition", "values": values, "pivot": pivot, "frames": frames}


def _traversal(args: ExampleInput, data: dict) -> dict | None:
    # BFS 工具仅支持无向图。指定邻接顺序与 DFS 默认排序不同，不能直接对照。
    if not args.edges or not args.start or args.neighbor_order or (
        args.algorithm == "dfs" and args.directed
    ):
        return None
    edges = sorted({tuple(sorted(pair)) for pair in args.edges})
    nodes = sorted({args.start, *(v for pair in edges for v in pair)})
    if len(nodes) > 6 or any(a == b for a, b in edges):
        return None
    order, bfs = bfs_trace(edges, args.start)
    dfs = dfs_trace(edges, args.start)
    primary = bfs if args.algorithm == "bfs" else dfs["steps"]
    if data["steps"] != primary or len(order) != len(dfs["order"]):
        return None
    frames = [{"queue": b["queue"], "path": d["stack"]}
              for b, d in zip(bfs[1:], dfs["steps"])]
    return {"kind": "traversal", "nodes": nodes, "edges": edges, "bfs": order,
            "dfs": dfs["order"], "frames": frames}


def _visual(artifact: dict) -> dict | None:
    if artifact.get("status") != "validated" or artifact.get("type") != "simulate_example":
        return None
    data = artifact["data"]
    if not data.get("steps") or not data.get("parameters") or data.get("question") or data.get("feedback"):
        return None
    algorithm = data.get("algorithm")
    if algorithm not in ("quick_partition", "bfs", "dfs"):
        return None
    args = ExampleInput.model_validate(data["parameters"])
    if args.algorithm != algorithm or args.mode != "demonstrate":
        return None
    return _partition(args, data) if algorithm == "quick_partition" else _traversal(args, data)


def _concept(message: str) -> str | None:
    if not re.search(r"前置|先修|知识图谱|知识地图|关联知识|哪些知识|知识关联|先复习|先学什么|有关联", message):
        return None
    # 只取用户明确写出的检索词，真实节点和关系必须由课程图谱解析。
    named = re.search(r"[「【《“]([^」】》”\n]{1,40})[」】》”]", message)
    if named:
        return named[1]
    term = re.search(r"[a-zA-Z][a-zA-Z0-9-]{1,31}|[\u4e00-\u9fff]{2,30}?(?=的前置|的先修|和哪些知识|有哪些前置|的知识图谱)", message)
    if term:
        return re.sub(r"^(?:请问|请|帮我|看看|学习|查看|讲讲)+", "", term[0])
    return ""


def project_lesson(result: dict, message: str) -> dict:
    """只对可安全分段的完整回答增加引用。任何无效旧数据按原样返回。"""
    if not result or result.get("formal_effect") or result.get("error"):
        return result
    try:
        text = (result.get("response_text") or result.get("text") or "").strip()
        hints = dict(result.get("render_hints") or {})
        if not text or len(text) > 8000 or "lesson" in hints or "[UNTRUSTED_DATA]" in text:
            return result
        if re.search(r"纯文字|只(?:用|要|给)文字|不要(?:画|图|演示)|不用(?:图|演示)", message):
            return {**result, "render_hints": {**hints, "text_only": True}}
        visuals = []
        for artifact in result.get("artifacts", []):
            visual = _visual(artifact)
            if visual:
                existing = next((old for old in visuals if old["kind"] == visual["kind"] == "traversal"
                                 and old["edges"] == visual["edges"] and old["bfs"] == visual["bfs"]), None)
                if existing:
                    # 同图双工具只画一次，保留原工具及其修改入口。
                    existing.setdefault("also", []).append(artifact["artifact_id"])
                    continue
                visuals.append({**visual, "artifact_id": artifact["artifact_id"]})
        query = _concept(message)
        if query is not None:
            visuals.append({"kind": "knowledge", "query": query})
        if not visuals or len(visuals) > 4:
            return result
        # 只拆独立的首段。后面的编号列表、围栏等保持完整，数组方括号允许出现在引言。
        end = len(text)
        boundary = re.search(r"\n\s*\n", text)
        if boundary:
            lead = text[:boundary.start()]
            if (not re.search(r"(?m)^(?: {2}|[#>|~]|[-*+] |\d+[.)] )|[\x60$]", lead)
                    and not re.search(r"(?m)^\s*\[[^\]]+\]:", text)
                    and lead.count("*") % 2 == 0 and lead.count("_") % 2 == 0):
                end = boundary.end()
        lesson = {"version": 1, "after": end, "length": len(text), "visuals": visuals}
        return {**result, "render_hints": {**hints, "lesson": lesson}}
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        logger.warning("教学布局投影失败，保留原回答")
        return result


def pending_partition(data: dict) -> dict:
    """待答时只投影已知题设，不暴露未来步骤、答案或可恢复完整演算的工具控制。"""
    if data.get("algorithm") != "quick_partition":
        return data
    params = data.get("parameters") or {}
    visible = {"algorithm": "quick_partition"}
    if isinstance(params, dict) and params.get("partition_scheme", "pit") == "pit":
        try:
            args = ExampleInput.model_validate(params)
            if args.algorithm == "quick_partition" and args.values and args.pivot_index < len(args.values):
                visible["initial"] = {"values": args.values, "pivot": args.pivot_index}
        except ValueError:
            pass
    return visible


def protect_wait(result: dict) -> dict:
    artifacts = []
    for item in result.get("artifacts", []):
        if item.get("type") == "simulate_example":
            item = {**item, "data": pending_partition(item.get("data") or {})}
        artifacts.append(item)
    return {**result, "artifacts": artifacts} if artifacts else result


def event_payload(kind: str, payload: dict, status: str) -> dict:
    if kind == "artifact_validated" and status != "finished" and payload.get("type") == "simulate_example":
        return {**payload, "data": pending_partition(payload.get("data") or {})}
    return payload
