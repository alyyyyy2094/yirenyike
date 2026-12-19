"""学习过程事件与有效时间开关服务（EP-1）。

只记录白名单学习动作并做幂等（stu_id + client_event_id），不存鼠标轨迹、
按键内容或剪贴板。总停留与有效时间分开；有效时间单题封顶由配置控制。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.unit_of_work import commit_or_flush
from app.models.consolidation import UserPreference
from app.models.learning_process_event import (
    EVENT_TYPES,
    LearningProcessEvent,
    SOURCE_TYPES,
)

logger = logging.getLogger(__name__)

MAX_EVENT_BATCH = 50
MAX_PAYLOAD_BYTES = 1024
MAX_OWN_WORDS = 500
FUTURE_SKEW = timedelta(minutes=5)
MAX_SOURCE_ID_LENGTH = 64
MAX_CLIENT_EVENT_ID_LENGTH = 64
MAX_NODE_UID_LENGTH = 36
MAX_NODE_NAME_LENGTH = 128

# 计划 3.2.2 的事件载荷白名单：只允许学习动作小字段，不放原题/按键/剪贴板；
# 学生自写想法 own_words 仅限 misconception_feedback 且 choice=other（≤500 字）。
EVENT_PAYLOAD_KEYS = {
    "question_opened": frozenset({"question_id", "view"}),
    "answer_changed": frozenset({"change_count"}),
    "hint_viewed": frozenset({"level"}),
    "explanation_viewed": frozenset({"kind"}),
    "self_assessment": frozenset({"value"}),
    "ability_check": frozenset({"dimension", "result", "hit_key_points"}),
    "misconception_feedback": frozenset({"rule_ids", "choice", "own_words"}),
    "review_recalled": frozenset({"result"}),
    "review_rated": frozenset({"rating"}),
}
FEEDBACK_CHOICES = frozenset({"confirmed", "rejected", "other"})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _to_naive_utc(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _clean_text(value, *, max_length: int, allow_empty: bool = False) -> tuple[bool, str | None]:
    if value is None:
        return True, None
    if not isinstance(value, str):
        return False, None
    text = value.strip()
    if not text:
        return (True, None) if allow_empty else (False, None)
    if len(text) > max_length:
        return False, None
    return True, text


def _clean_positive_int(value) -> tuple[bool, int | None]:
    if value is None:
        return True, None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0 or value >= 2**63:
        return False, None
    return True, value


def validate_event(item) -> tuple[bool, dict | None]:
    """校验单条过程事件；返回 (是否合法, 可落库字段)。"""
    ok, event_type = _clean_text(item.event_type, max_length=40)
    if not ok or event_type not in EVENT_TYPES:
        return False, None
    ok, source_type = _clean_text(item.source_type, max_length=24)
    if not ok or source_type not in SOURCE_TYPES:
        return False, None
    ok, client_event_id = _clean_text(item.client_event_id, max_length=MAX_CLIENT_EVENT_ID_LENGTH)
    if not ok or not client_event_id:
        return False, None
    ok, source_id = _clean_text(item.source_id, max_length=MAX_SOURCE_ID_LENGTH, allow_empty=True)
    if not ok:
        return False, None
    ok, kg_node_uid = _clean_text(item.kg_node_uid, max_length=MAX_NODE_UID_LENGTH, allow_empty=True)
    if not ok:
        return False, None
    ok, kg_node_name = _clean_text(item.kg_node_name, max_length=MAX_NODE_NAME_LENGTH, allow_empty=True)
    if not ok:
        return False, None
    ok, course_id = _clean_positive_int(item.course_id)
    if not ok:
        return False, None
    ok, kg_id = _clean_positive_int(item.kg_id)
    if not ok:
        return False, None
    occurred_at = getattr(item, "occurred_at", None)
    if not isinstance(occurred_at, datetime):
        return False, None
    occurred_at = _to_naive_utc(occurred_at)
    if occurred_at > _utcnow() + FUTURE_SKEW:
        return False, None
    payload = getattr(item, "payload", None)
    if payload is not None:
        if not isinstance(payload, dict):
            return False, None
        allowed_keys = EVENT_PAYLOAD_KEYS.get(event_type, frozenset())
        if set(payload) - allowed_keys:
            return False, None
        if event_type == "misconception_feedback":
            choice = payload.get("choice")
            if choice not in FEEDBACK_CHOICES:
                return False, None
            rule_ids = payload.get("rule_ids")
            if rule_ids is not None:
                if not isinstance(rule_ids, list) or len(rule_ids) > 3:
                    return False, None
                if any(not isinstance(rule_id, str) or not rule_id.strip() or len(rule_id) > 80
                       for rule_id in rule_ids):
                    return False, None
            if "own_words" in payload and choice != "other":
                return False, None
        if "own_words" in payload:
            own_words = payload["own_words"]
            if not isinstance(own_words, str) or not own_words.strip() or len(own_words) > MAX_OWN_WORDS:
                return False, None
        try:
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError):
            return False, None
        if len(encoded) > MAX_PAYLOAD_BYTES:
            return False, None
    return True, {
        "event_type": event_type,
        "source_type": source_type,
        "source_id": source_id,
        "kg_node_uid": kg_node_uid,
        "kg_node_name": kg_node_name,
        "course_id": course_id,
        "kg_id": kg_id,
        "occurred_at": occurred_at,
        "payload": payload,
        "client_event_id": client_event_id,
    }


async def process_recording_allowed(db: AsyncSession, stu_id: int) -> bool:
    """全局地基开关 + 本人过程记录偏好；缺行按默认开启。"""
    if not getattr(settings, "LEARNING_FOUNDATION_ENABLED", True):
        return False
    pref = await db.get(UserPreference, stu_id)
    if pref is None:
        return True
    value = getattr(pref, "process_recording_enabled", True)
    return True if value is None else bool(value)


class LearningProcessService:
    async def submit_events(self, stu_id: int, db: AsyncSession, items: list) -> dict:
        """批量幂等落过程事件；无效条目计数拒绝，关闭记录时接受但不落库。"""
        items = list(items)
        if not await process_recording_allowed(db, stu_id):
            return {"accepted": 0, "ignored": len(items), "rejected": 0}
        prepared: list[dict] = []
        rejected = 0
        for item in items:
            ok, clean = validate_event(item)
            if not ok:
                rejected += 1
                continue
            prepared.append(clean)
        if not prepared:
            return {"accepted": 0, "ignored": 0, "rejected": rejected}
        candidate_ids = {row["client_event_id"] for row in prepared}
        existing = set((await db.execute(
            select(LearningProcessEvent.client_event_id).where(
                LearningProcessEvent.stu_id == stu_id,
                LearningProcessEvent.client_event_id.in_(candidate_ids),
            )
        )).scalars().all())
        seen = set(existing)
        accepted = ignored = 0
        for row in prepared:
            client_id = row["client_event_id"]
            if client_id in seen:
                ignored += 1
                continue
            seen.add(client_id)
            db.add(LearningProcessEvent(stu_id=stu_id, client_event_id=client_id, **{
                key: value for key, value in row.items() if key != "client_event_id"
            }))
            accepted += 1
        if accepted:
            await commit_or_flush(db)
        return {"accepted": accepted, "ignored": ignored, "rejected": rejected}

    async def summary(self, stu_id: int, db: AsyncSession, course_id: int | None = None) -> dict:
        """本人过程事件汇总：只返回计数与最近时间，不返回 payload/原话。"""
        criteria = [LearningProcessEvent.stu_id == stu_id]
        if course_id is not None:
            criteria.append(LearningProcessEvent.course_id == course_id)
        rows = (await db.execute(
            select(
                LearningProcessEvent.event_type,
                LearningProcessEvent.source_type,
                func.count(LearningProcessEvent.id),
                func.max(LearningProcessEvent.occurred_at),
            ).where(*criteria).group_by(
                LearningProcessEvent.event_type,
                LearningProcessEvent.source_type,
            )
        )).all()
        by_event_type: dict[str, int] = {}
        by_source_type: dict[str, int] = {}
        total = 0
        last_event_at = None
        for event_type, source_type, count, latest in rows:
            n = int(count or 0)
            total += n
            if event_type is not None:
                by_event_type[event_type] = by_event_type.get(event_type, 0) + n
            if source_type is not None:
                by_source_type[source_type] = by_source_type.get(source_type, 0) + n
            if latest is not None and (last_event_at is None or latest > last_event_at):
                last_event_at = latest
        return {
            "course_id": course_id,
            "total": total,
            "by_event_type": by_event_type,
            "by_source_type": by_source_type,
            "last_event_at": last_event_at,
        }
