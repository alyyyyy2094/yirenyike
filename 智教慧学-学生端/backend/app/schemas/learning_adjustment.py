"""局部补丁只选择已有候选，不生成题目或改写完成要求。"""
from typing import Literal
import re
from pydantic import Field, model_validator
from app.schemas.learning_run import RunBody, RunCommand
from app.schemas.learning_diagnosis import check_grounded_diagnosis_text


class AdjustmentCommand(RunCommand):
    proposal_id: str = Field(min_length=1, max_length=100)


class LocalStep(RunBody):
    candidate_id: str = Field(min_length=1, max_length=160)
    resource_version: str = Field(min_length=1, max_length=160)
    mode: Literal['learn', 'practice']


class LocalDraft(RunBody):
    status: Literal['proposed', 'no_change', 'needs_resources']
    reason: str = Field(min_length=1, max_length=1200)
    activities: list[LocalStep] = Field(max_length=2)

    @model_validator(mode='after')
    def check_steps(self):
        if (self.status == 'proposed') != bool(self.activities):
            raise ValueError('补丁状态与活动数量不符')
        check_grounded_diagnosis_text(self.reason)
        if re.search(r'(?:practice|练习)(?:做|充当|算作)独立验证', self.reason, re.IGNORECASE):
            raise ValueError('补习练习不能冒充独立验证')
        return self
