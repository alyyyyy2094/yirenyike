"""从已公开的终态演算生成可丢弃的布局，不改变持久化回合和正式作答。"""
from __future__ import annotations

import logging
import re

from app.services.learning_algorithms.graph import bfs_trace, dfs_trace
from app.services.learning_algorithms.sort import quick_partition_trace
from app.services.generated_visuals import locate_anchor
from app.services.learning_tool_service import ExampleInput
from app.services.teaching_runtime.lesson_code import line_for, step_line, template

logger = logging.getLogger(__name__)

_TEXT_ONLY = re.compile(r"纯文字|只(?:用|要|给)文字|不要(?:画|图|演示)|不用(?:图|演示)")
_UNSAFE_BLOCK = re.compile(r"(?m)^(?: {2}|[#>|~]|[-*+] |\d+[.)] )|[\x60$]")

# W2 结构族：已有确定性步骤、但此前只走通用示例播放器的算法。
_STEP_ALGORITHMS = frozenset({
    "binary_search", "stack", "queue", "circular_queue", "linked_list", "sequential_list",
    "complexity_growth", "tree_inorder", "tree_traversal", "tree_iterative", "avl_rotate",
    "heap_sort", "selection_sort", "shell_sort", "binary_insert", "bubble_sort", "insertion_sort",
    "merge_sort_full", "radix_sort_full",
    "shortest_path", "prim", "kruskal", "bst", "topological", "critical_path", "bfs_shortest",
    "kmp_next", "hash_trace", "huffman", "huffman_decode",
    "doubly_linked", "btree_insert", "bplus_insert", "bracket_match", "expression_eval",
    "number_base_in", "number_base_out", "sparse_triple", "sparse_cross", "generalized_list",
    "union_find", "multiway_merge", "two_way_merge", "replacement_selection", "loser_tree",
    "forest_traversal",
})
# 方法演示（demonstrate_method）里已有确定性步骤、可投影成通用 steps 视图的方法。
_METHOD_STEP_METHODS = frozenset({
    "avl_rotate", "bplus_order", "btree_order", "critical_path", "expression_eval",
    "hash_chain", "hash_double", "hash_quadratic", "hash_rehash", "heap_sort",
    "huffman_decode", "huffman_optimality", "inorder_iterative", "loser_tree",
    "merge_sort_full", "multiway_merge", "number_base_in", "number_base_out",
    "postorder_iterative", "preorder_iterative", "radix_sort_full", "replacement_selection",
    "sparse_cross", "sparse_triple", "threaded_inorder", "traversal_space", "binary_number",
})


def _code(template_name: str, label: str) -> dict | None:
    line = line_for(template_name, label)
    return template(template_name, line=line)


def _partition(args: ExampleInput, data: dict) -> dict | None:
    scheme = args.partition_scheme or "pit"
    if not args.values or scheme not in ("pit", "swap", "lomuto"):
        return None
    values, pivot = args.values, args.pivot_index
    trace = quick_partition_trace(values, pivot_index=pivot, scheme=scheme,
                                  detailed=True, track_ids=True)
    if data["steps"] != quick_partition_trace(values, pivot_index=pivot, scheme=scheme):
        return None
    template_name = f"quick_partition.{scheme}"
    frames = []
    for index, row in enumerate(trace):
        if "ids" not in row or "low" not in row or "high" not in row:
            continue
        ids = row["ids"]
        if len(ids) != len(values):
            return None
        if any(value is not None and (not isinstance(value, int) or not 0 <= value < len(values))
               or (value is not None and values[value] != row["array"][i])
               for i, value in enumerate(ids)):
            return None
        label = row.get("label") or "划分"
        frames.append({
            "id": f"p{len(frames)}",
            "slots": ids,
            "lo": row["low"],
            "hi": row["high"],
            "label": label,
            "note": row.get("text", ""),
            "line": line_for(template_name, label),
            **({"pivot_position": row["pivot_position"]} if "pivot_position" in row else {}),
        })
    if not frames or "pivot_position" not in trace[-1]:
        return None
    return {"kind": "partition", "values": values, "pivot": pivot, "scheme": scheme,
            "frames": frames, "code": template(template_name)}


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
    frames = []
    for b, d in zip(bfs[1:], dfs["steps"]):
        if not b.get("active") or not d.get("active"):
            return None
        frames.append({
            "id": f"t{len(frames)}",
            "queue": b["queue"],
            "path": d["stack"],
            "active_bfs": b["active"],
            "active_dfs": d["active"],
            "label": "出队访问",
            "line_bfs": line_for("bfs", "出队访问"),
            "line_dfs": line_for("dfs", "访问"),
        })
    if not frames:
        return None
    return {"kind": "traversal", "nodes": nodes, "edges": edges, "bfs": order,
            "dfs": dfs["order"], "frames": frames,
            "codes": {"bfs": template("bfs"), "dfs": template("dfs")}}


def _path(args: ExampleInput, data: dict) -> dict | None:
    if args.algorithm != "shortest_path" or args.path_method != "dijkstra":
        return None
    graph = data.get("graph") or {}
    steps = data.get("steps") or []
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    if not nodes or not edges or not steps:
        return None
    frames = []
    for step in steps:
        selected = step.get("selected")
        changed = step.get("changed") or []
        label = "初始化" if not selected else "确定顶点"
        if selected and changed:
            label = "松弛"
        frames.append({
            "id": f"p{len(frames)}",
            "selected": selected,
            "distances": step.get("distances") or {},
            "predecessors": step.get("predecessors") or {},
            "changed": changed,
            "label": label,
            "line": line_for("dijkstra", label),
        })
    if not frames:
        return None
    return {
        "kind": "path", "method": "dijkstra", "directed": bool(graph.get("directed")),
        "nodes": nodes, "edges": edges, "start": graph.get("start"),
        "target": data.get("target") or graph.get("target"),
        "routes": data.get("routes") or {},
        "distance": data.get("distance"),
        "distances": data.get("distances") or {},
        "ties": data.get("ties") or {},
        "frames": frames, "code": template("dijkstra"),
    }


def _quicksort(args: ExampleInput, data: dict) -> dict | None:
    """未来工具产物若带完整快排帧，按同一实体身份协议展示；当前不主动伪造。"""
    if args.algorithm != "quick_sort" or not args.values:
        return None
    case = data.get("quick_sort") or {}
    frames = case.get("frames") or data.get("frames") or []
    if not frames:
        return None
    clean = []
    for index, frame in enumerate(frames):
        slots = frame.get("slots")
        if not isinstance(slots, list) or len(slots) != len(args.values):
            return None
        row = {
            "id": f"q{index}", "slots": slots, "array": frame.get("array") or args.values,
            "lo": frame.get("lo", 0), "hi": frame.get("hi", len(args.values) - 1),
            "label": frame.get("label") or "划分", "note": frame.get("note") or "",
            "sorting": frame.get("sorting") or [], "done": frame.get("done") or [],
            "phase": frame.get("phase") or "partition",
            "line": line_for("quick_sort.pit", frame.get("label") or "划分"),
        }
        if frame.get("pivot") is not None:
            row["pivot"] = frame["pivot"]
        if frame.get("pivot_position") is not None:
            row["pivot_position"] = frame["pivot_position"]
        clean.append(row)
    return {"kind": "quicksort", "values": list(args.values), "frames": clean,
            "code": template("quick_sort.pit")}


def _steps(args: ExampleInput, data: dict) -> dict | None:
    """把已有步骤序列投影成通用可播放视图；具体图示仍由前端播放器按算法渲染。"""
    steps = data.get("steps") or []
    if not isinstance(steps, list) or not steps or len(steps) > 120:
        return None
    frames = []
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            return None
        label = str(step.get("label") or step.get("action") or "").strip()
        note = str(step.get("text") or step.get("label") or "").strip()
        if not label and not note:
            label = f"第 {index + 1} 步"
        frames.append({
            "id": f"s{index}",
            "label": label[:120],
            "note": note[:400],
            "line": step_line(args.algorithm, step, index),
        })
    if not frames:
        return None
    code = template(args.algorithm)
    return {
        "kind": "steps",
        "algorithm": args.algorithm,
        "frames": frames,
        "parameters": dict(data.get("parameters") or {}),
        "values": list(getattr(args, "values", None) or []),
        **({"code": code} if code else {}),
    }


def _method_visual(artifact: dict) -> dict | None:
    """方法演示里的复杂度对照表也投影成 steps；渲染仍由 MethodVisual 负责。"""
    data = artifact.get("data") or {}
    if not isinstance(data, dict):
        return None
    method = data.get("method")
    if method not in _METHOD_STEP_METHODS:
        return None
    steps = data.get("steps") or []
    if not isinstance(steps, list) or not steps or len(steps) > 120:
        return None
    frames = []
    for index, row in enumerate(steps):
        if not isinstance(row, dict):
            return None
        label = str(row.get("mode") or row.get("label") or f"第 {index + 1} 项")
        note = "；".join(str(row.get(key)) for key in ("space", "complexity", "note") if row.get(key))
        frames.append({"id": f"s{index}", "label": label[:120], "note": note[:400]})
    return {"kind": "steps", "algorithm": method, "frames": frames}


def _visual(artifact: dict) -> dict | None:
    if artifact.get("status") != "validated":
        return None
    if artifact.get("type") == "generated_visual":
        data = artifact.get("data") if isinstance(artifact.get("data"), dict) else {}
        if data.get("schema_version") != "generated-visual.v1":
            return None
        title = str(data.get("title") or "").strip()
        if not title or len(title) > 80:
            return None
        height = data.get("height")
        if not isinstance(height, int) or not 180 <= height <= 640:
            return None
        quote = str(data.get("anchor_quote") or "").strip()
        if not quote:
            return None
        presentation = data.get("presentation")
        steps = data.get("steps") if isinstance(data.get("steps"), list) else []
        if presentation not in ("steps", "canvas"):
            presentation = "steps" if steps else "canvas"
        if presentation == "steps" and not steps:
            return None
        visual = {
            "kind": "generated",
            "artifact_id": artifact.get("artifact_id"),
            "title": title,
            "presentation": presentation,
            "height": height,
            "default_open": bool(data.get("default_open")),
            "anchor_quote": quote,
            "illustrative": bool(data.get("illustrative")),
        }
        if presentation == "steps":
            visual["steps"] = steps
        return visual
    if artifact.get("type") == "demonstrate_method":
        return _method_visual(artifact)
    if artifact.get("type") not in {"simulate_example", "example_comparison"}:
        return None
    data = artifact["data"]
    case = data.get("after") if artifact["type"] == "example_comparison" else data
    if not isinstance(case, dict) or not case.get("steps") or case.get("question") or case.get("feedback"):
        return None
    if artifact["type"] == "example_comparison":
        inherited = data.get("parameters")
        if isinstance(inherited, dict):
            case = {**case, "parameters": inherited}
    parameters = case.get("parameters") or data.get("parameters")
    if not isinstance(parameters, dict):
        return None
    algorithm = case.get("algorithm") or data.get("algorithm")
    if algorithm not in (
        "quick_partition", "bfs", "dfs", "shortest_path", "quick_sort", *_STEP_ALGORITHMS,
    ):
        return None
    try:
        args = ExampleInput.model_validate(parameters)
    except ValueError:
        return None
    if args.algorithm != algorithm or args.mode != "demonstrate":
        return None
    if algorithm == "quick_partition":
        return _partition(args, case)
    if algorithm == "shortest_path":
        visual = _path(args, case)
        return visual if visual is not None else _steps(args, case)
    if algorithm == "quick_sort":
        return _quicksort(args, case)
    if algorithm in ("bfs", "dfs"):
        return _traversal(args, case)
    if algorithm in _STEP_ALGORITHMS:
        return _steps(args, case)
    return _traversal(args, case)


def event_visual(artifact: dict) -> dict | None:
    """把已校验产物转成可流式下发的教学视图；只返回五类可渲染视图。"""
    visual = _visual(artifact)
    if not visual or visual.get("kind") not in {"partition", "traversal", "path", "quicksort", "steps"}:
        return None
    return {**visual, "artifact_id": artifact.get("artifact_id")}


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


def _safe_block(part: str) -> bool:
    """保守判断：只在不含围栏、列表、表格、引用和公式的普通段落边界插入。"""
    if not part.strip():
        return False
    if _UNSAFE_BLOCK.search(part):
        return False
    if re.search(r"(?m)^\s*\[[^\]]+\]:", part):
        return False
    return part.count("*") % 2 == 0 and part.count("_") % 2 == 0


def _boundaries(text: str) -> list[int]:
    """返回可安全插入视图的 Unicode 码点位置（段落末尾）。"""
    result = []
    for match in re.finditer(r"\n\s*\n", text):
        end = match.end()
        before = text[:end]
        after = text[end:]
        if not after.strip():
            continue
        # 只检查边界前最后一个完整块与紧邻的下一块，避免跨围栏或 loose list。
        previous = re.split(r"\n\s*\n", before.rstrip("\n"))[-1]
        # 边界只要求前一段可安全结束；后一段可以是列表、标题或围栏，
        # 因为视图插在它之前，不切开它。
        if _safe_block(previous):
            result.append(end)
    return result


def _needles(visual: dict) -> tuple[str, ...]:
    if visual["kind"] == "partition":
        values = visual["values"]
        needles = ["填入", "写回", "枢轴"]
        needles.extend(str(values[slot]) for frame in visual["frames"] for slot in frame["slots"]
                       if slot is not None)
        return tuple(dict.fromkeys(needles))
    if visual["kind"] == "traversal":
        return tuple(dict.fromkeys(
            ["出队", "访问", "入队", *visual["nodes"]]
        ))
    if visual["kind"] == "path":
        return tuple(dict.fromkeys(
            ["确定", "松弛", "距离", "最短路径", *visual["nodes"]]
        ))
    if visual["kind"] == "steps":
        return tuple(dict.fromkeys(
            ["步骤", *[str(frame.get("label") or "") for frame in visual.get("frames") or [] if frame.get("label")]]
        ))
    return ("划分", "递归", "区间")


def _anchors(text: str, visuals: list[dict]) -> list[int]:
    boundaries = _boundaries(text)
    assigned, cursor = [], 0
    for visual in visuals:
        if visual.get("kind") == "generated":
            anchor = visual.get("_anchor")
            if not isinstance(anchor, int):
                raise ValueError("生成视觉缺少锚点")
            assigned.append(anchor)
            continue
        if not boundaries:
            assigned.append(len(text))
            continue
        needles = _needles(visual)
        chosen = next((boundary for boundary in boundaries[cursor:]
                       if any(needle in text[boundaries[cursor - 1] if cursor else 0:boundary]
                              for needle in needles)), None)
        if chosen is None:
            chosen = boundaries[cursor] if cursor < len(boundaries) else boundaries[-1]
        assigned.append(chosen)
        cursor = max(cursor, boundaries.index(chosen) + 1) if chosen in boundaries else cursor
    return assigned


def _layout_v2(text: str, visuals: list[dict], anchors: list[int]) -> dict:
    chars = list(text)
    groups: dict[int, list[int]] = {}
    for index, anchor in enumerate(anchors):
        groups.setdefault(anchor, []).append(index)
    blocks: list[dict] = []
    links: list[dict] = []
    start = 0
    for anchor in sorted(groups):
        if anchor > start:
            blocks.append({"id": f"p{len(blocks)}", "kind": "text", "start": start, "end": anchor})
        for index in groups[anchor]:
            visual = visuals[index]
            block_id = f"v{len(blocks)}"
            blocks.append({"id": block_id, "kind": "visual", "visual": index})
            previous = next((block for block in reversed(blocks[:-1]) if block["kind"] == "text"), None)
            frames = visual.get("frames") or []
            if previous and frames:
                entities = []
                if visual["kind"] == "partition":
                    entities = [f"e{visual['pivot']}"]
                elif visual["kind"] in ("traversal", "path"):
                    entities = list(visual.get("nodes", []))[:3]
                links.append({"block_id": previous["id"], "visual_id": block_id,
                              "frame_id": frames[0].get("id", ""), "entities": entities})
        start = anchor
    if start < len(chars):
        blocks.append({"id": f"p{len(blocks)}", "kind": "text", "start": start, "end": len(chars)})
    if "".join("".join(chars[block["start"]:block["end"]])
               for block in blocks if block["kind"] == "text") != text:
        raise ValueError("布局文本范围不连续")
    return {"version": 2, "after": anchors[0], "length": len(chars),
            "visuals": visuals, "blocks": blocks, "links": links}


def project_lesson(result: dict, message: str, visual_focus: dict | None = None,
                   *, force: bool = False) -> dict:
    """只对可安全分段的完整回答增加引用。任何无效旧数据按原样返回。"""
    if not result or result.get("formal_effect") or result.get("error"):
        return result
    try:
        text = (result.get("response_text") or result.get("text") or "").strip()
        hints = dict(result.get("render_hints") or {})
        if not text or len(text) > 8000 or (
            "lesson" in hints and not force
        ) or "[UNTRUSTED_DATA]" in text:
            return result
        if _TEXT_ONLY.search(message):
            return {**result, "render_hints": {**hints, "text_only": True}}
        visuals = []
        generated_anchors: set[int] = set()
        for artifact in result.get("artifacts", []):
            visual = _visual(artifact)
            if not visual:
                continue
            if visual["kind"] == "generated":
                try:
                    anchor = locate_anchor(text, visual["anchor_quote"])["end"]
                except ValueError:
                    continue
                if anchor in generated_anchors:
                    continue
                generated_anchors.add(anchor)
                visual = {**visual, "_anchor": anchor}
            else:
                existing = next((old for old in visuals if old["kind"] == visual["kind"] == "traversal"
                                 and old["edges"] == visual["edges"] and old["bfs"] == visual["bfs"]), None)
                if existing:
                    existing.setdefault("also", []).append(artifact["artifact_id"])
                    continue
            visuals.append({**visual, "artifact_id": artifact["artifact_id"]})
        focus = visual_focus if isinstance(visual_focus, dict) else {}
        if focus.get("node_id") and focus.get("graph_name"):
            visuals.append({
                "kind": "knowledge", "query": "",
                "node_id": str(focus["node_id"])[:64],
                "graph_name": str(focus["graph_name"])[:120],
                **({"node_name": str(focus["node_name"])[:120]} if focus.get("node_name") else {}),
            })
        else:
            query = _concept(message)
            if query is not None:
                visuals.append({"kind": "knowledge", "query": query})
        non_generated = [visual for visual in visuals if visual.get("kind") != "generated"]
        if not visuals or len(non_generated) > 4 or any(
                len(visual.get("frames") or []) > 120 for visual in visuals):
            return result
        anchors = _anchors(text, visuals)
        clean_visuals = [
            {key: value for key, value in visual.items() if key != "_anchor"}
            for visual in visuals
        ]
        if len(set(anchors)) > 1:
            lesson = _layout_v2(text, clean_visuals, anchors)
        else:
            lesson = {"version": 1, "after": anchors[0], "length": len(text), "visuals": clean_visuals}
        return {**result, "render_hints": {**hints, "lesson": lesson}}
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        logger.warning("教学布局投影失败，保留原回答")
        return result


def lesson_anchors(lesson: dict, visuals: list[dict]) -> list[dict]:
    """把终态布局里的文本块→视图引用投影成事件锚点，不重复携带帧数据。"""
    if not isinstance(lesson, dict) or not visuals:
        return []
    if lesson.get("version") == 2:
        blocks = {
            block.get("id"): block for block in lesson.get("blocks") or []
            if isinstance(block, dict)
        }
        visual_blocks = {
            block.get("id"): block for block in lesson.get("blocks") or []
            if isinstance(block, dict) and block.get("kind") == "visual"
        }
        anchors = []
        for link in lesson.get("links") or []:
            if not isinstance(link, dict):
                continue
            text = blocks.get(link.get("block_id")) or {}
            visual_block = visual_blocks.get(link.get("visual_id")) or {}
            index = visual_block.get("visual")
            visual = visuals[index] if isinstance(index, int) and 0 <= index < len(visuals) else None
            if not visual or not isinstance(text.get("start"), int) or not isinstance(text.get("end"), int):
                continue
            frames = visual.get("frames") or []
            anchors.append({
                "start": text["start"], "end": text["end"],
                "artifact_id": visual.get("artifact_id"),
                "frame_id": link.get("frame_id") or (frames[0].get("id") if frames else ""),
                "entities": list(link.get("entities") or []),
            })
        return anchors
    after = lesson.get("after")
    length = lesson.get("length")
    frames = visuals[0].get("frames") or []
    if isinstance(after, int) and isinstance(length, int) and frames:
        return [{
            "start": 0, "end": max(after, 0),
            "artifact_id": visuals[0].get("artifact_id"),
            "frame_id": frames[0].get("id") or "",
            "entities": [],
        }]
    return []


def frame_exists(artifact: dict, frame_id: str) -> bool:
    visual = _visual(artifact)
    return bool(visual and any(frame.get("id") == frame_id for frame in visual.get("frames", [])))


def entity_exists(artifact: dict, entity_ids: list[str]) -> bool:
    """校验学生选中的实体属于该产物；分区/快排同时接受下标与 e{下标} 写法。"""
    visual = _visual(artifact)
    if not visual:
        return False
    size = len(visual.get("values") or []) if visual["kind"] in ("partition", "quicksort") else 0
    allowed = ({str(index) for index in range(size)} | {f"e{index}" for index in range(size)}
               if size else set(visual.get("nodes") or []))
    return bool(entity_ids) and all(str(item) in allowed for item in entity_ids)


def pending_partition(data: dict) -> dict:
    """待答时只投影已知题设，不暴露未来步骤、答案或可恢复完整演算的工具控制。"""
    if data.get("algorithm") != "quick_partition":
        return data
    params = data.get("parameters") or {}
    visible = {"algorithm": "quick_partition"}
    if isinstance(params, dict) and params.get("partition_scheme", "pit") in ("pit", "swap", "lomuto"):
        try:
            args = ExampleInput.model_validate(params)
            if args.algorithm == "quick_partition" and args.values and args.pivot_index < len(args.values):
                visible["initial"] = {"values": args.values, "pivot": args.pivot_index}
                if args.partition_scheme != "pit":
                    visible["partition_scheme"] = args.partition_scheme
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
