"""业务侧独立校验模型内容；身份、证据引用及版本另外核对。"""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1, max_length=1200)]
Identifier = Annotated[str, Field(min_length=1, max_length=160, pattern=r'^\S+$')]


class Hypothesis(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    statement: Text
    supporting_evidence_ids: list[Identifier] = Field(min_length=1, max_length=6)
    uncertainty: Text
    confidence: Literal['low', 'moderate']


class DiagnosisContent(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    status: Literal['hypotheses', 'insufficient_evidence']
    summary: Text
    hypotheses: list[Hypothesis] = Field(max_length=3)
    verification_needs: list[Text] = Field(min_length=1, max_length=3)
    next_action: Literal['review_rule', 'practice_with_help', 'independent_verification', 'collect_evidence']
    suggestion: Text

    @model_validator(mode='after')
    def status_matches(self):
        if (self.status == 'hypotheses') != bool(self.hypotheses):
            raise ValueError('假设状态不一致')
        return self
