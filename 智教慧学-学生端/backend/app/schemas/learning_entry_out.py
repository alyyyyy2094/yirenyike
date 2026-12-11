"""目录、任务来源与目标合同的只读响应模型；不参与资源审核或写入判定。

这些端点服务于任务入口和只读回看，字段比任务运行投影更浅：目录与就绪度是固定
结构，来源草稿按来源种类共享外层字段，目标合同的 plan/anchors/route 仍沿用现有
JSON 结构，避免在契约层复制教学路线规则。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.learning_run_out import LearningRunCompletionPolicy


class LearningCatalogRead(BaseModel):
    """`GET /learning/catalogs` 的目录项。"""

    model_config = ConfigDict(extra="forbid")

    course_id: int
    course_name: str
    catalog_version: int
    scope: str
    scope_label: str
    completion_policy: LearningRunCompletionPolicy


class SectionDirectoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    title: str
    name: str
    uid: str


class SectionDirectoryRead(BaseModel):
    """`GET /learning/sections/directory` 的 47 节只读目录。"""

    model_config = ConfigDict(extra="forbid")

    course_id: int
    sections: list[SectionDirectoryItem]


class LearningCatalogReadinessCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learn: int
    practice: int
    independent_check: int
    unseen_distinct_checks: int


class GoalResolutionRead(BaseModel):
    """有限目录内的目标解析结果；`choices` 复用目录项。"""

    model_config = ConfigDict(extra="forbid")

    status: Literal["resolved", "needs_clarification", "needs_resources"]
    choices: list[LearningCatalogRead]
    message: str


class LearningCatalogReadiness(BaseModel):
    """目录就绪度；资源不足时 `counts` 可为空，但 `gaps` 说明原因。"""

    model_config = ConfigDict(extra="forbid")

    course_id: int
    kg_id: int
    node_uid: str
    scope: str
    catalog_version: int
    ready: bool
    gaps: list[str] = Field(default_factory=list)
    counts: LearningCatalogReadinessCounts | None = None


class LearningSourceRef(BaseModel):
    """任务来源的身份引用；技能树使用 graph/target/node，其他来源使用 id。"""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["stuck_point", "skill_tree", "review_item", "operation_record"]
    version: str
    id: int | None = None
    graph_id: int | None = None
    target_uid: str | None = None
    node_uid: str | None = None


class LearningSourceDraft(BaseModel):
    """来源预览；只包含创建任务所需公开字段，不含内部绑定或评分。"""

    model_config = ConfigDict(extra="forbid")

    source: LearningSourceRef
    course_id: int
    scope: str
    node_name: str
    goal: str
    target_name: str | None = None
    target_id: str | None = None


class LearningGoalContractRead(BaseModel):
    """已确认目标合同、锚点和只读路线；嵌套策略继续使用现有 JSON。"""

    model_config = ConfigDict(extra="forbid")

    id: str
    goal_id: str
    version: int
    status: str
    outcome: str
    contract: dict[str, Any]
    anchors: list[dict[str, Any]] = Field(default_factory=list)
    route: dict[str, Any]
    created_at: str | None = None
