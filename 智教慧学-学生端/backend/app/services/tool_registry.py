"""只读工具的唯一聚合索引：元数据、策略、助手/P4 两个 surface。

执行仍按助手和 P4 各自适配器运行；本模块只回答“某个工具在哪些 surface
存在、对应哪个 LearningTool/ToolDefinition、使用哪条策略”，避免调用方
再从三张表各自拼装。
"""
from __future__ import annotations

from dataclasses import dataclass

from app.services.learning_tool_registry import REGISTRY, SHARED_ASSISTANT_DEFINITIONS, LearningTool
from app.services.teaching_runtime.catalog import (
    ANALYZE_QUANTITATIVE,
    COMPARE_TRACE,
    DEMONSTRATE_METHOD,
    DEMONSTRATE_PROCESS,
    FIND_EXERCISE,
    FIND_REFERENCE,
    LIST_RESUMABLE_RUNS,
    READ_FACT_CARD,
    READ_LEARNING_EVIDENCE,
    READ_LEARNING_HISTORY,
    READ_LEARNING_MEMORY,
    READ_REVIEW_DUE,
    READ_STUDY_PLAN,
    READ_VISIBLE_SOURCE,
    REVIEW_OPEN_ANSWER,
    SIMULATE_EXAMPLE,
    TRACE_PREREQUISITE_GAP,
    VERIFY_MATERIAL_QUOTES,
)
from app.services.teaching_runtime.contracts import ToolDefinition
from app.services.teaching_runtime.policy import POLICIES, ActionPolicy
from app.services.tool_specs import TOOL_SPECS, ToolSpec

P4_DEFINITIONS: dict[str, ToolDefinition] = {
    item.name: item for item in (
        ANALYZE_QUANTITATIVE, COMPARE_TRACE, DEMONSTRATE_METHOD, DEMONSTRATE_PROCESS,
        FIND_EXERCISE, FIND_REFERENCE, LIST_RESUMABLE_RUNS, READ_FACT_CARD,
        READ_LEARNING_EVIDENCE, READ_LEARNING_HISTORY, READ_LEARNING_MEMORY,
        READ_REVIEW_DUE, READ_STUDY_PLAN, READ_VISIBLE_SOURCE, REVIEW_OPEN_ANSWER,
        SIMULATE_EXAMPLE, TRACE_PREREQUISITE_GAP, VERIFY_MATERIAL_QUOTES,
    )
}


@dataclass(frozen=True)
class ToolRegistration:
    spec: ToolSpec
    assistant: LearningTool | None
    p4: ToolDefinition | None
    # 助手/P4 共用的同一个 ToolDefinition；None 表示仍按 surface 各自定义。
    shared_definition: ToolDefinition | None = None

    @property
    def policy(self) -> ActionPolicy:
        # 只读策略已并入 ToolDefinition；助手专用的目标核验从 POLICIES 取同一对象。
        if self.p4 is not None and self.p4.policy is not None:
            return self.p4.policy
        return POLICIES[self.spec.name]

    @property
    def surfaces(self) -> frozenset[str]:
        return frozenset({
            *(["assistant"] if self.assistant is not None else []),
            *(["p4"] if self.p4 is not None else []),
        })


REGISTRATIONS: dict[str, ToolRegistration] = {
    name: ToolRegistration(
        spec=spec,
        assistant=REGISTRY.get(name),
        p4=P4_DEFINITIONS.get(name),
        shared_definition=SHARED_ASSISTANT_DEFINITIONS.get(name),
    )
    for name, spec in TOOL_SPECS.items()
}


def registration(name: str) -> ToolRegistration:
    return REGISTRATIONS[name]


def names_for(surface: str) -> tuple[str, ...]:
    return tuple(sorted(
        name for name, item in REGISTRATIONS.items() if surface in item.surfaces
    ))
