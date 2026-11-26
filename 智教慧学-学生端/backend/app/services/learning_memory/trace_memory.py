"""轻量 Trace Memory：L1 会话摘要、薄弱概念和教学备注。

只处理调用方已授权的本人大学生数据；不做跨账号检索、不做向量森林、不写掌握度。
"""
from __future__ import annotations

from typing import Any


def plan_nodes(turns: list[dict[str, Any]], *, limit: int = 8) -> list[dict[str, Any]]:
    """L2：从已持久回合提取目标、策略和动作，不保存题面或答案。"""
    nodes: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in turns:
        goal = str(row.get("goal") or row.get("message") or "").strip()
        strategy = str(row.get("strategy") or "").strip()
        key = (goal[:120], strategy)
        if not goal or key in seen:
            continue
        seen.add(key)
        nodes.append({
            "turn_id": str(row.get("turn_id") or ""),
            "revision": row.get("revision"),
            "capability": str(row.get("capability") or "tutor"),
            "status": str(row.get("status") or ""),
            "goal": goal[:120],
            "strategy": strategy[:80],
        })
        if len(nodes) >= limit:
            break
    return nodes


def execution_nodes(turns: list[dict[str, Any]], *, limit: int = 12) -> list[dict[str, Any]]:
    """L3：从回合产物提取工具/证据摘要；只保留类型、状态和引用。"""
    nodes: list[dict[str, Any]] = []
    for row in turns:
        for artifact in (row.get("artifacts") or [])[:3]:
            if not isinstance(artifact, dict) or not artifact.get("type"):
                continue
            nodes.append({
                "turn_id": str(row.get("turn_id") or ""),
                "revision": row.get("revision"),
                "type": str(artifact.get("type"))[:80],
                "status": str(artifact.get("status") or "")[:24],
                "source_refs": [str(ref)[:160] for ref in (artifact.get("source_refs") or [])[:8]],
                "summary": str(artifact.get("summary") or "")[:160],
            })
            if len(nodes) >= limit:
                return nodes
    return nodes


def session_summary(turns: list[dict[str, Any]], *, limit: int = 12) -> dict[str, Any]:
    """从最近回合派生 L1/L2/L3 会话摘要；输入应已按本人/课程过滤。"""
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
        "plan_nodes": plan_nodes(rows),
        "execution_nodes": execution_nodes(rows),
        "note": "L1/L2/L3 只来自本人最近回合；不是掌握度结论。",
    }


def learner_profile(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """把 P7 证据快照降维为薄弱概念/反复问题/教学备注的只读画像。"""
    data = dict(snapshot or {})
    weak: list[str] = []
    notes: list[str] = []
    sections = [item for item in (data.get("sections") or [])[:48] if isinstance(item, dict)]
    for item in sections:
        evidence = item.get("evidence") or {}
        name = str(item.get("section_name") or item.get("section_code") or "")
        if not name:
            continue
        if (evidence.get("wrong_total") or 0) > 0 or (evidence.get("review_due") or 0) > 0:
            weak.append(name[:80])
        if (evidence.get("open_stuck") or 0) > 0:
            notes.append(f"{name}：有未解决卡点")
    if not sections:
        # P7 EvidenceSnapshot 用 facts/hypotheses/unknowns；兼容该口径。
        for item in (data.get("hypotheses") or [])[:8]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("scope") or item.get("claim") or "").strip()
            if name:
                weak.append(name[:80])
                notes.append(f"{name}：{str(item.get('basis') or '观察假设')[:120]}")
        for item in (data.get("facts") or [])[:8]:
            if not isinstance(item, dict):
                continue
            if item.get("kind") in {"attempt_record", "review_due"}:
                name = str(item.get("label") or "").strip()
                if name:
                    weak.append(name[:80])
    return {
        "weak_concepts": list(dict.fromkeys(weak))[:8],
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
