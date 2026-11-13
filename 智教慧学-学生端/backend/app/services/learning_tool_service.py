"""工作台 MCP 工具：检索公开教材索引，按确定性规则演算。"""
import re
import unicodedata
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.services.learning_example_algorithms import bfs_trace, huffman_trace
from app.services.learning_reference_search import search_references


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


def find_reference(args: ReferenceInput) -> dict:
    return search_references(args.query)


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
