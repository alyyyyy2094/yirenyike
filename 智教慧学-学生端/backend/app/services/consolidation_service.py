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
import logging
from app.core.account_scope import service_headers
from app.core.unit_of_work import commit_or_flush, reset_session_after_error
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException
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
LEARNING_RECALL = "learning_recall"
METHOD_RECALL = "method_recall"
CARD_BATCH_LIMIT = 10

logger = logging.getLogger(__name__)


from app.services.stuck_point_service import StuckPointService  # 共用卡点校验与持久化
def _utcnow() -> datetime:
    """当前 UTC 时间（剥成 naive，与 DateTime 列的 func.now() 存储形态一致）"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def course_id_from_card_meta(meta) -> int | None:
    """从复习项快照解析课程：优先顶层 course_id，其次卡片身份里的 course_id。

    快照来自 Python 写入，但历史行可能缺字段或类型不规整；解析失败返回 None，
    不把猜测值写进课程级归因。
    """
    payload = meta if isinstance(meta, dict) else {}
    identity = payload.get("identity")
    identity = identity if isinstance(identity, dict) else {}
    for raw in (payload.get("course_id"), identity.get("course_id")):
        if raw is None:
            continue
        try:
            return int(raw)
        except (TypeError, ValueError):
            continue
    return None


async def resolve_review_course_id(db: AsyncSession, item: ReviewItem) -> int | None:
    """评分流水写入课程：卡片快照优先，题目型回查题目归属，推不出留空。"""
    course_id = course_id_from_card_meta(item.card_meta)
    if course_id is not None:
        return course_id
    if item.target_type == "question" and item.question_id is not None:
        return await db.scalar(
            select(Question.course_id).where(Question.question_id == item.question_id))
    return None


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
        payload = data.model_dump(exclude_unset=True)
        for key, value in payload.items():
            # 可空字段显式传null表示清除；省略字段保留原值，非空档位不写null。
            if value is not None or key in ("exam_date", "goal"):
                setattr(pref, key, value)
        await commit_or_flush(db)
        await db.refresh(pref)
        return pref

    @staticmethod
    def _blank(stu_id: int) -> UserPreference:
        pref = UserPreference()
        pref.stu_id = stu_id
        pref.explanation_style = "neutral"
        pref.strictness = "direct"
        pref.answer_policy = "full"
        pref.examples_first = False
        pref.pace = "normal"
        pref.personalization = True
        pref.process_recording_enabled = True
        return pref


class ReviewService:
    async def study(self, stu_id, item_id, db, *, reveal=False):
        """自评卡只读材料，首次返回回忆提示，核对时返回已有参考。"""
        from app.core.account_scope import visible
        item = await self._get_owned(stu_id, item_id, db)
        if item is None:
            raise HTTPException(404, "复习项不存在")
        if (item.card_meta or {}).get("kind") in (LEARNING_RECALL, METHOD_RECALL):
            raise HTTPException(409, "请从独立复测入口打开这张卡")
        prompt, answer = item.kg_node_name, None
        if item.target_type == "question":
            question = await db.scalar(select(Question).where(
                Question.question_id == item.question_id, visible(Question, stu_id)))
            if question is None:
                raise HTTPException(409, "复习题目已不可用")
            prompt = question.question_description
            if reveal:
                answer = dict(text=question.question_answer, explanation=question.question_explanation)
        elif reveal and item.target_type == "card":
            meta = item.card_meta or {}
            if meta.get("identity") and await self._feedback_identity(stu_id, item, db) is None:
                raise HTTPException(409, "复习资料的课程或图谱已不可用")
            if meta.get("description"):
                answer = dict(text=meta["description"], source=meta.get("source"), chapter_path=meta.get("chapter_path"))
        return dict(item_id=item.id, target_type=item.target_type, prompt=prompt, due_date=item.due_date,
                    stage="recall" if not reveal else "check" if answer else "reference_unavailable",
                    reference=answer)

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

    @staticmethod
    def schedule_rating(item: ReviewItem, rating: str, now: datetime) -> None:
        ef = item.ease_factor
        if rating == "good":
            item.reps += 1
            if item.reps == 1:
                item.interval_days = 1
            elif item.reps == 2:
                item.interval_days = 6
            else:
                item.interval_days = max(1, round(item.interval_days * ef))
            ef = min(EASE_MAX, ef + 0.02)
        elif rating == "hard":
            item.reps += 1
            item.interval_days = max(item.interval_days, 1)
            ef = max(EASE_MIN, ef - 0.15)
        else:  # forget
            item.reps = 0
            item.interval_days = 1
            ef = max(EASE_MIN, ef - 0.20)
        item.ease_factor = ef
        item.last_result = rating
        next_days = 1 if rating == "forget" else max(item.interval_days, 1)
        item.due_date = now + timedelta(days=next_days)

    async def grade(self, stu_id: int, item_id: int, data: ReviewGradeRequest, db: AsyncSession) -> ReviewItem | None:
        item, _ = await self.grade_with_effects(stu_id, item_id, data, db, scoped=False)
        return item

    async def grade_with_effects(self, stu_id: int, item_id: int, data: ReviewGradeRequest,
                                 db: AsyncSession, *, scoped: bool = True,
                                 commit: bool = True) -> tuple[ReviewItem | None, int]:
        item = await self._get_owned(stu_id, item_id, db)
        if item is None:
            return None, 0
        if (item.card_meta or {}).get("kind") in (LEARNING_RECALL, METHOD_RECALL):
            raise HTTPException(409, "这张复习卡需要作答才能更新排期")
        expected = getattr(data, "expected_due_date", None)
        if expected is not None:
            if expected.tzinfo is not None:
                expected = expected.astimezone(timezone.utc).replace(tzinfo=None)
            if expected != item.due_date:
                raise HTTPException(409, "复习项排期已变化，请刷新后核对")
        self.schedule_rating(item, data.rating, _utcnow())
        # P4 复习自评回流掌握度：只调整已存在账本、不动做题次数；失败不阻断评分主链路
        node_name = item.kg_node_name
        if node_name is None and item.target_type == "question" and item.question_id:
            node_name = await db.scalar(
                select(Question.kg_node_name).where(Question.question_id == item.question_id))
        from app.services.mastery_service import MasteryService
        affected = 0
        ability_identity = None
        try:
            ability_identity = await self._feedback_identity(stu_id, item, db)
        except Exception:
            ability_identity = None
        if scoped:
            if ability_identity is not None:
                node_name, anchor = ability_identity
                affected = await MasteryService().apply_review_feedback(stu_id, node_name, data.rating, db, identity=anchor)
        else:
            try:
                affected = await MasteryService().apply_review_feedback(stu_id, node_name, data.rating, db)
            except Exception:
                logger.warning("[Review] 复习自评回流掌握度失败，评分照常 stu_id=%s node=%s",
                               stu_id, node_name, exc_info=True)
        # 复习自评成功只记 remember 带帮助证据（看参考后自评不伪造独立通过）；失败不阻断评分主链路
        if ability_identity is not None and data.rating == "good":
            try:
                from app.services.ability_mastery_service import AbilityMasteryService

                name, (ability_course, ability_kg, ability_uid) = ability_identity
                await AbilityMasteryService().record_review_evidence(
                    db, stu_id, course_id=ability_course, kg_id=ability_kg,
                    kg_node_uid=ability_uid, kg_node_name=name, correct=True,
                    independent=False, occurred_at=_utcnow(),
                )
            except Exception:
                logger.warning("[Review] 五格能力 remember 自评证据写入失败，评分照常",
                               stu_id=stu_id, exc_info=True)
        # 评分流水（学习周报"复习完成数"数据源）：与评分同一事务，原子落库
        db.add(ReviewGradeLog(
            stu_id=stu_id,
            review_item_id=item.id,
            target_type=item.target_type,
            grade=data.rating,
            course_id=await resolve_review_course_id(db, item),
        ))
        if commit:
            await commit_or_flush(db)
        else:
            await db.flush()
        await db.refresh(item)
        return item, affected

    async def _feedback_identity(self, stu_id, item, db):
        from app.core.account_scope import visible
        from app.models.course import Course
        if item.target_type == "question":
            question = await db.scalar(select(Question).where(
                Question.question_id == item.question_id, visible(Question, stu_id)))
            if question is None or (item.kg_node_name is not None and item.kg_node_name != question.kg_node_name):
                return None
            name, course_id, kg_id, uid = (
                question.kg_node_name, question.course_id, question.kg_id, question.kg_node_uid)
        else:
            anchor = (item.card_meta or {}).get("identity") or {}
            name, course_id, kg_id, uid = (
                item.kg_node_name, anchor.get("course_id"), anchor.get("kg_id"), anchor.get("uid"))
        if not all((name, course_id, kg_id, uid)):
            return None
        course = await db.scalar(select(Course).join(KgGraph, KgGraph.id == Course.kg_id).where(
            Course.course_id == course_id, Course.kg_id == kg_id,
            visible(Course, stu_id), visible(KgGraph, stu_id)))
        return (name, (course_id, kg_id, uid)) if course is not None else None

    async def remove(self, stu_id: int, item_id: int, db: AsyncSession) -> bool:
        item = await self._get_owned(stu_id, item_id, db)
        if item is None:
            return False
        await db.delete(item)
        await commit_or_flush(db)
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

        from app.services.course_scope import load_scope
        course, _, nodes = await load_scope(db)
        from app.services.mastery_service import MasteryService
        current_graph = await MasteryService()._get_graph_name(course, db)
        if graph_name is not None and graph_name != current_graph:
            raise ValueError("闪卡仅支持当前课程图")
        graph_name = current_graph
        graph_nodes = await self._fetch_graph_nodes(graph_name)
        if graph_nodes is None:
            raise RuntimeError("graph_unavailable")
        chunk_sources = await self._load_chunk_sources(db, graph_name, clean)

        created: list[str] = []
        skipped: list[dict] = []
        due = _utcnow() + timedelta(days=1)
        for name in clean:
            node = nodes.get(name)
            if node is None:
                skipped.append({"kg_node_name": name, "reason": "ambiguous_or_missing_node"})
                continue
            description = graph_nodes.get(name)
            if not description:
                skipped.append({"kg_node_name": name, "reason": "not_in_graph"})
                continue
            existing = await self._get_by_target(stu_id, CARD_TARGET, None, name, db)
            if existing is not None:
                anchor = (existing.card_meta or {}).get("identity")
                same = anchor == {"course_id": course.course_id, "kg_id": course.kg_id, "uid": node.get("uid")}
                skipped.append({"kg_node_name": name, "reason": "exists" if same else "identity_conflict"})
                continue
            source_info = chunk_sources.get(name) or {}
            item = ReviewItem()
            item.stu_id = stu_id
            item.target_type = CARD_TARGET
            item.question_id = None
            item.kg_node_name = name
            item.card_meta = {
                "identity": {"course_id": course.course_id, "kg_id": course.kg_id, "uid": node.get("uid")},
                "description": description,
                "chapter_path": source_info.get("chapter_path"),
                "source": source_info.get("source"),
            }
            item.due_date = due
            try:
                # 保存点逐卡 flush：并发撞 uq_review_target 只回退本卡
                async with db.begin_nested():
                    db.add(item)
                    await db.flush()
                created.append(name)
            except IntegrityError:
                skipped.append({"kg_node_name": name, "reason": "exists"})
        await commit_or_flush(db)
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
                    headers=service_headers(),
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
                      kg_node_name: str | None = None, wrong: bool = True, *, transactional: bool = False) -> None:
        """判分后入队（upsert：同目标已有项只把到期时间提前到今天）。

        实现走数据库唯一约束（uq_review_target）：直接插入，冲突回退后
        经 _get_by_target 取回已有行更新到期时间。
        失败安静降级：入队异常不阻断做题主流程（与掌握度记账同纪律）。
        """
        if transactional:
            # 任务回执持有学生行锁并在外层统一提交，失败传播；不能回滚后假报成功。
            target = "question" if question_id is not None else "node"
            if question_id is None and not kg_node_name:
                return
            existing = await self._get_by_target(stu_id, target, question_id, kg_node_name, db)
            if existing is None:
                existing = ReviewItem(stu_id=stu_id, target_type=target, question_id=question_id, kg_node_name=kg_node_name)
                now = _utcnow()
                existing.due_date = now if wrong else now + timedelta(days=1)
                db.add(existing)
            elif wrong:
                existing.due_date = _utcnow()
            await db.flush()
            return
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
            now = _utcnow()
            item.due_date = now if wrong else now + timedelta(days=1)
            db.add(item)
            await commit_or_flush(db)
        except Exception:
            logger.exception(
                "复习入队失败，回退 upsert stu_id=%s target=%s question=%s node=%s",
                stu_id, target_type, qid, node,
            )
            await reset_session_after_error(db)
            try:
                if target_type is None:
                    return
                existing = await self._get_by_target(stu_id, target_type, qid, node, db)
                if existing is not None and wrong:
                    existing.due_date = _utcnow()
                    await commit_or_flush(db)
            except Exception:
                logger.exception(
                    "复习入队最终失败 stu_id=%s target=%s question=%s node=%s",
                    stu_id, target_type, qid, node,
                )
                await reset_session_after_error(db)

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
        meta = r.card_meta if r.target_type == CARD_TARGET else None
        if meta and meta.get("kind") in (LEARNING_RECALL, METHOD_RECALL):
            meta = {key: meta[key] for key in ("kind", "title", "verified_at", "preferred_label") if key in meta}
        return {
            "id": r.id,
            "target_type": r.target_type,
            "question_id": r.question_id,
            "kg_node_name": r.kg_node_name,
            "question_stem": getattr(r, "question_stem", None),
            "card_meta": meta,
            "interval_days": r.interval_days,
            "reps": r.reps,
            "ease_factor": r.ease_factor,
            "due_date": r.due_date,
            "last_result": r.last_result,
            "overdue_days": overdue,
        }
