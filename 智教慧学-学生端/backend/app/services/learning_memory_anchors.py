"""检查点级学习记忆锚点注册表。

`detail_key` 是稳定的机器键，不接受自由文本；新增键必须版本化，旧键保留映射。
本模块只定义锚点和映射，不读写数据库，也不把记忆节点当掌握度或教材证据。
"""
from __future__ import annotations

from dataclasses import dataclass

REGISTRY_VERSION = "2026-11-30.v1"

PILOT_METHODS = ("bfs", "quick_partition", "circular_queue", "kmp_next")

_METHOD_ALIASES = {
    "kmp": "kmp_next",
    "queue": "circular_queue",
    "quick": "quick_partition",
    "quicksort": "quick_partition",
}

METHOD_LABELS = {
    "bfs": "BFS",
    "quick_partition": "快速排序",
    "circular_queue": "循环队列",
    "kmp_next": "KMP",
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


ANCHORS: tuple[MemoryAnchorSpec, ...] = (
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
)

ANCHOR_BY_KEY: dict[str, MemoryAnchorSpec] = {item.detail_key: item for item in ANCHORS}

# 确定性检查点/题型键到记忆检查点的映射；未列出的键不自动写入。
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
    ("kmp_next", "offset"): "kmp.fallback",
    ("kmp_next", "fallback"): "kmp.fallback",
}


def normalize_method(method: str | None) -> str | None:
    value = str(method or "").strip().lower()
    if not value:
        return None
    return _METHOD_ALIASES.get(value, value)


def method_label(method: str | None) -> str:
    return METHOD_LABELS.get(normalize_method(method) or "", str(method or "未登记方法"))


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
    return _SKILL_TO_KEY.get((canonical, key))


def detail_key_for_content(
    content: dict | None, *, method: str | None = None, independent: bool = False,
) -> str | None:
    """从确定性题面推断检查点键；只使用已登记映射，不临时造自由文本。"""
    content = content or {}
    canonical = normalize_method(method)
    verification = content.get("quick_partition_verification") or {}
    if canonical == "quick_partition" and verification:
        form = str(verification.get("form") or "")
        if form == "bounds":
            return "quick_partition.equal_stop"
        if form == "partition":
            return "quick_partition.full_trace"
    skill = content.get("checkpoint_skill")
    if canonical and skill and (key := detail_key_for_skill(canonical, skill)):
        return key
    exercise = content.get("external_exercise") or {}
    form = str(exercise.get("form") or "")
    if canonical == "bfs" and form in ("queue_state", "visit_order"):
        return detail_key_for_skill("bfs", form)
    instance = (content.get("source") or {}).get("instance") or {}
    ask = instance.get("ask")
    if canonical and ask and (key := detail_key_for_skill(canonical, str(ask))):
        return key
    # 独立验证没有细分检查点字段时，按方法给一个默认检查点；练习默认不写。
    if independent:
        return {
            "quick_partition": "quick_partition.full_trace",
            "bfs": "bfs.queue_state",
            "circular_queue": "circular_queue.full_empty",
            "kmp_next": "kmp.next_array",
        }.get(canonical or "")
    return None


def public_registry() -> dict:
    return {
        "version": REGISTRY_VERSION,
        "note": "检查点键由后端注册表维护；记忆节点是学生个人教学记忆，不是掌握度或教材证据。",
        "items": [item.public() for item in ANCHORS],
    }
