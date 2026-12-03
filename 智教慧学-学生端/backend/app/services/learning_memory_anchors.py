"""检查点级学习记忆锚点注册表。

`detail_key` 是稳定的机器键，不接受自由文本；新增键必须版本化，旧键保留映射。
本模块只定义锚点和映射，不读写数据库，也不把记忆节点当掌握度或教材证据。

注册表分两层：
- 细粒度检查点：BFS、快排、循环队列、KMP、线性探测、Prim、Floyd、树遍历和排序；
- 方法级结果：其余已登记验证方法的稳定结果锚点，避免为每个实例动态造键。
"""
from __future__ import annotations

from dataclasses import dataclass

from app.services.learning_methods.registry import METHOD_CAPABILITIES, METHOD_NAMES

REGISTRY_VERSION = "2026-12-01.v2"

# 保留旧名：最初四个试点方法；完整注册方法见 REGISTERED_METHODS。
PILOT_METHODS = ("bfs", "quick_partition", "circular_queue", "kmp_next")

_METHOD_ALIASES = {
    "kmp": "kmp_next",
    "queue": "circular_queue",
    "quick": "quick_partition",
    "quicksort": "quick_partition",
    "linear_probe": "hash_probe",
}

_EXTRA_METHOD_LABELS = {
    "bfs": "BFS",
    "circular_queue": "循环队列",
    "kmp_next": "KMP",
    "hash_probe": "线性探测",
    "forest_traversal": "森林遍历",
    "bfs_shortest_path": "BFS 最短路",
}

METHOD_LABELS = {**METHOD_NAMES, **_EXTRA_METHOD_LABELS}

_EXTRA_SECTION_CODES = {
    "bfs": "6.3",
    "bfs_shortest_path": "6.5",
    "circular_queue": "3.3",
    "kmp_next": "4.1",
    "hash_probe": "7.4",
    "forest_traversal": "5.5",
}


@dataclass(frozen=True)
class MemoryAnchorSpec:
    detail_key: str
    label: str
    method: str
    section_code: str
    micro_topic_id: str = ""
    description: str = ""

    def public(self) -> dict:
        return {
            "detail_key": self.detail_key,
            "label": self.label,
            "method": self.method,
            "section_code": self.section_code,
            "micro_topic_id": self.micro_topic_id,
            "description": self.description,
        }


# 细粒度检查点：一个键对应一个可独立验证、也能独立纠正的教学断言。
_DETAILED_ANCHORS: tuple[MemoryAnchorSpec, ...] = (
    MemoryAnchorSpec(
        "bfs.enqueue_mark", "BFS 入队标记", "bfs", "6.3", "bfs.discovery",
        "区分“已发现”和“已出队”，避免同一顶点重复入队。",
    ),
    MemoryAnchorSpec(
        "bfs.queue_state", "BFS 队列状态", "bfs", "6.3", "",
        "核对指定顶点处理后的队列内容与队首到队尾顺序。",
    ),
    MemoryAnchorSpec(
        "bfs.visit_order", "BFS 完整访问顺序", "bfs", "6.3", "",
        "核对从起点出发的完整访问序列。",
    ),
    MemoryAnchorSpec(
        "bfs.shortest_path", "BFS 无权图最短路", "bfs_shortest_path", "6.5", "",
        "核对首次发现的前驱链、路径和边数，不把访问序列当最短路。",
    ),
    MemoryAnchorSpec(
        "quick_partition.full_trace", "快排完整划分推演", "quick_partition", "8.3",
        "quick_partition.equal", "核对首次划分的扫描停位、写回值和枢轴归位。",
    ),
    MemoryAnchorSpec(
        "quick_partition.pivot_index", "快排枢轴归位下标", "quick_partition", "8.3", "",
        "只核对枢轴最终归位的下标。",
    ),
    MemoryAnchorSpec(
        "quick_partition.equal_stop", "快排相等元素停位", "quick_partition", "8.3",
        "quick_partition.equal", "核对相等元素在扫描时是否应继续移动。",
    ),
    MemoryAnchorSpec(
        "circular_queue.full_empty", "循环队列判空判满", "circular_queue", "3.3",
        "queue.circular_wrap", "核对预留空位或计数器口径下的空满判断。",
    ),
    MemoryAnchorSpec(
        "circular_queue.pointer_wrap", "循环队列指针回绕", "circular_queue", "3.3",
        "queue.circular_wrap", "核对 front/rear 在表尾后的取模回绕。",
    ),
    MemoryAnchorSpec(
        "circular_queue.count", "循环队列计数", "circular_queue", "3.3",
        "queue.circular_wrap", "核对成功入队/出队后的 count 变化。",
    ),
    MemoryAnchorSpec(
        "kmp.next_array", "KMP next 数组", "kmp_next", "4.1", "kmp.next",
        "按教材口径推导 next 数组，包括 0/1 起始下标约定。",
    ),
    MemoryAnchorSpec(
        "kmp.fallback", "KMP 失配跳转", "kmp_next", "4.1", "kmp.next",
        "核对失配后沿 next 继续跳转的位置。",
    ),
    MemoryAnchorSpec(
        "hash_probe.probe_index", "线性探测存储下标", "hash_probe", "7.4", "",
        "核对冲突后按 (当前下标 + 1) mod 表长 继续探查的最终下标。",
    ),
    MemoryAnchorSpec(
        "hash_probe.collisions", "线性探测冲突次数", "hash_probe", "7.4", "",
        "只统计探测到已占用位置的次数，找到空位的那次不计。",
    ),
    MemoryAnchorSpec(
        "prim.selected_edges", "Prim 选边顺序", "prim", "6.4", "",
        "核对连接已选集合与未选集合的最小边顺序。",
    ),
    MemoryAnchorSpec(
        "prim.total_weight", "Prim 最小生成树总权值", "prim", "6.4", "",
        "核对最终选入的 n-1 条边权值之和。",
    ),
    MemoryAnchorSpec(
        "prim.prefix_total", "Prim 前 k 条选边累计权值", "prim", "6.4", "",
        "只核对前 k 条已选边的累计权值，不提前加入后面的边。",
    ),
    MemoryAnchorSpec(
        "floyd.distance_matrix", "Floyd 距离矩阵", "floyd", "6.5", "",
        "核对逐轮松弛后的距离矩阵或指定矩阵格。",
    ),
    MemoryAnchorSpec(
        "floyd_each.round_matrix", "Floyd 逐轮矩阵", "floyd_each", "6.5", "",
        "核对每一轮只经一个中间顶点后的矩阵变化。",
    ),
    MemoryAnchorSpec(
        "preorder.visit_order", "先序遍历序列", "preorder", "5.3", "",
        "按根左右核对完整序列或指定位置的结点。",
    ),
    MemoryAnchorSpec(
        "inorder.visit_order", "中序遍历序列", "inorder", "5.3", "",
        "按左根右核对完整序列或指定位置的结点。",
    ),
    MemoryAnchorSpec(
        "postorder.visit_order", "后序遍历序列", "postorder", "5.3", "",
        "按左右根核对完整序列或指定位置的结点。",
    ),
    MemoryAnchorSpec(
        "levelorder.visit_order", "层次遍历序列", "levelorder", "5.3", "",
        "按层从左到右核对完整序列或指定位置的结点。",
    ),
    MemoryAnchorSpec(
        "shell_sort.pass_sequence", "希尔排序当前增量结果", "shell_sort", "8.2", "",
        "按当前增量分组做插入排序后的序列。",
    ),
    MemoryAnchorSpec(
        "binary_insert.pass_sequence", "折半插入排序当前趟结果", "binary_insert", "8.2", "",
        "核对当前元素插入已排序部分后的序列。",
    ),
    MemoryAnchorSpec(
        "heap_sort.pass_sequence", "堆排序当前趟结果", "heap_sort", "8.4", "",
        "核对建堆或交换堆顶后的剩余堆序列。",
    ),
    MemoryAnchorSpec(
        "merge_sort_full.pass_sequence", "归并排序当前趟结果", "merge_sort_full", "8.5", "",
        "核对二路归并每一趟合并后的序列。",
    ),
    MemoryAnchorSpec(
        "radix_sort_full.pass_sequence", "基数排序当前趟结果", "radix_sort_full", "8.6", "",
        "核对按当前位分配再收集后的序列。",
    ),
)


def _section_code(method: str) -> str:
    if method in _EXTRA_SECTION_CODES:
        return _EXTRA_SECTION_CODES[method]
    capability = METHOD_CAPABILITIES.get(method) or ""
    if capability == "tree.huffman_wpl":
        return "5.6"
    if capability.startswith("section."):
        return capability.removeprefix("section.")
    return ""


def _method_anchor(method: str) -> MemoryAnchorSpec:
    label = METHOD_LABELS.get(method, method)
    return MemoryAnchorSpec(
        f"{method}.result",
        f"{label}结果",
        method,
        _section_code(method),
        "",
        f"核对{label}的确定性结果；不记录单题答案。",
    )


_DETAILED_METHODS = {spec.method for spec in _DETAILED_ANCHORS}
_EXTRA_METHODS = tuple(
    method for method in (*METHOD_CAPABILITIES, "forest_traversal")
    if method not in _DETAILED_METHODS and method not in {"dfs", "dijkstra"}
)
_EXTRA_ANCHORS = tuple(_method_anchor(method) for method in _EXTRA_METHODS)

ANCHORS: tuple[MemoryAnchorSpec, ...] = (*_DETAILED_ANCHORS, *_EXTRA_ANCHORS)
ANCHOR_BY_KEY: dict[str, MemoryAnchorSpec] = {item.detail_key: item for item in ANCHORS}
REGISTERED_METHODS: tuple[str, ...] = tuple(dict.fromkeys(item.method for item in ANCHORS))

# 方法默认键：独立验证通过或无法细分时写入的稳定坐标。
_DEFAULT_BY_METHOD: dict[str, str] = {
    "bfs": "bfs.queue_state",
    "bfs_shortest_path": "bfs.shortest_path",
    "quick_partition": "quick_partition.full_trace",
    "circular_queue": "circular_queue.full_empty",
    "kmp_next": "kmp.next_array",
    "hash_probe": "hash_probe.probe_index",
    "prim": "prim.selected_edges",
    "floyd": "floyd.distance_matrix",
    "floyd_each": "floyd_each.round_matrix",
    "preorder": "preorder.visit_order",
    "inorder": "inorder.visit_order",
    "postorder": "postorder.visit_order",
    "levelorder": "levelorder.visit_order",
    "shell_sort": "shell_sort.pass_sequence",
    "binary_insert": "binary_insert.pass_sequence",
    "heap_sort": "heap_sort.pass_sequence",
    "merge_sort_full": "merge_sort_full.pass_sequence",
    "radix_sort_full": "radix_sort_full.pass_sequence",
}
_DEFAULT_BY_METHOD.update({
    method: f"{method}.result" for method in _EXTRA_METHODS
})

# 确定性检查点/题型键到记忆检查点的映射；未列出的键按方法默认键回落。
_SKILL_TO_KEY: dict[tuple[str, str], str] = {
    ("bfs", "queue"): "bfs.queue_state",
    ("bfs", "queue_state"): "bfs.queue_state",
    ("bfs", "next_vertex"): "bfs.queue_state",
    ("bfs", "discovery"): "bfs.enqueue_mark",
    ("bfs", "enqueue_mark"): "bfs.enqueue_mark",
    ("bfs", "visit_order"): "bfs.visit_order",
    ("quick_partition", "high_stop"): "quick_partition.full_trace",
    ("quick_partition", "left_fill"): "quick_partition.full_trace",
    ("quick_partition", "pivot_index"): "quick_partition.pivot_index",
    ("quick_partition", "equal_stop"): "quick_partition.equal_stop",
    ("circular_queue", "front"): "circular_queue.pointer_wrap",
    ("circular_queue", "rear"): "circular_queue.pointer_wrap",
    ("circular_queue", "count"): "circular_queue.count",
    ("circular_queue", "full_empty"): "circular_queue.full_empty",
    ("kmp_next", "next"): "kmp.next_array",
    ("kmp_next", "next_array"): "kmp.next_array",
    ("kmp_next", "border"): "kmp.next_array",
    ("kmp_next", "offset"): "kmp.next_array",
    ("kmp_next", "fallback"): "kmp.fallback",
    ("hash_probe", "probe"): "hash_probe.probe_index",
    ("hash_probe", "wrap"): "hash_probe.probe_index",
    ("hash_probe", "index"): "hash_probe.probe_index",
    ("hash_probe", "collisions"): "hash_probe.collisions",
    ("prim", "prefix"): "prim.prefix_total",
    ("prim", "total"): "prim.total_weight",
}

_TREE_METHODS = {"preorder", "inorder", "postorder", "levelorder",
                 "inorder_iterative", "preorder_iterative", "postorder_iterative",
                 "threaded_inorder"}
_SEQUENCE_METHODS = {"shell_sort", "binary_insert", "heap_sort", "merge_sort_full",
                     "radix_sort_full"}
_RULE_METHODS = {
    "section.4.1.v1": "kmp_next",
    "section.7.4.v1": "hash_probe",
    "queue.circular_counter.v1": "circular_queue",
    "tree.forest.traversal.v1": "forest_traversal",
    "graph.bfs.unweighted_shortest_path.v1": "bfs_shortest_path",
}


def normalize_method(method: str | None) -> str | None:
    value = str(method or "").strip().lower()
    if not value:
        return None
    return _METHOD_ALIASES.get(value, value)


def method_label(method: str | None) -> str:
    return METHOD_LABELS.get(normalize_method(method) or "", str(method or "未登记方法"))


def _instance_method(content: dict | None) -> str | None:
    instance = ((content or {}).get("source") or {}).get("instance") or {}
    return normalize_method(instance.get("method"))


def resolve_memory_method(content: dict | None, method: str | None = None) -> str | None:
    """把题面/规划中的方法族解析成注册表里的具体方法键。"""
    canonical = normalize_method(method)
    if canonical in REGISTERED_METHODS and canonical not in {"tree_order", "sequence"}:
        return canonical
    instance = _instance_method(content)
    if instance in REGISTERED_METHODS:
        return instance
    rule_id = str(((content or {}).get("source") or {}).get("rule_id") or "")
    if rule_id in _RULE_METHODS:
        return _RULE_METHODS[rule_id]
    if rule_id.startswith("section.5.3"):
        return instance if instance in _TREE_METHODS else None
    if rule_id.startswith("section.8."):
        return instance if instance in _SEQUENCE_METHODS else None
    if rule_id.startswith("section.6.5.floyd_each"):
        return "floyd_each"
    if rule_id.startswith("section.6.5.floyd"):
        return "floyd"
    if rule_id.startswith("section.6.4.prim"):
        return "prim"
    if rule_id.startswith("section.7.4") and instance:
        return instance
    return None


def default_detail_key(method: str | None) -> str | None:
    canonical = normalize_method(method)
    if not canonical:
        return None
    key = _DEFAULT_BY_METHOD.get(canonical)
    return key if key in ANCHOR_BY_KEY else None


def get_anchor(detail_key: str | None, method: str | None = None) -> MemoryAnchorSpec | None:
    if not detail_key:
        return None
    spec = ANCHOR_BY_KEY.get(str(detail_key).strip())
    if spec is None:
        return None
    if method and spec.method != normalize_method(method):
        return None
    return spec


def detail_key_for_skill(method: str | None, skill: str | None) -> str | None:
    canonical = normalize_method(method)
    key = str(skill or "").strip()
    if not canonical or not key:
        return None
    exact = _SKILL_TO_KEY.get((canonical, key))
    if exact:
        return exact
    if canonical in _TREE_METHODS:
        return f"{canonical}.visit_order" if canonical in ANCHOR_BY_KEY else default_detail_key(canonical)
    if canonical in _SEQUENCE_METHODS:
        return default_detail_key(canonical)
    if canonical == "floyd":
        return "floyd.distance_matrix" if key.startswith(("cell", "matrix")) else default_detail_key(canonical)
    if canonical == "floyd_each":
        return "floyd_each.round_matrix"
    if canonical == "prim":
        if key.startswith("edge"):
            return "prim.selected_edges"
        if key == "total":
            return "prim.total_weight"
        if key == "prefix":
            return "prim.prefix_total"
    if canonical == "hash_probe":
        return "hash_probe.collisions" if key == "collisions" else "hash_probe.probe_index"
    if canonical == "bfs":
        return "bfs.queue_state"
    if canonical == "circular_queue":
        return "circular_queue.full_empty"
    if canonical == "kmp_next":
        return "kmp.next_array"
    return default_detail_key(canonical)


def detail_key_for_content(
    content: dict | None, *, method: str | None = None, independent: bool = False,
) -> str | None:
    """从确定性题面推断检查点键；只使用已登记映射，不临时造自由文本。"""
    content = content or {}
    canonical = resolve_memory_method(content, method)
    if not canonical:
        return None
    verification = content.get("quick_partition_verification") or {}
    if canonical == "quick_partition" and verification:
        form = str(verification.get("form") or "")
        if form == "bounds":
            return "quick_partition.equal_stop"
        if form == "partition":
            return "quick_partition.full_trace"
    skill = content.get("checkpoint_skill")
    if skill and (key := detail_key_for_skill(canonical, skill)):
        return key
    exercise = content.get("external_exercise") or {}
    form = str(exercise.get("form") or "")
    if canonical == "bfs" and form in ("queue_state", "visit_order", "next_vertex"):
        return detail_key_for_skill("bfs", form)
    instance = (content.get("source") or {}).get("instance") or {}
    ask = instance.get("ask")
    if ask and (key := detail_key_for_skill(canonical, str(ask))):
        return key
    # 独立验证没有细分检查点字段时，按方法给一个默认检查点；练习默认不写。
    if independent:
        return default_detail_key(canonical)
    return None


def public_registry() -> dict:
    return {
        "version": REGISTRY_VERSION,
        "note": "检查点键由后端注册表维护；记忆节点是学生个人教学记忆，不是掌握度或教材证据。",
        "items": [item.public() for item in ANCHORS],
    }
