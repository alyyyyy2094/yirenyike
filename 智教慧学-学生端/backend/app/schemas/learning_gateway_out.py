"""网关与学习读接口的稳定外层模型。

代理到 AI 服务或运行时内部的动态 JSON 使用 `DynamicJSON`，只保证是 JSON 对象并
保留全部字段；本地稳定目录、材料、练习和视频笔记使用显式模型。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.practice import ExerciseRecordListResponse, QuestionResponse


class DynamicJSON(BaseModel):
    """代理/运行时动态 JSON 对象；保留全部键，不冻结上游字段。"""

    model_config = ConfigDict(extra="allow")


class CurrentUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    user_type: str
    name: str
    email: str | None = None
    gender: str | None = None
    stu_level: str | None = None


class DailyToday(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    profile: dict[str, Any] | None = None
    question: dict[str, Any] | None = None


class GraphStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph_id: int
    graph_name: str
    original_filename: str | None = None
    node_count: int
    edge_count: int
    chunk_count: int
    status: str


class MaterialSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    kg_graph_id: int | None = None
    filename: str
    has_content: bool
    created_at: str | None = None
    attached_count: int = 0
    pending_attachment_count: int = 0


class MaterialList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    items: list[MaterialSummary] = Field(default_factory=list)


class MaterialDetail(MaterialSummary):
    content: str | None = None


class OcrLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_file_mb: int
    max_files: int
    max_total_mb: int
    pdf_batch_pages: int


class KgBuildQuality(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph_id: int
    graph_name: str
    status: str
    quality_report: dict[str, Any]


class PracticeCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int
    graph_available: bool
    summary: dict[str, int] = Field(default_factory=dict)
    chapters: list[dict[str, Any]] = Field(default_factory=list)
    priority_gaps: list[dict[str, Any]] = Field(default_factory=list)


class PracticeCalibrationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: int
    question_difficulty: int | None = None
    label_band: str
    attempts: int
    correct: int
    p_value: float | None = None
    observed_band: str
    calibration: str


class PracticeQuestionCalibration(PracticeCalibrationItem):
    pass


class PracticeCalibration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int
    min_attempts: int
    total: int
    mismatch: int
    items: list[PracticeCalibrationItem] = Field(default_factory=list)
    note: str


class PracticeWrongGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_name: str
    records: list[ExerciseRecordListResponse] = Field(default_factory=list)


class PracticeQuestionStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    untouched: int
    wrong: int
    skipped: int
    done_right: int
    served_tier: str


class PracticeNextQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: QuestionResponse | None = None
    stats: PracticeQuestionStats
    reason_code: str | None = None


class PracticeQuestionStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: dict[str, str] = Field(default_factory=dict)


class PracticeDashboardQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: QuestionResponse | None = None
    random_index: int
    id_list: list[int] = Field(default_factory=list)


class VideoNoteSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    task_id: str
    status: str
    error: str | None = None
    bvid: str | None = None
    p: int | None = None
    title: str | None = None
    uploader: str | None = None
    duration: int | None = None
    url: str | None = None
    subtitle_track: str | None = None
    llm_calls: int | None = None
    markdown: str | None = None
    created_at: str | None = None


class VideoNoteList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: list[VideoNoteSummary] = Field(default_factory=list)


class GraphNodeStuckPoint(BaseModel):
    """图谱节点详情里的卡点条目（只读投影）。"""

    id: int
    description: str
    evidence: str = ""
    source: str
    created_at: datetime | None = None


class GraphNodeMistakePattern(BaseModel):
    """图谱节点详情里的错题共性条目（只读投影）。"""

    id: int
    description: str
    suggestion: str = ""
    question_type: str | None = None
    source: str


class GraphNodeReviewItem(BaseModel):
    """图谱节点详情里的到期复习条目（只读投影）。"""

    id: int
    target_type: str
    question_id: int | None = None
    question_stem: str | None = None
    card_meta: dict[str, Any] | None = None
    due_date: datetime
    overdue_days: int


class GraphNodeStates(BaseModel):
    """单词识点（节点名）的学习状态明细：卡点 / 错题共性 / 到期复习。"""

    node_name: str
    stuck_points: list[GraphNodeStuckPoint]
    mistake_patterns: list[GraphNodeMistakePattern]
    review_items: list[GraphNodeReviewItem]
