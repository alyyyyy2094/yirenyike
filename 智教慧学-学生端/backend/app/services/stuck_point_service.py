"""卡点只读写学生自己的条目，关联采用既有图谱接口的规范名字出口。"""
from datetime import datetime, timezone
import httpx
from fastapi import HTTPException
from sqlalchemy import select, func
from app.core.config import settings
from app.models.kg_graph import KgGraph
from app.models.stuck_point import StuckPoint


class StuckPointService:
    async def resolve_node(self, kg_id, node_name, db):
        graph = await db.scalar(select(KgGraph).where(KgGraph.id == kg_id))
        if graph is None:
            raise HTTPException(404, "图谱不存在")
        if graph.status != "completed":
            raise HTTPException(409, "图谱尚未构建完成")
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=5.0) as client:
                response = await client.get(f"{settings.AI_SERVICE_URL}/kg/graph/data",
                    params={"graph_name": graph.graph_name},
                    headers={"X-Service-Token": settings.AI_SERVICE_TOKEN})
                response.raise_for_status()
                nodes = response.json()["nodes"]
                # name来自图谱normalize_name出口；不对客户端名字另造归一化规则。
                matches = [node for node in nodes if node.get("name") == node_name]
                if not matches:
                    raise HTTPException(422, "知识点不在所选图谱中，请从图谱重新选择")
                if len(matches) != 1:
                    raise HTTPException(409, "知识点身份不唯一，暂不能关联")
                node = matches[0]
                uid = node.get("uid") or None
                if uid is not None and (not isinstance(uid, str) or len(uid) > 36):
                    raise ValueError("图谱UID格式异常")
                return node["name"], uid
        except HTTPException:
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            raise HTTPException(503, "图谱节点核对暂时不可用，可稍后重试或先保存未关联卡点") from None

    async def create(self, student_id, data, db):
        name, uid = None, None
        if data.kg_id is not None:
            name, uid = await self.resolve_node(data.kg_id, data.node_name, db)
        item = StuckPoint(stu_id=student_id, kg_id=data.kg_id, node_name=name, kg_node_uid=uid,
                          description=data.description, evidence=data.evidence, source=data.source, status="open")
        db.add(item)
        await db.commit()
        await db.refresh(item)
        return item

    async def list(self, student_id, db, kg_id=None, status=None, limit=100, offset=0):
        filters = [StuckPoint.stu_id == student_id]
        if kg_id is not None:
            filters.append(StuckPoint.kg_id == kg_id)
        if status is not None:
            filters.append(StuckPoint.status == status)
        total = await db.scalar(select(func.count()).select_from(StuckPoint).where(*filters))
        items = (await db.execute(select(StuckPoint).where(*filters).order_by(
            StuckPoint.created_at.desc(), StuckPoint.id.desc()).limit(limit).offset(offset))).scalars().all()
        return {"total": total, "items": items}

    async def owned_item(self, student_id, item_id, db):
        item = await db.scalar(select(StuckPoint).where(StuckPoint.id == item_id, StuckPoint.stu_id == student_id))
        if item is None:
            raise HTTPException(404, "卡点不存在")
        return item

    async def patch(self, student_id, item_id, data, db):
        item = await self.owned_item(student_id, item_id, db)
        for key, value in data.model_dump(exclude_unset=True).items():
            if key == "status" and value != item.status:
                item.resolved_at = datetime.now(timezone.utc) if value == "resolved" else None
            setattr(item, key, value)
        await db.commit()
        await db.refresh(item)
        return item

    async def delete(self, student_id, item_id, db):
        item = await self.owned_item(student_id, item_id, db)
        await db.delete(item)
        await db.commit()
