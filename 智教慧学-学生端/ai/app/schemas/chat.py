"""AI 对话请求/响应模型"""

from typing import Literal
from pydantic import BaseModel, Field, PositiveInt, model_validator
from app.schemas.preferences import ChatPreferences


class QuickChatRequest(BaseModel):
    """快速回答请求"""
    message: str
    preferences: ChatPreferences | None = None
    history: list[dict] = []  # 多轮对话历史
    # 服务端读者画像（backend 网关按登录身份查询后覆盖注入，客户端传入值不可信）
    reader_profile: dict[str, dict[str, dict]] = Field(default_factory=dict)
    stuck_points: list[dict] = Field(default_factory=list, description="服务端注入的历史卡点，客户端传入值被覆盖")
    mistake_patterns: list[dict] = Field(default_factory=list, description="服务端注入的错题共性条目，客户端传入值被覆盖")
    # 做题页自由提问的"不剧透"约束（backend 判定本题未提交后置 True；通用对话页恒 False）
    answer_guard: bool = Field(default=False, description="未提交本题时不直接给出答案，仅做概念解释与引导")


class DeepChatRequest(BaseModel):
    """深度解答请求"""
    question: str
    preferences: ChatPreferences | None = None
    history: list[dict] = []  # 多轮对话历史
    # 服务端读者画像（backend 网关按登录身份查询后覆盖注入，客户端传入值不可信）
    reader_profile: dict[str, dict[str, dict]] = Field(default_factory=dict)
    stuck_points: list[dict] = Field(default_factory=list, description="服务端注入的历史卡点，客户端传入值被覆盖")
    mistake_patterns: list[dict] = Field(default_factory=list, description="服务端注入的错题共性条目，客户端传入值被覆盖")
    # 指定资料范围（backend 按 source_documents 解析出的原始文件名；
    # 非空时检索域收敛到该资料，回答引用规则切换为"仅基于指定资料"）
    source_names: list[str] = []


class GuidedChatRequest(BaseModel):
    """引导式问答请求（做题页题目问答的引导模式）

    答案成分（reference_answer/question_explanation）只在讲解态被组进提示词——
    level 提示请求即使误传这两个字段也不会进入上下文（物理隔离答案）。
    """
    question_description: str
    preferences: ChatPreferences | None = None
    question_type: str = "single_choice"  # 题库五码：single_choice/multiple_choice/true_false/Fill_blanks/Q_A
    question_options: list[str] = []      # 客观题选项
    kg_node_name: str | None = None       # 挂接知识点（L1 定位与 L2 取材用）
    student_answer: str | None = None     # 学生当前作答（未提交也带："我这么想的，卡住了"）
    judge_status: str = "unsubmitted"     # unsubmitted / passed / failed——已判分自动切讲解态
    level: int = 1                        # 提示级别 1/2/3
    unveil: bool = False                  # 显式请求完整讲解
    repeat: bool = False                  # 同级重复请求（换角度重述，不跨级放水）
    history: list[dict] = []              # 本题引导会话历史（每题独立会话）
    reader_profile: dict[str, dict[str, dict]] = Field(default_factory=dict)
    stuck_points: list[dict] = Field(default_factory=list)
    mistake_patterns: list[dict] = Field(default_factory=list)
    # 讲解态参考（backend 在 unveil/判分态才随请求携带）
    reference_answer: str | None = None
    question_explanation: str | None = None
    retrieval_scope: Literal["graph", "none"] = "none"
    kg_graph_ids: list[PositiveInt] = Field(default_factory=list, max_length=1)
    source_names: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def validate_scope(self):
        if (self.retrieval_scope == "graph") != bool(self.kg_graph_ids):
            raise ValueError("引导检索必须显式限定题目图谱")
        if self.retrieval_scope == "none" and self.source_names:
            raise ValueError("无图谱时不得指定资料")
        return self


class RAGQueryRequest(BaseModel):
    question: str
    mode: str = "deep"  # "quick" | "deep"


class RAGQueryResponse(BaseModel):
    answer: str
    sources: list[dict]  # 引用来源
    confidence: float
