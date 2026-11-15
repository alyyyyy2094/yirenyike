"""外部题型目录及经本地规则复算的 BFS 题目适配。"""
from random import Random

from app.services.learning_example_algorithms import bfs_trace
from app.services.learning_verification_rules import VerificationInstance, _optionize


_BFS_EXERCISE = {
    "id": "opendsa.bfs-trace.v1",
    "title": "BFS 读图推演",
    "section_code": "6.3",
    "method": "bfs",
    "publisher": "OpenDSA",
    "url": "https://opendsax.cs.vt.edu/OpenDSA/AV/Graph/BFSPE.html",
    "catalog_url": "https://splice.cs.vt.edu/catalog/item/13485",
    "license": "MIT",
    "license_url": "https://github.com/OpenDSA/OpenDSA/blob/master/MIT-license.txt",
}


def exercise_candidates(section_code: str, method: str = "") -> list[dict]:
    if section_code == "6.3" and method in ("", "bfs"):
        return [_BFS_EXERCISE.copy()]
    return []


def bfs_exercise_answer(form: str, order: list[str], steps: list[dict]) -> str:
    if form == "next_vertex":
        return steps[2]["queue"][0]
    if form == "queue_state":
        return " → ".join(steps[2]["queue"])
    return " ".join(order)


def adapt_bfs_exercise(instance: VerificationInstance, content: dict, form: str) -> None:
    """保留审核规则和图的曝光签名，只改变同一实例的提问方式。"""
    graph = instance.source["instance"]
    edges = [(str(a), str(b)) for a, b in graph["edges"]]
    vertices = [str(node) for node in range(1, graph["size"] + 1)]
    order, steps = bfs_trace(edges, "1")
    introduction = (
        "从顶点 1 开始做 BFS。取队首进行访问，把尚未标记的邻点按编号升序入队，入队时标记。"
        f"无向边为 {'、'.join(f'{a}–{b}' for a, b in edges)}。"
    )
    visited = []
    answer = bfs_exercise_answer(form, order, steps)
    if form == "visit_order":
        question = "完整访问顺序是什么？"
        distractors = sorted(instance.options.values())
    else:
        checkpoint = steps[2]
        visited = checkpoint["order"]
        queue = checkpoint["queue"]
        prefix = "、".join(visited)
        if form == "next_vertex":
            question = f"已依次访问 {prefix}，并处理了它们的邻点。下一步应访问哪个顶点？"
            distractors = [*queue[1:], *(vertex for vertex in vertices if vertex not in visited), *visited]
        else:
            question = f"访问 {prefix} 并处理完它们的邻点后，队列从队首到队尾是什么？"
            distractors = [
                " → ".join(queue[::-1]), " → ".join([*queue, visited[-1]]),
                " → ".join(queue[1:]) or "空队列", " → ".join([visited[-1], *queue]),
            ]

    options, key = _optionize(answer, distractors, Random(f"{_BFS_EXERCISE['id']}:{form}:{instance.signature}"))
    explanation = "\n\n".join(
        f"访问 {step['active']} 后，队列是 {' → '.join(step['queue']) or '空队列'}。"
        for step in steps[1:]
    )
    content.update(
        question_description=introduction + question,
        question_options=options,
        question_answer=key,
        question_explanation=f"**{answer}**\n\n{explanation}",
        external_exercise={
            "source": _BFS_EXERCISE.copy(),
            "form": form,
            "graph": {"vertices": vertices, "edges": edges},
            "visited": visited,
        },
    )
