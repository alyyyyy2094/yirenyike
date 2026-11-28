"""可视化输入合同：画布/表格/参数表单统一提交语义字段。

坐标、缩放、选中态只属于 `layout`，不进入算法参数。后端只校验语义字段，
再把合法输入转换为 `simulate_example` 的严格参数；不执行模型生成的代码。
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.services.learning_example_algorithms import zero_based_kmp_next

Vertex = Annotated[str, StringConstraints(pattern=r"^[A-Z\u3400-\u9fff]$")]
Weight = Annotated[int, Field(strict=True, ge=1, le=99)]


class VisualBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    layout: dict[str, Any] = Field(default_factory=dict)
    title: str = Field(default="", max_length=120)


class GraphSpec(VisualBase):
    kind: Literal["graph"] = "graph"
    algorithm: Literal["bfs", "dfs", "prim", "topological", "critical_path", "shortest_path"] = "bfs"
    nodes: list[Vertex] = Field(default_factory=list, max_length=6)
    edges: list[tuple[Vertex, Vertex]] = Field(default_factory=list, max_length=12)
    weighted_edges: list[tuple[Vertex, Vertex, Weight]] = Field(default_factory=list, max_length=12)
    directed: bool = False
    start: Vertex | None = None
    target: Vertex | None = None
    path_method: Literal["dijkstra", "floyd", "bfs"] = "dijkstra"

    @model_validator(mode="after")
    def validate_edges(self):
        if self.nodes and len(set(self.nodes)) != len(self.nodes):
            raise ValueError("顶点不能重复")
        edges = self.edges or [(a, b) for a, b, _ in self.weighted_edges]
        for source, target in edges:
            if source == target:
                raise ValueError("边的两端不能是同一个顶点")
            if self.nodes and (source not in self.nodes or target not in self.nodes):
                raise ValueError("边引用了未声明的顶点")
        if self.algorithm in {"prim", "critical_path", "shortest_path"} and not self.weighted_edges:
            raise ValueError("该算法需要带权边")
        if self.algorithm in {"bfs", "dfs", "prim"} and not self.start:
            raise ValueError("该算法需要起点")
        if self.start and self.nodes and self.start not in self.nodes:
            raise ValueError("起点不在顶点集合中")
        if self.target and self.nodes and self.target not in self.nodes:
            raise ValueError("终点不在顶点集合中")
        return self


class TreeSpec(VisualBase):
    kind: Literal["tree"] = "tree"
    algorithm: Literal["tree_inorder", "tree_traversal"] = "tree_traversal"
    root: Vertex
    children: dict[Vertex, dict[str, Vertex | None]] = Field(default_factory=dict, max_length=8)

    @model_validator(mode="after")
    def validate_children(self):
        for node, pair in self.children.items():
            if pair.get("left") is not None and pair["left"] == pair.get("right"):
                raise ValueError("左右孩子不能是同一个节点")
            if node == pair.get("left") or node == pair.get("right"):
                raise ValueError("节点不能以自己为孩子")
        return self


class LinearSpec(VisualBase):
    kind: Literal["linear"] = "linear"
    structure: Literal["stack", "queue", "circular_queue", "linked_list"] = "stack"
    capacity: int | None = Field(default=None, ge=2, le=9)
    operations: list[int | str | None] = Field(default_factory=list, max_length=12)
    values: list[str] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def validate_linear(self):
        if self.structure == "circular_queue":
            if self.capacity is None:
                raise ValueError("循环队列需要容量")
            if not self.operations:
                raise ValueError("循环队列需要操作序列")
        if self.structure in {"stack", "queue"} and not self.operations:
            raise ValueError("栈/队列需要操作序列")
        if self.structure == "linked_list" and not self.values:
            raise ValueError("链表需要节点值")
        return self


class ArraySpec(VisualBase):
    kind: Literal["array"] = "array"
    algorithm: Literal["quick_partition", "binary_search"] = "quick_partition"
    values: list[int] = Field(min_length=2, max_length=12)
    pivot_index: int = Field(default=0, ge=0, le=11)
    partition_scheme: Literal["pit", "swap", "lomuto"] = "pit"
    target: int | None = Field(default=None, ge=-99, le=99)

    @model_validator(mode="after")
    def validate_array(self):
        if self.algorithm == "binary_search":
            if self.target is None:
                raise ValueError("折半查找需要目标值")
            if self.values != sorted(self.values):
                raise ValueError("折半查找要求数组升序")
        if self.algorithm == "quick_partition" and self.pivot_index >= len(self.values):
            raise ValueError("基准下标超出数组范围")
        return self


class WeightSpec(VisualBase):
    kind: Literal["weights"] = "weights"
    weights: list[Weight] = Field(min_length=3, max_length=6)


class StringSpec(VisualBase):
    kind: Literal["string"] = "string"
    text: str = Field(default="", max_length=80)
    pattern: str = Field(default="", max_length=40)
    next_array: list[int] = Field(default_factory=list, max_length=40)

    @model_validator(mode="after")
    def validate_text(self):
        if not self.text and not self.pattern:
            raise ValueError("字符串输入需要 text 或 pattern")
        if self.pattern and not self.text:
            self.text = self.pattern
        return self


VisualSpec = Annotated[
    GraphSpec | TreeSpec | LinearSpec | ArraySpec | WeightSpec | StringSpec,
    Field(discriminator="kind"),
]


class VisualValidationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 保留原始 dict，由 API 用 TypeAdapter 分型；语义错误返回 ok=false 而不是 422。
    spec: dict[str, Any]


class VisualValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    kind: str
    algorithm: str = ""
    arguments: dict[str, Any] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    preview: dict[str, Any] = Field(default_factory=dict)


def _graph_arguments(spec: GraphSpec) -> dict[str, Any]:
    if spec.algorithm == "shortest_path":
        return {
            "algorithm": "shortest_path",
            "weighted_edges": [list(edge) for edge in spec.weighted_edges],
            "start": spec.start,
            "target_vertex": spec.target,
            "path_method": spec.path_method,
            "directed": spec.directed,
            "mode": "demonstrate",
        }
    if spec.algorithm in {"prim", "critical_path"}:
        return {
            "algorithm": spec.algorithm,
            "weighted_edges": [list(edge) for edge in spec.weighted_edges],
            **({"start": spec.start} if spec.start else {}),
            "mode": "demonstrate",
        }
    return {
        "algorithm": spec.algorithm,
        "edges": [list(edge) for edge in spec.edges],
        **({"start": spec.start} if spec.start else {}),
        **({"directed": spec.directed} if spec.algorithm in {"dfs", "topological"} else {}),
        "mode": "demonstrate",
    }


def validate_visual_spec(spec: BaseModel) -> VisualValidationResult:
    """把可视化输入转换为确定性工具参数。"""
    try:
        if isinstance(spec, GraphSpec):
            arguments = _graph_arguments(spec)
            return VisualValidationResult(
                ok=True, kind="graph", algorithm=spec.algorithm, arguments=arguments,
                preview={"nodes": spec.nodes, "edges": spec.edges or spec.weighted_edges},
            )
        if isinstance(spec, TreeSpec):
            children = {
                node: {"left": pair.get("left"), "right": pair.get("right")}
                for node, pair in spec.children.items()
            }
            return VisualValidationResult(
                ok=True, kind="tree", algorithm=spec.algorithm,
                arguments={"algorithm": spec.algorithm, "root": spec.root,
                           "children": children, "mode": "demonstrate"},
                preview={"root": spec.root, "children": children},
            )
        if isinstance(spec, LinearSpec):
            if spec.structure == "linked_list":
                return VisualValidationResult(
                    ok=True, kind="linear", algorithm="linked_list",
                    arguments={"algorithm": "linked_list", "list_values": spec.values, "mode": "demonstrate"},
                    preview={"values": spec.values, "display": " → ".join(spec.values) + " → NULL"},
                )
            if spec.structure == "queue":
                return VisualValidationResult(
                    ok=True, kind="linear", algorithm="queue",
                    arguments={"algorithm": "queue", "operations": spec.operations, "mode": "demonstrate"},
                    preview={"operations": spec.operations},
                )
            if spec.structure == "circular_queue":
                return VisualValidationResult(
                    ok=True, kind="linear", algorithm="circular_queue",
                    arguments={"algorithm": "circular_queue", "capacity": spec.capacity,
                               "operations": spec.operations, "mode": "demonstrate"},
                    preview={"capacity": spec.capacity, "operations": spec.operations},
                )
            return VisualValidationResult(
                ok=True, kind="linear", algorithm="stack",
                arguments={
                    "algorithm": "stack",
                    "stack_operations": ["pop" if item is None else item for item in spec.operations],
                    "mode": "demonstrate",
                },
                preview={"operations": spec.operations},
            )
        if isinstance(spec, ArraySpec):
            arguments = {
                "algorithm": spec.algorithm, "values": spec.values, "mode": "demonstrate",
            }
            if spec.algorithm == "quick_partition":
                arguments.update(pivot_index=spec.pivot_index, partition_scheme=spec.partition_scheme)
            else:
                arguments["target"] = spec.target
            return VisualValidationResult(
                ok=True, kind="array", algorithm=spec.algorithm, arguments=arguments,
                preview={"values": spec.values},
            )
        if isinstance(spec, WeightSpec):
            return VisualValidationResult(
                ok=True, kind="weights", algorithm="huffman",
                arguments={"algorithm": "huffman", "weights": spec.weights, "mode": "demonstrate"},
                preview={"weights": spec.weights},
            )
        if isinstance(spec, StringSpec):
            pattern = spec.pattern or spec.text
            next_array = spec.next_array or zero_based_kmp_next(pattern)
            return VisualValidationResult(
                ok=True, kind="string", algorithm="kmp_next",
                arguments={"algorithm": "kmp_next", "text": spec.text, "pattern": pattern, "mode": "demonstrate"},
                preview={"text": spec.text, "pattern": spec.pattern, "next": next_array},
            )
    except ValueError as exc:
        return VisualValidationResult(ok=False, kind=getattr(spec, "kind", "unknown"),
                                      errors=[str(exc)])
    return VisualValidationResult(ok=False, kind="unknown", errors=["不支持的输入类型"])


def coverage_manifest() -> list[dict[str, Any]]:
    """47 小节/26 方法覆盖审计使用的输入原语清单。"""
    return [
        {"kind": "graph", "label": "节点-边画布", "algorithms": ["bfs", "dfs", "prim", "topological", "critical_path", "shortest_path"]},
        {"kind": "tree", "label": "二叉树画布", "algorithms": ["tree_traversal", "tree_inorder"]},
        {"kind": "linear", "label": "操作卡片与链表画布", "algorithms": ["stack", "queue", "circular_queue", "linked_list"]},
        {"kind": "array", "label": "数组画布", "algorithms": ["quick_partition", "binary_search"]},
        {"kind": "weights", "label": "哈夫曼权值画布", "algorithms": ["huffman"]},
        {"kind": "string", "label": "字符串对齐画布", "algorithms": ["kmp_next"]},
    ]
