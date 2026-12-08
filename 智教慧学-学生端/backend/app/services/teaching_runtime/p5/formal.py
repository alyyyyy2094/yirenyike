"""P5 正式命令适配。

原则：
- AM-08：本适配器是 `learning_turn_effects` 与正式学习命令的唯一写入口；
- 只接受显式、结构化的 `formal` 命令，不从自然语言自由生成；
- 每个效果先写 `learning_turn_effects`，再把同一个 `effect_id` 作为原命令
  `request_id`，重放返回原结果；
- 正式写入只调 `LearningRunService` / `learning_confirmed_goal` 等原服务，
  不复制评分、任务、掌握度或复习逻辑；
- 账本只保存安全摘要，不保存题面、选项、答案、解析或提示原文。
"""
from __future__ import annotations
from app.core.unit_of_work import checkpoint_or_commit

from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select

from app.models.learning_run import LearningCommand
from app.models.teaching_runtime import LearningTurnEffect
from app.schemas.learning_goal import ConfirmGoal
from app.schemas.learning_run import ConfirmedGoalRef, ControlRun, CreateRun, RunCommand, SubmitAttempt
from app.services.learning_confirmed_goal import (
    bind_confirmed_route,
    current_confirmation,
    owned_session,
)
from app.services.learning_run_service import LearningRunService
from app.services.learning_write_entry import LearningWriteEntry
from app.services.teaching_runtime.p3.runtime import canonical_hash, utcnow


class FormalCommandError(ValueError):
    def __init__(self, message: str, *, status_code: int = 422, code: str = "INPUT_INVALID"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


FormalAction = Literal[
    "resume",
    "confirm",
    "pause",
    "end",
    "submit",
    "help",
    "replace",
    "retry_practice",
    "confirm_goal",
    "start",
]
RUN_ACTIONS = {"resume", "confirm", "pause", "end"}
ATTEMPT_ACTIONS = {"submit", "help", "replace", "retry_practice"}


class FormalCommand(BaseModel):
    """P5 显式命令参数；必须由前端或受控入口填写，模型不能直接构造。"""

    model_config = ConfigDict(extra="forbid", strict=True)

    action: FormalAction
    run_id: str | None = Field(default=None, min_length=1, max_length=64)
    attempt_id: str | None = Field(default=None, min_length=1, max_length=64)
    goal_session_id: str | None = Field(default=None, min_length=1, max_length=80)
    expected_version: int | None = Field(default=None, ge=1)
    expected_turn: int | None = Field(default=None, ge=1)
    decision_id: str | None = Field(default=None, min_length=1, max_length=64)
    answer: str | None = Field(default=None, min_length=1, max_length=2000)
    action_option_id: str | None = Field(default=None, min_length=1, max_length=200)
    action_option_ids: list[str] | None = Field(default=None, max_length=3)
    method: str | None = Field(default=None, max_length=64)
    minutes: int = Field(default=20, ge=1, le=120)
    accept_reading_only: bool = False
    reason: str = Field(default="", max_length=240)

    @model_validator(mode="after")
    def required_fields(self):
        if self.action in RUN_ACTIONS:
            if not self.run_id or self.expected_version is None:
                raise ValueError(f"{self.action} 需要 run_id 与 expected_version")
        elif self.action in ATTEMPT_ACTIONS:
            if not self.attempt_id or self.expected_version is None:
                raise ValueError(f"{self.action} 需要 attempt_id 与 expected_version")
            if self.action == "submit" and not self.answer:
                raise ValueError("submit 需要 answer")
        elif self.action in {"confirm_goal", "start"}:
            if not self.goal_session_id or self.expected_turn is None:
                raise ValueError(f"{self.action} 需要 goal_session_id 与 expected_turn")
        return self

    def target_ref(self) -> str:
        if self.action in RUN_ACTIONS:
            return f"run:{self.run_id}"
        if self.action in ATTEMPT_ACTIONS:
            return f"attempt:{self.attempt_id}"
        return f"goal:{self.goal_session_id}:{self.expected_turn}"


def _public_error(exc: HTTPException) -> tuple[str, str, int]:
    detail = exc.detail
    if isinstance(detail, dict):
        code = str(detail.get("code") or "BUSINESS_COMMAND_FAILED")
        message = str(detail.get("message") or detail.get("detail") or "正式命令未执行")
    else:
        code = "BUSINESS_COMMAND_FAILED"
        message = str(detail or "正式命令未执行")
    return code[:80], message[:300], int(exc.status_code or 409)


def _run_summary(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    run = value.get("run") if isinstance(value.get("run"), dict) else value
    return {
        key: run.get(key)
        for key in ("id", "status", "phase", "version", "goal")
        if run.get(key) is not None
    }


def _safe_result(action: str, value: Any) -> dict[str, Any]:
    """只保留可公开、可复核的状态摘要，不把答案/解析/提示写进账本。"""
    if not isinstance(value, dict):
        return {}
    if action in {"resume", "confirm", "pause", "end", "replace", "retry_practice", "start"}:
        return {"run": _run_summary(value)}
    if action == "help":
        return {"run": _run_summary(value), "hint_available": bool(value.get("hint"))}
    if action == "submit":
        receipt = value.get("receipt") if isinstance(value.get("receipt"), dict) else {}
        return {
            "run": _run_summary(value),
            "receipt": {
                key: receipt.get(key)
                for key in ("attempt_id", "status", "correct", "score", "assisted")
                if receipt.get(key) is not None
            },
            "has_explanation": bool(value.get("explanation")),
        }
    if action == "confirm_goal":
        return {
            key: value.get(key)
            for key in ("version", "minutes", "reading_only")
            if value.get(key) is not None
        }
    return {}


class FormalCommandAdapter:
    """把 P5 显式命令转给原有服务，并用效果账本冻结副作用。"""

    def __init__(self, db, *, runs: LearningRunService | None = None):
        self.db = db
        self.runs = runs or LearningRunService()
        self.writes = LearningWriteEntry(db, runs=self.runs)

    async def execute(self, *, student: int, turn, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            command = FormalCommand.model_validate(arguments)
        except Exception as exc:
            raise FormalCommandError(f"正式命令参数不合法：{str(exc)[:240]}") from exc
        from app.services.teaching_runtime.policy import policy_for
        policy = policy_for(f"formal:{command.action}")
        if policy is None or not policy.formal_write:
            raise FormalCommandError(
                f"正式命令未登记统一策略：{command.action}",
                status_code=500, code="POLICY_MISSING",
            )
        effect_id = f"rt-{turn.id}-{command.action}"
        if len(effect_id) > 100:
            effect_id = effect_id[:100]
        payload = command.model_dump(mode="json")
        request_hash = canonical_hash(payload)
        target_ref = command.target_ref()
        effect = await self.db.get(LearningTurnEffect, effect_id)
        if effect is not None:
            if int(effect.stu_id) != int(student):
                raise FormalCommandError("效果不属于当前学生", status_code=404, code="NOT_FOUND")
            if effect.request_hash != request_hash:
                raise FormalCommandError(
                    "同一效果标识被用于不同参数，请刷新后重试",
                    status_code=409,
                    code="CONFLICT_REQUEST_REPLAY",
                )
            if effect.status == "reserved":
                # 预留后进程中断：无法确认原命令是否已提交，禁止盲目重放。
                effect.status = "unknown"
                effect.error_code = "EFFECT_UNKNOWN"
                effect.error_message = "上次正式命令结果未知，请刷新原任务核对"
                effect.finished_at = utcnow()
                await checkpoint_or_commit(self.db)
            return self._public(effect)
        effect = LearningTurnEffect(
            id=effect_id,
            stu_id=student,
            turn_id=turn.id,
            execution_id=turn.execution_id,
            action=command.action,
            target_ref=target_ref,
            request_hash=request_hash,
            status="reserved",
        )
        self.db.add(effect)
        await checkpoint_or_commit(self.db)
        try:
            value = await self._dispatch(student, turn, command, effect_id)
        except HTTPException as exc:
            # 写入口失败会整组回滚并 expire ORM 对象；先重新加载原回合和效果，
            # 再把失败写回，避免在同步属性访问时触发 MissingGreenlet。
            await self.db.refresh(turn)
            await self.db.refresh(effect)
            code, message, status_code = _public_error(exc)
            # 原命令可能已经提交、只在返回读模型时失败；有原命令行就按已提交收口，
            # 不能把已经发生的业务写入标成失败后让学生重试。
            if await self._business_committed(student, effect_id):
                effect.status = "applied"
                effect.result = {"recovered_after_read_error": True}
                effect.error_code = None
                effect.error_message = None
            else:
                effect.status = "failed"
                effect.error_code = code
                effect.error_message = message
            effect.finished_at = utcnow()
            await checkpoint_or_commit(self.db)
            return self._public(effect, extra={"http_status": status_code, "message": message})
        except ValidationError as exc:
            effect.status = "failed"
            effect.error_code = "INPUT_INVALID"
            effect.error_message = f"正式命令参数不符合原服务契约：{str(exc)[:300]}"
            effect.finished_at = utcnow()
            await checkpoint_or_commit(self.db)
            return self._public(effect, extra={"message": effect.error_message})
        except Exception as exc:  # 原命令可能已提交，未知副作用不能自动重放
            await self.db.refresh(turn)
            await self.db.refresh(effect)
            effect.status = "unknown"
            effect.error_code = "EFFECT_UNKNOWN"
            effect.error_message = str(exc)[:300]
            effect.finished_at = utcnow()
            await checkpoint_or_commit(self.db)
            return self._public(effect, extra={"message": "正式命令结果未知，请刷新原任务核对"})
        effect.status = "applied"
        effect.result = _safe_result(command.action, value)
        effect.finished_at = utcnow()
        await checkpoint_or_commit(self.db)
        return self._public(effect)

    async def _dispatch(self, student: int, turn, command: FormalCommand, effect_id: str) -> Any:
        if command.action == "start":
            session = await owned_session(self.db, student, str(command.goal_session_id))
            confirmed = await current_confirmation(self.db, session, int(command.expected_turn))
            course = await self.runs._course(self.db, student, session.course_id)
            binding = await bind_confirmed_route(
                self.db, student, course, session.id, confirmed,
            )
            step = binding.route.next_step
            if not step or step.state != "start":
                raise HTTPException(409, "当前范围不能开始新任务，请按已确认路线的下一步继续")
            body = CreateRun(
                request_id=effect_id,
                course_id=session.course_id,
                goal=session.original_goal,
                scope=step.scope,
                scope_confirmed=True,
                minutes=command.minutes,
                planning_mode="agent",
                confirmed_goal=ConfirmedGoalRef(
                    session_id=session.id,
                    version=int(command.expected_turn),
                    action_option_id=command.action_option_id,
                    method=command.method or None,
                ),
            )
            return await self.writes.create_run(student, body)
        if command.action == "confirm_goal":
            return await self.writes.confirm_goal(
                student, str(command.goal_session_id),
                ConfirmGoal(
                    expected_turn=int(command.expected_turn),
                    action_option_id=command.action_option_id,
                    action_option_ids=command.action_option_ids,
                    method=command.method or None,
                    minutes=command.minutes,
                    accept_reading_only=command.accept_reading_only,
                ),
            )
        if command.action in RUN_ACTIONS:
            return await self.writes.control_run(
                student, str(command.run_id),
                ControlRun(
                    request_id=effect_id,
                    expected_version=int(command.expected_version),
                    action=command.action,
                    decision_id=command.decision_id,
                ),
            )
        if command.action == "submit":
            return await self.writes.submit_attempt(
                student, str(command.attempt_id),
                SubmitAttempt(
                    request_id=effect_id,
                    expected_version=int(command.expected_version),
                    answer=str(command.answer),
                ),
            )
        body = RunCommand(
            request_id=effect_id,
            expected_version=int(command.expected_version),
        )
        if command.action == "help":
            return await self.writes.help_attempt(student, str(command.attempt_id), body)
        if command.action == "replace":
            return await self.writes.replace_attempt(
                student, str(command.attempt_id), body
            )
        if command.action == "retry_practice":
            return await self.writes.retry_practice(
                student, str(command.attempt_id), body
            )
        raise FormalCommandError("未支持的正式命令", status_code=422, code="INPUT_INVALID")

    async def _business_committed(self, student: int, effect_id: str) -> bool:
        row = (await self.db.execute(
            select(LearningCommand).where(
                LearningCommand.stu_id == student,
                LearningCommand.request_id == effect_id,
            )
        )).scalars().first()
        return row is not None

    def _public(self, effect: LearningTurnEffect, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = {
            "effect_id": effect.id,
            "action": effect.action,
            "status": effect.status,
            "target_ref": effect.target_ref,
            "result": dict(effect.result or {}),
            "error_code": effect.error_code,
            "error_message": effect.error_message,
        }
        if extra:
            payload.update(extra)
        return payload
