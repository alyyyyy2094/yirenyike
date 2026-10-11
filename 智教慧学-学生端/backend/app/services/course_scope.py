"""复用当前课程图的名字出口与UID兼容纪律，不生成新的名字或账本。"""
import asyncio
from sqlalchemy import select
from app.models.course import Course
from app.services.mastery_service import MasteryService


async def load_scope(db, course_id=None, *, lock=False):
    query = select(Course).where(Course.course_id == course_id) if course_id is not None else (
        select(Course).where(Course.course_name == "数据结构").order_by(Course.course_id).limit(1))
    if lock:
        query = query.with_for_update()
    course = (await db.execute(query)).scalars().first()
    if course is None or course.course_name != "数据结构":
        raise ValueError("数据结构课程不存在")
    if course.kg_id is None:
        raise ValueError("课程未绑定图谱")
    svc = MasteryService()
    name = await svc._get_graph_name(course, db)
    try:
        data = await asyncio.wait_for(svc._fetch_graph_data(name), 2.0) if name else None
    except TimeoutError:
        data = None
    if data is None:
        raise RuntimeError("graph_unavailable")
    groups = {}
    for node in data.get("nodes", []):
        groups.setdefault(node.get("name"), []).append(node)
    nodes = {name: rows[0] for name, rows in groups.items() if name and len(rows) == 1}
    return course, data, nodes


def matches(row, course, nodes):
    node = nodes.get(row.kg_node_name)
    return bool(row.kg_id == course.kg_id and node is not None and (
        not row.kg_node_uid or not node.get("uid") or row.kg_node_uid == node["uid"]))
