"""VideoNote SQLAlchemy ORM 模型 — 视频导入（B 站链接 → 学习笔记）

独立小表（不写 source_documents，不碰合并链路——决策记录《视频导入-视频转笔记》取舍 3）。
产出物是一篇 Markdown 笔记，前端可预览/下载 .md，用户随后自行走既有「笔记合并」。
"""
from sqlalchemy import BigInteger, Column, DateTime, Integer, String, Text, UniqueConstraint, func
from app.core.database import Base


class VideoNote(Base):
    __tablename__ = "video_notes"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, nullable=False, index=True)
    task_id = Column(String(64), nullable=False)
    # pending/processing/completed/failed
    status = Column(String(20), nullable=False, server_default="pending")
    error = Column(Text, nullable=True)
    bvid = Column(String(32), nullable=True)
    p = Column(Integer, nullable=True, server_default="1")
    title = Column(String(512), nullable=True)
    uploader = Column(String(255), nullable=True)
    duration = Column(Integer, nullable=True)
    url = Column(String(512), nullable=True)
    subtitle_track = Column(String(128), nullable=True)
    llm_calls = Column(Integer, nullable=True)
    markdown = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("task_id", name="uq_video_notes_task_id"),
    )
