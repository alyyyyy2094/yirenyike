"""Question SQLAlchemy ORM 模型"""
from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Integer, SmallInteger, String, Text, func, Index, CheckConstraint
from sqlalchemy.dialects.postgresql import JSON
from app.core.database import Base
from app.core.ownership import OwnedResource

# SQLite（测试内存库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 生产不受影响
_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")


class Question(OwnedResource, Base):
    __tablename__ = "questions"

    question_id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    question_description = Column(Text, nullable=False)
    question_answer = Column(Text, nullable=False)
    question_options = Column(JSON, nullable=True)
    # 选项级误区绑定：{"A": "misconception_id 或一句话误区", ...}；仅用于错答反馈，不改判分。
    option_misconceptions = Column(JSON, nullable=True)
    question_type = Column(String(32), nullable=False)
    question_difficulty = Column(SmallInteger, nullable=False)
    question_explanation = Column(Text, nullable=True)
    course_id = Column(BigInteger, ForeignKey("courses.course_id"), nullable=False, index=True)
    kg_id = Column(BigInteger, ForeignKey("kg_graphs.id"), nullable=True, index=True)
    kg_node_name = Column(String(128), nullable=True, index=True)
    # 稳定节点 UID（AGE n.uid），题库绑定锚点；与 kg_node_name 双写过渡
    kg_node_uid = Column(String(36), nullable=True, index=True)
    # 期末急救：来源试卷（exam_papers.id）；NULL=常规题库题。同卷入库幂等键
    source_paper_id = Column(BigInteger, nullable=True, index=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_questions_difficulty", "question_difficulty"),
        CheckConstraint(
            "question_difficulty >= 1 AND question_difficulty <= 5",
            name="ck_question_difficulty_range",
        ),
    )
