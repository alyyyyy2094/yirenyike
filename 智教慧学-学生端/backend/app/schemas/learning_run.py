"""首条真实任务 API；客户端不能提交身份、评分、候选权限或完成结论。"""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PositiveId = Annotated[int, Field(gt=0, lt=2**63)]
RequestId = Annotated[str, Field(min_length=8, max_length=100, pattern=r"^\S+$")]


class RunBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class StuckRunSource(RunBody):
    kind: Literal['stuck_point']
    id: PositiveId
    version: Annotated[str, Field(pattern=r'^sha256:[a-f0-9]{64}$')]


class SkillRunSource(RunBody):
    kind: Literal['skill_tree']
    graph_id: PositiveId
    target_uid: Annotated[str, Field(min_length=1, max_length=160)]
    node_uid: Annotated[str, Field(min_length=1, max_length=160)]
    version: Annotated[str, Field(pattern=r'^sha256:[a-f0-9]{64}$')]


class ReviewRunSource(RunBody):
    kind: Literal['review_item']
    id: PositiveId
    version: Annotated[str, Field(pattern=r'^sha256:[a-f0-9]{64}$')]


class OperationRunSource(RunBody):
    kind: Literal["operation_record"]
    id: PositiveId
    version: Annotated[str, Field(pattern=r'^sha256:[a-f0-9]{64}$')]


class ConfirmedGoalRef(RunBody):
    session_id: Annotated[str, Field(min_length=1, max_length=80)]
    version: Annotated[int, Field(ge=1)]
    action_option_id: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    method: Annotated[str, Field(max_length=64)] | None = None


class CreateRun(RunBody):
    request_id: RequestId
    course_id: PositiveId
    goal: Annotated[str, Field(min_length=1, max_length=400)]
    scope: Annotated[str, Field(min_length=1, max_length=80, pattern=r"^\S+$")]
    scope_confirmed: Literal[True]
    minutes: Annotated[int, Field(ge=1, le=120)] = 20
    planning_mode: Literal["agent", "rules"] = "agent"
    source: Annotated[StuckRunSource | SkillRunSource | ReviewRunSource | OperationRunSource,
                      Field(discriminator='kind')] | None = None
    confirmed_goal: ConfirmedGoalRef | None = None

    @model_validator(mode="after")
    def legacy_minutes(self):
        if self.planning_mode == "rules" and self.confirmed_goal is not None:
            raise ValueError("已确认目标沿用当前通用安排，规则专题模式不接受额外确认目标")
        if self.confirmed_goal is None and self.minutes < 10:
            raise ValueError("原任务入口至少需要 10 分钟")
        return self

    @field_validator("goal")
    @classmethod
    def goal_not_blank(cls, value):
        if not value.strip():
            raise ValueError("目标不能为空白")
        return value.strip()


class RunCommand(RunBody):
    request_id: RequestId
    expected_version: Annotated[int, Field(ge=1)]


class ControlRun(RunCommand):
    action: Literal["confirm", "pause", "suspend_for_chat", "resume", "end", "replan"]
    decision_id: str | None = None


class ResolveRunSource(RunCommand):
    confirmed: Literal[True]


class SubmitAttempt(RunCommand):
    answer: Annotated[str, Field(min_length=1, max_length=2000)]


class WarmupCheck(RunCommand):
    answer: Annotated[str, Field(min_length=1, max_length=200)]


class ResolveGoal(RunBody):
    course_id: PositiveId
    goal: Annotated[str, Field(min_length=1, max_length=400)]
