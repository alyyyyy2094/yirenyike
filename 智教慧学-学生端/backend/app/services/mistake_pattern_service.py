"""错题共性条目：只读写学生自己的条目，知识点锚点走既有图谱名字出口（kg_node）。

与卡点同纪律：确认制（客户端显式 confirmed）、按 stu_id 隔离、软证据不碰账本。
同一 (学生, 图, 知识点, 题型) 的 active 条目按幂等 upsert——重复确认是同一共性，
刷新描述而不是堆重复行；已解决条目不受影响（重新确认会新建一条 active）。
"""
from app.core.unit_of_work import commit_or_flush
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.models.kg_graph import KgGraph
from app.models.mistake_pattern import MistakePattern
from app.services.kg_node import resolve_graph_node


class MistakePatternService:
    async def create(self, student_id, data, db):
        name, uid = None, None
        if data.kg_id is not None:
            name, uid = await resolve_graph_node(data.kg_id, data.node_name, db, subject="共性条目")

        # 幂等：同 (学生, 图, 知识点, 题型) 的 active 条目刷新描述，不重复堆积。
        # 知识点身份 UID 优先；旧行 UID 为空时按名字回退并在本轮补齐。
        base_filters = [
            MistakePattern.stu_id == student_id,
            MistakePattern.status == "active",
            MistakePattern.question_type.is_(None) if data.question_type is None
            else MistakePattern.question_type == data.question_type,
        ]
        existing = None
        if data.kg_id is None:
            existing = await db.scalar(select(MistakePattern).where(
                *base_filters,
                MistakePattern.kg_id.is_(None),
                MistakePattern.kg_node_name.is_(None),
            ))
        else:
            by_uid = None
            if uid:
                by_uid = await db.scalar(select(MistakePattern).where(
                    *base_filters,
                    MistakePattern.kg_id == data.kg_id,
                    MistakePattern.kg_node_uid == uid,
                ))
            by_name = await db.scalar(select(MistakePattern).where(
                *base_filters,
                MistakePattern.kg_id == data.kg_id,
                MistakePattern.kg_node_name == name,
            ))
            if by_name is not None and uid and by_name.kg_node_uid and by_name.kg_node_uid != uid:
                from fastapi import HTTPException
                raise HTTPException(409, "知识点身份冲突，请刷新图谱后重试")
            if by_uid is not None and by_name is not None and by_uid.id != by_name.id:
                from fastapi import HTTPException
                raise HTTPException(409, "知识点身份存在重复条目，请先处理历史数据")
            existing = by_uid or by_name

        if existing is not None:
            existing.description = data.description
            existing.suggestion = data.suggestion
            existing.evidence = data.evidence
            existing.last_seen = datetime.now(timezone.utc)
            if name and existing.kg_node_name != name:
                existing.kg_node_name = name
            if uid and existing.kg_node_uid is None:
                existing.kg_node_uid = uid
            if data.course_id is not None:
                existing.course_id = data.course_id
            await commit_or_flush(db)
            await db.refresh(existing)
            return existing

        now = datetime.now(timezone.utc)
        item = MistakePattern(
            stu_id=student_id, course_id=data.course_id, kg_id=data.kg_id,
            kg_node_name=name, kg_node_uid=uid, question_type=data.question_type,
            description=data.description, suggestion=data.suggestion, evidence=data.evidence,
            source=data.source, status="active", first_seen=now, last_seen=now,
        )
        db.add(item)
        await commit_or_flush(db)
        await db.refresh(item)
        return item

    async def list(self, student_id, db, course_id=None, kg_id=None, status=None, limit=100, offset=0):
        filters = [MistakePattern.stu_id == student_id]
        if course_id is not None:
            filters.append(MistakePattern.course_id == course_id)
        if kg_id is not None:
            filters.append(MistakePattern.kg_id == kg_id)
        if status is not None:
            filters.append(MistakePattern.status == status)
        total = await db.scalar(select(func.count()).select_from(MistakePattern).where(*filters))
        items = (await db.execute(select(MistakePattern).where(*filters).order_by(
            MistakePattern.created_at.desc(), MistakePattern.id.desc()).limit(limit).offset(offset))).scalars().all()
        return {"total": total, "items": items}

    async def owned_item(self, student_id, item_id, db):
        item = await db.scalar(select(MistakePattern).where(
            MistakePattern.id == item_id, MistakePattern.stu_id == student_id))
        if item is None:
            from fastapi import HTTPException
            raise HTTPException(404, "共性条目不存在")
        return item

    async def patch(self, student_id, item_id, data, db):
        item = await self.owned_item(student_id, item_id, db)
        for key, value in data.model_dump(exclude_unset=True).items():
            if key == "status" and value != item.status:
                item.resolved_at = datetime.now(timezone.utc) if value == "resolved" else None
            setattr(item, key, value)
        if item.status == "active":
            item.last_seen = datetime.now(timezone.utc)
        await commit_or_flush(db)
        await db.refresh(item)
        return item

    async def delete(self, student_id, item_id, db):
        item = await self.owned_item(student_id, item_id, db)
        await db.delete(item)
        await commit_or_flush(db)

    async def active_entries(self, student_id, db, graph_ids=None, limit=10):
        """对话注入用的 active 条目（只保留挂到已完成图谱的），新→旧、上限 10。"""
        query = (
            select(MistakePattern.kg_node_name, MistakePattern.description, MistakePattern.suggestion)
            .join(KgGraph, MistakePattern.kg_id == KgGraph.id)
            .where(
                MistakePattern.stu_id == student_id,
                MistakePattern.status == "active",
                KgGraph.status == "completed",
                MistakePattern.kg_node_name.is_not(None),
            )
            .order_by(MistakePattern.created_at.desc())
            .limit(limit)
        )
        if graph_ids is not None:
            query = query.where(MistakePattern.kg_id.in_(graph_ids))
        rows = (await db.execute(query)).all()
        return [{"kg_node_name": name, "description": desc, "suggestion": sug}
                for name, desc, sug in rows]
