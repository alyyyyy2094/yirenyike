"""期末急救 Pydantic Schemas — 试卷域接口契约"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool


class PaperSubmitResponse(BaseModel):
    """上传试卷响应（任务已提交，前端凭 task_id 轮询）"""
    paper_id: int
    task_id: str
    status: str
    status_url: str


class ExamQuestionItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    question_no: str
    question_type: str
    content: str
    options: list[str] = []
    score: float | None = None
    answer: str | None = None
    kg_node_name: str | None = None
    kg_node_uid: str | None = None
    match_type: str | None = None
    confidence: float | None = None
    confirmed: bool = False
    source_reviewed: bool = False
    requires_source_review: bool = False
    source_fingerprint: str = ''
    # 选项质量 lint 提醒（卷题入库规范清理立项 M2）：确认面板标黄数据源，只提醒不拦截
    lint_warnings: list[str] = []


class PaperListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    original_filename: str
    kg_graph_id: int
    status: str
    error: str | None = None
    question_count: int = 0
    total_score: float | None = None
    # 已入库题库可练的题数（0=尚未入库——分类题库"按卷子"来源里不可选）
    ingested_count: int = 0
    created_at: str | None = None


class PaperDetail(PaperListItem):
    questions: list[ExamQuestionItem] = []
    ingested_count: int = 0  # 已入库题库可练的题数（M3，0=尚未入库）


class QuestionRelinkRequest(BaseModel):
    """人工改挂：挂接目标知识点名（来自 /kg/graph/search 的结果，不做前端自定义归一化）"""
    kg_node_name: str


class QuestionAnswerRequest(BaseModel):
    """人工改参考答案（卷题入库确认面板）：先预览校验、再修正入库"""
    answer: str


class QuestionSourceReviewRequest(BaseModel):
    """完整题面保存；勾选核验意味着用户已逐项对照原卷。"""
    model_config = ConfigDict(extra='forbid')
    content: str = Field(min_length=1, max_length=50000)
    options: list[str] = Field(max_length=30)
    question_type: Literal['single_choice', 'multiple_choice', 'true_false', 'fill_blank', 'Q_A']
    expected_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    reviewed: StrictBool = False


class VerifyIssueOut(BaseModel):
    """答案校验闸单条问题（L0 结构/L1 复算/L2 盲测；severity=error/suspect/info）"""
    level: str
    severity: str
    message: str


class AnswerPreviewItem(BaseModel):
    """单题答案预览：参考答案 + 盲测作答 + 校验问题清单"""
    id: int
    question_no: str
    question_type: str
    answer: str | None = None
    blind_answer: str | None = None
    issues: list[VerifyIssueOut] = []


class AnswerPreviewResponse(BaseModel):
    """卷题答案预览与校验（入库前人工复核）——只报告不拦截，人工可改答案"""
    paper_id: int
    generated: int  # 本次新生成的参考答案数
    verified: int  # 参与校验的已挂接题数
    llm_ok: bool  # 大模型可用性（False=仅 L0/L1，L2 未跑）
    flagged: int  # 有 error/suspect 的题数
    items: list[AnswerPreviewItem] = []


class RescuePathItem(BaseModel):
    """复习路径单项——规则引擎算出的硬信号 + 可选 LLM 建议文案"""
    rank: int
    kg_node_name: str
    kg_id: int
    kg_node_uid: str | None = None
    identity_conflict: bool = False  # 同图同名卷题UID矛盾，不能注入个人掌握度
    paper_count: int  # 考过卷数
    question_count: int  # 累计题目数
    total_score: float  # 累计分值
    avg_score_per_paper: float  # 平均每卷分值
    freq_ratio: float  # 考频权重 = paper_count / 总卷数
    score_ratio: float  # 分值权重 = 平均每卷分值 / 全体最大平均每卷分值
    mastery: float  # 当前掌握度 0~1；无作答记录按 0（界面明牌）
    mastery_known: bool  # False=无作答记录（mastery 是按 0 计的默认值）
    roi: float  # 考频 × 分值 × (1 − 掌握度)
    advice: str | None = None  # LLM 复习建议（手动生成，可为空）


class RescueOverviewResponse(BaseModel):
    paper_count: int  # 参与聚合的 completed 卷数
    linked_question_count: int  # 有挂接的题目总数
    unlinked_question_count: int  # 未归类题数（不计入路径）
    node_count: int  # 覆盖知识点数
    sample_warning: bool  # 卷数 <3：样本量不足，路径仅供参考（明牌）
    items: list[RescuePathItem]
