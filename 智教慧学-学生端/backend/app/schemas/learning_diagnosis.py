"""业务侧独立校验模型内容；身份、证据引用及版本另外核对。"""
from typing import Annotated, Literal
import json
import re
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.schemas.learning_run import RunCommand

Text = Annotated[str, Field(min_length=1, max_length=1200)]
Identifier = Annotated[str, Field(min_length=1, max_length=160, pattern=r'^\S+$')]


def check_grounded_diagnosis_text(text):
    # 与 Agent 双端拒绝实调中观察到的未经核验事实，不能代替完整语义审核。
    if re.search(r'后序.{0,12}倒序|题干答案标记不一致|参考答案.{0,8}(?:有误|错误)|提示学生尚未|说明学生尚未', text):
        raise ValueError('诊断包含未经核验的事实或能力结论')
    if re.search(r'(?:未受助|没有.{0,8}帮助|未显示.{0,8}帮助).{0,40}(?:因此|所以|说明|更可能)|(?:因此|所以).{0,20}(?:不是|而非).{0,8}(?:审题|粗心)', text):
        raise ValueError('受助状态不能用于推断错因或排除其他原因')


class Hypothesis(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    statement: Text
    supporting_evidence_ids: list[Identifier] = Field(min_length=1, max_length=6)
    uncertainty: Text
    confidence: Literal['low', 'moderate']


class SkillGap(Hypothesis):
    skill_id: Literal['stack_top', 'state_tracking', 'sequence_feasibility',
                      'bfs_queue', 'bfs_discovery', 'tree_order', 'tree_trace']

    @model_validator(mode='after')
    def tentative_skill(self):
        if re.search(r'(?:你|学生)(?:不会|不懂|未掌握|没有掌握)|确定.{0,8}(?:不会|不懂|未掌握)', self.statement):
            raise ValueError('能力缺口只能是待核验假设')
        return self


class SubmitSkillChecks(RunCommand):
    answers: dict[str, Literal['A','B','C','D']] = Field(min_length=2, max_length=3)


class DiagnosisContent(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    status: Literal['hypotheses', 'insufficient_evidence']
    summary: Text
    hypotheses: list[Hypothesis] = Field(max_length=3)
    skill_gaps: list[SkillGap] = Field(default_factory=list, max_length=3)
    verification_needs: list[Text] = Field(min_length=1, max_length=3)
    next_action: Literal['review_rule', 'practice_with_help', 'independent_verification', 'collect_evidence']
    suggestion: Text

    @model_validator(mode='after')
    def status_matches(self):
        if (self.status == 'hypotheses') != bool(self.hypotheses):
            raise ValueError('假设状态不一致')
        check_grounded_diagnosis_text(json.dumps(self.model_dump(), ensure_ascii=False))
        return self
