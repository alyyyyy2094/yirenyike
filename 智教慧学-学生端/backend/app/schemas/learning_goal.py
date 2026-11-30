"""自由目标理解的服务端契约；只收目标文本，摘要与审计由服务端返回。"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.learning_run import PositiveId, RequestId


class GoalBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class UnderstandGoal(GoalBody):
    request_id: RequestId
    course_id: PositiveId
    goal: Annotated[str, Field(min_length=1, max_length=2000)]

    @field_validator("goal")
    @classmethod
    def goal_not_blank(cls, value):
        if not value.strip():
            raise ValueError("目标不能为空白")
        return value.strip()


class GoalSpan(GoalBody):
    role: Literal["current", "condition", "excluded"]
    text: Annotated[str, Field(min_length=2, max_length=120)]
    quote: Annotated[str, Field(min_length=2, max_length=300)]


class GoalConstraint(GoalBody):
    text: Annotated[str, Field(min_length=2, max_length=120)]
    quote: Annotated[str, Field(min_length=2, max_length=300)]


class GoalScopeOption(GoalBody):
    """范围歧义时的可选章节/小节；只用于展示，不直接建任务。"""

    kind: Literal["section", "chapter"]
    uid: Annotated[str, Field(min_length=1, max_length=160)]
    name: Annotated[str, Field(min_length=1, max_length=255)]


class GoalScope(GoalBody):
    """目标范围：具体小节、整章或整门课；由后端确定性判定。"""

    status: Literal["resolved", "needs_clarification", "unsupported"]
    kind: Literal["section", "chapter", "chapters", "sections", "course", "unknown"]
    section_uid: Annotated[str, Field(max_length=160)] | None = None
    section_name: Annotated[str, Field(max_length=255)] | None = None
    chapter_uid: Annotated[str, Field(max_length=160)] | None = None
    chapter_name: Annotated[str, Field(max_length=255)] | None = None
    options: list[GoalScopeOption] = Field(default_factory=list, max_length=50)
    reason: Annotated[str, Field(max_length=64)] = ""
    message: Annotated[str, Field(max_length=500)] = ""


GoalMethod = Literal["bfs", "dfs", "floyd", "floyd_each", "dijkstra",
                     "preorder", "inorder", "postorder", "levelorder",
                     "bracket_match", "binary_number", "quick_partition", "prim",
                     "shell_sort", "binary_insert", "heap_sort", "huffman_code",
                     "expression_eval", "number_base_out", "number_base_in",
                     "hash_chain", "hash_quadratic", "hash_double", "hash_rehash",
                     "inorder_iterative", "preorder_iterative", "huffman_decode",
                     "merge_sort_full", "radix_sort_full",
                     "traversal_space", "sparse_triple", "sparse_cross",
                     "threaded_inorder", "postorder_iterative", "huffman_optimality",
                     "critical_path", "avl_rotate", "btree_order", "bplus_order",
                     "multiway_merge", "replacement_selection", "loser_tree",
                     "doubly_insert", "doubly_delete", "doubly_links"]


class GoalMethodOption(GoalBody):
    """多方法目标待学生选择；只展示后端已审核的方法。"""

    method: GoalMethod
    name: Annotated[str, Field(min_length=1, max_length=64)]
    section_uid: Annotated[str, Field(max_length=160)] | None = None
    section_name: Annotated[str, Field(max_length=255)] | None = None


class GoalActionOption(GoalBody):
    """宽泛目标下可选择的已审核安排；确认后才会生成任务。"""

    option_id: Annotated[str, Field(min_length=1, max_length=200)]
    name: Annotated[str, Field(min_length=1, max_length=255)]
    action: Annotated[str, Field(min_length=1, max_length=255)]
    method: GoalMethod | Literal[""] = ""
    node_uid: Annotated[str, Field(max_length=160)] | None = None
    node_name: Annotated[str, Field(max_length=255)] = ""
    section_uid: Annotated[str, Field(max_length=160)] | None = None
    section_name: Annotated[str, Field(max_length=255)] | None = None
    can_verify: bool = False
    recommended: bool = False
    reason: Annotated[str, Field(max_length=500)] = ""
    evidence: Annotated[str, Field(max_length=500)] = ""


class GoalRecall(GoalBody):
    """扩写只用于候选召回；原话、条件和排除项不因扩写改变。"""

    source: Literal["original", "expanded", "none"] = "none"
    terms: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(default_factory=list, max_length=8)
    used_terms: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(default_factory=list, max_length=8)
    rejected_terms: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(default_factory=list, max_length=8)
    before: list[Annotated[str, Field(max_length=255)]] = Field(default_factory=list, max_length=20)
    after: list[Annotated[str, Field(max_length=255)]] = Field(default_factory=list, max_length=20)


class GoalClause(GoalBody):
    """顺序目标的一步。仅用于核对草案，不能独立授权开始任务。"""

    quote: str
    action: str = ""
    method: GoalMethod | Literal[""] = ""
    scope: GoalScope
    verification_gap: str = ""
    focus_capability: str | None = None
    blockers: list[str] = Field(default_factory=list)


class GoalMaterialAnchor(GoalBody):
    section_uid: str
    section_name: str
    role: Literal["primary", "related"] = "primary"
    excerpt: str = ""


class GoalCapabilityStep(GoalBody):
    """确认时冻结的教学能力；小节只提供教材和执行锚点。"""

    capability_id: str
    version: str
    label: str
    section_uid: str
    method: GoalMethod | Literal[""] = ""
    rule_id: str | None = None
    action_option_id: str | None = None
    node_uid: str | None = None
    reading_only: bool = False
    materials: list[GoalMaterialAnchor] = Field(min_length=1)


class GoalPlan(GoalBody):
    """可核对的草案；只有会话内确认后的版本可约束任务。"""

    scope: GoalScope
    excluded: list[GoalScopeOption] = Field(default_factory=list)
    ordered: bool = False
    clauses: list[GoalClause] = Field(default_factory=list)
    capability_mode: Literal["off", "pilot", "course"] = "off"
    focus_capability: str | None = None
    reading_offer: bool = False
    object: str = ""
    action: str = ""
    method: GoalMethod | Literal[""] = ""
    action_options: list[GoalActionOption] = Field(default_factory=list, max_length=10)
    action_question: str = ""
    method_options: list[GoalMethodOption] = Field(default_factory=list, max_length=20)
    method_question: str = ""
    excluded_methods: list[str] = Field(default_factory=list)
    node_uid: str | None = None
    conditions: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list)
    minutes: int | None = None
    suggested_minutes: int | None = None
    blockers: list[str] = Field(default_factory=list)
    verification_gap: str | None = None
    evidence: str = "完成小节活动及未受助独立验证"
    recall: GoalRecall = Field(default_factory=GoalRecall)


class ConfirmGoal(GoalBody):
    expected_turn: Annotated[int, Field(ge=1)]
    option_uid: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    action_option_id: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    action_option_ids: list[Annotated[str, Field(min_length=1, max_length=200)]] | None = None
    method: GoalMethod | None = None
    minutes: Annotated[int, Field(ge=1, le=120)] = 20
    accept_reading_only: bool = False


class ConfirmedGoalSelection(GoalBody):
    """多选确认时逐项保存的安排；单选取继续只用 plan 兼容旧客户端。"""

    action_option_id: Annotated[str, Field(min_length=1, max_length=200)]
    name: Annotated[str, Field(min_length=1, max_length=255)]
    action: Annotated[str, Field(min_length=1, max_length=255)]
    method: GoalMethod | Literal[""] = ""
    node_uid: Annotated[str, Field(max_length=160)] | None = None
    node_name: Annotated[str, Field(max_length=255)] = ""
    section_uid: Annotated[str, Field(max_length=160)] | None = None
    section_name: Annotated[str, Field(max_length=255)] | None = None
    evidence: Annotated[str, Field(max_length=500)] = ""


class ConfirmedGoal(GoalBody):
    version: int
    plan: GoalPlan
    selections: list[ConfirmedGoalSelection] = Field(default_factory=list, max_length=3)
    minutes: int
    reading_only: bool = False
    capability_steps: list[GoalCapabilityStep] = Field(default_factory=list)


class GoalRouteStep(GoalBody):
    section_uid: str
    title: str
    scope: str
    reason: str
    minutes: int
    state: Literal["start", "continue", "done", "later", "blocked"]
    run_id: str | None = None
    action_option_id: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    method: GoalMethod | Literal[""] = ""
    capability_id: str | None = None
    capability: GoalCapabilityStep | None = None


class ConfirmedGoalRoute(GoalBody):
    version: int
    steps: list[GoalRouteStep] = Field(default_factory=list)
    next_step: GoalRouteStep | None = None
    gaps: list[str] = Field(default_factory=list)


class GoalSummary(GoalBody):
    status: Literal["intent", "clarify", "reject"]
    object: str = ""
    action: str = ""
    constraints: list[GoalConstraint] = Field(default_factory=list, max_length=8)
    uncovered: list[Annotated[str, Field(min_length=2, max_length=120)]] = Field(default_factory=list, max_length=8)
    question: str = ""
    search_terms: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(default_factory=list, max_length=8)

    @model_validator(mode="before")
    @classmethod
    def normalize_clarify(cls, data):
        if isinstance(data, dict) and data.get("status") == "clarify":
            data = dict(data)
            data["action"] = ""
            data["constraints"] = []
            data["uncovered"] = []
            question = str(data.get("question") or "").strip()
            if question and not question.endswith(("？", "?")):
                question = question.rstrip("。！!，,；;、 ") + "？"
            data["question"] = question
        return data

    @model_validator(mode="after")
    def check_shape(self):
        if self.status == "intent":
            if not (1 <= len(self.object.strip()) <= 120 and 2 <= len(self.action.strip()) <= 120):
                raise ValueError("intent 需要对象和动作")
            if self.question:
                raise ValueError("intent 不返回追问")
        elif self.status == "clarify":
            if not (1 <= len(self.object.strip()) <= 120):
                raise ValueError("clarify 需要对象")
            if not (4 <= len(self.question.strip()) <= 120 and self.question.strip().endswith(("？", "?"))):
                raise ValueError("clarify 需要具体追问")
            if self.constraints or self.uncovered or self.action:
                raise ValueError("clarify 不返回动作或条件")
        elif any((self.object, self.action, self.constraints, self.uncovered, self.question)):
            raise ValueError("reject 不返回摘要字段")
        return self


class GoalAgentError(GoalBody):
    code: str
    message: str


class GoalAgentCallRecord(GoalBody):
    model: str
    trace_id: str
    model_requests: int
    inventory_ok: bool
    summary_ok: bool
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    prompt_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None


class GoalAgentResult(GoalBody):
    success: bool
    summary: GoalSummary | None = None
    inventory: list[GoalSpan] = Field(default_factory=list)
    inventory_ok: bool = False
    error: GoalAgentError | None = None
    call_record: GoalAgentCallRecord


class GoalAudit(GoalBody):
    request_id: str
    guard: Literal["passed", "rejected"]
    fallback: Literal["none", "course_topic"] = "none"
    model: str | None = None
    prompt_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None
    inventory_ok: bool = False
    inventory: list[GoalSpan] = Field(default_factory=list)
    original_summary: GoalSummary | None = None
    original_uncovered: list[str] = Field(default_factory=list)
    added: list[GoalSpan] = Field(default_factory=list)
    search_terms: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(default_factory=list, max_length=8)
    recall: GoalRecall = Field(default_factory=GoalRecall)


class GoalUnderstanding(GoalBody):
    request_id: str
    status: Literal["intent", "clarify", "reject"]
    object: str = ""
    action: str = ""
    constraints: list[GoalConstraint] = Field(default_factory=list)
    uncovered: list[str] = Field(default_factory=list)
    question: str = ""
    search_terms: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(default_factory=list, max_length=8)
    scope: GoalScope | None = None
    plan: GoalPlan | None = None
    audit: GoalAudit


class GoalClarification(GoalBody):
    question: Annotated[str, Field(min_length=4, max_length=200)]
    answer: Annotated[str, Field(min_length=1, max_length=1000)]


class StartGoalSession(GoalBody):
    request_id: RequestId
    course_id: PositiveId
    goal: Annotated[str, Field(min_length=1, max_length=2000)]

    @field_validator("goal")
    @classmethod
    def goal_not_blank(cls, value):
        if not value.strip():
            raise ValueError("目标不能为空白")
        return value.strip()


class MessageGoalSession(GoalBody):
    request_id: RequestId
    message: Annotated[str, Field(min_length=1, max_length=1000)]

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, value):
        if not value.strip():
            raise ValueError("补充说明不能为空白")
        return value.strip()


class GoalSessionTurn(GoalBody):
    id: str
    index: Annotated[int, Field(ge=1)]
    question: str = ""
    answer: str = ""
    status: Literal["pending", "completed", "failed"]
    created_at: str | None = None


class GoalSession(GoalBody):
    id: str
    status: Literal["intent", "clarify", "reject", "failed"]
    original_goal: str
    object: str = ""
    action: str = ""
    constraints: list[GoalConstraint] = Field(default_factory=list)
    uncovered: list[str] = Field(default_factory=list)
    question: str = ""
    search_terms: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(default_factory=list, max_length=8)
    scope: GoalScope | None = None
    current_turn: int = 0
    pending: bool = False
    plan: GoalPlan | None = None
    confirmed: ConfirmedGoal | None = None
    turns: list[GoalSessionTurn] = Field(default_factory=list)
    remaining_turns: Annotated[int | None, Field(ge=0)] = None
    remaining_daily: Annotated[int | None, Field(ge=0)] = None
    daily_limit: Annotated[int | None, Field(ge=0)] = None
    audit: GoalAudit
    model: str | None = None
    message: str = ""
