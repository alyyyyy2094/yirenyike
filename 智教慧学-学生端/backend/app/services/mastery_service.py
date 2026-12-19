"""Mastery service for the student knowledge graph closed loop.

Flow:
  exercise submit -> knowledge-unit mastery -> section mastery
  -> chapter mastery -> course mastery.

The course graph uses Chapter nodes for chapters/sections. A leaf Chapter with
no knowledge point children is treated as a virtual knowledge point, matching
the product rule that "a section without knowledge points is itself the
knowledge point".
"""

from app.core.account_scope import service_headers
import logging
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.unit_of_work import commit_or_flush
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning import StudentCourseMastery, StudentKnowledgeMastery
from app.services.graph_snapshot import GraphUnavailable, load_graph_snapshot
from app.services.kg_identity import GraphIdentityIndex

logger = logging.getLogger(__name__)

# 客观判分口径（判对满账 5.0 / 判错零账）：五题型客观码 + 结构操作（operation，
# 判定即状态机全量复算，走通=对——M3 账本闭环与做题闭环同口径）
OBJECTIVE_TYPES = {"single_choice", "multiple_choice", "T_or_F", "choice", "true_false", "operation"}
CONTAINS_RELATION_NAMES = {"包含"}
PASS_DEGREE = 3.0

# 难度加权（掌握度增强 P1，决策记录 2026-10-15）：仅客观题生效——
# 做对按难度给 4.00~5.00（难题更值钱），做错恒 0；主观题仍按得分映射，不叠加。
# 难度缺失/越界回退 d=3（= 4.50）。主观题与存量历史口径不变。
DIFFICULTY_CORRECT_DEGREE = {1: 4.0, 2: 4.25, 3: 4.5, 4: 4.75, 5: 5.0}
DEFAULT_DIFFICULTY = 3


def confidence_of(answered_count: int | None) -> str:
    """证据量分档（纯函数，仅展示/提示，不改分值）：样本越多越可信。

    ≥5 高 / 3~4 中 / 1~2 低 / 0 无。与"答 1 次 = 已掌握"的观感问题对齐。
    """
    n = int(answered_count or 0)
    if n >= 5:
        return "high"
    if n >= 3:
        return "medium"
    if n >= 1:
        return "low"
    return "none"


def _utcnow() -> datetime:
    """UTC 裸值（与全库时钟纪律一致，见技术文档「时钟约定」）。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _apply_decay(degree: float, last_answered_at: datetime | None, now: datetime) -> float:
    """时间衰减（P2）：以半衰期向地板渐近，不归零。

    R = 0.5 ** (Δt_days / HL)；degree<=地板 或 无锚点 → 原值不衰减。
    读取层实时展示、写入层先衰减再加权——两处同公式，以"原值 + 时间戳"为锚，不重复计衰减。
    """
    x = float(degree or 0.0)
    if last_answered_at is None:
        return x
    floor = float(settings.MASTERY_DECAY_FLOOR)
    if x <= floor:
        return x
    delta_days = (now - last_answered_at).total_seconds() / 86400.0
    if delta_days <= 0:
        return x
    r = 0.5 ** (delta_days / float(settings.MASTERY_DECAY_HALF_LIFE_DAYS))
    return round(floor + (x - floor) * r, 4)


# 掌握度置信封顶（P1，2026-12-01）：样本少时不允许直接顶满。
# 归一化建议 {1:0.5, 2:0.8, 3:0.9, >=4:1.0} ×5 = {1:2.5, 2:4.0, 3:4.5, >=4:5.0}。
# 只影响读取/展示/解锁，不回写 student_knowledge_mastery 历史账本。
CONFIDENCE_CAP_BY_ANSWERS = {0: 0.0, 1: 2.5, 2: 4.0, 3: 4.5}
FULL_CONFIDENCE_ANSWERS = 4
UNLOCK_BAR = 3.5  # 0~5 分制下的 0.7 线，与技能树 UNLOCK_BAR 同线
UNLOCK_CONFIDENCE = frozenset({"medium", "high"})


def confidence_cap(answered_count: int | None) -> float:
    """本样本量下允许展示的最高掌握度（0~5）；>=4 次才允许满 5 分。"""
    n = max(0, int(answered_count or 0))
    if n >= FULL_CONFIDENCE_ANSWERS:
        return 5.0
    return CONFIDENCE_CAP_BY_ANSWERS.get(n, 5.0)


def effective_degree(
    degree: float | None,
    answered_count: int | None,
    last_answered_at: datetime | None = None,
    now: datetime | None = None,
) -> float:
    """读取层的有效掌握度：先时间衰减，再按作答次数封顶。

    这是展示/解锁口径，不改变账本原值；写入层仍用 ``_apply_decay`` 的衰减值加权。
    """
    x = _apply_decay(float(degree or 0.0), last_answered_at, now or _utcnow())
    return round(min(max(x, 0.0), confidence_cap(answered_count)), 4)


def unlock_eligible(
    degree: float | None,
    answered_count: int | None,
    last_answered_at: datetime | None = None,
    now: datetime | None = None,
) -> bool:
    """解锁是否达标：有效掌握 ≥0.7 且置信至少 medium（≥3 次作答）。"""
    return (
        effective_degree(degree, answered_count, last_answered_at, now) >= UNLOCK_BAR
        and confidence_of(answered_count) in UNLOCK_CONFIDENCE
    )


class MasteryIdentityConflictError(ValueError):
    """同名账本已有另一图或明确不同UID，禁止改挂并混算历史。"""


class MasteryService:
    """Student knowledge graph mastery service."""

    async def update_knowledge_mastery(
        self,
        stu_id: int,
        course_id: int,
        kg_node_name: str | None,
        question_type: str,
        do_score: Optional[float],
        do_isTrue: Optional[bool],
        db: AsyncSession,
        kg_id: int | None = None,
        kg_node_uid: str | None = None,
        difficulty: int | None = None,
        retried: bool = False,
        commit: bool = True,
        strict: bool = False,
        ability_dimensions: tuple[str, ...] | list[str] | None = None,
        ability_assisted: bool = False,
        ability_different_shape: bool = False,
        ability_source_id: str | int | None = None,
        ability_occurred_at: datetime | None = None,
    ) -> None:
        """Update one knowledge unit after an exercise submission.

        Knowledge unit names come from questions.kg_node_name. For ordinary
        sections this is a real knowledge point; for sections without children
        it can be the section name itself.

        kg_node_uid（AGE n.uid）随题库双写：有值即落库/补齐，缺值保留旧值——
        名字仍是现行挂接主键，uid 供将来基准图重建/别名迁移时锚定身份。

        difficulty：题目难度 1~5（掌握度增强 P1），仅客观题用于加权；缺省回退 d=3。
        """
        if not kg_node_name:
            return

        this_degree = self._calc_degree(question_type, do_score, do_isTrue, difficulty, retried)
        result = await db.execute(
            select(StudentKnowledgeMastery).where(
                StudentKnowledgeMastery.stu_id == stu_id,
                StudentKnowledgeMastery.course_id == course_id,
                StudentKnowledgeMastery.kg_node_name == kg_node_name,
            )
        )
        mastery = result.scalar_one_or_none()

        now = _utcnow()
        if mastery is None:
            mastery = StudentKnowledgeMastery(
                stu_id=stu_id,
                course_id=course_id,
                kg_id=kg_id,
                kg_node_name=kg_node_name,
                kg_node_uid=kg_node_uid or None,
                kg_degree=this_degree,
                answered_count=1,
                correct_count=1 if this_degree >= PASS_DEGREE else 0,
                last_answered_at=now,
            )
            db.add(mastery)
        else:
            # 名字仍为主键；身份冲突必须在任何加权、改挂或flush之前拒绝。
            # 缺UID沿用既有兼容，但无图记录不能猜测属于某张图。
            if mastery.kg_id != kg_id or (
                mastery.kg_node_uid and kg_node_uid and mastery.kg_node_uid != kg_node_uid
            ):
                raise MasteryIdentityConflictError("mastery_identity_conflict")
            old_count = mastery.answered_count or 0
            new_count = old_count + 1
            # P2 时间衰减：先把旧值按"距上次作答时长"衰减，再与本次加权（Δt≈0 时与旧公式一致）。
            base = _apply_decay(float(mastery.kg_degree or 0.0),
                                getattr(mastery, "last_answered_at", None), now)
            mastery.kg_degree = round((base * old_count + this_degree) / new_count, 2)
            mastery.answered_count = new_count
            mastery.last_answered_at = now
            mastery.kg_id = kg_id or mastery.kg_id
            mastery.kg_node_uid = kg_node_uid or mastery.kg_node_uid
            if this_degree >= PASS_DEGREE:
                mastery.correct_count = (mastery.correct_count or 0) + 1

        await db.flush()

        if ability_dimensions:
            await self._record_ability_evidence(
                stu_id, course_id, kg_node_name, kg_node_uid, kg_id,
                question_type, do_score, do_isTrue, db,
                dimensions=ability_dimensions,
                assisted=ability_assisted,
                different_shape=ability_different_shape,
                source_id=ability_source_id,
                occurred_at=ability_occurred_at,
            )

        try:
            await self.sync_course_mastery(stu_id, course_id, db)
        except Exception as exc:
            if strict:
                raise
            logger.error(
                "[MasteryService] failed to sync course mastery stu_id=%s course_id=%s: %s",
                stu_id,
                course_id,
                exc,
                exc_info=True,
            )

        if commit:
            await commit_or_flush(db)

    async def _record_ability_evidence(
        self, stu_id: int, course_id: int, kg_node_name: str | None,
        kg_node_uid: str | None, kg_id: int | None, question_type: str,
        do_score: float | None, do_isTrue: bool | None, db: AsyncSession, *,
        dimensions: tuple[str, ...] | list[str], assisted: bool,
        different_shape: bool, source_id: str | int | None,
        occurred_at: datetime | None,
    ) -> None:
        """五格能力写入挂点：判分结果/受助信号作为同一事务里的维度证据，不写第二套分数。"""
        try:
            if not kg_node_uid or not kg_node_name:
                return
            graded = isinstance(do_isTrue, bool) or do_score is not None
            if not graded:
                return
            correct = (do_isTrue if isinstance(do_isTrue, bool)
                       else bool(do_score is not None and do_score >= 6.0))
            from app.services.learning_ability_dimensions import dimensions_for_node
            from app.services.ability_mastery_service import AbilityMasteryService

            applicable = dimensions_for_node(kg_node_uid, kg_node_name)
            chosen = [dim for dim in dimensions if dim in applicable]
            if not chosen:
                return
            service = AbilityMasteryService()
            effective_assisted = bool(assisted)
            if not effective_assisted and source_id is not None:
                try:
                    effective_assisted = await service.has_hint_signal(
                        db, stu_id, course_id, source_id=source_id, kg_node_uid=kg_node_uid,
                    )
                except Exception:
                    effective_assisted = False
            outcome = "correct" if correct else "wrong"
            for dimension in chosen:
                await service.record_evidence(
                    db, stu_id, course_id, kg_node_uid, kg_node_name, dimension, outcome,
                    independent=not effective_assisted, kg_id=kg_id,
                    occurred_at=occurred_at, different_shape=different_shape, commit=False,
                )
        except Exception:
            logger.warning(
                "[MasteryService] 五格能力状态写入失败，判分/掌握度照常 stu_id=%s course_id=%s node=%s",
                stu_id, course_id, kg_node_name, exc_info=True,
            )

    async def apply_review_feedback(self, stu_id: int, kg_node_name: str | None, rating: str,
                                    db: AsyncSession, *, identity: tuple[int, int, str] | None = None) -> int:
        """SM-2 复习自评回流掌握度（P4；决策记录豁免"入账源唯一＝做题判分"）。

        只调整**已存在**的账本行（不为从未做过的知识点凭空造账本），不动 `answered_count`，
        仅累加 `review_count`。基准取**时间衰减后的有效值**（与读取层同口径）：
        good → min(5, x+0.3)；hard → max(0, x−0.5)；forget → max(地板, x×0.8)。
        返回受影响行数；由调用方在同一事务内提交（失败不阻断评分主链路）。
        """
        if not kg_node_name:
            return 0
        query = select(StudentKnowledgeMastery).where(
            StudentKnowledgeMastery.stu_id == stu_id,
            StudentKnowledgeMastery.kg_node_name == kg_node_name,
        )
        if identity is not None:
            course_id, graph_id, node_uid = identity
            query = query.where(StudentKnowledgeMastery.course_id == course_id,
                                StudentKnowledgeMastery.kg_id == graph_id,
                                StudentKnowledgeMastery.kg_node_uid == node_uid)
        rows = (await db.scalars(query)).all()
        if not rows:
            return 0
        now = _utcnow()
        floor = float(settings.MASTERY_DECAY_FLOOR)
        for row in rows:
            x = _apply_decay(float(row.kg_degree or 0.0), getattr(row, "last_answered_at", None), now)
            if rating == "good":
                x = min(5.0, x + 0.3)
            elif rating == "hard":
                x = max(0.0, x - 0.5)
            else:  # forget / 其它
                x = max(floor, x * 0.8)
            row.kg_degree = round(x, 2)
            row.review_count = int(row.review_count or 0) + 1
            row.last_answered_at = now
        await db.flush()
        return len(rows)

    @staticmethod
    def _calc_degree(
        question_type: str,
        do_score: Optional[float],
        do_isTrue: Optional[bool],
        difficulty: int | None = None,
        retried: bool = False,
    ) -> float:
        """Convert one answer into a 0-5 mastery score.

        客观题按难度加权（做对 4.00~5.00、做错 0）；操作题错步后通过（retried）在
        难度加权值上再 −1.0（钳 ≥0，P3 过程信号）；主观题按得分映射，不叠加难度。
        """
        if question_type in OBJECTIVE_TYPES:
            if not do_isTrue:
                return 0.0
            d = difficulty if isinstance(difficulty, int) and 1 <= difficulty <= 5 else DEFAULT_DIFFICULTY
            base = DIFFICULTY_CORRECT_DEGREE[d]
            return round(max(0.0, base - 1.0) if retried else base, 2)
        if do_score is None:
            return 0.0
        return round(max(0.0, min(5.0, do_score / 10 * 5)), 2)

    async def get_mastery_batch(
        self,
        stu_id: int,
        course_id: int,
        node_names: Optional[list[str]],
        db: AsyncSession,
    ) -> dict[str, Any]:
        """批量查询节点掌握度（P0：图谱染色 / AI 读者画像的轻量数据通道）。

        只查 student_knowledge_mastery 表，不做层级聚合；掌握度归一化为 0~1。
        仅返回有做题记录的节点，"未学过"（无记录）与"学过得 0 分"由
        是否出现在 masteries 中区分。node_names 传入时按其过滤，
        不传则返回该课程全部已作答节点，过滤在 SQL 层完成。
        """
        if node_names == []:
            return {"course_id": course_id, "masteries": {}, "answered_counts": {}, "node_states": {}}
        query = select(StudentKnowledgeMastery).where(
            StudentKnowledgeMastery.stu_id == stu_id,
            StudentKnowledgeMastery.course_id == course_id,
            StudentKnowledgeMastery.answered_count > 0,
        )
        # None 表示全部；显式空列表表示不查询任何节点，不扩大为全课程。
        # 名字直接使用题库/图谱既有出口，不引入第二套归一化逻辑。
        if node_names is not None:
            query = query.where(StudentKnowledgeMastery.kg_node_name.in_(node_names))
        result = await db.execute(query)
        rows = result.scalars().all()
        now = _utcnow()
        masteries = {
            row.kg_node_name: round(effective_degree(
                row.kg_degree, row.answered_count,
                getattr(row, "last_answered_at", None), now,
            ) / 5, 2)
            for row in rows
        }
        answered_counts = {row.kg_node_name: int(row.answered_count or 0) for row in rows}
        node_states = {
            row.kg_node_name: {
                "kg_id": row.kg_id,
                "kg_node_uid": row.kg_node_uid,
                "mastery": masteries[row.kg_node_name],
                "mastery_status": self._mastery_status(masteries[row.kg_node_name]),
                "answered_count": answered_counts[row.kg_node_name],
                "correct_count": int(row.correct_count or 0),
                "confidence": confidence_of(answered_counts[row.kg_node_name]),
                "updated_at": row.updated_at,
            }
            for row in rows
        }
        return {
            "course_id": course_id,
            "masteries": masteries,
            "answered_counts": answered_counts,
            "node_states": node_states,
        }

    @staticmethod
    def _mastery_status(mastery: float) -> str:
        """与现有图谱判色档位一致，不另设掌握度算法；缺记录由消费方标未评估。"""
        if mastery >= 0.7:
            return "mastered"
        if mastery >= 0.3:
            return "learning"
        return "weak"

    async def sync_course_mastery(
        self, stu_id: int, course_id: int, db: AsyncSession
    ) -> dict[str, Any]:
        """Recompute and upsert student_course_mastery for dashboards.

        图谱服务不可用时保留已有 course_mastery 行，不写 0、不抛给调用方，
        避免后台聚合把"图谱故障"落成"学习进度归零"。
        """
        try:
            hierarchy = await self.get_mastery_hierarchy(stu_id, course_id, db)
        except GraphUnavailable as exc:
            logger.warning(
                "[MasteryService] skip course mastery sync, graph unavailable "
                "stu_id=%s course_id=%s: %s", stu_id, course_id, exc,
            )
            return {}
        result = await db.execute(
            select(StudentCourseMastery).where(
                StudentCourseMastery.stu_id == stu_id,
                StudentCourseMastery.course_id == course_id,
            )
        )
        mastery = result.scalar_one_or_none()
        if mastery is None:
            mastery = StudentCourseMastery(
                stu_id=stu_id,
                course_id=course_id,
                course_degree=hierarchy["course_degree"],
                course_process=hierarchy["course_process"],
            )
            db.add(mastery)
        else:
            mastery.course_degree = hierarchy["course_degree"]
            mastery.course_process = hierarchy["course_process"]
        await db.flush()
        return hierarchy

    async def _get_graph(self, course: Course | None, db: AsyncSession) -> KgGraph | None:
        if isinstance(course, int):
            course = await db.get(Course, course)
        # 层级入口已读取课程，直接复用，避免同一次请求重复查 courses。
        if course is None or course.kg_id is None:
            return None
        graph_result = await db.execute(
            select(KgGraph).where(KgGraph.id == course.kg_id)
        )
        return graph_result.scalar_one_or_none()

    async def _get_graph_name(self, course: Course | None, db: AsyncSession) -> Optional[str]:
        graph = await self._get_graph(course, db)
        return graph.graph_name if graph else None

    async def _fetch_graph_data(self, graph_name: str) -> Optional[dict[str, Any]]:
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=30.0) as client:
                resp = await client.get(
                    f"{settings.AI_SERVICE_URL}/kg/graph/data",
                    params={"graph_name": graph_name},
                    headers=service_headers(),
                )
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            logger.error(
                "[MasteryService] failed to fetch graph data graph_name=%s: %s",
                graph_name,
                exc,
            )
            return None

    @staticmethod
    def _parse_hierarchy(data: dict[str, Any]) -> dict[str, Any]:
        nodes = data.get("nodes", [])
        edges = data.get("edges", [])
        node_map = {n["id"]: n for n in nodes if "id" in n}

        chapter_contains_targets: set[str] = set()
        chapter_children: dict[str, list[dict[str, Any]]] = {}
        chapter_knowledge_points: dict[str, list[dict[str, Any]]] = {}

        for edge in edges:
            if edge.get("relationship_name") not in CONTAINS_RELATION_NAMES:
                continue
            source = node_map.get(edge.get("source"))
            target = node_map.get(edge.get("target"))
            if not source or not target:
                continue

            source_is_chapter = source.get("type") == "Chapter"
            target_is_chapter = target.get("type") == "Chapter"
            if source_is_chapter and target_is_chapter:
                chapter_contains_targets.add(edge["target"])
                chapter_children.setdefault(edge["source"], []).append(target)
            elif source_is_chapter and not target_is_chapter:
                chapter_knowledge_points.setdefault(edge["source"], []).append(target)

        top_level_chapters = [
            node
            for node in nodes
            if node.get("type") == "Chapter" and node.get("id") not in chapter_contains_targets
        ]
        top_level_chapters.sort(key=lambda node: node.get("name", ""))

        return {
            "top_level_chapters": top_level_chapters,
            "chapter_children": chapter_children,
            "chapter_knowledge_points": chapter_knowledge_points,
            "node_map": node_map,
        }

    async def get_mastery_hierarchy(
        self, stu_id: int, course_id: int, db: AsyncSession,
        *, graph_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        course_result = await db.execute(
            select(Course).where(Course.course_id == course_id)
        )
        course = course_result.scalar_one_or_none()
        course_name = course.course_name if course else f"course-{course_id}"
        if course is None or course.kg_id is None:
            return self._empty_hierarchy(course_id, course_name)

        mastery_result = await db.execute(
            select(StudentKnowledgeMastery).where(
                StudentKnowledgeMastery.stu_id == stu_id,
                StudentKnowledgeMastery.course_id == course_id,
                StudentKnowledgeMastery.kg_id == course.kg_id,
                StudentKnowledgeMastery.answered_count > 0,
            )
        )
        mastery_rows = mastery_result.scalars().all()

        graph = await self._get_graph(course, db)
        if graph is None:
            return self._empty_hierarchy(course_id, course_name)

        # 图谱染色网关已拉过同一张图时复用结果；否则走版本化快照，避免每次拉全图。
        if graph_data is not None:
            data = graph_data
        else:
            try:
                data = (await load_graph_snapshot(graph, self._fetch_graph_data)).data
            except GraphUnavailable as exc:
                # 图谱服务不可用与"课程未绑图"是两回事：不能把故障渲染成 0 掌握度，
                # 否则前端会把整张图涂成"未学"，掌握度看起来像真实结论。
                logger.error(
                    "[MasteryService] graph snapshot unavailable course=%s graph=%s: %s",
                    course_id, getattr(graph, "graph_name", None), exc,
                )
                raise GraphUnavailable(
                    "知识图谱服务暂不可用，掌握度暂不可计算，请稍后重试"
                ) from exc
        if data is None:
            raise GraphUnavailable("知识图谱数据为空，掌握度暂不可计算")

        # UID 优先、名字回退：改名后旧名字行按 UID 归到当前图名字；重建后 UID
        # 变化则由新 UID 决定，旧同名行不借给新节点。同名多节点只在空 UID 时拒绝。
        identity = GraphIdentityIndex(data.get("nodes", []))
        rows_by_name: dict[str, list] = {}
        for row in mastery_rows:
            node = identity.resolve(row.kg_node_name, row.kg_node_uid)
            if node is None:
                continue
            current_name = str(node.get("name") or "").strip()
            if current_name:
                rows_by_name.setdefault(current_name, []).append(row)
        now = _utcnow()
        degree_map: dict[str, float] = {}
        answered_map: dict[str, int] = {}
        correct_map: dict[str, int] = {}
        confidence_map: dict[str, float] = {}
        for name, rows in rows_by_name.items():
            total = sum(max(0, int(row.answered_count or 0)) for row in rows)
            if total <= 0:
                continue
            weighted = sum(
                effective_degree(
                    row.kg_degree, row.answered_count,
                    getattr(row, "last_answered_at", None), now,
                ) * max(0, int(row.answered_count or 0))
                for row in rows
            )
            degree_map[name] = weighted / total
            answered_map[name] = total
            correct_map[name] = sum(int(row.correct_count or 0) for row in rows)
            confidence_map[name] = confidence_of(total)
        nodes_by_name = identity.name_groups

        hierarchy = self._parse_hierarchy(data)
        chapters = [
            self._build_chapter_node(
                chapter,
                hierarchy["chapter_children"],
                hierarchy["chapter_knowledge_points"],
                degree_map,
                answered_map,
                correct_map,
                confidence_map,
            )
            for chapter in hierarchy["top_level_chapters"]
        ]

        # 跨章共享知识点仍各章展示，课程汇总只按唯一名字学习单元计一次。
        units = self._unique_learning_units(chapters)
        assigned_names = {unit["name"] for unit in units}
        # 无章、知识点下的包含边或纯章节环都可能使真实知识点不在章树中。
        # 仍读取原账本并计入课程，不伪造章/包含边，不给同名或UID冲突借掌握度。
        unassigned = [self._knowledge_point_node(
            name, degree_map, answered_map, correct_map, confidence_map,
        )
            for name, nodes in nodes_by_name.items()
            if name and len(nodes) == 1 and nodes[0].get("type") != "Chapter"
            and name not in assigned_names]
        units = self._unique_learning_units(chapters, unassigned)
        course_degree = self._avg([unit["degree"] for unit in units])
        course_process = self._avg([1.0 if unit["answered_count"] > 0 else 0.0 for unit in units])

        return {
            "course_id": course_id,
            "course_name": course_name,
            "course_degree": course_degree,
            "course_process": course_process,
            "chapters": chapters,
            "unassigned_knowledge_points": unassigned,
        }

    def _build_chapter_node(
        self,
        chapter: dict[str, Any],
        chapter_children: dict[str, list[dict[str, Any]]],
        chapter_knowledge_points: dict[str, list[dict[str, Any]]],
        degree_map: dict[str, float],
        answered_map: dict[str, int],
        correct_map: dict[str, int],
        confidence_map: dict[str, str] | None = None,
        on_path: frozenset = frozenset(),
    ) -> dict[str, Any]:
        chapter_id = chapter["id"]
        section_nodes = chapter_children.get(chapter_id, [])
        direct_kps = chapter_knowledge_points.get(chapter_id, [])

        # 防环兜底：跳过已在当前递归路径上的章节（数据层自环/循环包含边兜底，
        # 避免建树无限递归爆栈）
        section_nodes = [s for s in section_nodes if s.get("id") not in on_path | {chapter_id}]
        sections = [
            self._build_chapter_node(
                section,
                chapter_children,
                chapter_knowledge_points,
                degree_map,
                answered_map,
                correct_map,
                confidence_map,
                on_path=on_path | {chapter_id},
            )
            for section in section_nodes
        ]

        kp_nodes = [
            self._knowledge_point_node(
                kp.get("name", ""), degree_map, answered_map, correct_map, confidence_map,
            )
            for kp in direct_kps
        ]

        if not chapter_children.get(chapter_id) and not kp_nodes:
            # Product rule: a section without knowledge points is itself a
            # practiceable knowledge unit.
            kp_nodes.append(
                self._knowledge_point_node(
                    chapter.get("name", ""),
                    degree_map,
                    answered_map,
                    correct_map,
                    confidence_map,
                    is_virtual=True,
                )
            )

        # 不平均已经四舍五入的小节均值，避免布局和多父挂接改变权重。
        units = self._unique_learning_units(sections, kp_nodes)
        child_degrees = [unit["degree"] for unit in units]
        child_processes = [1.0 if unit["answered_count"] > 0 else 0.0 for unit in units]

        return {
            "name": chapter.get("name", ""),
            "degree": self._avg(child_degrees),
            "process": self._avg(child_processes),
            "sections": sections,
            "knowledge_points": kp_nodes,
        }

    @staticmethod
    def _unique_learning_units(chapters, knowledge_points=()):
        """按现行名字主键收集唯一叶学习单元，仅汇总，不改变树的展示。"""
        by_name = {point["name"]: point for point in knowledge_points if point["name"]}
        pending = list(chapters)
        while pending:
            chapter = pending.pop()
            for point in chapter["knowledge_points"]:
                if point["name"]:
                    by_name.setdefault(point["name"], point)
            pending.extend(chapter["sections"])
        return list(by_name.values())

    @staticmethod
    def _knowledge_point_node(
        name: str,
        degree_map: dict[str, float],
        answered_map: dict[str, int],
        correct_map: dict[str, int],
        confidence_map: dict[str, str] | None = None,
        is_virtual: bool = False,
    ) -> dict[str, Any]:
        node = {
            "name": name,
            "degree": degree_map.get(name, 0.0),
            "answered_count": answered_map.get(name, 0),
            "correct_count": correct_map.get(name, 0),
            "confidence": (confidence_map or {}).get(name, "none"),
        }
        if is_virtual:
            node["is_virtual"] = True
        return node

    @staticmethod
    def _avg(values: list[float]) -> float:
        return round(sum(values) / len(values), 2) if values else 0.0

    @staticmethod
    def _empty_hierarchy(course_id: int, course_name: str) -> dict[str, Any]:
        return {
            "course_id": course_id,
            "course_name": course_name,
            "course_degree": 0.0,
            "course_process": 0.0,
            "chapters": [],
            "unassigned_knowledge_points": [],
        }
