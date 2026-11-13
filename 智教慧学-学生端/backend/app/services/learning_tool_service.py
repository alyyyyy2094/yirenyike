"""工作台 MCP 工具：检索公开教材索引，按确定性规则演算。"""
import re
import unicodedata
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.services.learning_example_algorithms import bfs_trace, huffman_trace


# 只索引章节元数据与自写导读，避免复制网页正文或将学生问题发送给站外。
REFERENCES = (
    ("哈夫曼编码树", "Huffman Coding Trees",
     "https://opendsa.org/OpenDSA/Books/CS3/html/Huffman.html",
     "从合并最小权值开始，分步演示如何建树、给边标 0/1、读编码和解码。",
     ("哈夫曼", "霍夫曼", "huffman", "前缀编码", "前缀码", "解码", "huffman tree", "建树")),
    ("哈夫曼编码的最优性", "Proof of Optimality for Huffman Coding",
     "https://opendsa.org/OpenDSA/Books/CS3/html/HuffProof.html",
     "适合在会建树后阅读：为什么可以让最小的两个权值成为兄弟节点，以及如何逐层归约。",
     ("最小", "最优", "贪心", "带权路径", "wpl", "optimality")),
    ("图的遍历", "Graph Traversals",
     "https://opendsa.org/OpenDSA/Books/Catalog/html/GraphTraversal.html",
     "定位到 Breadth-First Search，结合动画观察先入队的顶点先被访问，并对照深度优先遍历。",
     ("图的遍历", "图遍历", "bfs", "广度优先", "宽度优先", "breadth first search",
      "深度优先", "dfs", "入队", "出队")),
    ("图的基本概念", "Graphs Chapter Introduction",
     "https://opendsa.org/OpenDSA/Books/CS3/html/GraphIntro.html",
     "回顾顶点、边、有向图和无向图，再进入遍历算法。",
     ("无向图", "有向图", "邻接", "顶点", "graph")),
)


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReferenceInput(ToolInput):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


Vertex = Annotated[str, StringConstraints(pattern=r"^[A-Z]$")]
Weight = Annotated[int, Field(strict=True, ge=1, le=99)]


class ExampleInput(ToolInput):
    algorithm: Literal["huffman", "bfs"]
    weights: Annotated[list[Weight], Field(min_length=3, max_length=6)] | None = None
    edges: Annotated[list[tuple[Vertex, Vertex]], Field(min_length=1, max_length=12)] | None = None
    start: Vertex | None = None
    mode: Literal["demonstrate", "practice"] = "demonstrate"
    prediction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None = None


def _keyword(text: str) -> str:
    return re.sub(r"[^a-z0-9\u3400-\u9fff]+", "", unicodedata.normalize("NFKC", text).casefold())


def find_reference(args: ReferenceInput) -> dict:
    query = _keyword(args.query)
    scores = [sum(len(word) for term in row[4] if (word := _keyword(term)) in query) for row in REFERENCES]
    # 最优性是哈夫曼的进阶资料；只有用户同时问到该主题才召回。
    if not scores[0]:
        scores[1] = 0
    elif scores[1] and "为什么" in query:
        scores[1] += 3
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    return {"sources": [{"title": title, "original_title": original, "url": url,
                         "guide": guide, "publisher": "OpenDSA · Virginia Tech", "language": "英文"}
                        for i in order[:3] if scores[i]
                        for title, original, url, guide, _ in [REFERENCES[i]]]}


def simulate_example(args: ExampleInput) -> dict:
    if args.prediction is not None and args.mode != "practice":
        raise ValueError("请先进入自测，再提交答案。")
    if args.algorithm == "huffman":
        if args.edges is not None or args.start is not None or args.weights is None:
            raise ValueError("哈夫曼演算需要 3 到 6 个正整数权值。")
        codes, steps = huffman_trace(args.weights)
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
        order, steps = bfs_trace(edges, args.start)
        question, expected = f"从 {args.start} 出发，访问顺序是什么？", "".join(order)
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
    return {**base, "steps": steps}


TOOLS = {
    "find_reference": ("在数据结构课程的公开 OpenDSA 索引中检索章节。", ReferenceInput, find_reference),
    "simulate_example": ("演算哈夫曼树或无向图的 BFS，提供分步图与自测。", ExampleInput, simulate_example),
}
