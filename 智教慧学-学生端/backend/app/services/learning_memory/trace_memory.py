"""轻量 Trace Memory：L1 会话摘要、薄弱概念和教学备注。

只处理调用方已授权的本人大学生数据；不做跨账号检索、不做向量森林、不写掌握度。
"""
from __future__ import annotations

from typing import Any


def session_summary(turns: list[dict[str, Any]], *, limit: int = 12) -> dict[str, Any]:
    """从最近回合派生会话摘要；输入应已按本人/课程过滤。"""
    rows = list(turns[:limit])
    capabilities: dict[str, int] = {}
    goals: list[str] = []
    errors = 0
    for row in rows:
        capability = str(row.get("capability") or "tutor")
        capabilities[capability] = capabilities.get(capability, 0) + 1
        goal = str(row.get("goal") or row.get("message") or "").strip()
        if goal and goal not in goals:
            goals.append(goal[:120])
        if row.get("status") == "failed" or row.get("error"):
            errors += 1
    return {
        "turn_count": len(rows),
        "capabilities": capabilities,
        "recent_goals": goals[:5],
        "failed_turns": errors,
        "note": "会话摘要只来自本人最近回合，不是掌握度结论。",
    }


def learner_profile(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """把 P7 证据快照降维为薄弱概念/反复问题/教学备注的只读画像。"""
    data = dict(snapshot or {})
    weak: list[str] = []
    notes: list[str] = []
    for item in (data.get("sections") or [])[:48]:
        if not isinstance(item, dict):
            continue
        evidence = item.get("evidence") or {}
        name = str(item.get("section_name") or item.get("section_code") or "")
        if not name:
            continue
        if (evidence.get("wrong_total") or 0) > 0 or (evidence.get("review_due") or 0) > 0:
            weak.append(name[:80])
        if (evidence.get("open_stuck") or 0) > 0:
            notes.append(f"{name}：有未解决卡点")
    return {
        "weak_concepts": weak[:8],
        "teaching_notes": (notes or ["暂无足够证据形成教学备注"])[:8],
        "source": "learner_evidence_snapshot",
        "read_only": True,
    }


def read_learning_history(snapshot: dict[str, Any] | None,
                          turns: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """统一只读历史：L1 摘要 + 薄弱概念；调用方负责本人范围。"""
    return {
        "session": session_summary(list(turns or [])),
        "profile": learner_profile(snapshot),
        "boundary": "只本人可读；不跨账号，不写掌握度，不把模型摘要当事实。",
    }
