"""期末急救 Pydantic Schemas — 试卷域接口契约"""
from pydantic import BaseModel, ConfigDict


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
