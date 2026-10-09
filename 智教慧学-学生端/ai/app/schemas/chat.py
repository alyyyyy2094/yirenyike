"""AI 对话请求/响应模型"""

from pydantic import BaseModel, Field


class QuickChatRequest(BaseModel):
    """快速回答请求"""
    message: str
    history: list[dict] = []  # 多轮对话历史
    # 服务端读者画像（backend 网关按登录身份查询后覆盖注入，客户端传入值不可信）
    reader_profile: dict[str, dict[str, dict]] = Field(default_factory=dict)
    stuck_points: list[dict] = Field(default_factory=list, description="服务端注入的历史卡点，客户端传入值被覆盖")


class DeepChatRequest(BaseModel):
    """深度解答请求"""
    question: str
    history: list[dict] = []  # 多轮对话历史
    # 服务端读者画像（backend 网关按登录身份查询后覆盖注入，客户端传入值不可信）
    reader_profile: dict[str, dict[str, dict]] = Field(default_factory=dict)
    stuck_points: list[dict] = Field(default_factory=list, description="服务端注入的历史卡点，客户端传入值被覆盖")
    # 指定资料范围（backend 按 source_documents 解析出的原始文件名；
    # 非空时检索域收敛到该资料，回答引用规则切换为"仅基于指定资料"）
    source_names: list[str] = []


class RAGQueryRequest(BaseModel):
    question: str
    mode: str = "deep"  # "quick" | "deep"


class RAGQueryResponse(BaseModel):
    answer: str
    sources: list[dict]  # 引用来源
    confidence: float
