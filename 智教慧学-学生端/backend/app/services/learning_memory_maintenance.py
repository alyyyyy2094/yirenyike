"""学习记忆保留清理：计划、审批令牌与运行监控。

清理永不自动执行：
1. 定时任务或维护者生成计划（只读）；
2. 维护者复核计划后用服务令牌签名审批；
3. 计划 ID 未变化且令牌未过期时才执行。

只处理 evidence 的软删除和已删除 evidence 的物理清理；fact/abstract 不自动清理。
"""
from __future__ import annotations

import hashlib
import hmac
import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.config import settings
from app.models.learning_run import LearningMemoryNode
from app.services.learning_memory_quality import (
    DELETED_RETENTION_DAYS,
    EVIDENCE_RETENTION_DAYS,
    MAX_EVIDENCE_PER_ANCHOR,
    LearningMemoryQualityService,
    cleanup_candidates,
)

PLAN_TTL_MINUTES = 30
PLAN_VERSION = "learning-memory-cleanup.v1"
_SIGNING_CONTEXT = "learning-memory-cleanup-approval.v1"
_BOUNDARY = (
    "清理计划只处理 evidence 的保留期/超量软删除和已删除 evidence 的物理清理；"
    "fact/abstract、掌握度、复习、弱点画像和原始学习账本都不受影响。"
)

_METRICS: dict = {
    "plans": 0,
    "applies": 0,
    "soft_deleted": 0,
    "purged": 0,
    "last_plan_at": None,
    "last_apply_at": None,
    "last_plan_id": None,
    "last_error": None,
}


class PlanChanged(RuntimeError):
    """审批后候选集发生变化，必须重新生成计划。"""

    def __init__(self, current_plan: dict):
        super().__init__("清理候选已变化，请重新生成并审批计划")
        self.current_plan = current_plan


class ApprovalInvalid(RuntimeError):
    """审批令牌缺失、过期或不匹配。"""


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _fingerprint(items: list[dict], policy: dict) -> str:
    payload = {
        "version": PLAN_VERSION,
        "policy": policy,
        "items": sorted(
            f"{item['student_id']}:{item['course_id']}:{item['node_id']}:{item['action']}"
            for item in items
        ),
    }
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:20]


def _plan_digest(plan: dict) -> str:
    public = {key: value for key, value in plan.items() if not key.startswith("_")}
    return hashlib.sha256(_canonical(public).encode("utf-8")).hexdigest()


def sign_plan(plan: dict) -> str:
    message = (
        f"{_SIGNING_CONTEXT}|{plan['plan_id']}|{plan['expires_at']}|{_plan_digest(plan)}"
    )
    return hmac.new(
        settings.SERVICE_TOKEN.encode("utf-8"), message.encode("utf-8"), hashlib.sha256,
    ).hexdigest()


def verify_plan(plan: dict, approval_token: str, *, now: datetime | None = None) -> None:
    if not approval_token:
        raise ApprovalInvalid("缺少审批令牌")
    expires_at = str(plan.get("expires_at") or "")
    if not expires_at:
        raise ApprovalInvalid("计划缺少过期时间")
    try:
        expiry = datetime.fromisoformat(expires_at)
    except ValueError as exc:
        raise ApprovalInvalid("计划过期时间格式不正确") from exc
    now = now or _now()
    if expiry <= now:
        raise ApprovalInvalid("审批计划已过期，请重新生成")
    expected = sign_plan(plan)
    if not hmac.compare_digest(expected, str(approval_token)):
        raise ApprovalInvalid("审批令牌与计划不匹配")


def _field(row, key: str):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _public_item(row, *, student_id: int, course_id: int, action: str, reason: str) -> dict:
    return {
        "student_id": int(student_id),
        "course_id": int(course_id),
        "node_id": _field(row, "id"),
        "action": action,
        "reason": reason,
        "node_type": _field(row, "node_type"),
        "method": _field(row, "method"),
        "detail_key": _field(row, "detail_key"),
        "section_uid": _field(row, "section_uid"),
        "claim": str(_field(row, "claim") or "")[:300],
    }


def public_plan(plan: dict) -> dict:
    return {key: value for key, value in plan.items() if not key.startswith("_")}


def _metrics_snapshot() -> dict:
    return {**_METRICS, "boundary": _BOUNDARY}


def _record_error(exc: Exception) -> None:
    _METRICS["last_error"] = f"{type(exc).__name__}: {str(exc)[:240]}"


class LearningMemoryMaintenanceService:
    async def build_plan(
        self, db, *, student_id: int | None = None, course_id: int | None = None,
        evidence_retention_days: int = EVIDENCE_RETENTION_DAYS,
        max_evidence_per_anchor: int = MAX_EVIDENCE_PER_ANCHOR,
        deleted_retention_days: int = DELETED_RETENTION_DAYS,
        now: datetime | None = None,
        record: bool = True,
    ) -> dict:
        """只读生成清理计划；按学生+课程分组复用保留策略。"""
        now = now or _now()
        query = select(LearningMemoryNode)
        if student_id is not None:
            query = query.where(LearningMemoryNode.stu_id == int(student_id))
        if course_id is not None:
            query = query.where(LearningMemoryNode.course_id == int(course_id))
        rows = (await db.execute(
            query.order_by(LearningMemoryNode.stu_id, LearningMemoryNode.course_id)
        )).scalars().all()

        grouped: dict[tuple[int, int], list] = defaultdict(list)
        for row in rows:
            grouped[(int(row.stu_id), int(row.course_id))].append(row)

        items: list[dict] = []
        candidates_by_group: dict[tuple[int, int], dict] = {}
        for (stu_id, course), group_rows in grouped.items():
            candidates = cleanup_candidates(
                group_rows, now=now,
                evidence_retention_days=evidence_retention_days,
                max_evidence_per_anchor=max_evidence_per_anchor,
                deleted_retention_days=deleted_retention_days,
            )
            candidates_by_group[(stu_id, course)] = candidates
            for row in candidates["soft_delete"]:
                items.append(_public_item(
                    row, student_id=stu_id, course_id=course,
                    action="soft_delete", reason=row["reason"],
                ))
            for row in candidates["purge"]:
                items.append(_public_item(
                    row, student_id=stu_id, course_id=course,
                    action="purge", reason=row["reason"],
                ))

        policy = {
            "evidence_retention_days": int(evidence_retention_days),
            "max_evidence_per_anchor": int(max_evidence_per_anchor),
            "deleted_retention_days": int(deleted_retention_days),
        }
        plan_id = _fingerprint(items, policy)
        plan = {
            "version": PLAN_VERSION,
            "plan_id": plan_id,
            "created_at": _iso(now),
            "expires_at": _iso(now + timedelta(minutes=PLAN_TTL_MINUTES)),
            "policy": policy,
            "scope": {"student_id": student_id, "course_id": course_id},
            "summary": {
                "students": len({item["student_id"] for item in items}),
                "courses": len({(item["student_id"], item["course_id"]) for item in items}),
                "soft_delete": sum(1 for item in items if item["action"] == "soft_delete"),
                "purge": sum(1 for item in items if item["action"] == "purge"),
                "total": len(items),
            },
            "items": items,
            "approval": {
                "required": True,
                "ttl_minutes": PLAN_TTL_MINUTES,
                "hint": "复核 items 后由维护者用服务令牌签名；令牌只对当前 plan_id 和 expires_at 有效。",
            },
            "boundary": _BOUNDARY,
        }
        if record:
            _METRICS["plans"] += 1
            _METRICS["last_plan_at"] = plan["created_at"]
            _METRICS["last_plan_id"] = plan_id
            _METRICS["last_error"] = None
        return {**plan, "_candidates_by_group": candidates_by_group}

    async def apply_plan(
        self, db, plan: dict, approval_token: str, *, now: datetime | None = None,
    ) -> dict:
        """校验审批令牌与当前候选集后执行；候选变化返回 409 语义。"""
        now = now or _now()
        verify_plan(plan, approval_token, now=now)
        current = await self.build_plan(
            db, student_id=(plan.get("scope") or {}).get("student_id"),
            course_id=(plan.get("scope") or {}).get("course_id"),
            **{key: int(value) for key, value in (plan.get("policy") or {}).items()},
            now=now,
        )
        if current["plan_id"] != plan["plan_id"]:
            raise PlanChanged({key: value for key, value in current.items()
                               if not key.startswith("_")})

        service = LearningMemoryQualityService()
        applied = {"soft_deleted": 0, "purged": 0, "groups": []}
        for (stu_id, course), candidates in current["_candidates_by_group"].items():
            soft_ids = [item["id"] for item in candidates["soft_delete"]]
            purge_ids = [item["id"] for item in candidates["purge"]]
            if not soft_ids and not purge_ids:
                continue
            result = await service.apply_cleanup(
                db, student=stu_id, course_id=course,
                soft_delete_ids=soft_ids, purge_ids=purge_ids,
            )
            applied["soft_deleted"] += result["soft_deleted"]
            applied["purged"] += result["purged"]
            applied["groups"].append({
                "student_id": stu_id, "course_id": course, **result,
            })
        _METRICS["applies"] += 1
        _METRICS["soft_deleted"] += applied["soft_deleted"]
        _METRICS["purged"] += applied["purged"]
        _METRICS["last_apply_at"] = _iso(now)
        _METRICS["last_error"] = None
        return {
            "plan_id": plan["plan_id"],
            "applied": applied,
            "policy": plan.get("policy"),
            "boundary": _BOUNDARY,
        }

    def status(self, pending: dict | None = None) -> dict:
        return {
            "state": _metrics_snapshot(),
            "pending": pending or {},
            "plan_ttl_minutes": PLAN_TTL_MINUTES,
            "approval": "manual_service_token",
            "automatic_apply": False,
        }
