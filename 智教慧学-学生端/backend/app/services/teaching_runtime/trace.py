"""Activity Trace：把运行时事件收敛为可展示的阶段/工具/来源摘要。

默认只返回短标签和耗时，不复制教材正文、题面、选项或答案。
"""
from __future__ import annotations

from typing import Any

_STAGE_LABELS = {
    "route_finished": ("理解", "已理解问题与学习目标"),
    "model_finished": ("回答", "已整理回复"),
    "capability_selected": ("能力", "已选择教学能力"),
    "teaching_state_updated": ("状态", "教学状态已更新"),
    "strategy_selected": ("策略", "已选择教学策略"),
    "tool_started": ("工具", "开始执行只读工具"),
    "tool_finished": ("工具", "只读工具完成"),
    "tool_error": ("工具", "只读工具失败"),
    "artifact_validated": ("产物", "产物已校验"),
    "lesson_view_ready": ("视图", "教学视图已就绪"),
    "lesson_view_retracted": ("视图", "教学视图已撤回"),
    "expert_started": ("专家", "开始按需专家"),
    "expert_finished": ("专家", "专家返回"),
    "expert_error": ("专家", "专家失败"),
    "prerequisite_gap": ("先修", "已计算先修缺口候选"),
    "prerequisite_probe_observed": ("先修", "前置检查题已核对"),
    "knowledge_pack_built": ("图谱", "已构建知识小包"),
    "answer_basis_selected": ("依据", "已声明回答依据"),
    "answer_basis_degraded": ("依据", "回答依据校验失败已降级"),
    "formal_effect_applied": ("正式命令", "正式命令已应用"),
    "formal_effect_failed": ("正式命令", "正式命令失败"),
    "wait": ("等待", "等待学生补充"),
    "wait_consumed": ("等待", "等待已消费"),
    "turn_finished": ("结束", "回合结束"),
    "error": ("错误", "回合失败"),
}


def trace_entries(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for event in events:
        event_type = str(event.get("type") or "")
        if event_type not in _STAGE_LABELS:
            continue
        data = dict(event.get("data") or {})
        stage, label = _STAGE_LABELS[event_type]
        tool = str(data.get("name") or data.get("role") or "") or None
        source_count = int(data.get("source_count") or 0)
        duration = data.get("duration_ms")
        summary = ""
        if event_type == "capability_selected":
            summary = f"{data.get('capability') or 'tutor'}（{data.get('source') or 'default'}）"
        elif event_type == "strategy_selected":
            summary = str(data.get("intent") or "")
        elif event_type in {"tool_started", "tool_finished", "tool_error"}:
            summary = tool or ""
        elif event_type == "prerequisite_gap":
            decision = data.get("decision") or {}
            gaps = data.get("gaps") or []
            top = str((gaps[0] or {}).get("node_name") or "") if gaps and isinstance(gaps[0], dict) else ""
            summary = f"{data.get('status') or ''}：{decision.get('recommended') or ''}"
            if top:
                summary += f"（{top}）"
        elif event_type == "prerequisite_probe_observed":
            summary = f"{data.get('prerequisite') or ''}：{'通过' if data.get('correct') else '未通过'}"
            if data.get("branch"):
                summary += f" / {data.get('branch')}"
        elif event_type == "knowledge_pack_built":
            summary = f"{data.get('status') or ''}：先修 {data.get('prerequisites') or 0}，邻居 {data.get('neighbors') or 0}"
        elif event_type == "answer_basis_selected":
            summary = str(data.get("mode") or "")
        elif event_type == "artifact_validated":
            summary = str(data.get("type") or "")
        elif event_type == "lesson_view_ready":
            summary = str((data.get("visual") or {}).get("kind") or "")
        elif event_type == "lesson_view_retracted":
            summary = str(data.get("artifact_id") or "")
        elif event_type == "formal_effect_applied":
            summary = f"{data.get('action') or 'formal'}：已应用"
        elif event_type == "formal_effect_failed":
            summary = f"{data.get('action') or 'formal'}：{data.get('status') or 'failed'}"
        elif event_type == "wait":
            summary = str(data.get("kind") or "")
        entries.append({
            "stage": stage, "label": label,
            "status": "failed" if event_type in {"tool_error", "expert_error", "error", "formal_effect_failed"} else "done",
            "duration_ms": int(duration) if isinstance(duration, (int, float)) and duration >= 0 else None,
            "summary": summary[:300], "tool": tool, "source_count": max(0, source_count),
        })
    return entries[-20:]
