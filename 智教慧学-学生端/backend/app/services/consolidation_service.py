"""P1 巩固闭环服务 — 卡点本 / SM-2 复习队列 / 偏好设置（服务类在下方分节）。

设计要点（落地方案 + 诚实边界纪律）：
- 全部按登录学生行级隔离，不接受指定其他学生；
- SM-2 调度纯本地零 LLM：间隔阶梯 1 → 6 → ×EF（EF 下限 1.3，上限 2.8）；
- 偏好缺失走默认档（直答优先、风格中性），个性化安静降级；
- 可选过滤在 Python 侧过滤（单人数据量小）；ORM 对象一律属性赋值构造；
- 查询为 SQLAlchemy ORM 绑定参数（Column == 值），无字符串拼 SQL。

时钟约定（2026-10-09 统一）：本服务一切时间取 UTC——与全库 DateTime 列的
server_default=func.now() 同时钟（PG 服务器时区 Etc/UTC，SQLite CURRENT_TIMESTAMP
同为 UTC）；前端按 UTC 解释转本地展示（utils/datetime.ts）。自此不存在
"created_at 存 UTC、due_date 取本地"的混用。
"""
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.consolidation import StuckPoint, ReviewItem, ReviewGradeLog, UserPreference
from app.models.document_chunk import DocumentChunkRow
from app.models.kg_graph import KgGraph
from app.models.question import Question
from app.schemas.consolidation import (
    StuckPointCreate,
    StuckPointUpdate,
    ReviewGradeRequest,
    PreferenceUpdate,
)

STATUS_OPEN = "open"
STATUS_RESOLVED = "resolved"
EASE_MIN = 1.3
EASE_MAX = 2.8
# 概念闪卡（知识点闪卡立项）：target_type 扩展值与批量上限（拍板：单次 ≤10 提示分批）
CARD_TARGET = "card"
CARD_BATCH_LIMIT = 10


def _utcnow() -> datetime:
    """当前 UTC 时间（剥成 naive，与 DateTime 列的 func.now() 存储形态一致）"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class StuckPointService:
    """卡点本：对话困惑的结构化沉淀（方向三 3.1）。"""

    async def list_points(self, stu_id: int, db: AsyncSession, status: str | None = None,
                          kg_node_name: str | None = None) -> list[StuckPoint]:
        query = select(StuckPoint).where(
            StuckPoint.stu_id == stu_id,
        )
        query = query.order_by(StuckPoint.created_at.desc())
        rows = list((await db.execute(query)).scalars().all())
        if status in (STATUS_OPEN, STATUS_RESOLVED):
            rows = [r for r in rows if r.status == status]
        if kg_node_name:
            rows = [r for r in rows if r.kg_node_name == kg_node_name]
        return rows

    async def distill_groups(self, stu_id: int, db: AsyncSession, min_cards: int = 2) -> list[dict]:
        """同知识点 open 卡点分组（归并预览的数据源）；未挂接知识点（kg_node_name NULL）跳过"""
        rows = await self.list_points(stu_id, db, status=STATUS_OPEN)
        groups: dict[str, list] = {}
        for r in rows:
            if not r.kg_node_name:
                continue
            groups.setdefault(r.kg_node_name, []).append(r)
        return [
            {
                "kg_node_name": name,
                "kg_id": cards[0].kg_id,
                "cards": [
                    {"id": c.id, "description": c.description, "evidence": c.evidence or ""}
                    for c in cards
                ],
            }
            for name, cards in groups.items() if len(cards) >= min_cards
        ]

    async def distill_confirm(self, stu_id: int, db: AsyncSession, items: list[dict]) -> dict:
        """执行归并：组内旧条目标记 resolved，每组新建一条归并卡点（确认制落库）

        items: [{kg_node_name, merged_description, merged_evidence, source_ids}]
        source_ids 必须属于当前学生且当前为 open，否则整组拒绝。
        """
        merged_groups = resolved_cards = 0
        for item in items:
            source_ids = [int(x) for x in (item.get("source_ids") or [])]
            if not source_ids or not (item.get("merged_description") or "").strip():
                continue
            rows = list((await db.execute(
                select(StuckPoint).where(
                    StuckPoint.stu_id == stu_id,
                    StuckPoint.id.in_(source_ids),
                    StuckPoint.status == STATUS_OPEN,
                )
            )).scalars().all())
            if len(rows) != len(source_ids):
                continue  # 有越权/已解决条目，整组拒绝
            for r in rows:
                r.status = STATUS_RESOLVED
            first = rows[0]
            point = StuckPoint()
            point.stu_id = stu_id
            point.kg_id = first.kg_id
            point.kg_node_name = first.kg_node_name
            point.description = item["merged_description"].strip()
            point.evidence = (item.get("merged_evidence") or "").strip() or None
            point.source = "chat"
            db.add(point)
            merged_groups += 1
            resolved_cards += len(rows)
        await db.commit()
        return {"groups_merged": merged_groups, "cards_resolved": resolved_cards}

    async def create(self, stu_id: int, data: StuckPointCreate, db: AsyncSession) -> StuckPoint:
        point = StuckPoint()
        point.stu_id = stu_id
        point.kg_id = data.kg_id
        point.kg_node_name = data.kg_node_name
        point.description = data.description
        point.evidence = data.evidence
        point.source = data.source
        db.add(point)
        await db.commit()
        await db.refresh(point)
        return point

    async def update(self, stu_id: int, point_id: int, data: StuckPointUpdate, db: AsyncSession) -> StuckPoint | None:
        point = await self._get_owned(stu_id, point_id, db)
        if point is None:
            return None
        if data.status is not None:
            point.status = data.status
        if data.description is not None:
            point.description = data.description
        await db.commit()
        await db.refresh(point)
        return point

    async def delete(self, stu_id: int, point_id: int, db: AsyncSession) -> bool:
        point = await self._get_owned(stu_id, point_id, db)
        if point is None:
            return False
        await db.delete(point)
        await db.commit()
        return True

    async def redo(self, stu_id: int, point_id: int, db: AsyncSession, limit: int = 10) -> dict | None:
        """卡点重做：查该知识点下的题目 id 列表（无挂接卡点返回空列表）。"""
        point = await self._get_owned(stu_id, point_id, db)
        if point is None:
            return None
        node = point.kg_node_name
        ids: list[int] = []
        if node:
            query = select(Question.question_id).where(
                Question.kg_node_name == node,
            )
            rows = list((await db.execute(query)).scalars().all())
            ids = [int(x) for x in rows][-limit:]
        return {"kg_node_name": node, "question_ids": ids, "total": len(ids)}

    async def _get_owned(self, stu_id: int, point_id: int, db: AsyncSession) -> StuckPoint | None:
        query = select(StuckPoint).where(
            StuckPoint.stu_id == stu_id,
            StuckPoint.id == point_id,
        )
        return (await db.execute(query)).scalar_one_or_none()

class PreferenceService:
    """偏好档位：缺失走默认档（直答优先、风格中性），GET 未设置不落库。

    查询走 Session.get 主键 API（stu_id 即主键），无 where 条件构造。
    """

    async def get(self, stu_id: int, db: AsyncSession) -> UserPreference:
        pref = await db.get(UserPreference, stu_id)
        if pref is None:
            pref = self._blank(stu_id)
        return pref

    async def update(self, stu_id: int, data: PreferenceUpdate, db: AsyncSession) -> UserPreference:
        pref = await db.get(UserPreference, stu_id)
        if pref is None:
            pref = self._blank(stu_id)
            db.add(pref)
        payload = data.model_dump(exclude_none=True)
        for key, value in payload.items():
            setattr(pref, key, value)
        await db.commit()
        await db.refresh(pref)
        return pref

    @staticmethod
    def _blank(stu_id: int) -> UserPreference:
        pref = UserPreference()
        pref.stu_id = stu_id
        pref.explanation_style = "neutral"
        pref.strictness = "direct"
        pref.personalization = True
        return pref


class ReviewService:
    """SM-2 复习队列（方向四 4.2，纯本地规则零 LLM）。

    间隔阶梯：reps=0 → 1 天；reps=1 → 6 天；之后 interval × EF。
    good=顺利进阶（EF+0.02）/ hard=费劲（EF−0.15）/ forget=忘了重置（EF−0.20）。
    """

    async def due_items(self, stu_id: int, db: AsyncSession, limit: int = 100) -> dict:
        now = _utcnow()
        query = select(ReviewItem).where(
            ReviewItem.stu_id == stu_id,
            ReviewItem.due_date <= now,
        ).order_by(ReviewItem.due_date.asc())
        rows = list((await db.execute(query)).scalars().all())
        await self._attach_stems(rows, db)
        items = [self._to_out(r, now) for r in rows[:max(1, min(limit, 500))]]
        return {"items": items, "total": len(items)}

    async def forecast(self, stu_id: int, db: AsyncSession, days: int = 7) -> list[dict]:
        """未来 N 天到期量前瞻：单条件全量拉取后 Python 侧按日聚合。"""
        days = max(1, min(days, 30))
        start = _utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=days)
        query = select(ReviewItem).where(
            ReviewItem.stu_id == stu_id,
        )
        rows = list((await db.execute(query)).scalars().all())
        counts: dict[str, int] = {}
        for r in rows:
            if start <= r.due_date < end:
                key = r.due_date.strftime("%Y-%m-%d")
                counts[key] = counts.get(key, 0) + 1
        return [
            {"date": (start + timedelta(days=i)).strftime("%Y-%m-%d"),
             "count": counts.get((start + timedelta(days=i)).strftime("%Y-%m-%d"), 0)}
            for i in range(days)
        ]

    async def grade(self, stu_id: int, item_id: int, data: ReviewGradeRequest, db: AsyncSession) -> ReviewItem | None:
        item = await self._get_owned(stu_id, item_id, db)
        if item is None:
            return None
        now = _utcnow()
        ef = item.ease_factor
        if data.rating == "good":
            item.reps += 1
            if item.reps == 1:
                item.interval_days = 1
            elif item.reps == 2:
                item.interval_days = 6
            else:
                item.interval_days = max(1, round(item.interval_days * ef))
            ef = min(EASE_MAX, ef + 0.02)
        elif data.rating == "hard":
            item.reps += 1
            item.interval_days = max(item.interval_days, 1)
            ef = max(EASE_MIN, ef - 0.15)
        else:  # forget
            item.reps = 0
            item.interval_days = 1
            ef = max(EASE_MIN, ef - 0.20)
        item.ease_factor = ef
        item.last_result = data.rating
        next_days = 1 if data.rating == "forget" else max(item.interval_days, 1)
        item.due_date = now + timedelta(days=next_days)
        # 评分流水（学习周报"复习完成数"数据源）：与评分同一事务，原子落库
        db.add(ReviewGradeLog(
            stu_id=stu_id,
            review_item_id=item.id,
            target_type=item.target_type,
            grade=data.rating,
        ))
        await db.commit()
        await db.refresh(item)
        return item

    async def remove(self, stu_id: int, item_id: int, db: AsyncSession) -> bool:
        item = await self._get_owned(stu_id, item_id, db)
        if item is None:
            return False
        await db.delete(item)
        await db.commit()
        return True

    async def generate_cards(self, stu_id: int, db: AsyncSession,
                             kg_node_names: list[str],
                             graph_name: str | None = None) -> dict:
        """知识点闪卡批量生成（知识点闪卡立项，模板组装零 LLM 零幻觉）。

        - 名单清洗去重；超出 CARD_BATCH_LIMIT 截断并在 omitted 明牌；
        - 节点存在性以 ai 图数据为准（服务端校验，不采信客户端伪造图谱内容）；
          ai 不可用抛 RuntimeError（路由转 502 明牌，不安静生成空卡）；
        - 教材出处从该图切片实体标注取首个命中的章节路径（尽力而为，缺失为 null）；
        - 内容为生成时点快照存 card_meta，到期清单零额外取数；
        - 新卡 due=次日（SM-2 新卡纪律，拍板记录）；同知识点重复生成 skipped=exists；
        - 并发撞唯一约束按保存点逐卡回退，记 exists 不影响同批其他卡。
        """
        clean: list[str] = []
        for raw in kg_node_names:
            name = (raw or "").strip()
            if name and name not in clean:
                clean.append(name)
        if not clean:
            raise ValueError("知识点名单为空")
        omitted = max(0, len(clean) - CARD_BATCH_LIMIT)
        clean = clean[:CARD_BATCH_LIMIT]

        graph_nodes = await self._fetch_graph_nodes(graph_name)
        if graph_nodes is None:
            raise RuntimeError("graph_unavailable")

        chunk_sources = await self._load_chunk_sources(db, graph_name, clean)

        created: list[str] = []
        skipped: list[dict] = []
        due = _utcnow() + timedelta(days=1)
        for name in clean:
            description = graph_nodes.get(name)
            if not description:
                skipped.append({"kg_node_name": name, "reason": "not_in_graph"})
                continue
            existing = await self._get_by_target(stu_id, CARD_TARGET, None, name, db)
            if existing is not None:
                skipped.append({"kg_node_name": name, "reason": "exists"})
                continue
            source_info = chunk_sources.get(name) or {}
            item = ReviewItem()
            item.stu_id = stu_id
            item.target_type = CARD_TARGET
            item.question_id = None
            item.kg_node_name = name
            item.card_meta = {
                "description": description,
                "chapter_path": source_info.get("chapter_path"),
                "source": source_info.get("source"),
            }
            item.due_date = due
            db.add(item)
            try:
                # 保存点逐卡 flush：并发撞 uq_review_target 只回退本卡
                async with db.begin_nested():
                    await db.flush()
                created.append(name)
            except IntegrityError:
                skipped.append({"kg_node_name": name, "reason": "exists"})
        await db.commit()
        return {"created": created, "skipped": skipped, "omitted": omitted}

    async def _fetch_graph_nodes(self, graph_name: str | None) -> dict[str, str] | None:
        """拉取图数据构建 名字→描述 映射；ai 不可用返回 None（调用方明牌 502）。

        与 mastery_service._fetch_graph_data 同款直连（trust_env=False 绕系统代理）。
        """
        try:
            from app.core.config import settings

            params = {"graph_name": graph_name} if graph_name else None
            async with httpx.AsyncClient(trust_env=False, timeout=30.0) as client:
                resp = await client.get(
                    f"{settings.AI_SERVICE_URL}/kg/graph/data",
                    params=params,
                    headers={"X-Service-Token": settings.AI_SERVICE_TOKEN},
                )
                resp.raise_for_status()
                data = resp.json()
            return {
                n.get("name", ""): (n.get("description") or "").strip()
                for n in data.get("nodes", [])
                if n.get("name")
            }
        except Exception:
            return None

    async def _load_chunk_sources(self, db: AsyncSession, graph_name: str | None,
                                  names: list[str]) -> dict[str, dict]:
        """按图定位教材切片，取每知识点首个实体命中切片的章节路径与来源文件名。

        实体标注为生成期"节点名出现在切片文本"的口径（backfill 同款），
        单人数据量小（百级切片），Python 侧过滤足够。
        """
        if not graph_name:
            return {}
        graph_row = (await db.execute(
            select(KgGraph).where(KgGraph.graph_name == graph_name)
        )).scalar_one_or_none()
        if graph_row is None:
            return {}
        chunks = (await db.scalars(
            select(DocumentChunkRow).where(DocumentChunkRow.kg_graph_id == graph_row.id)
        )).all()
        sources: dict[str, dict] = {}
        for name in names:
            for chunk in chunks:
                meta = chunk.chunk_metadata or {}
                if name in (meta.get("entities") or []):
                    sources[name] = {
                        "chapter_path": meta.get("chapter_path"),
                        "source": meta.get("source"),
                    }
                    break
        return sources

    async def enqueue(self, stu_id: int, db: AsyncSession, question_id: int | None = None,
                      kg_node_name: str | None = None, wrong: bool = True) -> None:
        """判分后入队（upsert：同目标已有项只把到期时间提前到今天）。

        实现走数据库唯一约束（uq_review_target）：直接插入，冲突回退后
        经 _get_by_target 取回已有行更新到期时间。
        失败安静降级：入队异常不阻断做题主流程（与掌握度记账同纪律）。
        """
        target_type = None
        qid = None
        node = None
        try:
            if question_id is not None:
                target_type, qid, node = "question", question_id, kg_node_name
            elif kg_node_name:
                target_type, qid, node = "node", None, kg_node_name
            else:
                return
            item = ReviewItem()
            item.stu_id = stu_id
            item.target_type = target_type
            item.question_id = qid
            item.kg_node_name = node
            if wrong:
                item.due_date = _utcnow()
            db.add(item)
            await db.commit()
        except Exception:
            await db.rollback()
            try:
                if target_type is None:
                    return
                existing = await self._get_by_target(stu_id, target_type, qid, node, db)
                if existing is not None and wrong:
                    existing.due_date = _utcnow()
                    await db.commit()
            except Exception:
                await db.rollback()

    async def _get_by_target(self, stu_id: int, target_type: str, qid: int | None,
                             node: str | None, db: AsyncSession) -> ReviewItem | None:
        query = select(ReviewItem).where(
            ReviewItem.stu_id == stu_id,
            ReviewItem.target_type == target_type,
            ReviewItem.question_id == qid,
            ReviewItem.kg_node_name == node,
        )
        return (await db.execute(query)).scalar_one_or_none()

    async def _get_owned(self, stu_id: int, item_id: int, db: AsyncSession) -> ReviewItem | None:
        query = select(ReviewItem).where(
            ReviewItem.stu_id == stu_id,
            ReviewItem.id == item_id,
        )
        return (await db.execute(query)).scalar_one_or_none()

    async def _attach_stems(self, rows: list[ReviewItem], db: AsyncSession) -> None:
        qids = [r.question_id for r in rows if r.target_type == "question" and r.question_id]
        stems: dict[int, str] = {}
        if qids:
            query = select(Question.question_id, Question.question_description).where(
                Question.question_id.in_(qids),
            )
            for qid, desc in (await db.execute(query)).all():
                stems[qid] = desc
        for r in rows:
            r.question_stem = stems.get(r.question_id) if r.target_type == "question" else None

    def _to_out(self, r: ReviewItem, now: datetime) -> dict:
        overdue = max(0, (now - r.due_date).days)
        return {
            "id": r.id,
            "target_type": r.target_type,
            "question_id": r.question_id,
            "kg_node_name": r.kg_node_name,
            "question_stem": getattr(r, "question_stem", None),
            "card_meta": r.card_meta if r.target_type == CARD_TARGET else None,
            "interval_days": r.interval_days,
            "reps": r.reps,
            "ease_factor": r.ease_factor,
            "due_date": r.due_date,
            "last_result": r.last_result,
            "overdue_days": overdue,
        }
