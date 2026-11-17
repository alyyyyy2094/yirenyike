"""学习工具编排请求；学生身份、工具结果、分数和业务动作不由客户端提供。"""
from typing import Annotated

from pydantic import Field

from app.schemas.learning_run import PositiveId, RequestId, RunBody


class AskLearningAssistant(RunBody):
    request_id: RequestId
    course_id: PositiveId
    section_uid: Annotated[str, Field(min_length=1, max_length=160)]
    question: Annotated[str, Field(min_length=1, max_length=1000)]
    previous_probe: RequestId | None = None


class AdoptAssistantAction(RunBody):
    action_id: Annotated[str, Field(min_length=1, max_length=80)]


class AnswerAssistantProbe(RunBody):
    request_id: RequestId
    action_id: Annotated[str, Field(min_length=1, max_length=80)]
    prediction: Annotated[str, Field(min_length=1, max_length=40)]
