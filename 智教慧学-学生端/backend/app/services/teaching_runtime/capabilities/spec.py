"""教学 Agent Capability 合同：一个回合只由一个能力接管。

本模块只声明能力边界，不实现教学决策。意图由显式能力或 LLM 路由决定；
工具执行、判分、权限和副作用仍由 P3/P4/P5 与确定性服务负责。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CapabilityId = Literal[
    "tutor", "practice", "demo", "diagnose", "plan", "review", "task",
]
CapabilityAnswerPolicy = Literal["full", "hints_only", "withhold_until_submit"]
CapabilityWritePolicy = Literal["none", "review_only", "formal", "verification"]


@dataclass(frozen=True)
class CapabilitySpec:
    """一个能力的静态合同。

    - `tools` 是模型可见的工具白名单；上下文门控仍由执行器负责。
    - `answer_policy` 决定作答前是否允许完整答案/步骤。
    - `write_policy` 只描述允许的写边界，不绕过 P5 权限和幂等。
    """

    id: CapabilityId
    label: str
    description: str
    prompt_pack: str
    tools: tuple[str, ...]
    required_context: tuple[str, ...] = ()
    answer_policy: CapabilityAnswerPolicy = "full"
    write_policy: CapabilityWritePolicy = "none"
    exit_kinds: tuple[str, ...] = ("finish",)
    artifact_types: tuple[str, ...] = ()
    visible_to_user: bool = True

    @property
    def allows_complete_answer(self) -> bool:
        return self.answer_policy == "full"


TUTOR = CapabilitySpec(
    id="tutor",
    label="讲解",
    description="讲解、答疑、追问和教材依据；默认能力。",
    prompt_pack="tutor",
    tools=("read_visible_source", "read_learning_evidence", "read_fact_card",
           "find_reference", "simulate_example", "analyze_quantitative",
           "verify_material_quotes", "review_open_answer", "read_learning_history",
           "read_learning_memory"),
    artifact_types=("teaching_response", "teaching_finish", "tool_result"),
)

PRACTICE = CapabilitySpec(
    id="practice",
    label="出题带练",
    description="出题、带练、判分和错后补练；作答前不展示完整步骤。",
    prompt_pack="practice",
    tools=("read_learning_evidence", "find_exercise", "simulate_example", "compare_trace"),
    required_context=("course_id",),
    answer_policy="hints_only",
    write_policy="review_only",
    exit_kinds=("finish", "wait"),
    artifact_types=("practice_question", "practice_feedback", "simulate_example", "find_exercise"),
)

DEMO = CapabilitySpec(
    id="demo",
    label="演示",
    description="确定性演算、画图和通用算法过程；生成示意在界面标明校验状态。",
    prompt_pack="demo",
    tools=("read_visible_source", "find_reference", "simulate_example", "demonstrate_method", "demonstrate_process"),
    required_context=("course_id",),
    answer_policy="full",
    artifact_types=("simulate_example", "method_demo", "demonstrate_process", "teaching_response"),
)

DIAGNOSE = CapabilitySpec(
    id="diagnose",
    label="诊断",
    description="学情、错因、卡点和先修诊断；只读，不写掌握度。",
    prompt_pack="diagnose",
    tools=("read_learning_evidence", "read_learning_history", "read_learning_memory",
           "trace_prerequisite_gap"),
    required_context=("course_id",),
    answer_policy="full",
    artifact_types=("diagnosis_report", "practice_feedback", "teaching_response"),
)

PLAN = CapabilitySpec(
    id="plan",
    label="规划",
    description="目标澄清、路线和任务建议；不直接创建任务。",
    prompt_pack="plan",
    tools=("read_learning_evidence", "read_learning_history", "list_resumable_runs", "read_study_plan"),
    required_context=("course_id",),
    answer_policy="full",
    artifact_types=("plan_draft", "teaching_response"),
)

REVIEW = CapabilitySpec(
    id="review",
    label="复习",
    description="到期复习、延迟复测和复习结果；复用现有 SM-2 队列。",
    prompt_pack="review",
    tools=("read_learning_evidence", "read_review_due", "simulate_example"),
    required_context=("course_id",),
    answer_policy="hints_only",
    write_policy="review_only",
    exit_kinds=("finish", "wait"),
    artifact_types=("review_card", "practice_feedback", "teaching_response"),
)

TASK = CapabilitySpec(
    id="task",
    label="任务",
    description="正式任务控制；只通过 P5 显式命令执行，不进入教学循环。",
    prompt_pack="task",
    tools=("read_learning_evidence", "list_resumable_runs"),
    required_context=("course_id",),
    answer_policy="full",
    write_policy="formal",
    artifact_types=("formal_effect", "teaching_response"),
)

CORE_CAPABILITIES: tuple[CapabilitySpec, ...] = (
    TUTOR, PRACTICE, DEMO, DIAGNOSE, PLAN, REVIEW, TASK,
)


@dataclass(frozen=True)
class CapabilityRoute:
    capability: CapabilityId
    confidence: float
    reason: str
    needs_clarification: bool = False
    source: str = "llm"
    actions: tuple[dict, ...] = ()
    hints_only: bool = False
    clarification: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def safe(self) -> bool:
        """低置信度不猜；调用方应进入 ask_user 或安全澄清。"""
        return self.confidence >= 0.65 and not self.needs_clarification
