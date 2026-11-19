"""PydanticAI 候选：真实 Agent + FunctionModel + DBOS 持久执行。

DBOS 只自动包裹模型请求与 MCP/动态工具；普通函数工具必须显式 `@DBOS.step()`，
否则崩溃恢复会重跑工具。本候选按此要求包装两个读/写适配器，并用 effect_id 幂等。
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.services.teaching_runtime.contracts import ToolContext
from app.services.teaching_runtime.p2.brain import decide
from app.services.teaching_runtime.p2.store import ExperimentStore
from app.services.teaching_runtime.p2.toolbox import ExperimentToolbox

try:  # 候选依赖只在实验目录存在时导入。
    import dbos
    from pydantic_ai import Agent, RunContext
    from pydantic_ai.durable_exec.dbos import DBOSDurability
    from pydantic_ai.messages import (
        ModelResponse,
        TextPart,
        ToolCallPart,
        ToolReturnPart,
    )
    from pydantic_ai.models.function import FunctionModel

    PYDANTIC_AI_AVAILABLE = True
except Exception:  # pragma: no cover - 未安装候选依赖时由测试跳过
    PYDANTIC_AI_AVAILABLE = False
    dbos = None  # type: ignore[assignment]
    Agent = None  # type: ignore[assignment]
    RunContext = None  # type: ignore[assignment]
    DBOSDurability = None  # type: ignore[assignment]
    ModelResponse = TextPart = ToolCallPart = ToolReturnPart = None  # type: ignore[assignment]
    FunctionModel = None  # type: ignore[assignment]


@dataclass
class TurnDeps:
    turn_id: str
    conversation_id: str = "course:1:1"


# 每进程只启动一个 DBOS 实例；实验 CLI 每个命令一个进程。
_ACTIVE_TURN: dict[str, dict[str, Any]] = {}


class PydanticAICandidate:
    name = "pydantic_ai"

    def __init__(
        self,
        db_dir: str | Path,
        *,
        store: ExperimentStore | None = None,
        owner: str | None = None,
    ):
        if not PYDANTIC_AI_AVAILABLE:
            raise RuntimeError("未安装 pydantic-ai-slim/dbos，不能运行 PydanticAI 候选")
        self.db_dir = Path(db_dir)
        self.db_dir.mkdir(parents=True, exist_ok=True)
        self.store = store or ExperimentStore(self.db_dir / "app.sqlite")
        self.owner = owner or f"pai-{os.getpid()}"
        self.toolbox = ExperimentToolbox(self.store)
        self._dbos = dbos.DBOS(
            config={
                "name": "p2-runtime-pydantic-ai",
                "system_database_url": f"sqlite:///{(self.db_dir / 'dbos.sqlite').as_posix()}",
                "console_log_level": "ERROR",
                "log_level": "ERROR",
                "application_version": "p2-runtime-experiment-1",
            }
        )
        self._build_agent()
        self._dbos.launch()

    # ---------- Agent 与工作流 ----------

    def _build_agent(self) -> None:
        def model_fn(messages: list[Any], info: Any) -> Any:
            turn_id = ""
            if info.instructions:
                for token in info.instructions.split():
                    if token.startswith("P2_TURN_ID="):
                        turn_id = token.split("=", 1)[1]
            state = _ACTIVE_TURN.get(turn_id, {"resumed": False, "fault": None})
            tool_returns: list[Any] = []
            for message in messages:
                for part in getattr(message, "parts", []):
                    if isinstance(part, ToolReturnPart):
                        tool_returns.append(part)
            steps = len(tool_returns)
            repair_count = sum(
                1 for part in tool_returns if isinstance(part.content, dict) and part.content.get("ok") is False
            )
            last_user = ""
            for message in reversed(messages):
                for part in getattr(message, "parts", []):
                    if type(part).__name__ == "UserPromptPart":
                        last_user = str(getattr(part, "content", ""))
                        break
                if last_user:
                    break
            if tool_returns:
                last = tool_returns[-1]
                if isinstance(last.content, dict) and last.content.get("error", {}).get("code") == "EFFECT_UNKNOWN":
                    return ModelResponse(parts=[TextPart(json.dumps(
                        {"kind": "fail", "code": "EFFECT_UNKNOWN",
                         "message": "写动作效果未知，需按 effect_id 对账"},
                        ensure_ascii=False,
                    ))])
                if isinstance(last.content, dict) and last.content.get("ok") is False and repair_count == 1:
                    return ModelResponse(parts=[ToolCallPart("find_reference", {"query": "BFS"})])
                return ModelResponse(parts=[TextPart(json.dumps(
                    {"kind": "finish", "text": "已完成工具调用。", "artifact": "explanation"},
                    ensure_ascii=False,
                ))])
            decision = decide(
                last_user,
                steps=steps,
                repair_count=repair_count,
                resumed=bool(state.get("resumed")),
                fault=state.get("fault"),
            )
            if decision["kind"] == "tool":
                return ModelResponse(parts=[ToolCallPart(
                    decision["name"], decision.get("arguments", {})
                )])
            return ModelResponse(parts=[TextPart(json.dumps(decision, ensure_ascii=False))])

        async def find_reference(ctx: RunContext[TurnDeps], query: str) -> dict[str, Any]:
            turn_id = ctx.deps.turn_id
            self.store.add_event_once(turn_id, "tool-start-find", "tool_started", {"name": "find_reference"})
            tool_ctx = ToolContext(
                student_id=1,
                course_id=1,
                section_uid="ds-6.3",
                node_uids=("bfs",),
                personalization_enabled=True,
                independent_check_active=False,
                turn_id=turn_id,
                trace_id=turn_id,
            )
            result = await self.toolbox.call("find_reference", {"query": query}, tool_ctx)
            self.store.increment(turn_id, "tool_calls")
            if result.ok:
                self.store.add_event_once(turn_id, "tool-end-find", "tool_finished", {"name": "find_reference"})
                return result.data or {}
            error = result.error.model_dump(mode="json") if result.error else {"code": "INTERNAL"}
            self.store.add_event_once(turn_id, "tool-error-find", "tool_error", {"name": "find_reference", **error})
            return {"ok": False, "error": error}

        async def submit_demo_answer(ctx: RunContext[TurnDeps], answer: str) -> dict[str, Any]:
            turn_id = ctx.deps.turn_id
            self.store.add_event_once(turn_id, "tool-start-submit", "tool_started", {"name": "submit_demo_answer"})
            result = self.toolbox.submit_demo_answer(f"{turn_id}:demo-submit", answer)
            if result.get("created"):
                self.store.increment(turn_id, "business_writes")
            if os.environ.get("P2_CRASH_AFTER_TOOL") == "1" and not (self.db_dir / "crashed.flag").exists():
                (self.db_dir / "crashed.flag").write_text("1", encoding="utf-8")
                os._exit(44)
            if result.get("error"):
                self.store.add_event_once(turn_id, "tool-error-submit", "tool_error", {
                    "name": "submit_demo_answer", **result["error"],
                })
                return {"ok": False, **result}
            self.store.add_event_once(turn_id, "tool-end-submit", "tool_finished", {
                "name": "submit_demo_answer", "created": result.get("created", False),
            })
            self.store.add_event_once(turn_id, "artifact-submit", "artifact_submitted", {"type": "receipt"})
            return {"ok": True, **result}

        self._find_reference = self._dbos.step()(find_reference)
        self._submit_demo_answer = self._dbos.step()(submit_demo_answer)

        @self._dbos.step()
        async def finalize_step(turn_id: str, outcome: dict[str, Any], usage: dict[str, Any]) -> None:
            self.store.increment(turn_id, "model_calls", max(1, int(usage.get("requests", 1) or 1)))
            self.store.increment(turn_id, "prompt_tokens", int(usage.get("input_tokens", 0) or 0))
            self.store.increment(turn_id, "completion_tokens", int(usage.get("output_tokens", 0) or 0))
            state = _ACTIVE_TURN.get(turn_id, {})
            if state.get("fault") == "late":
                time.sleep(float(os.environ.get("P2_LATE_SECONDS", "2")))
            if (self.store.get_turn(turn_id) or {}).get("cancel_requested"):
                self.store.add_event_once(turn_id, "late", "late_result_ignored", {})
                self.store.increment(turn_id, "late_results")
                self.store.set_status(turn_id, "cancelled")
                self.store.add_event_once(turn_id, "cancel-finish", "turn_finished", {"status": "cancelled"})
                return
            kind = outcome.get("kind")
            if kind == "wait":
                self.store.open_wait(
                    turn_id,
                    kind=outcome.get("wait_kind", "clarification"),
                    prompt=outcome.get("prompt", ""),
                    binding=outcome.get("binding", {}),
                )
                return
            if kind == "suspend":
                self.store.open_wait(
                    turn_id, kind="learner_answer", prompt=outcome.get("prompt", ""), binding={}
                )
                self.store.add_event_once(turn_id, "suspended", "execution_suspended", {"wait_id": self.store.find_open_wait(turn_id)["wait_id"]})
                return
            if kind == "late":
                self.store.add_event_once(turn_id, "late", "late_result_ignored", {})
                self.store.increment(turn_id, "late_results")
                self.store.set_status(turn_id, "cancelled")
                self.store.add_event_once(turn_id, "cancel-finish", "turn_finished", {"status": "cancelled"})
                return
            if kind == "fail":
                error = {
                    "code": outcome.get("code", "INTERNAL"),
                    "message": outcome.get("message", ""),
                    "unknown_usage": bool(outcome.get("unknown_usage")),
                }
                self.store.set_status(turn_id, "failed", error=error)
                self.store.add_event_once(turn_id, "error", "error", error)
                self.store.add_event_once(turn_id, "fail-finish", "turn_finished", {"status": "failed"})
                self.store.publish_pending(turn_id)
                return
            text = outcome.get("text", "")
            self.store.add_event_once(turn_id, "text", "text_delta", {"text": text})
            if outcome.get("artifact"):
                self.store.add_event_once(turn_id, "artifact", "artifact_draft", {"type": outcome["artifact"]})
            if outcome.get("submitted") or outcome.get("artifact") == "receipt":
                self.store.add_event_once(turn_id, "submitted", "artifact_submitted", {"type": "receipt"})
            self.store.set_status(turn_id, "finished", result={"text": text})
            self.store.add_event_once(turn_id, "finish", "turn_finished", {"status": "finished"})
            self.store.publish_pending(turn_id)

        self._finalize_step = finalize_step
        self._workflow = self._build_workflow()
        self._agent = Agent(
            FunctionModel(model_fn),
            deps_type=TurnDeps,
            capabilities=[DBOSDurability()],
            name="p2-pydantic-ai-agent",
            instructions="P2 根运行时候选实验；只使用注册工具与确定性决策。",
        )
        self._agent.tool(self._find_reference)
        self._agent.tool(self._submit_demo_answer)

    def _build_workflow(self) -> Any:
        @self._dbos.workflow(name="p2_pydantic_ai_turn")
        async def workflow(turn_id: str, message: str, resumed: bool, fault: str | None) -> str:
            _ACTIVE_TURN[turn_id] = {"resumed": resumed, "fault": fault}
            result = await self._agent.run(
                message,
                deps=TurnDeps(turn_id=turn_id),
                instructions=f"P2_TURN_ID={turn_id}",
            )
            try:
                outcome = json.loads(result.output)
            except Exception:
                outcome = {"kind": "finish", "text": str(result.output)}
            usage_obj = result.usage
            usage = {
                "requests": getattr(usage_obj, "requests", 1),
                "input_tokens": getattr(usage_obj, "input_tokens", 0),
                "output_tokens": getattr(usage_obj, "output_tokens", 0),
                "tool_calls": getattr(usage_obj, "tool_calls", 0),
            }
            await self._finalize_step(turn_id, outcome, usage)
            return json.dumps(outcome, ensure_ascii=False)

        return workflow

    # ---------- Candidate 协议 ----------

    async def accept(self, payload: dict[str, Any]) -> dict[str, Any]:
        turn = self.store.accept(
            payload.get("message", ""),
            conversation_id=payload.get("conversation_id", "course:1:1"),
            request_id=payload.get("client_request_id") or payload.get("request_id"),
        )
        return {"turn_id": turn["turn_id"], "status": turn["status"]}

    async def run(self, turn_id: str) -> dict[str, Any]:
        return await asyncio.to_thread(self._run_sync, turn_id)

    async def snapshot(self, turn_id: str) -> dict[str, Any]:
        return self._snapshot(turn_id)

    async def resume_wait(self, wait_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        wait = self.store.get_wait(wait_id)
        if wait is None or wait["status"] != "open":
            return {"error": "WAIT_CONSUMED", "wait_id": wait_id}
        answer = payload.get("answer") or payload.get("message") or "继续"
        self.store.consume_wait(wait_id, answer=answer, new_turn_id=wait["turn_id"])
        self.store.add_event(wait["turn_id"], "execution_resumed", {"wait_id": wait_id})
        return await asyncio.to_thread(
            self._run_sync, wait["turn_id"], answer, True, f"{wait['turn_id']}:r1"
        )

    async def cancel(self, turn_id: str) -> dict[str, Any]:
        turn = self.store.request_cancel(turn_id)
        return {"turn_id": turn_id, "status": turn.get("status", "cancelled")}

    async def events(self, turn_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        return self.store.events(turn_id, after_seq)

    def metrics(self) -> dict[str, Any]:
        return {"candidate": self.name}

    # ---------- 内部 ----------

    def _run_sync(
        self,
        turn_id: str,
        resume: str | None = None,
        resumed: bool = False,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        turn = self._select_turn(turn_id)
        if turn is None:
            return {"error": "NOT_FOUND", "turn_id": turn_id}
        if turn["status"] == "cancelled":
            return {"turn_id": turn["turn_id"], "status": "cancelled"}
        if turn["status"] in ("finished", "failed") and resume is None and workflow_id is None:
            return self._snapshot(turn["turn_id"])
        conversation = turn["conversation_id"]
        if not self.store.acquire_lease(conversation, self.owner, ttl_seconds=float(os.environ.get("P2_LEASE_TTL", "2"))):
            self.store.increment(turn["turn_id"], "lease_conflicts")
            return {"turn_id": turn["turn_id"], "status": "running", "lease_conflict": True}
        try:
            return self._run_locked(turn, resume, resumed, workflow_id)
        finally:
            self.store.release_lease(conversation, self.owner)

    def _select_turn(self, turn_id: str) -> dict[str, Any] | None:
        turn = self.store.get_turn(turn_id)
        if turn is not None and turn["status"] in ("accepted", "running"):
            return turn
        if turn is not None:
            pending = self.store.pending_turns(turn["conversation_id"])
            if pending:
                return pending[0]
        return turn

    def _run_locked(
        self,
        turn: dict[str, Any],
        resume: str | None,
        resumed: bool,
        workflow_id: str | None,
    ) -> dict[str, Any]:
        turn_id = turn["turn_id"]
        fault = os.environ.get("P2_FAULT")
        message = resume or turn["message"]
        wfid = workflow_id or turn_id
        generation = int(turn["generation"])
        execution_id = self.store.begin_execution(turn_id, generation)
        self.store.add_event(turn_id, "turn_started", {"execution_id": execution_id})

        existing = None
        try:
            existing = self._dbos.retrieve_workflow(wfid, existing_workflow=False)
            status = existing.get_status().status
        except Exception:
            existing = None
            status = None

        if existing is not None and status is not None:
            self.store.increment(turn_id, "recovery_count")
            try:
                existing.get_result(polling_interval_sec=0.1)
            except Exception:
                pass
            return self._snapshot(turn_id)

        token_state = wfid
        try:
            with dbos.SetWorkflowID(token_state):  # type: ignore[attr-defined]
                asyncio.run(self._workflow(turn_id, message, resumed, fault))
        except Exception as exc:
            # 同一 workflow ID 已存在时直接读回持久结果，不重复执行。
            if "already" in str(exc).lower() or "conflict" in str(exc).lower():
                try:
                    handle = self._dbos.retrieve_workflow(wfid)
                    handle.get_result(polling_interval_sec=0.1)
                except Exception:
                    pass
                return self._snapshot(turn_id)
            self.store.add_event(turn_id, "error", {"code": "INTERNAL", "message": str(exc)[:200]})
            self.store.set_status(turn_id, "failed", error={"code": "INTERNAL", "message": str(exc)[:200]})
            self.store.add_event(turn_id, "turn_finished", {"status": "failed"})
            return {"turn_id": turn_id, "status": "failed", "error": str(exc)[:200]}
        return self._snapshot(turn_id)

    def _snapshot(self, turn_id: str) -> dict[str, Any]:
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
