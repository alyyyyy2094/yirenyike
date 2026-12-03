"""课程访问最小依赖：供目标解析等反向调用方复用，避免导入任务服务 facade。"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select

from app.core.account_scope import visible
from app.models.course import Course
from app.models.kg_graph import KgGraph


async def course(db, student, course_id):
    row = (await db.execute(select(Course).where(Course.course_id == course_id, visible(Course, student)))).scalars().first()
    if row is None or row.course_name != "数据结构":
        raise HTTPException(404, "课程不存在或不可访问")
    graph = (await db.execute(select(KgGraph).where(KgGraph.id == row.kg_id, visible(KgGraph, student)))).scalars().first()
    if graph is None:
        raise HTTPException(404, "课程图谱不存在或不可访问")
    if graph.status != "completed":
        raise HTTPException(409, "课程图谱尚未就绪")
    return row
