"""全章节通用学习任务的能力描述注册表（Phase 1 只读）。

这里只登记已审核的“知识点 + 可观察动作 + 方法限制 + 练习筛选 + 验证规则”；
它不是固定 TOPICS，不直接创建任务、不写资源、不调用模型。新增能力必须走审核，
不能按名字临时猜测，也不能为单个样例手写题包。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Capability:
    """一条可复用的能力描述；规则族可在 Phase 3 接入 verification_rule。"""

    capability_id: str
    version: str
    node_names: tuple[str, ...]
    section_names: tuple[str, ...]
    action: str
    method: str
    action_keywords: tuple[str, ...]
    method_keywords: tuple[str, ...]
    wrong_action_keywords: tuple[str, ...] = ()
    near_miss_keywords: tuple[str, ...] = ()
    practice_node_names: tuple[str, ...] = ()
    practice_keywords: tuple[str, ...] = ()
    practice_exclude_keywords: tuple[str, ...] = ()
    verification_rule: str | None = None
    method_required: bool = False
    reviewed: bool = True


CAPABILITIES: tuple[Capability, ...] = (
    Capability(
        capability_id="queue.circular_counter",
        version="v1",
        node_names=("循环队列",),
        section_names=("3.3 队列的定义与实现",),
        action="推演入队/出队后的计数、队头与队尾",
        method="用 count/size 记录元素个数的计数器方案",
        action_keywords=("入队", "出队", "计数", "队头", "队尾", "元素个数", "推演", "状态"),
        method_keywords=("计数器", "count", "size", "记录元素个数", "单独计数"),
        wrong_action_keywords=("顺序队列", "链队列", "优先队列"),
        near_miss_keywords=("留空一格", "牺牲一个", "牺牲单元", "假溢出", "假上溢", "队满条件"),
        practice_node_names=("循环队列",),
        practice_keywords=("元素个数", "计数器", "count", "size"),
        practice_exclude_keywords=("牺牲一个", "牺牲单元", "留空一格", "假溢出", "假上溢", "队满条件"),
        verification_rule="queue.circular_counter.v1",
        method_required=True,
    ),
    Capability(
        capability_id="tree.huffman_wpl",
        version="v1",
        node_names=("哈夫曼树",),
        section_names=("5.6 哈夫曼树与哈夫曼编码",),
        action="计算哈夫曼树的带权路径长度 WPL",
        method="按哈夫曼合并过程复算 WPL",
        action_keywords=("WPL", "带权路径长度", "加权路径长度", "权值"),
        method_keywords=("哈夫曼算法", "合并"),
        wrong_action_keywords=("哈夫曼编码", "前缀码", "总结点数"),
        near_miss_keywords=("哈夫曼编码", "前缀码", "总结点数"),
        practice_node_names=("哈夫曼树",),
        practice_keywords=("WPL", "带权路径长度", "加权路径长度"),
        practice_exclude_keywords=("总结点数",),
        verification_rule="tree.huffman_wpl.v1",
        method_required=False,
    ),
    Capability(
        capability_id="search.binary_exit",
        version="v1",
        node_names=("折半查找",),
        section_names=("7.2 线性表上的查找",),
        action="判断折半查找失败时 low/high 的退出边界",
        method="闭区间 low<=high 循环，退出时 low>high",
        action_keywords=("失败", "退出", "边界", "low", "high", "查找不到", "不存在"),
        method_keywords=("闭区间", "low<=high", "low <= high", "二分"),
        wrong_action_keywords=("插入排序", "折半插入", "成功", "平均查找长度"),
        near_miss_keywords=("顺序查找", "成功", "平均查找长度", "折半插入", "插入排序"),
        practice_node_names=("折半查找",),
        practice_keywords=("失败", "退出", "边界", "low", "high", "查找不到", "不存在"),
        practice_exclude_keywords=("成功", "平均查找长度", "插入排序", "折半插入"),
        verification_rule="search.binary_exit.v1",
        method_required=False,
    ),
)

CAPABILITY_BY_ID = {item.capability_id: item for item in CAPABILITIES}
CAPABILITY_BY_NODE = {name: item for item in CAPABILITIES for name in item.node_names}


def capability_for_node(node_name: str | None) -> Capability | None:
    """按图谱节点名取能力；同名只允许一条审核描述。"""
    if not node_name:
        return None
    return CAPABILITY_BY_NODE.get(node_name)


def capability_for_id(capability_id: str | None) -> Capability | None:
    if not capability_id:
        return None
    return CAPABILITY_BY_ID.get(capability_id)


def descriptors_for_text(text: str) -> list[Capability]:
    """按节点名在文本中出现的位置召回能力；只做确定性匹配，不问模型。"""
    lowered = (text or "").lower()
    return [
        item for item in CAPABILITIES
        if any(name in lowered for name in item.node_names)
    ]


def practice_match(text: str | None, capability: Capability | None) -> bool:
    """题目文本是否符合该能力的练习口径；近邻方法优先排除。"""
    if not text:
        return False
    lowered = text.lower()
    if capability is not None:
        if any(word.lower() in lowered for word in capability.practice_exclude_keywords):
            return False
        if capability.practice_keywords:
            return any(word.lower() in lowered for word in capability.practice_keywords)
    return True
