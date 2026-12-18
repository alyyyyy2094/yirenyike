"""复用当前课程图的名字出口与UID兼容纪律，不生成新的名字或账本。"""
from sqlalchemy import select
from app.models.course import Course
from app.services.graph_snapshot import GraphUnavailable, load_graph_snapshot
from app.services.kg_identity import GraphIdentityIndex
from app.services.mastery_service import MasteryService


class ScopeNodes(dict):
    """名字→节点映射，附带 UID 优先解析器；旧调用方的 nodes.get(name) 不变。"""

    def __init__(self, identity: GraphIdentityIndex):
        super().__init__(identity.by_name)
        self.identity = identity

    def resolve(self, name, uid):
        return self.identity.resolve(name, uid)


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
    graph = await svc._get_graph(course, db)
    if graph is None:
        raise ValueError("课程未绑定图谱")
    try:
        # 写入口（lock=True）强制回源，避免把旧快照借给需要新鲜身份的写入；
        # 普通读取允许旧快照降级，AI 不可用时仍可展示已知学情。
        snapshot = await load_graph_snapshot(
            graph,
            svc._fetch_graph_data,
            refresh=lock,
            allow_stale=not lock,
        )
        data = snapshot.data
    except GraphUnavailable:
        raise RuntimeError("graph_unavailable") from None
    nodes = ScopeNodes(GraphIdentityIndex(data.get("nodes", [])))
    # 供知识小包等读取标记快照来源；旧调用方的三返回值和 nodes.get(name) 不变。
    nodes.snapshot_version = snapshot.version
    nodes.snapshot_source = snapshot.source
    nodes.snapshot_stale = snapshot.source == "stale"
    return course, data, nodes


def matches(row, course, nodes):
    if row.kg_id != course.kg_id:
        return False
    resolver = getattr(nodes, "resolve", None)
    if resolver is not None:
        return resolver(row.kg_node_name, row.kg_node_uid) is not None
    # 兼容直接传入普通 dict 的旧测试/调用方。
    node = nodes.get(row.kg_node_name)
    return bool(node is not None and (
        not row.kg_node_uid or not node.get("uid") or row.kg_node_uid == node["uid"]))
