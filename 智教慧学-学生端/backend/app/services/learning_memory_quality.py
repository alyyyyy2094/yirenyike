"""学习记忆质量治理：只读审计、交叉核对、保留候选和人工抽检样本。

本模块不自动删除或改写记忆；清理必须由 `tools/runbook/cleanup_learning_memory.py`
显式确认后执行。交叉核对只做规则提示，不写成教学因果或掌握度结论。
"""
from __future__ import annotations
from app.core.unit_of_work import commit_or_flush

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from random import Random

from sqlalchemy import delete, select, update

from app.models.learning_run import LearningMemoryNode, LearningStrategyAttempt
from app.services.learning_memory_anchors import (
    ANCHORS,
    get_anchor,
    normalize_method,
)

EVIDENCE_RETENTION_DAYS = 365
MAX_EVIDENCE_PER_ANCHOR = 20
DELETED_RETENTION_DAYS = 90
SAMPLE_SIZE = 20
SAMPLE_SEED = 20261201

_COORD_LEVELS = {"section", "method", "checkpoint", "micro_topic", "node"}
_CHECKPOINT_LEVELS = {"checkpoint", "micro_topic"}
_BOUNDARY = (
    "质量审计只基于已有记忆、弱点画像、策略尝试和复习投影做规则核对；"
    "不是教学因果结论，也不自动修改记忆、掌握度或复习队列。"
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _refs(row) -> list[str]:
    return [str(item) for item in (getattr(row, "evidence_refs", None) or [])][:20]


def _node_summary(row) -> dict:
    spec = get_anchor(getattr(row, "detail_key", None), getattr(row, "method", None))
    return {
        "id": row.id,
        "node_type": row.node_type,
        "claim": row.claim,
        "confidence": row.confidence,
        "status": row.status,
        "anchor_level": row.anchor_level,
        "section_uid": row.section_uid,
        "method": row.method,
        "detail_key": row.detail_key,
        "anchor_label": spec.label if spec else "",
        "node_uid": row.node_uid,
        "evidence_refs": _refs(row),
        "source_ref": row.source_ref,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def audit_issues(nodes, *, valid_sections: set[str] | None = None) -> list[dict]:
    """结构性问题；不判断 claim 的教学正确性。"""
    issues: list[dict] = []
    for row in nodes:
        spec = get_anchor(getattr(row, "detail_key", None), getattr(row, "method", None))
        if row.detail_key and spec is None:
            issues.append(_issue(
                row, "unregistered_detail_key", "attention",
                f"detail_key「{row.detail_key}」未在注册表中登记",
            ))
        elif spec is not None and normalize_method(row.method) != spec.method:
            issues.append(_issue(
                row, "method_mismatch", "attention",
                f"detail_key「{row.detail_key}」应属于 {spec.method}，当前为 {row.method}",
            ))
        if row.anchor_level in _COORD_LEVELS and not row.section_uid:
            issues.append(_issue(row, "missing_section_uid", "attention", "该层级缺少 section_uid"))
        if row.anchor_level in _CHECKPOINT_LEVELS and not row.detail_key:
            issues.append(_issue(row, "missing_detail_key", "attention", "检查点层级缺少 detail_key"))
        if valid_sections is not None and row.section_uid and row.section_uid not in valid_sections:
            issues.append(_issue(
                row, "unknown_section_uid", "attention",
                "section_uid 不在当前课程可见小节中",
            ))
        if not str(row.claim or "").strip():
            issues.append(_issue(row, "empty_claim", "attention", "claim 为空"))
        if row.node_type in ("fact", "abstract") and not _refs(row):
            issues.append(_issue(
                row, "fact_without_evidence", "info",
                "fact/abstract 没有 evidence_refs；应能回到原始作答或回合",
            ))
        if row.node_type == "evidence" and not _refs(row) and not row.source_ref:
            issues.append(_issue(
                row, "evidence_without_refs", "info",
                "evidence 没有 evidence_refs 或 source_ref；无法追溯来源",
            ))

    groups: dict[tuple, list] = defaultdict(list)
    for row in nodes:
        if (row.node_type in ("fact", "abstract") and row.status == "active"
                and row.section_uid and row.method and row.detail_key):
            groups[(row.section_uid, row.method, row.detail_key, row.node_type)].append(row)
    for (section_uid, method, detail_key, node_type), rows in groups.items():
        if len(rows) > 1:
            issues.append({
                "kind": "duplicate_active_fact",
                "severity": "attention",
                "node_id": rows[0].id,
                "section_uid": section_uid,
                "method": method,
                "detail_key": detail_key,
                "message": f"同一坐标存在 {len(rows)} 条 active {node_type}",
                "evidence_refs": _refs(rows[0]),
            })
    return issues


def cleanup_candidates(
    nodes, *, now: datetime | None = None,
    evidence_retention_days: int = EVIDENCE_RETENTION_DAYS,
    max_evidence_per_anchor: int = MAX_EVIDENCE_PER_ANCHOR,
    deleted_retention_days: int = DELETED_RETENTION_DAYS,
) -> dict:
    """返回保留策略候选；只计算，不修改。"""
    now = now or _now()
    evidence_cutoff = now - timedelta(days=max(1, int(evidence_retention_days)))
    deleted_cutoff = now - timedelta(days=max(1, int(deleted_retention_days)))
    max_per_anchor = max(1, int(max_evidence_per_anchor))

    active_evidence = [
        row for row in nodes
        if row.node_type == "evidence" and row.status == "active" and row.updated_at
    ]
    old = [row for row in active_evidence if row.updated_at < evidence_cutoff]

    groups: dict[tuple, list] = defaultdict(list)
    for row in active_evidence:
        groups[(row.section_uid, row.method, row.detail_key)].append(row)
    excess: list = []
    for rows in groups.values():
        rows.sort(key=lambda item: (item.updated_at or item.created_at), reverse=True)
        excess.extend(rows[max_per_anchor:])

    old_ids = {row.id for row in old}
    seen: set[str] = set()
    candidates: list[dict] = []
    for reason, rows in (("old_evidence", old), ("excess_evidence", excess)):
        for row in rows:
            if row.id in seen:
                continue
            seen.add(row.id)
            item = _node_summary(row)
            item["reason"] = reason
            candidates.append(item)

    purge: list[dict] = []
    for row in nodes:
        if row.status != "deleted" or row.node_type != "evidence":
            continue
        ended = row.valid_to or row.updated_at
        if ended and ended < deleted_cutoff:
            item = _node_summary(row)
            item["reason"] = "deleted_expired"
            purge.append(item)

    return {
        "evidence_retention_days": int(evidence_retention_days),
        "max_evidence_per_anchor": max_per_anchor,
        "deleted_retention_days": int(deleted_retention_days),
        "old_evidence": len(old),
        "excess_evidence": len([row for row in excess if row.id not in old_ids]),
        "deleted_purge": len(purge),
        "soft_delete": candidates,
        "purge": purge,
        "note": "只处理 evidence 的软删除和已删除 evidence 的物理清理；fact/abstract 不自动清理。",
    }


def cross_checks(
    nodes, *, weaknesses=(), review_due: dict[str, int] | None = None,
    strategy_attempts=(),
) -> list[dict]:
    """与弱点画像、复习到期和策略尝试做规则交叉核对；不做因果判断。"""
    review_due = review_due or {}
    facts_by_section: dict[str, list] = defaultdict(list)
    evidence_by_section: dict[str, list] = defaultdict(list)
    for row in nodes:
        if row.status != "active" or not row.section_uid:
            continue
        if row.node_type in ("fact", "abstract"):
            facts_by_section[row.section_uid].append(row)
        elif row.node_type == "evidence":
            evidence_by_section[row.section_uid].append(row)

    found: list[dict] = []
    seen: set[tuple] = set()

    def add(kind: str, severity: str, section_uid: str, message: str, rows=(), **extra) -> None:
        key = (kind, section_uid)
        if key in seen:
            return
        seen.add(key)
        first = rows[0] if rows else None
        found.append({
            "kind": kind,
            "severity": severity,
            "section_uid": section_uid,
            "method": getattr(first, "method", None) if first else extra.get("method"),
            "detail_key": getattr(first, "detail_key", None) if first else extra.get("detail_key"),
            "message": message,
            "evidence_refs": _refs(first) if first else [],
        })

    for item in weaknesses:
        section_uid = _value(item, "section_uid")
        status = _value(item, "status")
        if section_uid and status in ("active", "pending") and facts_by_section.get(section_uid):
            add(
                "weakness_conflict", "attention", section_uid,
                "记忆事实称该小节已通过，但弱点画像仍有 active/pending 弱点；需人工确认哪条证据更新。",
                facts_by_section[section_uid],
            )

    for section_uid, due in review_due.items():
        if due and facts_by_section.get(section_uid):
            add(
                "review_due_with_fact", "info", section_uid,
                f"该小节有到期复习 {due} 项，同时存在 active 记忆结论；复习结果可用来交叉验证。",
                facts_by_section[section_uid],
            )

    latest: dict[str, object] = {}
    for row in strategy_attempts:
        section_uid = _value(row, "section_uid")
        if section_uid and section_uid not in latest:
            latest[section_uid] = row
    for section_uid, row in latest.items():
        outcome = str(_value(row, "outcome") or "")
        if outcome.endswith("incorrect") and facts_by_section.get(section_uid):
            add(
                "strategy_conflict", "attention", section_uid,
                f"最近策略结果为「{outcome}」，但该小节已有 active 记忆结论；需核对是否后续已独立通过。",
                facts_by_section[section_uid],
            )
        elif outcome == "independent_correct" and not facts_by_section.get(section_uid) \
                and evidence_by_section.get(section_uid):
            add(
                "strategy_correct_missing_fact", "info", section_uid,
                "最近策略结果为独立通过，但只有 evidence 没有 fact；可考虑在下次独立验证后形成结论。",
                evidence_by_section[section_uid],
            )
    return found


def select_samples(nodes, *, limit: int = SAMPLE_SIZE, seed: int = SAMPLE_SEED) -> list[dict]:
    """按稳定 ID 排序后随机抽检；同 seed 可复现。"""
    rows = [row for row in nodes if row.status != "deleted"]
    rows.sort(key=lambda item: item.id)
    take = min(max(0, int(limit)), len(rows))
    selected = Random(seed).sample(rows, take) if take else []
    return [_node_summary(row) for row in selected]


def _value(item, key: str, default=None):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _issue(row, kind: str, severity: str, message: str) -> dict:
    return {
        "kind": kind,
        "severity": severity,
        "node_id": row.id,
        "section_uid": row.section_uid,
        "method": row.method,
        "detail_key": row.detail_key,
        "message": message,
        "evidence_refs": _refs(row),
    }


class LearningMemoryQualityService:
    async def candidates(self, db, student: int, course_id: int, *,
                         evidence_retention_days: int = EVIDENCE_RETENTION_DAYS,
                         max_evidence_per_anchor: int = MAX_EVIDENCE_PER_ANCHOR,
                         deleted_retention_days: int = DELETED_RETENTION_DAYS) -> dict:
        rows = (await db.execute(select(LearningMemoryNode).where(
            LearningMemoryNode.stu_id == student,
            LearningMemoryNode.course_id == course_id,
        ).order_by(LearningMemoryNode.updated_at.desc()).limit(5000))).scalars().all()
        return cleanup_candidates(
            rows, evidence_retention_days=evidence_retention_days,
            max_evidence_per_anchor=max_evidence_per_anchor,
            deleted_retention_days=deleted_retention_days,
        )

    async def build(self, db, student: int, course_id: int, *,
                    sample_size: int = SAMPLE_SIZE, sample_seed: int = SAMPLE_SEED,
                    evidence_retention_days: int = EVIDENCE_RETENTION_DAYS,
                    max_evidence_per_anchor: int = MAX_EVIDENCE_PER_ANCHOR,
                    deleted_retention_days: int = DELETED_RETENTION_DAYS) -> dict:
        rows = (await db.execute(select(LearningMemoryNode).where(
            LearningMemoryNode.stu_id == student,
            LearningMemoryNode.course_id == course_id,
        ).order_by(LearningMemoryNode.updated_at.desc()).limit(5000))).scalars().all()

        status = None
        profile = None
        try:
            from app.schemas.learning_course_status import CourseStatusRequest
            from app.services.learning_course_status_service import LearningCourseStatusService
            from app.services.learning_weakness_profile import LearningWeaknessProfileService

            status = await LearningCourseStatusService().status(
                db, student, CourseStatusRequest(course_id=course_id),
            )
            if status.status == "resolved":
                profile = LearningWeaknessProfileService.from_status(status)
        except Exception:
            # 课程图或学情暂不可用时，质量审计仍可检查记忆自身结构。
            status = None
            profile = None

        sections = {
            section.section_uid: section
            for chapter in (status.chapters if status is not None else [])
            for section in chapter.sections
        }
        weaknesses = list(profile.weaknesses) if profile is not None else []
        review_due = {
            uid: int(section.evidence.review_due or 0)
            for uid, section in sections.items()
        }
        strategy_rows = (await db.execute(select(LearningStrategyAttempt).where(
            LearningStrategyAttempt.stu_id == student,
            LearningStrategyAttempt.course_id == course_id,
        ).order_by(LearningStrategyAttempt.created_at.desc()).limit(500))).scalars().all()
        strategies = [{
            "section_uid": row.section_uid,
            "strategy": row.strategy,
            "outcome": row.outcome,
            "created_at": _iso(row.created_at),
        } for row in strategy_rows]

        active_keys = {
            (normalize_method(row.method), row.detail_key)
            for row in rows if row.status == "active" and row.detail_key
        }
        covered = sum(1 for spec in ANCHORS if (spec.method, spec.detail_key) in active_keys)
        cleanup = cleanup_candidates(
            rows, evidence_retention_days=evidence_retention_days,
            max_evidence_per_anchor=max_evidence_per_anchor,
            deleted_retention_days=deleted_retention_days,
        )
        issues = audit_issues(rows, valid_sections=set(sections) if sections else None)
        checks = cross_checks(
            rows, weaknesses=weaknesses, review_due=review_due,
            strategy_attempts=strategies,
        )
        return {
            "captured_at": _iso(_now()),
            "student_id": student,
            "course_id": course_id,
            "summary": {
                "total": len(rows),
                "active": sum(1 for row in rows if row.status == "active"),
                "evidence": sum(1 for row in rows if row.node_type == "evidence"),
                "fact": sum(1 for row in rows if row.node_type == "fact"),
                "abstract": sum(1 for row in rows if row.node_type == "abstract"),
                "superseded": sum(1 for row in rows if row.status == "superseded"),
                "deleted": sum(1 for row in rows if row.status == "deleted"),
                "coverage": {
                    "registered": len(ANCHORS),
                    "covered": covered,
                    "ratio": round(covered / len(ANCHORS), 4) if ANCHORS else 0.0,
                },
                "issues": len(issues),
                "cross_checks": len(checks),
            },
            "issues": issues,
            "cross_checks": checks,
            "cleanup": cleanup,
            "samples": select_samples(rows, limit=sample_size, seed=sample_seed),
            "boundary": _BOUNDARY,
        }

    async def apply_cleanup(self, db, *, student: int, course_id: int,
                            soft_delete_ids: list[str], purge_ids: list[str]) -> dict:
        soft_ids = [value for value in dict.fromkeys(soft_delete_ids) if value]
        purge = [value for value in dict.fromkeys(purge_ids) if value]
        soft_count = 0
        purge_count = 0
        if soft_ids:
            result = await db.execute(update(LearningMemoryNode).where(
                LearningMemoryNode.id.in_(soft_ids),
                LearningMemoryNode.stu_id == student,
                LearningMemoryNode.course_id == course_id,
                LearningMemoryNode.node_type == "evidence",
                LearningMemoryNode.status == "active",
            ).values(status="deleted", valid_to=_now()))
            soft_count = int(result.rowcount or 0)
        if purge:
            result = await db.execute(delete(LearningMemoryNode).where(
                LearningMemoryNode.id.in_(purge),
                LearningMemoryNode.stu_id == student,
                LearningMemoryNode.course_id == course_id,
                LearningMemoryNode.node_type == "evidence",
                LearningMemoryNode.status == "deleted",
            ))
            purge_count = int(result.rowcount or 0)
        await commit_or_flush(db)
        return {"soft_deleted": soft_count, "purged": purge_count}
