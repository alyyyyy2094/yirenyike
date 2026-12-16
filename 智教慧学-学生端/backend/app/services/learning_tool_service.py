"""工作台 MCP 工具：检索公开教材索引，按确定性规则演算。"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.services.learning_external_exercises import exercise_candidates
from app.services.learning_public_resources import public_exercise_collections
from app.services.learning_reference_search import search_references
from app.services.learning_tool_handlers import HANDLERS
from app.services.learning_trace_evidence import TreeChildren


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReferenceInput(ToolInput):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    section_code: Annotated[str, StringConstraints(pattern=r"^\d{1,2}\.\d{1,2}$")] | None = None


class ExerciseInput(ToolInput):
    section_code: Annotated[str, StringConstraints(pattern=r"^\d{1,2}\.\d{1,2}$")]
    method: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] = ""


def find_exercise(args: ExerciseInput) -> dict:
    return {
        "exercises": exercise_candidates(args.section_code, args.method),
        "collections": public_exercise_collections(args.section_code),
    }


Vertex = Annotated[str, StringConstraints(pattern=r"^[A-Z\u3400-\u9fff]$")]
Weight = Annotated[int, Field(strict=True, ge=1, le=99)]


class ExampleInput(ToolInput):
    algorithm: Literal[
        "huffman", "bfs", "circular_queue", "tree_inorder", "tree_traversal",
        "stack", "queue", "linked_list", "sequential_list", "complexity_growth",
        "kmp_next", "quick_partition", "quick_sort", "binary_search", "shortest_path",
        "dfs", "prim", "kruskal", "bst", "topological", "critical_path", "heap_sort", "selection_sort",
        "bubble_sort", "insertion_sort", "merge_sort_full", "radix_sort_full",
        "hash_trace",
        "avl_rotate",
        "doubly_linked",
        "shell_sort",
        "binary_insert",
        "btree_insert",
        "bplus_insert",
        "tree_iterative",
        "bracket_match",
        "expression_eval",
        "number_base_out",
        "number_base_in",
        "sparse_triple",
        "sparse_cross",
        "generalized_list",
        "union_find",
        "multiway_merge",
        "two_way_merge",
        "replacement_selection",
        "loser_tree",
        "huffman_decode",
        "forest_traversal",
        "bfs_shortest",
    ]
    weights: Annotated[list[Weight], Field(min_length=3, max_length=6)] | None = None
    edges: Annotated[list[tuple[Vertex, Vertex]], Field(min_length=1, max_length=12)] | None = None
    neighbor_order: dict[Vertex, list[Vertex]] | None = Field(default=None, max_length=6)
    weighted_edges: Annotated[list[tuple[Vertex, Vertex, Weight]], Field(min_length=1, max_length=12)] | None = None
    start: Vertex | None = None
    target: Annotated[int, Field(strict=True, ge=-99, le=99)] | None = None
    target_vertex: Vertex | None = None
    path_method: Literal["dijkstra", "floyd", "bfs"] = "dijkstra"
    floyd_view: Literal["distance", "matrix"] | None = None
    base: Literal[2, 8, 16] | None = None
    payload: dict | None = None
    directed: bool = True
    capacity: Annotated[int, Field(strict=True, ge=2, le=9)] | None = None
    hash_method: Literal["chain", "quadratic", "double", "rehash"] | None = None
    tree_variant: Literal[
        "preorder", "inorder", "postorder", "levelorder",
        "preorder_iterative", "inorder_iterative", "postorder_iterative", "threaded_inorder",
    ] | None = None
    operations: list[int | str | None] | None = Field(default=None, max_length=12)
    stack_operations: list[str] | None = Field(default=None, max_length=12)
    list_operations: list[str] | None = Field(default=None, max_length=12)
    list_values: list[Annotated[str, StringConstraints(min_length=1, max_length=120)]] | None = Field(
        default=None, min_length=1, max_length=12,
    )
    doubly_operation: Literal["insert_after", "delete"] | None = None
    doubly_target: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None
    doubly_new_value: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None
    text: str | None = Field(default=None, min_length=1, max_length=80)
    pattern: str | None = Field(default=None, min_length=1, max_length=80)
    values: list[Annotated[int, Field(strict=True, ge=-99, le=99)]] | None = Field(default=None, min_length=2, max_length=12)
    pivot_index: Annotated[int, Field(strict=True, ge=0, le=11)] = 0
    partition_scheme: Literal["pit", "swap", "lomuto"] = "pit"
    root: Vertex | None = None
    children: dict[Vertex, TreeChildren] | None = Field(default=None, max_length=8)
    mode: Literal["demonstrate", "practice"] = "demonstrate"
    prediction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None = None
    comparison: Literal["late_marking"] | None = None
    challenge: Literal["next_vertex", "queue_state", "discovery"] | None = None

    @field_validator("operations", mode="before")
    @classmethod
    def normalize_operations(cls, value):
        """接受模型常见的 enqueue:1 / dequeue 写法，统一为整数或 None。"""
        if value is None:
            return None
        if not isinstance(value, list):
            return value
        normalized = []
        for item in value:
            if item is None:
                normalized.append(None)
            elif isinstance(item, int) and not isinstance(item, bool):
                normalized.append(item)
            elif isinstance(item, str):
                text = item.strip().lower()
                if text in {"dequeue", "deque", "out", "null", "none", "出队", "空"}:
                    normalized.append(None)
                else:
                    text = text.removeprefix("enqueue:").removeprefix("enqueue=").removeprefix("in:").removeprefix("in=").strip()
                    try:
                        normalized.append(int(text))
                    except ValueError as exc:
                        raise ValueError("operations 只接受正整数或 dequeue/null") from exc
            else:
                normalized.append(item)
        return normalized

    @field_validator("stack_operations", mode="before")
    @classmethod
    def normalize_stack_operations(cls, value):
        """兼容 push A / push:A / 入栈 A 与 pop / 出栈。"""
        if value is None:
            return None
        if not isinstance(value, list):
            return value
        normalized = []
        for item in value:
            if isinstance(item, int) and not isinstance(item, bool):
                normalized.append(f"push:{item}")
                continue
            if not isinstance(item, str):
                normalized.append(item)
                continue
            text = item.strip().replace("：", ":").lower()
            if text in {"pop", "出栈", "退栈"}:
                normalized.append("pop")
            elif text.startswith(("push", "入栈")):
                label = text.removeprefix("push").removeprefix("入栈").lstrip(": =").strip()
                normalized.append(f"push:{label.upper()}" if label else "push:")
            else:
                normalized.append(item)
        return normalized


def find_reference(args: ReferenceInput) -> dict:
    return search_references(args.query, args.section_code or "")


def simulate_example(args: ExampleInput) -> dict:
    """校验公共字段后按算法族分发给处理器，保持原有返回结构。"""
    if args.neighbor_order is not None and args.algorithm != "bfs":
        raise ValueError("邻接点次序仅用于 BFS。")
    if args.prediction is not None and args.mode != "practice":
        raise ValueError("请先进入自测，再提交答案。")
    if args.comparison and (args.algorithm != "bfs" or args.mode != "demonstrate"):
        raise ValueError("延迟标记只用于 BFS 对照演示。")
    if args.challenge and (args.algorithm != "bfs" or args.mode != "practice"):
        raise ValueError("这类题只用于 BFS 自测。")
    for handler in HANDLERS:
        result = handler(args)
        if result is not None:
            return result
    raise ValueError("未知演算算法。")


TOOLS = {
    "find_reference": ("在数据结构公开资料目录中按主题与小节检索原站入口。", ReferenceInput, find_reference),
    "find_exercise": ("按小节和方法查找已核对来源的外部练习题型。", ExerciseInput, find_exercise),
    "simulate_example": ("分步演算图、树、栈、队列、链表、数组、哈夫曼和 KMP 匹配。", ExampleInput, simulate_example),
}
