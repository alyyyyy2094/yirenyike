"""五格能力状态服务（EP-3）。

状态机只用真实作答/操作/回忆/讲解验证证据，不由模型写状态：
- 受助做对 -> helped；独立做对 -> just_learned；
- 隔天或换问题形状/新题独立再做对 -> steady；
- 独立做错降一档（steady->just_learned，just_learned->helped，最低 helped），历史次数保留；
- 新写入必须有 kg_node_uid；缺 UID 不猜不写；原有 StudentKnowledgeMastery 0～5 总账公式不变。
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.unit_of_work import commit_or_flush
from app.models.ability_mastery import StudentAbilityMastery
from app.models.learning_process_event import LearningProcessEvent
from app.services.kg_identity import normalize_uid
from app.services.learning_ability_dimensions import (
    DIMENSION_IDS, STATUSES, STATUS_LABELS, dimension_label, dimensions,
    dimensions_for_node, key_points_for_node, known_complete_nodes,
    match_key_points,
)
from app.services.learning_process_service import process_recording_allowed

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def transition_status(
    status: str,
    *,
    outcome: str,
    independent: bool,
    last_independent_at: datetime | None,
    independent_count: int,
    occurred_at: datetime,
    different_shape: bool = False,
) -> str:
    """纯状态迁移函数；调用方负责次数与时间戳累计。"""
    current = status if status in STATUSES else "unseen"
    when = _naive(occurred_at) or _utcnow()
    last = _naive(last_independent_at)
    if outcome == "correct":
        if not independent:
            return "helped"
        if current == "steady":
            return "steady"
        if int(independent_count or 0) >= 1 and last is not None:
            if different_shape or when.date() != last.date():
                return "steady"
        return "just_learned"
    if outcome == "wrong":
        if not independent:
            return current
        if current == "steady":
            return "just_learned"
        if current == "just_learned":
            return "helped"
        return "helped"
    return current


class AbilityMasteryService:
    async def record_evidence(
        self,
        db: AsyncSession,
        stu_id: int,
        course_id: int,
        kg_node_uid: str | None,
        kg_node_name: str | None,
        dimension: str,
        outcome: str,
        *,
        independent: bool,
        kg_id: int | None = None,
        occurred_at: datetime | None = None,
        different_shape: bool = False,
        commit: bool = True,
    ) -> StudentAbilityMastery | None:
        if dimension not in DIMENSION_IDS or outcome not in ("correct", "wrong"):
            return None
        try:
            uid = normalize_uid(kg_node_uid)
        except ValueError:
            return None
        if not uid:
            return None  # 新写必须有 UID；旧数据缺 UID 留空不猜
        try:
            allowed = await process_recording_allowed(db, stu_id)
        except Exception:
            # 旧测试库缺偏好表时按全局开关兜底；生产表由迁移 010 保证存在。
            allowed = bool(getattr(settings, "LEARNING_FOUNDATION_ENABLED", True))
        if not allowed:
            return None
        when = _naive(occurred_at) or _utcnow()
        known_name = known_complete_nodes().get(uid)
        name = known_name or ((str(kg_node_name).strip() if kg_node_name else None) or None)
        if dimension not in dimensions_for_node(uid, name):
            return None
        row = (await db.execute(select(StudentAbilityMastery).where(
            StudentAbilityMastery.stu_id == stu_id,
            StudentAbilityMastery.course_id == course_id,
            StudentAbilityMastery.kg_node_uid == uid,
            StudentAbilityMastery.dimension == dimension,
        ))).scalar_one_or_none()
        if row is None:
            row = StudentAbilityMastery(
                stu_id=stu_id, course_id=course_id, kg_id=kg_id,
                kg_node_uid=uid, kg_node_name=name, dimension=dimension,
                status="unseen", evidence_count=0, independent_count=0, helped_count=0,
            )
            db.add(row)
        else:
            if kg_id is not None and row.kg_id is None:
                row.kg_id = kg_id
            if name and not row.kg_node_name:
                row.kg_node_name = name
        old_status = row.status or "unseen"
        old_independent_count = int(row.independent_count or 0)
        new_status = transition_status(
            old_status, outcome=outcome, independent=independent,
            last_independent_at=row.last_independent_at,
            independent_count=old_independent_count,
            occurred_at=when, different_shape=different_shape,
        )
        row.status = new_status
        row.evidence_count = int(row.evidence_count or 0) + 1
        row.last_evidence_at = when
        if outcome == "correct" and independent:
            row.independent_count = old_independent_count + 1
            row.last_independent_at = when
        elif outcome == "correct":
            row.helped_count = int(row.helped_count or 0) + 1
        if commit:
            await commit_or_flush(db)
        else:
            await db.flush()
        return row

    async def record_review_evidence(
        self, db, stu_id: int, *, course_id: int | None, kg_id: int | None,
        kg_node_uid: str | None, kg_node_name: str | None, correct: bool,
        independent: bool, different_shape: bool = False,
        occurred_at: datetime | None = None, commit: bool = False,
    ) -> StudentAbilityMastery | None:
        if not course_id or not kg_node_uid:
            return None
        uid = str(kg_node_uid).strip()
        name = known_complete_nodes().get(uid) or (str(kg_node_name).strip() if kg_node_name else None)
        if "remember" not in dimensions_for_node(uid, name):
            return None
        return await self.record_evidence(
            db, stu_id, course_id, kg_node_uid, name, "remember",
            "correct" if correct else "wrong", independent=independent,
            kg_id=kg_id, occurred_at=occurred_at, different_shape=different_shape,
            commit=commit,
        )

    async def has_hint_signal(
        self, db: AsyncSession, stu_id: int, course_id: int | None,
        *, source_id: str | int | None = None, kg_node_uid: str | None = None,
    ) -> bool:
        """受助判定结合 EP-1 的 hint_viewed/explanation_viewed 过程事件。"""
        if source_id is None and not kg_node_uid:
            return False
        criteria = [
            LearningProcessEvent.stu_id == stu_id,
            LearningProcessEvent.event_type.in_(("hint_viewed", "explanation_viewed")),
        ]
        if course_id is not None:
            criteria.append(LearningProcessEvent.course_id == course_id)
        if source_id is not None:
            criteria.append(LearningProcessEvent.source_id == str(source_id))
        else:
            criteria.append(LearningProcessEvent.kg_node_uid == kg_node_uid)
        row = await db.scalar(select(LearningProcessEvent.id).where(*criteria).limit(1))
        return row is not None

    async def get_profile(
        self, db: AsyncSession, stu_id: int, *,
        course_id: int | None = None,
        kg_node_uid: str | None = None,
        dimension: str | None = None,
    ) -> dict:
        criteria = [StudentAbilityMastery.stu_id == stu_id]
        if course_id is not None:
            criteria.append(StudentAbilityMastery.course_id == course_id)
        if kg_node_uid:
            criteria.append(StudentAbilityMastery.kg_node_uid == kg_node_uid.strip())
        if dimension:
            criteria.append(StudentAbilityMastery.dimension == dimension)
        rows = (await db.execute(select(StudentAbilityMastery).where(*criteria).order_by(
            StudentAbilityMastery.course_id,
            StudentAbilityMastery.kg_node_uid,
            StudentAbilityMastery.dimension,
            StudentAbilityMastery.id,
        ))).scalars().all()

        def _item(row=None, *, node_uid: str, node_name: str | None, dim: str) -> dict:
            if row is None:
                status = "unseen"
                return {
                    "id": None,
                    "course_id": course_id,
                    "kg_id": None,
                    "kg_node_uid": node_uid,
                    "kg_node_name": node_name,
                    "dimension": dim,
                    "dimension_label": dimension_label(dim),
                    "status": status,
                    "status_label": STATUS_LABELS[status],
                    "evidence_count": 0,
                    "independent_count": 0,
                    "helped_count": 0,
                    "last_evidence_at": None,
                    "last_independent_at": None,
                    "basis": "暂无有效证据",
                }
            status = row.status if row.status in STATUSES else "unseen"
            basis = (
                f"独立做对 {int(row.independent_count or 0)} 次 / 受助 {int(row.helped_count or 0)} 次"
                f" / 共 {int(row.evidence_count or 0)} 条有效证据"
                if status != "unseen" else "暂无有效证据"
            )
            return {
                "id": row.id,
                "course_id": row.course_id,
                "kg_id": row.kg_id,
                "kg_node_uid": row.kg_node_uid,
                "kg_node_name": row.kg_node_name,
                "dimension": row.dimension,
                "dimension_label": dimension_label(row.dimension),
                "status": status,
                "status_label": STATUS_LABELS[status],
                "evidence_count": int(row.evidence_count or 0),
                "independent_count": int(row.independent_count or 0),
                "helped_count": int(row.helped_count or 0),
                "last_evidence_at": _naive(row.last_evidence_at),
                "last_independent_at": _naive(row.last_independent_at),
                "basis": basis,
            }

        items = [
            _item(row, node_uid=row.kg_node_uid, node_name=row.kg_node_name, dim=row.dimension)
            for row in rows if row.kg_node_uid
        ]
        # 指定节点时补齐未出现的适用格（unseen），保证只读能力格完整。
        uid = (kg_node_uid or "").strip()
        if uid and not dimension:
            name = next((row.kg_node_name for row in rows if row.kg_node_name), None)
            name = name or known_complete_nodes().get(uid)
            existing_dims = {item["dimension"] for item in items}
            for dim in (dimensions_for_node(uid, name) if name else []):
                if dim not in existing_dims:
                    items.append(_item(None, node_uid=uid, node_name=name, dim=dim))
        by_status: dict[str, int] = {}
        by_dimension: dict[str, int] = {}
        for item in items:
            by_status[item["status"]] = by_status.get(item["status"], 0) + 1
            by_dimension[item["dimension"]] = by_dimension.get(item["dimension"], 0) + 1
        return {
            "items": items,
            "summary": {
                "total_items": len(items),
                "by_status": by_status,
                "by_dimension": by_dimension,
            },
            "dimensions": dimensions(),
        }

    async def _record_check_outcome(
        self, db, stu_id, course_id, kg_id, uid, name, dimension, *,
        independent: bool, outcome: str, occurred_at: datetime | None,
        different_shape: bool = False, commit: bool = True,
    ) -> StudentAbilityMastery | None:
        return await self.record_evidence(
            db, stu_id, course_id, uid, name, dimension, outcome,
            independent=independent, kg_id=kg_id, occurred_at=occurred_at,
            different_shape=different_shape, commit=commit,
        )

    async def verify_remember(
        self, db, stu_id: int, course_id: int, kg_node_uid: str | None,
        kg_node_name: str | None, recalled_text: str | None, *,
        small_question_correct: bool = False, saw_answer: bool = False,
        kg_id: int | None = None, required_key_points: list | None = None,
        occurred_at: datetime | None = None, different_shape: bool = False,
        commit: bool = True,
    ) -> dict:
        """remember 验证：自己回忆关键点 + 一道小题确认；看过答案后说对不算独立通过。"""
        uid = str(kg_node_uid or "").strip()
        resolved_name = known_complete_nodes().get(uid) or (
            str(kg_node_name).strip() if kg_node_name else None) or None
        required = list(required_key_points) if required_key_points else key_points_for_node(uid, resolved_name)
        match = match_key_points(recalled_text or "", required)
        key_ok = bool(required) and match["all_hit"]
        when = _naive(occurred_at) or _utcnow()
        if not uid:
            return {
                "dimension": "remember", "recorded": "ignored", "independent": False,
                "status": None, "reason": "缺少知识点 UID，未写入",
                "matched_key_points": match["matched"], "missing_key_points": match["missing"],
            }
        if "remember" not in dimensions_for_node(uid, resolved_name):
            return {
                "dimension": "remember", "recorded": "ignored", "independent": False,
                "status": None, "reason": "该知识点不适用 remember 能力格",
                "matched_key_points": match["matched"], "missing_key_points": match["missing"],
            }
        if saw_answer:
            if small_question_correct or key_ok:
                row = await self._record_check_outcome(
                    db, stu_id, course_id, kg_id, kg_node_uid, resolved_name, "remember",
                    independent=False, outcome="correct", occurred_at=when, commit=commit,
                )
                return {
                    "dimension": "remember", "recorded": "helped" if row else "practiced",
                    "independent": False,
                    "status": row.status if row else None,
                    "reason": "看过答案后说对不算独立通过，只记带帮助",
                    "matched_key_points": match["matched"], "missing_key_points": match["missing"],
                }
            return {
                "dimension": "remember", "recorded": "practiced", "independent": False,
                "status": None, "reason": "看过答案且未形成有效回忆/确认",
                "matched_key_points": match["matched"], "missing_key_points": match["missing"],
            }
        if not small_question_correct:
            return {
                "dimension": "remember", "recorded": "practiced", "independent": False,
                "status": None, "reason": "缺少小题确认，不能记为独立通过",
                "matched_key_points": match["matched"], "missing_key_points": match["missing"],
            }
        if not key_ok:
            row = await self._record_check_outcome(
                db, stu_id, course_id, kg_id, kg_node_uid, resolved_name, "remember",
                independent=False, outcome="correct", occurred_at=when, commit=commit,
            )
            return {
                "dimension": "remember", "recorded": "helped" if row else "practiced",
                "independent": False,
                "status": row.status if row else None,
                "reason": "关键点未全部覆盖或缺少可核对关键点，只记带帮助",
                "matched_key_points": match["matched"], "missing_key_points": match["missing"],
            }
        row = await self._record_check_outcome(
            db, stu_id, course_id, kg_id, kg_node_uid, resolved_name, "remember",
            independent=True, outcome="correct", occurred_at=when,
            different_shape=different_shape, commit=commit,
        )
        return {
            "dimension": "remember", "recorded": "independent" if row else "ignored",
            "independent": bool(row), "status": row.status if row else None,
            "reason": "回忆关键点 + 小题确认独立通过" if row else "缺 UID 或缺少可用证据，未写入",
            "matched_key_points": match["matched"], "missing_key_points": match["missing"],
        }

    async def verify_explain(
        self, db, stu_id: int, course_id: int, kg_node_uid: str | None,
        kg_node_name: str | None, explained_text: str | None = None, *,
        explained_without_reference: bool = False,
        follow_up_available: bool = False,
        follow_up_answered: bool = False,
        used_reference: bool = False,
        kg_id: int | None = None, required_key_points: list | None = None,
        occurred_at: datetime | None = None, different_shape: bool = False,
        commit: bool = True,
    ) -> dict:
        """explain 验证：讲一遍 + Agent 追问；未接上 AI 追问前不伪造独立通过。"""
        uid = str(kg_node_uid or "").strip()
        resolved_name = known_complete_nodes().get(uid) or (
            str(kg_node_name).strip() if kg_node_name else None) or None
        required = list(required_key_points) if required_key_points else key_points_for_node(uid, resolved_name)
        match = match_key_points(explained_text or "", required)
        key_ok = bool(required) and match["all_hit"]
        when = _naive(occurred_at) or _utcnow()
        if not uid:
            return {
                "dimension": "explain", "recorded": "ignored", "independent": False,
                "status": None, "reason": "缺少知识点 UID，未写入",
                "matched_key_points": match["matched"], "missing_key_points": match["missing"],
            }
        if "explain" not in dimensions_for_node(uid, resolved_name):
            return {
                "dimension": "explain", "recorded": "ignored", "independent": False,
                "status": None, "reason": "该知识点不适用 explain 能力格",
                "matched_key_points": match["matched"], "missing_key_points": match["missing"],
            }
        independent = bool(
            key_ok and explained_without_reference and follow_up_available and follow_up_answered
        )
        if independent:
            row = await self._record_check_outcome(
                db, stu_id, course_id, kg_id, kg_node_uid, resolved_name, "explain",
                independent=True, outcome="correct", occurred_at=when,
                different_shape=different_shape, commit=commit,
            )
            return {
                "dimension": "explain", "recorded": "independent" if row else "ignored",
                "independent": bool(row), "status": row.status if row else None,
                "reason": "讲清关键点并答上追问" if row else "缺 UID 或缺少可用证据，未写入",
                "matched_key_points": match["matched"], "missing_key_points": match["missing"],
            }
        if key_ok and (explained_without_reference or used_reference):
            row = await self._record_check_outcome(
                db, stu_id, course_id, kg_id, kg_node_uid, resolved_name, "explain",
                independent=False, outcome="correct", occurred_at=when, commit=commit,
            )
            reason = (
                "当前未接上 AI 追问，只记练过，不点亮独立通过"
                if not (follow_up_available and follow_up_answered)
                else "看过资料/提示或未完整讲清，只记带帮助"
            )
            return {
                "dimension": "explain", "recorded": "helped" if row else "practiced",
                "independent": False, "status": row.status if row else None,
                "reason": reason,
                "matched_key_points": match["matched"], "missing_key_points": match["missing"],
            }
        return {
            "dimension": "explain", "recorded": "practiced", "independent": False,
            "status": None,
            "reason": "缺少讲解或关键点证据，不伪造成绩",
            "matched_key_points": match["matched"], "missing_key_points": match["missing"],
        }

    async def emit_check_event(
        self, db, stu_id: int, course_id: int, kg_id: int | None,
        kg_node_uid: str | None, kg_node_name: str | None, result: dict,
    ) -> None:
        """写入 ability_check 过程事件（失败安静丢弃，不阻断能力核验）。"""
        try:
            from app.schemas.learning_process import ProcessEventIn
            from app.services.learning_process_service import LearningProcessService

            payload = {
                "dimension": result.get("dimension"),
                "result": result.get("recorded"),
                "hit_key_points": len(result.get("matched_key_points") or []),
            }
            event = ProcessEventIn(
                event_type="ability_check", client_event_id=f"ability-{uuid4().hex}"[:64],
                occurred_at=_utcnow(), source_type="study", source_id=str(kg_node_uid or ""),
                course_id=course_id, kg_id=kg_id, kg_node_uid=kg_node_uid,
                kg_node_name=kg_node_name, payload=payload,
            )
            await LearningProcessService().submit_events(stu_id, db, [event])
        except Exception:
            logger.warning("[Ability] ability_check 过程事件写入失败，已安静丢弃", exc_info=True)

    async def backfill_from_records(
        self, db: AsyncSession, *, stu_id: int | None = None, course_id: int | None = None,
        dry_run: bool = False,
    ) -> dict:
        """从既有 ExerciseRecord/OperationRecord/ReviewGradeLog 回填可推导能力状态。

        幂等：按发生顺序重放并覆盖计算值；缺 UID 的记录跳过不猜；算不出的留空。
        """
        if not getattr(settings, "LEARNING_FOUNDATION_ENABLED", True):
            return {"enabled": False, "upserted": 0, "created": 0, "updated": 0,
                    "skipped_missing_uid": 0, "dry_run": dry_run}
        from app.models.exercise_record import ExerciseRecord
        from app.models.operation import OperationQuestion, OperationRecord
        from app.models.consolidation import ReviewGradeLog, ReviewItem
        from app.services.learning_result_rules import result_from_fields

        events: list[dict] = []
        skipped_missing_uid = 0

        ex_query = select(
            ExerciseRecord.do_id, ExerciseRecord.stu_id, ExerciseRecord.course_id,
            ExerciseRecord.kg_id, ExerciseRecord.kg_node_uid, ExerciseRecord.kg_node_name,
            ExerciseRecord.question_id, ExerciseRecord.do_isTrue, ExerciseRecord.do_score,
            ExerciseRecord.do_stu_answer, ExerciseRecord.assisted, ExerciseRecord.created_at,
        ).where(ExerciseRecord.course_id.is_not(None))
        if stu_id is not None:
            ex_query = ex_query.where(ExerciseRecord.stu_id == stu_id)
        if course_id is not None:
            ex_query = ex_query.where(ExerciseRecord.course_id == course_id)
        for (do_id, sid, cid, kid, uid, name, qid, is_true, score, answer,
             assisted, created) in (await db.execute(ex_query)).all():
            if not uid:
                skipped_missing_uid += 1
                continue
            outcome = result_from_fields(is_true, score, answer)
            if outcome not in ("right", "wrong"):
                continue
            events.append({
                "key": (int(sid), int(cid), int(do_id)),
                "stu_id": int(sid), "course_id": int(cid), "kg_id": kid,
                "kg_node_uid": uid, "kg_node_name": name, "question_id": int(qid),
                "outcome": "correct" if outcome == "right" else "wrong",
                "independent": not bool(assisted), "occurred_at": _naive(created),
                "dims": ("understand", "operate"), "source": "exercise",
            })

        op_query = select(OperationRecord).where(OperationRecord.id > 0)
        if stu_id is not None:
            op_query = op_query.where(OperationRecord.stu_id == stu_id)
        for record in (await db.scalars(op_query)).all():
            meta = record.learning_source if isinstance(record.learning_source, dict) else {}
            uid = meta.get("node_uid")
            if not uid:
                skipped_missing_uid += 1
                continue
            cid = meta.get("course_id")
            if course_id is not None and cid not in (None, course_id):
                continue
            if stu_id is not None and record.stu_id != stu_id:
                continue
            if cid is None:
                continue
            events.append({
                "key": (int(record.stu_id), int(cid), int(record.id)),
                "stu_id": int(record.stu_id), "course_id": int(cid), "kg_id": meta.get("kg_id"),
                "kg_node_uid": uid, "kg_node_name": meta.get("node_name") or "",
                "question_id": int(record.question_id),
                "outcome": "correct" if record.is_correct else "wrong",
                "independent": not (record.is_correct and record.first_wrong_idx is not None),
                "occurred_at": _naive(record.created_at), "dims": ("operate",), "source": "operation",
            })

        rg_query = select(ReviewGradeLog).where(ReviewGradeLog.course_id.is_not(None))
        if stu_id is not None:
            rg_query = rg_query.where(ReviewGradeLog.stu_id == stu_id)
        if course_id is not None:
            rg_query = rg_query.where(ReviewGradeLog.course_id == course_id)
        review_rows = (await db.scalars(rg_query)).all()
        if review_rows:
            item_ids = {row.review_item_id for row in review_rows}
            items = {item.id: item for item in (await db.scalars(select(ReviewItem).where(
                ReviewItem.id.in_(item_ids)))).all()}
            for row in review_rows:
                item = items.get(row.review_item_id)
                if item is None:
                    continue
                meta = item.card_meta if isinstance(item.card_meta, dict) else {}
                identity = meta.get("identity") if isinstance(meta.get("identity"), dict) else {}
                uid = meta.get("node_uid") or identity.get("uid") or getattr(item, "kg_node_uid", None)
                if not uid:
                    skipped_missing_uid += 1
                    continue
                if row.grade != "good":
                    continue  # 自评非顺利不伪造独立失败
                events.append({
                    "key": (int(row.stu_id), int(row.course_id), 10**9 + int(row.id)),
                    "stu_id": int(row.stu_id), "course_id": int(row.course_id),
                    "kg_id": meta.get("kg_id") or identity.get("kg_id") or getattr(item, "kg_id", None),
                    "kg_node_uid": uid,
                    "kg_node_name": known_complete_nodes().get(str(uid)) or item.kg_node_name,
                    "question_id": item.question_id or item.id,
                    "outcome": "correct", "independent": False,
                    "occurred_at": _naive(row.created_at), "dims": ("remember",),
                    "source": "review_grade",
                })

        events.sort(key=lambda e: (e["occurred_at"] or datetime.min, e["key"], e["source"]))

        # 重放得出目标状态，按 (stu, course, uid, dim) 汇总
        from app.services.learning_ability_dimensions import dimensions_for_node

        desired: dict[tuple, dict] = {}
        seen_questions: dict[tuple, set[int]] = {}
        known_nodes = known_complete_nodes()
        for ev in events:
            canonical_name = ev["kg_node_name"] or known_nodes.get(ev["kg_node_uid"])
            dims = [dim for dim in ev["dims"]
                    if dim in dimensions_for_node(ev["kg_node_uid"], canonical_name)]
            if not dims:
                continue
            ev["kg_node_name"] = canonical_name
            qkey = (ev["stu_id"], ev["course_id"], ev["kg_node_uid"])
            prev_questions = seen_questions.setdefault(qkey, set())
            different_shape = bool(prev_questions and ev["question_id"] not in prev_questions)
            prev_questions.add(ev["question_id"])
            when = ev["occurred_at"] or _utcnow()
            for dim in dims:
                key = (ev["stu_id"], ev["course_id"], ev["kg_node_uid"], dim)
                state = desired.get(key)
                if state is None:
                    state = {
                        "stu_id": ev["stu_id"], "course_id": ev["course_id"],
                        "kg_id": ev["kg_id"], "kg_node_uid": ev["kg_node_uid"],
                        "kg_node_name": ev["kg_node_name"], "dimension": dim,
                        "status": "unseen", "evidence_count": 0,
                        "independent_count": 0, "helped_count": 0,
                        "last_evidence_at": None, "last_independent_at": None,
                    }
                    desired[key] = state
                old_count = state["independent_count"]
                state["status"] = transition_status(
                    state["status"], outcome=ev["outcome"], independent=ev["independent"],
                    last_independent_at=state["last_independent_at"],
                    independent_count=old_count, occurred_at=when,
                    different_shape=different_shape,
                )
                state["evidence_count"] += 1
                state["last_evidence_at"] = when
                if ev["outcome"] == "correct" and ev["independent"]:
                    state["independent_count"] = old_count + 1
                    state["last_independent_at"] = when
                elif ev["outcome"] == "correct":
                    state["helped_count"] += 1

        created = updated = 0
        if not dry_run and desired:
            existing_rows = {
                (row.stu_id, row.course_id, row.kg_node_uid, row.dimension): row
                for row in (await db.scalars(select(StudentAbilityMastery).where(
                    StudentAbilityMastery.kg_node_uid.is_not(None),
                ))).all()
            }
            for key, state in desired.items():
                row = existing_rows.get(key)
                if row is None:
                    db.add(StudentAbilityMastery(**state))
                    created += 1
                    continue
                changed = False
                for field in (
                    "kg_id", "kg_node_name", "status", "evidence_count",
                    "independent_count", "helped_count", "last_evidence_at",
                    "last_independent_at",
                ):
                    if getattr(row, field) != state[field]:
                        setattr(row, field, state[field])
                        changed = True
                if changed:
                    updated += 1
            await commit_or_flush(db)
        return {
            "enabled": True,
            "events": len(events),
            "nodes": len(desired),
            "upserted": len(desired),
            "created": created,
            "updated": updated,
            "skipped_missing_uid": skipped_missing_uid,
            "dry_run": dry_run,
        }
