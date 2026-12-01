"""微知识点试点目录：只登记有教材和验证规则的细目标，不创建任务。"""
from __future__ import annotations

from dataclasses import dataclass

from app.schemas.learning_agent_contracts import Anchor
from app.services.learning_verification_rules import (
    has_verification_rule,
    method_rule_id,
    rule_meta,
)


@dataclass(frozen=True)
class MicroTopic:
    id: str
    label: str
    section_code: str
    section_name: str
    capability_id: str
    method: str
    description: str
    misconceptions: tuple[dict[str, str], ...] = ()

    @property
    def verification_rule(self) -> str | None:
        rule = method_rule_id(self.capability_id, self.method)
        if rule:
            return rule
        # 队列/KMP 使用微知识点方法别名，不在 METHOD_CAPABILITIES 里；
        # 只要能力本身登记了验证规则，就允许落到能力级规则。
        if has_verification_rule(self.capability_id):
            try:
                return rule_meta(self.capability_id)[0]
            except KeyError:
                return None
        return None

    @property
    def can_verify(self) -> bool:
        return bool(self.verification_rule)

    def public(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "section_code": self.section_code,
            "section_name": self.section_name,
            "capability_id": self.capability_id,
            "method": self.method,
            "description": self.description,
            "misconceptions": list(self.misconceptions),
            "can_teach": True,
            "can_verify": self.can_verify,
            "verification_rule": self.verification_rule,
        }

    def to_anchor(self, section_uid: str, section_name: str | None = None) -> Anchor:
        return Anchor(
            anchor_id=f"anchor:micro:{self.id.replace('.', '_')}",
            level="micro_topic",
            label=self.label,
            section_uid=section_uid,
            section_name=section_name or self.section_name,
            method=self.method,
            micro_topic_id=self.id,
            can_teach=True,
            can_verify=self.can_verify,
            resource_refs=[f"section:{section_uid}"],
            verification_rule=self.verification_rule,
            question_tags=[self.method],
            confidence="medium",
            source="micro_topic_pilot",
        )


MICRO_TOPICS: tuple[MicroTopic, ...] = (
    MicroTopic(
        id="bfs.discovery",
        label="BFS 入队标记",
        section_code="6.3",
        section_name="6.3 图的遍历",
        capability_id="section.6.3",
        method="bfs",
        description="区分“已发现”和“已出队”，避免同一顶点重复入队。",
        misconceptions=(
            {"id": "bfs.mark_on_dequeue", "claim": "把“出队”当成标记时机，导致同一顶点重复入队"},
            {"id": "bfs.mark_on_visit", "claim": "把“访问”与“发现”混为一谈，漏掉入队标记"},
        ),
    ),
    MicroTopic(
        id="queue.circular_wrap",
        label="循环队列指针回绕",
        section_code="3.3",
        section_name="3.3 循环队列",
        capability_id="queue.circular_counter",
        method="circular_queue",
        description="判断 front/rear/count 在入队、出队和回绕时如何变化。",
        misconceptions=(
            {"id": "queue.rear_plus_one", "claim": "只把 rear 加一，忘记对容量取模"},
            {"id": "queue.count_ignored", "claim": "只看 front/rear，不维护 count，空满判断混淆"},
        ),
    ),
    MicroTopic(
        id="quick_partition.equal",
        label="快排相等元素停位",
        section_code="8.3",
        section_name="8.3 快速排序",
        capability_id="section.8.3",
        method="quick_partition",
        description="用挖坑法或 Lomuto 划分时，相等元素应停在哪一侧。",
        misconceptions=(
            {"id": "quick.equal_stops_wrong_side", "claim": "相等元素停错一侧，导致划分区间与枢轴位置不一致"},
            {"id": "quick.pivot_moved", "claim": "把枢轴当成普通元素交换，忘记最后归位"},
        ),
    ),
    MicroTopic(
        id="kmp.next",
        label="KMP next 数组",
        section_code="4.1",
        section_name="4.1 串",
        capability_id="section.4.1",
        method="kmp_next",
        description="按教材口径推导 next 数组，并处理失配后的跳转。",
        misconceptions=(
            {"id": "kmp.next_shifted", "claim": "next 数组整体错位，把 next[0] 当成 -1 或 0 混用"},
            {"id": "kmp.fallback_wrong", "claim": "失配后只回退一位，没有沿 next 继续跳转"},
        ),
    ),
)

MICRO_TOPIC_BY_ID = {item.id: item for item in MICRO_TOPICS}


def public_micro_topics() -> list[dict]:
    return [item.public() for item in MICRO_TOPICS]


def micro_topics_for(section_name: str, method: str = "") -> list[MicroTopic]:
    return [
        item for item in MICRO_TOPICS
        if item.section_name == section_name and (not method or item.method == method)
    ]


def misconceptions_for(section_code: str, method: str = "") -> list[dict[str, str]]:
    for item in MICRO_TOPICS:
        if item.section_code == section_code and (not method or item.method == method):
            return list(item.misconceptions)
    return []
