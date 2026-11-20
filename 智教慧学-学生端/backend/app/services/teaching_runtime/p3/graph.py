"""P3 LangGraph 根循环：单回合节点编排，持久快照由 backend 持有。

本图不启用框架 checkpointer：等待/恢复按合同保存应用快照并结束尝试，恢复时
创建新执行尝试。这样避免第二个持久化格式，也不会把 checkpoint 当业务账本。
"""
from __future__ import annotations

import os
import sys
from typing import Any

# 本机隔离依赖目录（P2 实验包）只用于开发/验收；生产由 requirements.txt 安装。
_LIBS = os.getenv("P2_CANDIDATE_LIBS") or os.getenv("TEACHING_RUNTIME_LIBS")
if _LIBS and _LIBS not in sys.path:
    sys.path.insert(0, _LIBS)

from app.services.teaching_runtime.p3.runtime import RuntimeGraphState, TeachingRuntime

try:  # 生产依赖；缺失时由调用方给出明确 503，不偷偷换第二套循环。
    from langgraph.graph import END, START, StateGraph

    LANGGRAPH_AVAILABLE = True
except Exception:  # pragma: no cover - 仅在未安装生产依赖时触发
    END = START = None  # type: ignore[assignment]
    StateGraph = None  # type: ignore[assignment]
    LANGGRAPH_AVAILABLE = False


def _route_start(state: RuntimeGraphState) -> str:
    phase = state.get("phase") or "start"
    if phase == "decided":
        return "tool"
    if phase == "failed":
        return "fail"
    if phase == "finished":
        return "finish"
    if phase in ("waiting", "cancelled"):
        return "end"
    return "decide"


def _route_decide(state: RuntimeGraphState) -> str:
    phase = state.get("phase")
    if phase == "waiting":
        return "end"
    if phase == "failed":
        return "fail"
    decision = state.get("decision") or {}
    if phase == "decided" and decision.get("kind") == "tool":
        return "tool"
    return "finish"


def build_runtime_graph(runtime: TeachingRuntime) -> Any:
    if not LANGGRAPH_AVAILABLE:
        raise RuntimeError(
            "未安装 langgraph==1.2.22；教学运行时 P3 需要生产根运行时依赖。"
        )
    builder = StateGraph(RuntimeGraphState)
    builder.add_node("decide", runtime.node_decide)
    builder.add_node("tool", runtime.node_tool)
    builder.add_node("finish", runtime.node_finish)
    builder.add_node("fail", runtime.node_fail)
    builder.add_conditional_edges(
        START, _route_start, {"decide": "decide", "tool": "tool", "finish": "finish",
                              "fail": "fail", "end": END},
    )
    builder.add_conditional_edges(
        "decide", _route_decide, {"tool": "tool", "finish": "finish", "fail": "fail", "end": END},
    )
    builder.add_edge("tool", "decide")
    builder.add_edge("finish", END)
    builder.add_edge("fail", END)
    return builder.compile()
