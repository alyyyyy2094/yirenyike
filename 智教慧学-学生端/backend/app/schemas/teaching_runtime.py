"""教学运行时 P3 HTTP 契约：接收输入、快照、等待恢复、取消与事件分页。"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.services.teaching_runtime.contracts import ArtifactRef, TurnStatus, WaitSpec

RuntimeCommandKind = Literal[
    "auto",
    "note",
    "formal",
    "read_learning_evidence",
    "read_visible_source",
    "find_reference",
    "find_exercise",
    "simulate_example",
    "compare_trace",
    "list_resumable_runs",
    "skill_practice",
    "edit_example",
    "practice_example",
]


class RuntimeCommand(BaseModel):
    """显式只读动作；`auto` 才交给模型步决定，不从消息关键词猜工具。"""

    model_config = ConfigDict(extra="forbid")

    kind: RuntimeCommandKind = "auto"
    arguments: dict[str, Any] = Field(default_factory=dict)


ConversationTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class CreateRuntimeConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int = Field(gt=0, lt=2**63)
    title: ConversationTitle = "新对话"


class UpdateRuntimeConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: ConversationTitle | None = None
    archived: bool | None = None


class RuntimeConversation(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    course_id: int
    title: str
    revision: int
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RuntimeMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120, pattern=r"^[^\r\n]+$")
    text: str = Field(min_length=1, max_length=6000)
    kind: Literal["text", "csv", "image_ocr", "pdf_ocr"]


class RuntimeReadingFocus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: str = Field(min_length=1, max_length=64)
    focus_id: str = Field(pattern=r"^[a-f0-9]{20}:(paragraphs|steps|example|method):[0-9]{1,4}$")


class RuntimeVisualFocus(BaseModel):
    """学生从上一回合的图或课程子图选中的稳定引用；不是模型生成的坐标或答案。"""

    model_config = ConfigDict(extra="forbid")

    base_turn_id: str | None = Field(default=None, min_length=1, max_length=64)
    artifact_id: str | None = Field(default=None, min_length=1, max_length=64)
    frame_id: str | None = Field(default=None, min_length=1, max_length=64)
    entity_ids: list[str] = Field(default_factory=list, max_length=8)
    graph_name: str | None = Field(default=None, max_length=120)
    node_id: str | None = Field(default=None, max_length=64)
    node_name: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def require_target(self):
        if not any((self.base_turn_id, self.artifact_id, self.node_id)):
            raise ValueError("visual_focus 至少需要 base_turn_id、artifact_id 或 node_id")
        if self.frame_id and not self.artifact_id:
            raise ValueError("frame_id 需要同时提供 artifact_id")
        if self.node_id and not self.graph_name:
            raise ValueError("node_id 需要同时提供 graph_name")
        if self.artifact_id and self.node_id:
            raise ValueError("一次只能引用一个图产物或一个课程节点")
        if self.entity_ids and not self.artifact_id:
            raise ValueError("entity_ids 需要同时提供 artifact_id")
        if len(set(self.entity_ids)) != len(self.entity_ids):
            raise ValueError("entity_ids 不得重复")
        return self


class AcceptRuntimeTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=100)
    course_id: int | None = Field(default=None, gt=0, lt=2**63)
    conversation_id: str | None = Field(default=None, min_length=1, max_length=64)
    message: str = Field(default="", max_length=4000)
    material: RuntimeMaterial | None = None
    # 画布/表格/参数表单提交的语义字段；由后端严格校验后再转工具参数。
    visual_spec: dict[str, Any] | None = None
    # 前端从随机示例卡选中的预置示例；后端只接受池内 ID。
    example_id: str | None = Field(default=None, max_length=64)
    # 显式能力；auto 交给 LLM 路由。省略时按 tutor 兼容旧客户端。
    capability: str | None = Field(default=None, max_length=32)
    command: RuntimeCommand | None = None
    # 当前学习任务上下文：前端从 runtimeTaskContext 带入，后端校验归属后作为本轮权威范围。
    run_id: str | None = Field(default=None, max_length=64)
    section_uid: str | None = Field(default=None, max_length=160)
    reading_focus: RuntimeReadingFocus | None = None
    # 学生从上一回合的图/课程子图选中的引用；后端回读原回合与产物后再使用。
    visual_focus: RuntimeVisualFocus | None = None
    expected_revision: int | None = Field(default=None, ge=0)
    expected_teaching_version: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def require_course_or_conversation(self):
        if self.course_id is None and not self.conversation_id:
            raise ValueError("course_id 与 conversation_id 至少提供一个")
        if self.reading_focus and (
            not self.run_id or not self.message.strip() or self.material or self.visual_spec or self.example_id
            or (self.command and self.command.kind != "auto") or self.capability not in (None, "tutor")
        ):
            raise ValueError("引用阅读位置需要当前任务和一条解释问题")
        if self.reading_focus and self.visual_focus:
            raise ValueError("阅读位置与图上选点不能同时提交")
        if self.visual_focus and self.material:
            raise ValueError("引用图上选点时不能同时提交附件")
        return self


class ResumeRuntimeWait(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=100)
    answer: str = Field(default="", max_length=4000)
    answer_kind: Literal["text", "prediction", "condition_correction", "choice"] = "text"
    structured_answer: dict[str, Any] | None = None
    selected_option: str | None = Field(default=None, max_length=64)
    expected_revision: int | None = Field(default=None, ge=0)
    approval: bool | None = None

    @model_validator(mode="after")
    def require_option_or_answer(self):
        if not (self.selected_option or "").strip() and not (self.answer or "").strip() \
                and self.approval is None and not self.structured_answer:
            raise ValueError("selected_option 与 answer 至少提供一个")
        return self


class CancelRuntimeExecution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=100)
    expected_generation: int | None = Field(default=None, ge=0)


class RuntimeArtifact(ArtifactRef):
    """在合同 ArtifactRef 上附带可展示数据；正式回执仍只由业务命令产生。"""

    data: dict[str, Any] = Field(default_factory=dict)


class RuntimeWait(WaitSpec):
    pass


class RuntimeTurnSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    turn_id: str
    course_id: int
    status: TurnStatus
    revision: int = Field(default=0, ge=0)
    generation: int = Field(default=0, ge=0)
    execution_id: str | None = None
    wait: RuntimeWait | None = None
    artifacts: tuple[RuntimeArtifact, ...] = ()
    last_event_seq: int = Field(default=0, ge=0)
    event_floor: int = Field(default=0, ge=0)
    error: dict[str, Any] | None = None
    result: dict[str, Any] | None = None
    capability: str = "tutor"
    capability_state: dict[str, Any] = Field(default_factory=dict)
    cancel_requested: bool = False
    created_at: str | None = None
    updated_at: str | None = None
    teaching_state_version: int = Field(default=0, ge=0)
    strategy: str | None = None
    hypotheses: list[dict[str, Any]] = Field(default_factory=list)
    # 当前任务上下文（run/section/goal）；旧回合为空。
    task_context: dict[str, Any] = Field(default_factory=dict)
    # budget 是教学状态累计值；turn_budget 只统计本回合，成本对照必须读后者。
    budget: dict[str, Any] = Field(default_factory=dict)
    turn_budget: dict[str, Any] = Field(default_factory=dict)
    expert_calls: list[dict[str, Any]] = Field(default_factory=list)


class RuntimeTurnAccepted(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    turn_id: str
    status: TurnStatus
    capability: str = "tutor"
    revision: int = Field(default=0, ge=0)
    last_event_seq: int = Field(default=0, ge=0)
    idempotent: bool = False


class RuntimeWaitResumed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    turn_id: str
    previous_turn_id: str
    wait_id: str
    status: TurnStatus
    capability: str = "tutor"
    revision: int = Field(default=0, ge=0)
    idempotent: bool = False


class RuntimeEffect(BaseModel):
    """正式命令效果账本的公开只读视图；不返回题面、答案或解析。"""

    model_config = ConfigDict(extra="forbid")

    effect_id: str
    action: str
    status: str
    target_ref: str
    result: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime | None = None
    finished_at: datetime | None = None


class RuntimeCancelResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str
    execution_id: str | None = None
    status: TurnStatus
    generation: int = Field(default=0, ge=0)
    cancel_requested: bool = False


class RuntimeTeachingState(BaseModel):
    """教学运行时的只读状态摘要；动态目标/策略/证据保留为受控字典。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: str
    version: int
    capability: str | None = None
    capability_state: dict[str, Any] = Field(default_factory=dict)
    run_id: str | None = None
    section_uid: str | None = None
    goal: dict[str, Any] = Field(default_factory=dict)
    constraints: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    hypotheses: list[dict[str, Any]] = Field(default_factory=list)
    strategy: dict[str, Any] = Field(default_factory=dict)
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    budget: dict[str, float | None] = Field(default_factory=dict)


class RuntimeEventPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    turn_id: str
    events: list[dict[str, Any]] = Field(default_factory=list)
    last_seq: int = Field(default=0, ge=0)
    event_floor: int = Field(default=0, ge=0)
    terminal: bool = False


class RuntimeVersionPolicy(BaseModel):
    """AM-08：运行时版本的权威/实验状态与退场条件。"""

    version: str
    status: Literal["authoritative", "experimental", "disabled"]
    enabled: bool
    owner: str
    review_by: str | None = None
    retirement_condition: str


class RuntimeAuthority(BaseModel):
    """AM-08：默认入口权威版本、正式写入口和 P4/P5 退场条件。"""

    authoritative_version: str
    authority_owner: str
    default_target_version: str
    formal_write_entry: str
    versions: list[RuntimeVersionPolicy]


class RuntimeRollout(BaseModel):
    """P8 灰度与 AM-08 权威版本的只读响应。"""

    target_version: str
    control_version: str
    canary_percent: int
    salt: str
    drain_enabled: bool
    formal_command_version: str | None = None
    conversation_id: str | None = None
    bucket: int | None = None
    assigned_version: str | None = None
    authority: RuntimeAuthority


class RuntimeExposure(BaseModel):
    source_kind: str
    source_id: str | None = None
    section_uid: str | None = None
    variant_signature: str
    created_at: datetime | None = None


class RuntimeActivityConstraints(BaseModel):
    run_id: str
    version: int
    scope: str
    status: str
    policy: dict[str, Any]
    policy_source: str
    required_checks: int
    expected_modes: list[str]
    started_prefix: list[str]
    frozen: bool


class RuntimeCapability(BaseModel):
    id: str
    label: str
    description: str
    answer_policy: str
    write_policy: str
    artifact_types: list[str]


class RuntimeCapabilityList(BaseModel):
    default: str
    caps: list[RuntimeCapability]


class RuntimeTurnSummary(BaseModel):
    snapshot: RuntimeTurnSnapshot | None = None
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    turn_id: str
    status: TurnStatus
    kind: str
    message: str = ""
    capability: str = "tutor"
    revision: int = Field(default=0, ge=0)
    created_at: str | None = None
    updated_at: str | None = None
    last_event_seq: int = Field(default=0, ge=0)
    wait_id: str | None = None


class ExecutionTraceStep(BaseModel):
    at: str
    operation: str
    site: str
    status: str
    execution_id: str | None = None
    duration_ms: int | None = None
    detail: str | None = None


class ExecutionTrace(BaseModel):
    turn_id: str
    accepted_site: str | None
    status: str
    steps: list[ExecutionTraceStep]
