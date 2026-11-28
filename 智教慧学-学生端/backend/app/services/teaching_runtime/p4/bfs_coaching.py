"""BFS 对话纠错用原题复算、审核小测和未见变式。"""
from __future__ import annotations

from itertools import permutations
import re
import unicodedata

from app.services.learning_example_algorithms import bfs_trace
from app.services.learning_tool_service import ExampleInput, simulate_example
from app.services.learning_trace_evidence import TraceInput, compare_trace
from app.services.learning_traversal_diagnosis import traversal_preview
from app.services.learning_verification_rules import generate_variants


BFS_COACH_REQUEST = re.compile(r"卡在|卡哪|错在|错哪|诊断|定向补练|核对[^。！？]{0,10}(?:步骤|队列)")
_CHECKPOINT = re.compile(r"第\s*(\d+)\s*步[^。；;！？]{0,14}?队列\s*[:：=]\s*\[([A-Za-z\s,，、→]*)\]")
BFS_SKILL_HELP = {
    "queue": "画两个位置看队列：队首先走，队尾只接收新节点。先划掉出队的节点，再把新节点接在原来等待的节点后面。",
    "discovery": "想象菱形图的两条支路都通向 D。第一条支路把 D 放进队列时就给 D 做标记；第二条支路遇到 D 时跳过它。",
}


def observed_queue(arguments: dict, message: str) -> dict:
    """接受显式标了步号的队列，只核对这些已提交检查点。"""
    checkpoints = [
        {"step": int(step), "queue": list(re.sub(r"[^A-Za-z]", "", queue).upper())}
        for step, queue in _CHECKPOINT.findall(unicodedata.normalize("NFKC", message))
    ]
    if not checkpoints:
        return {"status": "needs_steps"}
    return compare_trace(TraceInput.model_validate({
        "algorithm": "bfs", "edges": [list(edge) for edge in arguments["edges"]],
        "start": arguments["start"], "step_mode": "expansion", "checkpoints": checkpoints,
    }))


def bfs_probe(seed: str, skill: str) -> tuple[dict, str]:
    question, _, expected = traversal_preview("bfs", seed, discovery=skill == "discovery")
    return question, expected


def bfs_shape(edges: list, start: str) -> str:
    """固定起点，按所有重标号取最小表示，避免换字母重发同一结构。"""
    vertices = sorted({start, *(vertex for edge in edges for vertex in edge)})
    if len(vertices) > 7:
        raise ValueError("结构签名最多支持七个顶点")
    shapes = []
    for labels in permutations(vertex for vertex in vertices if vertex != start):
        mapping = {vertex: index for index, vertex in enumerate((start, *labels))}
        links = sorted({tuple(sorted((mapping[a], mapping[b]))) for a, b in edges})
        shapes.append("".join(f"{a}{b}" for a, b in links))
    return f"runtime-bfs:{len(vertices)}:{min(shapes)}"


def _discovery_checkpoint(edges: list[list[str]], *, include_new: bool) -> tuple[str, str] | None:
    edges_set = {tuple(sorted(edge)) for edge in edges}
    _, steps = bfs_trace([tuple(edge) for edge in edges], "A")
    for before, after in zip(steps, steps[1:]):
        active = after.get("active")
        old_queue = before["queue"][1:]
        if not active or not any(tuple(sorted((active, vertex))) in edges_set for vertex in old_queue):
            continue
        added = after["queue"][len(old_queue):]
        if bool(added) == include_new:
            prompt = (
                f"刚取出 {active}，队列中还等着 {'、'.join(old_queue)}。"
                f"处理 {active} 的所有邻点后，哪些节点应首次入队？按入队顺序写字母，没有就写「无」。"
            )
            return prompt, "".join(added) or "无"
    return None


def verification_question(seed: str, skill: str, seen: set[str], *, include_new: bool) -> dict | None:
    candidate = {}

    def suitable(instance):
        source = instance.source["instance"]
        if not 5 <= source["size"] <= 6:
            return False
        edges = [[chr(64 + a), chr(64 + b)] for a, b in source["edges"]]
        shape = bfs_shape(edges, "A")
        if shape in seen:
            return False
        args = {"algorithm": "bfs", "edges": edges, "start": "A", "mode": "practice"}
        if skill == "discovery":
            checkpoint = _discovery_checkpoint(edges, include_new=include_new)
            if checkpoint is None:
                return False
            prompt, expected = checkpoint
            result = simulate_example(ExampleInput.model_validate(args))
        else:
            try:
                result = simulate_example(ExampleInput.model_validate({
                    **args, "challenge": "queue_state", "prediction": "?",
                }))
            except ValueError:
                return False
            prompt, expected = result["question"], result["feedback"]["expected"].replace(" → ", "")
        candidate.update(shape=shape, signature=f"rule:{instance.signature}", expected=expected,
                         prompt=f"{result['description']}，邻点按字母顺序。\n\n{prompt}")
        return True

    try:
        generate_variants("section.6.3", 1, seed, method="bfs", excluded=seen, suitable=suitable)
    except ValueError:
        return None
    return candidate
