"""卡点只读写学生自己的条目，关联采用既有图谱接口的规范名字出口。"""

from app.core.account_scope import service_headers
from datetime import datetime, timezone
import httpx
from fastapi import HTTPException
from sqlalchemy import select, func
from app.core.config import settings
from app.models.kg_graph import KgGraph
from app.models.stuck_point import StuckPoint
from app.models.question import Question
from app.models.course import Course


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
                    headers=service_headers())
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

    async def list(self, student_id, db, kg_id=None, status=None, limit=100, offset=0, kg_node_name=None):
        filters = [StuckPoint.stu_id == student_id]
        if kg_id is not None:
            filters.append(StuckPoint.kg_id == kg_id)
        if status is not None:
            filters.append(StuckPoint.status == status)
        if kg_node_name is not None:
            filters.append(StuckPoint.kg_node_name == kg_node_name)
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

    async def distill_groups(self, student_id, db, min_cards=2):
        rows = (await db.execute(select(StuckPoint).where(
            StuckPoint.stu_id == student_id, StuckPoint.status == "open",
            StuckPoint.kg_id.is_not(None), StuckPoint.kg_node_name.is_not(None))
            .order_by(StuckPoint.id))).scalars().all()
        groups = {}
        for row in rows:
            groups.setdefault((row.kg_id, row.kg_node_name, row.kg_node_uid), []).append(row)
        return [{"kg_id": key[0], "kg_node_name": key[1],
                 "cards": [{"id": r.id, "description": r.description, "evidence": r.evidence} for r in cards]}
                for key, cards in groups.items() if len(cards) >= min_cards]

    async def distill_confirm(self, student_id, db, items):
        # 整批先校验、锁行再修改，避免跨图、跨账号、重复ID或过期确认造成部分归并。
        prepared, used = [], set()
        for item in items:
            ids = item["source_ids"]
            if len(ids) < 2 or len(set(ids)) != len(ids) or used.intersection(ids):
                raise HTTPException(422, "归并需至少两条互不重复的卡点")
            rows = (await db.execute(select(StuckPoint).where(
                StuckPoint.stu_id == student_id, StuckPoint.id.in_(ids))
                .order_by(StuckPoint.id).with_for_update())).scalars().all()
            if len(rows) != len(ids):
                raise HTTPException(404, "归并卡点不存在")
            first = rows[0]
            identity = (first.kg_id, first.kg_node_name, first.kg_node_uid)
            if first.kg_id is None or first.kg_node_name != item["kg_node_name"] or any(
                r.status != "open" or (r.kg_id, r.kg_node_name, r.kg_node_uid) != identity for r in rows):
                raise HTTPException(409, "卡点已解决或知识点归属不一致，请重新预览")
            prepared.append((item, rows))
            used.update(ids)
        for item, rows in prepared:
            first = rows[0]
            for row in rows:
                row.status = "resolved"
                row.resolved_at = datetime.now(timezone.utc)
            db.add(StuckPoint(stu_id=student_id, kg_id=first.kg_id,
                kg_node_name=first.kg_node_name, kg_node_uid=first.kg_node_uid,
                description=item["merged_description"], evidence=item["merged_evidence"], source="chat"))
        await db.commit()
        return {"groups_merged": len(prepared), "cards_resolved": len(used)}

    async def redo(self, student_id, item_id, db, limit=10):
        item = await self.owned_item(student_id, item_id, db)
        ids = []
        if item.kg_id is not None and item.kg_node_name:
            # 名字仍为主键，同时限定当前课程图；UID仅做兼容核对，不猜测旧图归属。
            query = select(Question.question_id).join(Course, Question.course_id == Course.course_id).where(
                Question.kg_id == item.kg_id, Course.kg_id == item.kg_id,
                Question.kg_node_name == item.kg_node_name)
            if item.kg_node_uid:
                query = query.where((Question.kg_node_uid.is_(None)) | (Question.kg_node_uid == item.kg_node_uid))
            ids = list((await db.execute(query.order_by(Question.question_id).limit(limit))).scalars().all())
        return {"kg_node_name": item.kg_node_name, "question_ids": ids, "total": len(ids)}
