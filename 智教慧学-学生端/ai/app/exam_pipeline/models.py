"""试卷拆题领域模型

与 KG 抽取的 KnowledgeGraph3D 无关——试卷拆出来的是"题目×分值×知识点挂接"，
不是图节点/边。挂接字段（kg_node_name/match_type/confidence）由 NodeLinker 填充。
"""
from pydantic import BaseModel


class ParsedQuestion(BaseModel):
    """LLM 拆出的单道题（未挂接）"""

    no: str  # 题号，保留试卷原貌，小问拆行如 "5(1)"
    type: str = "unknown"  # 题库题型码：single_choice/multiple_choice/true_false/fill_blank/Q_A/unknown
    content: str = ""  # 题干原文（去题号前缀）
    options: list[str] = []  # 客观题选项；主观题为空列表
    score: float | None = None  # 卷面分值；未标注为 None（不计入分值统计）
    answer: str | None = None  # 卷面参考答案；无答案卷为 None（M1/M2 不依赖）
    knowledge_hint: str = ""  # LLM 猜测的考查知识点名（教材标准叫法；拿不准留空）
    # LLM 按内容估的难度 1~5（不按题型）；拿不准为 None，入库时回退题型默认档
    difficulty: int | None = None


class LinkedQuestion(ParsedQuestion):
    """挂接后的题目——ParsedQuestion + 挂接结果"""

    kg_node_name: str | None = None  # 基准图知识点名；None=未挂接（进人工确认）
    kg_node_uid: str | None = None  # 稳定锚点（红线 6 双写纪律）
    match_type: str | None = None  # exact / substring / semantic / context / manual
    confidence: float | None = None  # 挂接置信度 0~1


class PaperParseResult(BaseModel):
    """整卷解析结果（写入 Redis exam:result:{task_id}，backend 回写 exam_questions）"""

    status: str = "pending_confirm"  # pending_confirm / failed
    questions: list[LinkedQuestion] = []
    question_count: int = 0
    error: str | None = None
