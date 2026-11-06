"""规划私有失败摘要；与独立Agent契约分别校验，不向页面透传。"""
from typing import Annotated, Literal
from pydantic import Field, model_validator
from app.schemas.learning_run import RunBody

Mode = Literal['learn', 'practice', 'independent_check']
FAILURE_STAGES = dict(MODEL_PLAN_INVALID='schema', SCOPE_UNCONFIRMED='scope', POLICY_MISMATCH='policy',
    RESOURCE_DENIED='resources', EVIDENCE_INVALID='evidence', ACTIVITIES_INVALID='activities',
    RESOURCE_INVALID='resources', RESOURCE_REPEATED='resources', NEW_VARIANT_REQUIRED='novelty', TIME_BUDGET_EXCEEDED='time')


class PlanningValidationFailure(RunBody):
    stage: Literal['json', 'schema', 'scope', 'policy', 'evidence', 'activities', 'resources', 'novelty', 'time']
    rule: Literal['MODEL_PLAN_INVALID', 'SCOPE_UNCONFIRMED', 'POLICY_MISMATCH', 'RESOURCE_DENIED', 'EVIDENCE_INVALID',
                  'ACTIVITIES_INVALID', 'RESOURCE_INVALID', 'RESOURCE_REPEATED', 'NEW_VARIANT_REQUIRED', 'TIME_BUDGET_EXCEEDED']
    fields: list[Literal['$', 'status', 'goal_summary', 'scope', 'activities', 'reasons', 'evidence_ids', 'strategy']] = Field(max_length=8)
    expected_modes: list[Mode] = Field(min_length=2, max_length=12)
    returned_modes: list[Mode] = Field(max_length=30)
    activity_count: Annotated[int, Field(strict=True, ge=0, le=30)] | None
    response_chars: Annotated[int, Field(strict=True, ge=0, le=1_000_000)]
    response_sha256: Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]

    @model_validator(mode='after')
    def consistent(self):
        if (self.stage != FAILURE_STAGES[self.rule] and not (self.rule == 'MODEL_PLAN_INVALID' and self.stage == 'json') or
            len(set(self.fields)) != len(self.fields) or
            (self.activity_count is None and self.returned_modes) or
            (self.activity_count is not None and self.activity_count != len(self.returned_modes)) or
            (self.rule == 'ACTIVITIES_INVALID' and (self.activity_count is None or self.returned_modes == self.expected_modes))):
            raise ValueError('规划失败摘要的分类或活动数量不一致')
        return self
