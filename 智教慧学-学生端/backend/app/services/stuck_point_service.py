"""卡点只读写学生自己的条目，关联采用既有图谱接口的规范名字出口。"""
from app.core.unit_of_work import commit_or_flush
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import select, func
from app.services.kg_identity import identity_clause
from app.services.kg_node import resolve_graph_node
from app.models.stuck_point import StuckPoint
from app.models.question import Question
from app.models.course import Course


class StuckPointService:
    async def resolve_node(self, kg_id, node_name, db):
        # 单一实现见 kg_node.resolve_graph_node；subject 仅用于 503 提示语。
        return await resolve_graph_node(kg_id, node_name, db, subject="卡点")

    async def create(self, student_id, data, db):
        name, uid = None, None
        if data.kg_id is not None:
            name, uid = await self.resolve_node(data.kg_id, data.node_name, db)
        item = StuckPoint(stu_id=student_id, kg_id=data.kg_id, node_name=name, kg_node_uid=uid,
                          description=data.description, evidence=data.evidence, source=data.source, status="open")
        db.add(item)
        await commit_or_flush(db)
        await db.refresh(item)
        return item

    async def list(self, student_id, db, kg_id=None, status=None, limit=100, offset=0,
                   kg_node_name=None, item_id=None, kg_node_uid=None):
        filters = [StuckPoint.stu_id == student_id]
        if item_id is not None:
            filters.append(StuckPoint.id == item_id)
        if kg_id is not None:
            filters.append(StuckPoint.kg_id == kg_id)
        if status is not None:
            filters.append(StuckPoint.status == status)
        if kg_node_name is not None or kg_node_uid is not None:
            filters.append(identity_clause(StuckPoint, kg_node_name, kg_node_uid))
        total = await db.scalar(select(func.count()).select_from(StuckPoint).where(*filters))
        items = (await db.execute(select(StuckPoint).where(*filters).order_by(
            StuckPoint.created_at.desc(), StuckPoint.id.desc()).limit(limit).offset(offset))).scalars().all()
        return {"total": total, "items": items}

    async def owned_item(self, student_id, item_id, db, lock=False):
        query = select(StuckPoint).where(StuckPoint.id == item_id, StuckPoint.stu_id == student_id).execution_options(populate_existing=True)
        item = await db.scalar(query.with_for_update() if lock else query)
        if item is None:
            raise HTTPException(404, "卡点不存在")
        return item

    async def patch(self, student_id, item_id, data, db):
        item = await self.owned_item(student_id, item_id, db, lock=True)
        for key, value in data.model_dump(exclude_unset=True).items():
            if key == "status" and value != item.status:
                item.resolved_at = datetime.now(timezone.utc) if value == "resolved" else None
            setattr(item, key, value)
        await commit_or_flush(db)
        await db.refresh(item)
        return item

    async def delete(self, student_id, item_id, db):
        item = await self.owned_item(student_id, item_id, db, lock=True)
        await db.delete(item)
        await commit_or_flush(db)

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
        await commit_or_flush(db)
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
