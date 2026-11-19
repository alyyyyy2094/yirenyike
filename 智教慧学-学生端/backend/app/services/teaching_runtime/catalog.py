"""P1 首批两个只读动作的合同适配。

- `find_reference`：公开目录、同步纯函数，无学生身份。
- `read_learning_evidence`：本人课程、异步数据库上下文，输出投影不含题面/答案。

生产调用仍通过既有服务；本模块只提供统一执行器所需的窄输入/输出模型。
"""
from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.learning_section import DiagnoseSectionRequest
from app.services.learning_internal_tools import read_learning_evidence
from app.services.learning_tool_service import ReferenceInput, find_reference
from app.services.teaching_runtime.contracts import (
    GuardPolicy,
    ToolContext,
    ToolDefinition,
    ToolScope,
)
from app.services.teaching_runtime.executor import ToolAdapter, ToolExecutor


class FindReferenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    query: str = Field(min_length=1, max_length=120)


class ReferenceSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    original_title: str
    url: str
    guide: str
    publisher: str
    language: str


class FindReferenceOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sources: list[ReferenceSource] = Field(default_factory=list)
    clarification: str | None = None


class LearningEvidenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_id: int = Field(ge=1)
    section_uid: str = Field(min_length=1, max_length=160)
    limit: int = Field(default=5, ge=1, le=10)


class LearningEvidenceRecentError(BaseModel):
    """错题只保留归属与受助状态；题面、选项、答案、解析和来源不进入证据工具。"""

    model_config = ConfigDict(extra="ignore")

    attempt_id: str
    activity_id: str = ""
    mode: str = ""
    assisted: bool = False
    submitted_at: str | None = None


class LearningEvidenceOutput(BaseModel):
    """只保留证据与就绪字段；题面、选项、标准答案和讲解不进入本动作输出。"""

    model_config = ConfigDict(extra="ignore")

    course_id: int = Field(ge=1)
    status: str
    message: str = ""
    section_uid: str
    section_name: str
    capability_id: str | None = None
    readiness: dict[str, Any] | None = None
    evidence: dict[str, Any] | None = None
    progress: dict[str, Any] | None = None
    priority: float = 0
    recent_errors: list[LearningEvidenceRecentError] = Field(default_factory=list)
    stuck_points: list[dict[str, Any]] = Field(default_factory=list)
    mistake_patterns: list[dict[str, Any]] = Field(default_factory=list)
    prerequisites: list[dict[str, Any]] = Field(default_factory=list)


class LearningEvidencePort(Protocol):
    async def read(self, ctx: ToolContext, args: LearningEvidenceInput) -> dict[str, Any]:
        ...


class ExistingLearningEvidencePort:
    """用现有小节诊断服务读取本人证据；不提交事务、不写学习账本。"""

    def __init__(self, db: Any, student: int):
        self._db = db
        self._student = student

    async def read(self, ctx: ToolContext, args: LearningEvidenceInput) -> dict[str, Any]:
        request = DiagnoseSectionRequest(
            course_id=args.course_id, section_uid=args.section_uid, limit=args.limit,
        )
        return await read_learning_evidence(request, self._db, self._student)


class FindReferenceAdapter:
    async def __call__(self, args: FindReferenceInput, ctx: ToolContext) -> dict[str, Any]:
        return find_reference(ReferenceInput(query=args.query))


class LearningEvidenceAdapter:
    def __init__(self, port: LearningEvidencePort):
        self._port = port

    async def __call__(self, args: LearningEvidenceInput, ctx: ToolContext) -> dict[str, Any]:
        return await self._port.read(ctx, args)


FIND_REFERENCE = ToolDefinition(
    name="find_reference",
    version="1.0.0",
    description="在数据结构公开 OpenDSA 索引中检索章节；只读。",
    scope=ToolScope.PUBLIC_CATALOG,
    input_model=FindReferenceInput,
    output_model=FindReferenceOutput,
    read_only=True,
    guard_policy=GuardPolicy.ALLOW_DURING_INDEPENDENT_CHECK,
    timeout_seconds=5.0,
)

READ_LEARNING_EVIDENCE = ToolDefinition(
    name="read_learning_evidence",
    version="1.0.0",
    description="读取本人指定课程小节的错答证据、卡点与学习进度；不返回题面或标准答案。",
    scope=ToolScope.CURRENT_STUDENT_COURSE,
    input_model=LearningEvidenceInput,
    output_model=LearningEvidenceOutput,
    read_only=True,
    requires_student=True,
    requires_course=True,
    requires_personalization=True,
    guard_policy=GuardPolicy.ALLOW_DURING_INDEPENDENT_CHECK,
    timeout_seconds=10.0,
)


def build_executor(evidence_port: LearningEvidencePort) -> ToolExecutor:
    definitions: dict[str, tuple[ToolDefinition, ToolAdapter]] = {
        FIND_REFERENCE.name: (FIND_REFERENCE, FindReferenceAdapter()),
        READ_LEARNING_EVIDENCE.name: (READ_LEARNING_EVIDENCE, LearningEvidenceAdapter(evidence_port)),
    }
    return ToolExecutor(definitions)
