"""教学应用私有数据，快照独立于不可变制品。"""
from time import time
from uuid import uuid4

from sqlalchemy import BigInteger, Column, Float, Index, Integer, JSON, String, UniqueConstraint

from app.core.database import Base


def key():
    return Column(String(32), primary_key=True, default=lambda: uuid4().hex)


class Job(Base):
    __tablename__ = "visual_jobs"
    id = key()
    stu_id = Column(BigInteger, nullable=False)
    request_id = Column(String(128), nullable=False)
    payload = Column(JSON, nullable=False)
    status = Column(String(24), nullable=False, default="accepted")
    generation = Column(Integer, nullable=False, default=0)
    lease = Column(Float, nullable=False, default=0)
    created = Column(Float, nullable=False, default=time)
    deadline = Column(Float, nullable=False)
    events = Column(JSON, nullable=False, default=list)
    slots = Column(JSON, nullable=False, default=list)
    __table_args__ = (UniqueConstraint("stu_id", "request_id"), Index("ix_visual_queue", "status", "lease"))


class App(Base):
    __tablename__ = "visual_apps"
    id = key()
    stu_id = Column(BigInteger, nullable=False)
    source = Column(JSON, nullable=False)
    head = Column(Integer, nullable=False, default=0)
    favorite = Column(Integer)
    updated = Column(Float, nullable=False, default=time)
    __table_args__ = (Index("ix_visual_owner", "stu_id", "updated"),)


class Version(Base):
    __tablename__ = "visual_versions"
    app_id = Column(String(32), primary_key=True)
    version = Column(Integer, primary_key=True)
    stu_id = Column(BigInteger, nullable=False)
    parent = Column(Integer)
    title = Column(String(256), nullable=False)
    instruction = Column(String, nullable=False)
    artifact = Column(JSON, nullable=False)
    digest = Column(String(64), nullable=False)
    verification = Column(JSON, nullable=False)
    created = Column(Float, nullable=False, default=time)
    restore_id = Column(String(128))
    state = Column(JSON)
    __table_args__ = (UniqueConstraint("app_id", "restore_id"),)


class Preference(Base):
    __tablename__ = "visual_preferences"
    stu_id = Column(BigInteger, primary_key=True)
    settings = Column(JSON, nullable=False)
