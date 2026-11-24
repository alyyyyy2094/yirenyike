"""P4 根图：协调者 → 工具/专家 → 协调者，直到等待、结束或失败。"""
from __future__ import annotations

from typing import Any

from app.services.teaching_runtime.p3.runtime import RuntimeGraphState, TeachingRuntime

try:
    from langgraph.graph import END, START, StateGraph
except Exception:  # pragma: no cover
    END = START = None
    StateGraph = None


def _route_start(state: RuntimeGraphState) -> str:
    phase = state.get("phase") or "start"
    if phase in ("waiting", "cancelled"):
        return "end"
    if phase == "finished":
        return "finish"
    if phase == "failed":
        return "fail"
    if phase == "decided":
        kind = (state.get("decision") or {}).get("kind")
        if kind == "next_action":
            return "decide"
        return "tool" if kind == "tool" else ("expert" if kind == "expert" else "finish")
    return "decide"


def _route_decide(state: RuntimeGraphState) -> str:
    phase = state.get("phase")
    if phase == "waiting":
        return "end"
    if phase == "failed":
        return "fail"
    if phase == "decided":
        kind = (state.get("decision") or {}).get("kind")
        if kind == "next_action":
            return "decide"
        if kind == "tool":
            return "tool"
        if kind == "expert":
            return "expert"
        return "finish"
    return "fail"


def build_p4_graph(runtime: TeachingRuntime) -> Any:
    if StateGraph is None or START is None:
        raise RuntimeError("未安装 langgraph==1.2.22；教学运行时 P4 需要生产根运行时依赖。")
    builder = StateGraph(RuntimeGraphState)
    builder.add_node("decide", runtime.node_decide)
    builder.add_node("tool", runtime.node_tool)
    builder.add_node("expert", runtime.node_expert)  # type: ignore[attr-defined]
    builder.add_node("finish", runtime.node_finish)
    builder.add_node("fail", runtime.node_fail)
    builder.add_conditional_edges(
        START, _route_start,
        {"decide": "decide", "tool": "tool", "expert": "expert",
         "finish": "finish", "fail": "fail", "end": END},
    )
    builder.add_conditional_edges(
        "decide", _route_decide,
        {"decide": "decide", "tool": "tool", "expert": "expert", "finish": "finish", "fail": "fail", "end": END},
    )
    builder.add_edge("tool", "decide")
    builder.add_edge("expert", "decide")
    builder.add_edge("finish", END)
    builder.add_edge("fail", END)
    return builder.compile()
