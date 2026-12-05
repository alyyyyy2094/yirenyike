"""ExamPaper / ExamQuestion SQLAlchemy ORM 模型 — 期末急救的试卷域

试卷是"考核证据"不是"知识本体"：拆题后的题目按 kg_node_name 挂接基准图
知识点（同 questions 的弱挂接 + kg_node_uid 双写锚点），绝不写入 AGE——
防止基准图被试卷内容污染（docs/plans/一人一课-期末急救-试卷解析与复习路径.md）。
"""
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, Integer, SmallInteger, String, Text, func

from app.core.database import Base
from app.core.ownership import OwnedResource

# SQLite（测试内存库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 生产不受影响
_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")


class ExamPaper(OwnedResource, Base):
    """上传的试卷（一次解析任务一张卷）"""

    __tablename__ = "exam_papers"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    original_filename = Column(String(256), nullable=False)
    # 服务端临时文件路径（ai 侧流水线读取；解析完成后文件保留供重试排查）
    file_path = Column(String(512), nullable=False)
    # 挂接目标基准图（kg_graphs.id）——试卷题目只挂这张图里的知识点
    kg_graph_id = Column(BigInteger, nullable=False, index=True)
    # pending → processing → pending_confirm（拆完待人工确认）→ completed / failed
    status = Column(String(20), default="pending")
    error = Column(String(512), nullable=True)
    # 确认落定时回写的统计（供清单页直读，免联表）
    question_count = Column(Integer, default=0)
    total_score = Column(Float, nullable=True)
    # 试卷 markdown 全文（解析成功时经 Redis 中转落列）——确认后切片进检索域，
    # 试卷由此成为 deep"资料范围"可选资料（source_documents 同步存档）
    paper_text = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class ExamQuestion(Base):
    """试卷拆题后的题目（M1/M2 只做挂接与统计，不进题库不做判分）"""

    __tablename__ = "exam_questions"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    paper_id = Column(BigInteger, nullable=False, index=True)
    # 题号保留试卷原貌，支持小问拆行（如 "5(1)"）
    question_no = Column(String(32), nullable=False)
    # 对齐题库五题型码：single_choice / multiple_choice / true_false / fill_blank / Q_A
    question_type = Column(String(20), default="unknown")
    content = Column(Text, nullable=False)
    # 客观题选项，JSON 数组字符串；主观题 NULL
    options = Column(Text, nullable=True)
    # 分值缺失（卷面未标）时 NULL，不计入分值统计（诚实边界）
    score = Column(Float, nullable=True)
    # 参考答案（卷面带答案时存；M3 卷题入库可练的预留列）
    answer = Column(Text, nullable=True)
    # 拆题 LLM 按内容估的难度 1~5（不按题型）；空=未给，入库时回退题型默认档
    question_difficulty = Column(SmallInteger, nullable=True)
    # 挂接基准图知识点；confidence 低于阈值时为 NULL，进人工确认
    kg_node_name = Column(String(128), nullable=True)
    kg_node_uid = Column(String(36), nullable=True, index=True)
    # exact / substring / semantic / context / manual；context不伪造数值置信度
    match_type = Column(String(20), nullable=True)
    confidence = Column(Float, nullable=True)
    # 人工已裁决过（改挂或显式确认保留）——聚合只看卷子状态，此列供确认页回显
    confirmed = Column(Boolean, default=False, nullable=False)
    # 核验绑定题面指纹；题面变动后不得沿用旧核验。
    source_review_hash = Column(String(64), nullable=True)
    source_reviewed_by = Column(BigInteger, nullable=True)
    source_reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
