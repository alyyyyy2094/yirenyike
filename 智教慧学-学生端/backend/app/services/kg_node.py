"""图谱节点核对：复用图谱接口的规范名字出口，不引入第二套归一化（红线 6）。

卡点、错题共性等"把一条学习记录挂到知识点"的写入都走这里，保证只有一份实现：
先按 graph_id 取绑定图，再从图谱数据里按名字精确命中；命中不唯一或不在图中即拒绝。
"""
import httpx
from fastapi import HTTPException
from sqlalchemy import select

from app.core.account_scope import service_headers
from app.core.config import settings
from app.models.kg_graph import KgGraph
from app.services.kg_identity import normalize_uid


async def resolve_graph_node(kg_id, node_name, db, subject: str = "条目"):
    """核对知识点属于所选图谱并返回（规范名字, 稳定 UID）。

    失败语义与既有卡点一致：图不存在 404 / 未构建完成 409 / 名字不在图 422 /
    身份不唯一 409 / 图谱接口不可用 503。新写入必须有 UID；旧图节点缺 UID 时
    返回 409，先完成图谱重建或 UID 回填再挂接。
    """
    graph = await db.scalar(select(KgGraph).where(KgGraph.id == kg_id))
    if graph is None:
        raise HTTPException(404, "图谱不存在")
    if graph.status != "completed":
        raise HTTPException(409, "图谱尚未构建完成")
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=5.0) as client:
            response = await client.get(f"{settings.AI_SERVICE_URL}/kg/graph/data",
                params={"graph_name": graph.graph_name},
                headers=service_headers())
            response.raise_for_status()
            nodes = response.json()["nodes"]
            # name 来自图谱 normalize_name 出口；不对客户端名字另造归一化规则。
            matches = [node for node in nodes if node.get("name") == node_name]
            if not matches:
                raise HTTPException(422, "知识点不在所选图谱中，请从图谱重新选择")
            if len(matches) != 1:
                raise HTTPException(409, "知识点身份不唯一，暂不能关联")
            node = matches[0]
            try:
                uid = normalize_uid(node.get("uid"))
            except ValueError:
                raise HTTPException(409, "图谱 UID 格式异常，暂不能关联") from None
            if uid is None:
                raise HTTPException(409, "知识点缺少稳定 UID，暂不能关联；请先重建图谱或完成 UID 回填")
            return node["name"], uid
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, f"图谱节点核对暂时不可用，可稍后重试或先保存未关联{subject}") from None
