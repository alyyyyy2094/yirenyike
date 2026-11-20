"""LangGraph 候选：真实 StateGraph + AsyncSqliteSaver + interrupt。

本模块是实验候选，不接默认路由。图节点只调用共享决策器/工具与实验存储；
检查点保存可序列化状态，业务回执仍以 effect_id 幂等。
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any, TypedDict

from app.services.teaching_runtime.contracts import ToolContext
from app.services.teaching_runtime.p2.brain import decide
from app.services.teaching_runtime.p2.store import ExperimentStore
from app.services.teaching_runtime.p2.toolbox import ExperimentToolbox

try:  # 候选依赖只在实验目录存在时导入。
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import Command, interrupt

    LANGGRAPH_AVAILABLE = True
except Exception:  # pragma: no cover - 未安装候选依赖时由测试跳过
    LANGGRAPH_AVAILABLE = False
    AsyncSqliteSaver = None  # type: ignore[assignment]
    StateGraph = None  # type: ignore[assignment]
    START = END = None  # type: ignore[assignment]
    Command = None  # type: ignore[assignment]
    interrupt = None  # type: ignore[assignment]


class LGState(TypedDict, total=False):
    turn_id: str
    message: str
    steps: int
    repair_count: int
    resumed: bool
    fault: str | None
    decision: dict[str, Any]
    tool_result: dict[str, Any]
    tool_failed: dict[str, Any]
    text: str
    artifact: str | None
    submitted: bool
    error: dict[str, Any]
    wait_id: str
    done: bool
    cancelled: bool
    late: bool


class LangGraphCandidate:
    name = "langgraph"

    def __init__(
        self,
        db_dir: str | Path,
        *,
        store: ExperimentStore | None = None,
        owner: str | None = None,
    ):
        if not LANGGRAPH_AVAILABLE:
            raise RuntimeError("未安装 langgraph==1.2.22，不能运行 LangGraph 候选")
        self.db_dir = Path(db_dir)
        self.db_dir.mkdir(parents=True, exist_ok=True)
        self.store = store or ExperimentStore(self.db_dir / "app.sqlite")
        self.checkpoint_path = self.db_dir / "langgraph-checkpoints.sqlite"
        self.owner = owner or f"lg-{os.getpid()}"
        self.toolbox = ExperimentToolbox(self.store)

    # ---------- Candidate 协议 ----------

    async def accept(self, payload: dict[str, Any]) -> dict[str, Any]:
        turn = self.store.accept(
            payload.get("message", ""),
            conversation_id=payload.get("conversation_id", "course:1:1"),
            request_id=payload.get("client_request_id") or payload.get("request_id"),
        )
        return {"turn_id": turn["turn_id"], "status": turn["status"]}

    async def run(self, turn_id: str) -> dict[str, Any]:
        turn = self._select_turn(turn_id)
        if turn is None:
            return {"error": "NOT_FOUND", "turn_id": turn_id}
        conversation = turn["conversation_id"]
        if not self.store.acquire_lease(conversation, self.owner, ttl_seconds=float(os.environ.get("P2_LEASE_TTL", "2"))):
            self.store.increment(turn["turn_id"], "lease_conflicts")
            return {
                "turn_id": turn["turn_id"],
                "status": "running",
                "lease_conflict": True,
            }
        try:
            return await self._run_turn(turn)
        finally:
            self.store.release_lease(conversation, self.owner)

    async def snapshot(self, turn_id: str) -> dict[str, Any]:
        turn = self.store.get_turn(turn_id)
        if turn is None:
            return {"error": "NOT_FOUND", "turn_id": turn_id}
        return {
            "conversation_id": turn["conversation_id"],
            "turn_id": turn["turn_id"],
            "status": turn["status"],
            "revision": turn["revision"],
            "generation": turn["generation"],
            "execution_id": turn.get("execution_id"),
            "wait": turn.get("wait"),
            "artifacts": [],
            "last_event_seq": self.store.last_event_seq(turn_id),
            "error": turn.get("error"),
            "result": turn.get("result"),
        }

    async def resume_wait(self, wait_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        wait = self.store.get_wait(wait_id)
        if wait is None or wait["status"] != "open":
            return {"error": "WAIT_CONSUMED", "wait_id": wait_id}
        turn = self.store.get_turn(wait["turn_id"])
        if turn is None:
            return {"error": "NOT_FOUND", "wait_id": wait_id}
        answer = payload.get("answer") or payload.get("message") or "继续"
        self.store.set_meta(f"resume-wait:{turn['turn_id']}", wait_id)
        self.store.consume_wait(wait_id, answer=answer, new_turn_id=turn["turn_id"])
        return await self._run_turn(turn, resume=answer)

    async def cancel(self, turn_id: str) -> dict[str, Any]:
        turn = self.store.request_cancel(turn_id)
        return {"turn_id": turn_id, "status": turn.get("status", "cancelled")}

    async def events(self, turn_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        return self.store.events(turn_id, after_seq)

    def metrics(self) -> dict[str, Any]:
        return {"candidate": self.name}

    # ---------- 内部 ----------

    def _select_turn(self, turn_id: str) -> dict[str, Any] | None:
        turn = self.store.get_turn(turn_id)
        if turn is not None and turn["status"] in ("accepted", "running"):
            return turn
        if turn is not None:
            pending = self.store.pending_turns(turn["conversation_id"])
            if pending:
                return pending[0]
        return turn

    async def _run_turn(self, turn: dict[str, Any], *, resume: str | None = None) -> dict[str, Any]:
        turn_id = turn["turn_id"]
        turn = self.store.get_turn(turn_id) or turn
        if turn["status"] in ("cancelled",):
            return {"turn_id": turn_id, "status": "cancelled"}
        if turn["status"] in ("finished", "failed") and not resume:
            return {"turn_id": turn_id, "status": turn["status"], "wait_id": (turn.get("wait") or {}).get("wait_id")}

        generation = int(turn["generation"])
        if resume is None:
            pending_execution = turn.get("execution_id")
            if pending_execution and (self.store.execution(pending_execution) or {}).get("status") == "running":
                self.store.increment(turn_id, "recovery_count")
        execution_id = self.store.begin_execution(turn_id, generation)
        self.store.add_event(turn_id, "turn_started", {"execution_id": execution_id})

        fault = os.environ.get("P2_FAULT")
        graph_state: LGState = {
            "turn_id": turn_id,
            "message": resume or turn["message"],
            "steps": 0,
            "repair_count": 0,
            "resumed": resume is not None,
            "fault": fault,
            "done": False,
        }
        config = {"configurable": {"thread_id": turn_id, "generation": generation}}

        async with AsyncSqliteSaver.from_conn_string(str(self.checkpoint_path)) as saver:
            graph = self._build_graph(saver)
            existing = await graph.aget_state(config)
            has_checkpoint = bool(existing.values)
            if has_checkpoint and existing.values.get("done"):
                self.store.finish_execution(execution_id, "completed")
                return await self.snapshot(turn_id)
            try:
                if resume is not None and has_checkpoint:
                    result = await graph.ainvoke(Command(resume={"answer": resume}), config)
                elif has_checkpoint and existing.values.get("wait_id"):
                    result = await graph.ainvoke(Command(resume={"answer": "继续"}), config)
                elif has_checkpoint and not existing.values.get("done"):
                    result = await graph.ainvoke(None, config)
                else:
                    result = await graph.ainvoke(graph_state, config)
            except Exception as exc:
                self.store.add_event(turn_id, "error", {"code": "INTERNAL", "message": str(exc)[:200]})
                self.store.finish_execution(execution_id, "failed")
                self.store.set_status(
                    turn_id, "failed", error={"code": "INTERNAL", "message": str(exc)[:200]}
                )
                self.store.add_event(turn_id, "turn_finished", {"status": "failed"})
                return {"turn_id": turn_id, "status": "failed", "error": str(exc)[:200]}

        current = self.store.get_turn(turn_id) or {}
        execution_status = "completed" if current.get("status") == "finished" else (
            "suspended" if current.get("status") == "waiting" else (
                "cancelled" if current.get("status") == "cancelled" else "failed"
            )
        )
        self.store.finish_execution(execution_id, execution_status)
        wait = current.get("wait") or {}
        return {
            "turn_id": turn_id,
            "status": current.get("status"),
            "wait_id": wait.get("wait_id"),
            "events": len(result.get("__interrupt__", []) if isinstance(result, dict) else []),
        }

    def _build_graph(self, saver: Any) -> Any:
        builder = StateGraph(LGState)
        builder.add_node("decide", self._decide_node)
        builder.add_node("tool", self._tool_node)
        builder.add_node("wait", self._wait_node)
        builder.add_node("finish", self._finish_node)
        builder.add_node("fail", self._fail_node)
        builder.add_edge(START, "decide")
        builder.add_conditional_edges(
            "decide",
            self._route,
            {"tool": "tool", "wait": "wait", "finish": "finish", "fail": "fail", "end": END},
        )
        builder.add_edge("tool", "decide")
        builder.add_edge("wait", "decide")
        builder.add_edge("finish", END)
        builder.add_edge("fail", END)
        return builder.compile(checkpointer=saver)

    def _generation(self, state: LGState) -> int:
        turn = self.store.get_turn(state["turn_id"]) or {}
        return int(turn.get("generation", 0))

    def _cancelled(self, state: LGState) -> bool:
        turn = self.store.get_turn(state["turn_id"]) or {}
        return bool(turn.get("cancel_requested")) or turn.get("status") == "cancelled"

    def _decide_node(self, state: LGState) -> LGState:
        if self._cancelled(state):
            return {"decision": {"kind": "end"}, "cancelled": True}
        if state.get("tool_failed"):
            failed = state["tool_failed"]
            return {"decision": {
                "kind": "fail",
                "code": failed.get("code", "EFFECT_UNKNOWN"),
                "message": failed.get("message", "写动作效果未知，需对账"),
            }}
        decision = decide(
            state.get("message", ""),
            steps=int(state.get("steps", 0)),
            repair_count=int(state.get("repair_count", 0)),
            resumed=bool(state.get("resumed")),
            fault=state.get("fault"),
        )
        decision["effect_id"] = f"{state['turn_id']}:{decision.get('effect_id', 'demo-submit')}"
        return {"decision": decision}

    def _route(self, state: LGState) -> str:
        kind = (state.get("decision") or {}).get("kind")
        if state.get("cancelled"):
            return "end"
        if kind == "tool":
            return "tool"
        if kind in ("wait", "suspend"):
            return "wait"
        if kind == "finish":
            return "finish"
        if kind == "fail":
            return "fail"
        return "end"

    async def _tool_node(self, state: LGState) -> LGState:
        if self._cancelled(state):
            return {"cancelled": True, "decision": {"kind": "end"}}
        decision = state["decision"]
        name = decision.get("name")
        turn_id = state["turn_id"]
        if name == "submit_demo_answer":
            self.store.add_event(turn_id, "tool_started", {"name": name})
            result = self.toolbox.submit_demo_answer(decision["effect_id"], decision["arguments"]["answer"])
            if result.get("error"):
                code = result["error"].get("code", "EFFECT_UNKNOWN")
                self.store.add_event(turn_id, "tool_error", {"name": name, "code": code})
                return {
                    "steps": int(state.get("steps", 0)) + 1,
                    "tool_failed": {"code": code, "message": result["error"].get("message", "")},
                }
            if result.get("created"):
                self.store.increment(turn_id, "business_writes")
            if os.environ.get("P2_CRASH_AFTER_TOOL") == "1" and not (self.db_dir / "crashed.flag").exists():
                (self.db_dir / "crashed.flag").write_text("1", encoding="utf-8")
                os._exit(44)
            self.store.add_event(turn_id, "tool_finished", {"name": name, "created": result["created"]})
            self.store.add_event(turn_id, "artifact_submitted", {"type": "receipt"})
            return {"steps": int(state.get("steps", 0)) + 1, "submitted": True,
                    "tool_result": result, "artifact": "receipt"}
        ctx = ToolContext(
            student_id=1,
            course_id=1,
            section_uid="ds-6.3",
            node_uids=("bfs",),
            personalization_enabled=True,
            independent_check_active=False,
            turn_id=turn_id,
            execution_id=None,
            trace_id=turn_id,
        )
        self.store.add_event(turn_id, "tool_started", {"name": name})
        self.store.increment(turn_id, "tool_calls")
        result = await self.toolbox.call(name, decision.get("arguments", {}), ctx)
        if not result.ok:
            self.store.add_event(
                turn_id, "tool_error",
                {"name": name, "code": result.error.code.value if result.error else "INTERNAL"},
            )
            return {
                "repair_count": int(state.get("repair_count", 0)) + 1,
                "tool_result": {"error": result.error.model_dump(mode="json") if result.error else None},
            }
        self.store.add_event(turn_id, "tool_finished", {"name": name})
        return {
            "steps": int(state.get("steps", 0)) + 1,
            "tool_result": result.data or {},
        }

    def _wait_node(self, state: LGState) -> LGState:
        if self._cancelled(state):
            return {"decision": {"kind": "end"}, "cancelled": True}
        decision = state["decision"]
        turn_id = state["turn_id"]
        kind = "learner_answer" if decision["kind"] == "suspend" else decision.get("wait_kind", "clarification")
        if decision["kind"] == "suspend":
            self.store.add_event(turn_id, "execution_suspended", {"reason": "process_restart"})
        wait = None
        resume_wait_id = self.store.get_meta(f"resume-wait:{turn_id}")
        if resume_wait_id:
            wait = self.store.get_wait(resume_wait_id)
        if wait is None and state.get("wait_id"):
            wait = self.store.get_wait(state["wait_id"])
        if wait is None:
            wait = self.store.find_open_wait(turn_id)
        if wait is None:
            wait = self.store.open_wait(
                turn_id,
                kind=kind,
                prompt=decision.get("prompt", ""),
                binding=decision.get("binding", {}),
            )
        answer = interrupt({"wait_id": wait["wait_id"], "kind": kind, "prompt": wait["prompt"]})
        self.store.set_meta(f"resume-wait:{turn_id}", "")
        self.store.add_event(turn_id, "execution_resumed", {"wait_id": wait["wait_id"]})
        if isinstance(answer, dict):
            answer = answer.get("answer") or answer.get("message") or "继续"
        return {"message": str(answer), "resumed": True, "steps": 0, "wait_id": wait["wait_id"]}

    def _finish_node(self, state: LGState) -> LGState:
        turn_id = state["turn_id"]
        if self._cancelled(state):
            self.store.add_event_once(
                turn_id, "late", "late_result_ignored", {"generation": self._generation(state)}
            )
            self.store.increment(turn_id, "late_results")
            self.store.add_event_once(turn_id, "cancel-finish", "turn_finished", {"status": "cancelled"})
            return {"cancelled": True}
        if state.get("fault") == "late" and not state.get("late"):
            import time

            time.sleep(float(os.environ.get("P2_LATE_SECONDS", "2")))
            if self._cancelled(state) or self.store.get_turn(turn_id).get("generation", 0) != self._generation(state):
                self.store.add_event_once(
                    turn_id, "late", "late_result_ignored", {"generation": self._generation(state)}
                )
                self.store.increment(turn_id, "late_results")
                self.store.add_event_once(turn_id, "cancel-finish", "turn_finished", {"status": "cancelled"})
                return {"late": True, "cancelled": True}
        decision = state["decision"]
        text = decision.get("text", "")
        self.store.add_event(turn_id, "text_delta", {"text": text})
        if decision.get("artifact"):
            self.store.add_event(turn_id, "artifact_draft", {"type": decision["artifact"]})
        self.store.set_status(
            turn_id,
            "finished",
            result={"text": text, "submitted": bool(decision.get("submitted"))},
        )
        self.store.add_event(turn_id, "turn_finished", {"status": "finished"})
        self.store.publish_pending(turn_id)
        return {"text": text, "done": True}

    def _fail_node(self, state: LGState) -> LGState:
        turn_id = state["turn_id"]
        decision = state["decision"]
        error = {
            "code": decision.get("code", "INTERNAL"),
            "message": decision.get("message", ""),
            "unknown_usage": bool(decision.get("unknown_usage")),
        }
        self.store.set_status(turn_id, "failed", error=error)
        self.store.add_event(turn_id, "error", error)
        self.store.add_event(turn_id, "turn_finished", {"status": "failed"})
        self.store.publish_pending(turn_id)
        return {"error": error, "done": True}
