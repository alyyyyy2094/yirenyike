"""统一只读动作执行器（P1 合同原型）。

只负责 Schema、授权、错误分型、超时与结果投影；不提交业务事务、不写学习账本。
P3 接入生产运行时后，写动作仍通过既有命令服务执行，不在此模块直接落库。
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Protocol

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

from app.services.subject_adapters import adapter_for
from app.services.tool_specs import TOOL_SPECS
from app.services.teaching_runtime.contracts import (
    ErrorCategory,
    ErrorCode,
    GuardPolicy,
    ToolCall,
    ToolContext,
    ToolDefinition,
    ToolError,
    ToolResult,
    ToolScope,
)

logger = logging.getLogger(__name__)


class ToolAdapter(Protocol):
    async def __call__(self, args: BaseModel, ctx: ToolContext) -> dict[str, Any]:
        ...


AccessCheck = Callable[
    [ToolDefinition, dict[str, Any], ToolContext],
    tuple[ErrorCode, ErrorCategory, str, str] | None,
]


class ToolExecutor:
    def __init__(
        self,
        definitions: dict[str, tuple[ToolDefinition, ToolAdapter]],
        *,
        access_checks: tuple[AccessCheck, ...] = (),
    ):
        for name, (definition, _) in definitions.items():
            if definition.name != name:
                raise ValueError(f"工具注册名不一致：{name} != {definition.name}")
        self._definitions = dict(definitions)
        self._access_checks = access_checks

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._definitions))

    async def execute(self, call: ToolCall, ctx: ToolContext) -> ToolResult:
        started = time.perf_counter()
        entry = self._definitions.get(call.name)
        if entry is None:
            return self._failure(call, started, ErrorCode.TOOL_NOT_FOUND, ErrorCategory.INPUT,
                                 "未注册的学习工具", model_correctable=True)
        definition, adapter = entry
        if call.version != definition.version:
            return self._failure(call, started, ErrorCode.SCHEMA_VERSION_UNSUPPORTED, ErrorCategory.INPUT,
                                 "工具版本不在本次授权范围内", model_correctable=True)
        if not definition.read_only:
            return self._failure(call, started, ErrorCode.WRITE_NOT_ENABLED, ErrorCategory.PERMISSION,
                                 "P1 只读执行器不接受写入动作")

        try:
            args = definition.input_model.model_validate(call.arguments)
        except ValidationError as exc:
            return self._failure(
                call, started, ErrorCode.TOOL_INPUT_INVALID, ErrorCategory.INPUT,
                "工具参数不符合 Schema", model_correctable=True,
                details={"errors": self._validation_details(exc)},
            )

        denied = self._authorize(definition, args.model_dump(), ctx)
        if denied is not None:
            return self._failure(call, started, denied[0], denied[1], denied[2], scope=denied[3])
        for check in self._access_checks:
            denied = check(definition, args.model_dump(), ctx)
            if denied is not None:
                return self._failure(call, started, denied[0], denied[1], denied[2], scope=denied[3])

        try:
            raw = await asyncio.wait_for(adapter(args, ctx), timeout=definition.timeout_seconds)
        except TimeoutError:
            return self._failure(call, started, ErrorCode.TOOL_TIMEOUT, ErrorCategory.DEPENDENCY,
                                 "工具执行超时", retryable=True)
        except HTTPException as exc:
            code, category, retryable = self._http_error(exc.status_code)
            return self._failure(call, started, code, category, str(exc.detail), retryable=retryable)
        except ValueError as exc:
            return self._failure(call, started, ErrorCode.DOMAIN_RULE_VIOLATION, ErrorCategory.INPUT,
                                 str(exc) or "动作不满足业务规则", model_correctable=True)
        except Exception:
            logger.exception("learning tool failed: %s", call.name)
            return self._failure(call, started, ErrorCode.INTERNAL, ErrorCategory.INTERNAL,
                                 "工具执行失败")

        try:
            output = definition.output_model.model_validate(raw)
        except ValidationError as exc:
            return self._failure(
                call, started, ErrorCode.TOOL_OUTPUT_INVALID, ErrorCategory.INTERNAL,
                "工具输出不符合合同", details={"errors": self._validation_details(exc)},
            )

        return ToolResult(
            tool_call_id=call.tool_call_id,
            name=call.name,
            version=call.version,
            ok=True,
            read_only=definition.read_only,
            data=output.model_dump(mode="json", exclude_none=definition.output_exclude_none),
            duration_ms=self._elapsed(started),
        )

    def _authorize(
        self, definition: ToolDefinition, arguments: dict[str, Any], ctx: ToolContext
    ) -> tuple[ErrorCode, ErrorCategory, str, str] | None:
        # 合成测试工具不在 TOOL_SPECS 中，只对正式登记工具执行学科白名单；
        # 未注册学科仍先拒绝，避免课程配置缺失时默认放行。
        try:
            adapter = adapter_for(ctx.subject_id)
        except KeyError:
            return (ErrorCode.SUBJECT_NOT_REGISTERED, ErrorCategory.PERMISSION,
                    "当前课程没有登记学科适配器", "course")
        if definition.name in TOOL_SPECS and definition.name not in adapter.tool_allowlist:
            return (ErrorCode.SUBJECT_TOOL_NOT_ALLOWED, ErrorCategory.PERMISSION,
                    f"工具 {definition.name} 不适用于当前学科", "tool")
        if definition.requires_student and ctx.student_id is None:
            return ErrorCode.AUTH_REQUIRED, ErrorCategory.AUTH, "动作缺少本人身份", "request"
        if definition.scope == ToolScope.CURRENT_STUDENT_COURSE:
            if ctx.student_id is None:
                return ErrorCode.AUTH_REQUIRED, ErrorCategory.AUTH, "动作缺少本人身份", "request"
            if definition.requires_course and ctx.course_id is None:
                return ErrorCode.AUTH_REQUIRED, ErrorCategory.AUTH, "动作缺少课程上下文", "request"
        if definition.requires_personalization and not ctx.personalization_enabled:
            return (ErrorCode.PERSONALIZATION_DISABLED, ErrorCategory.PERMISSION,
                    "个性化已关闭，不能读取本人学习记录", "tool")
        if definition.guard_policy == GuardPolicy.DENY_DURING_INDEPENDENT_CHECK and ctx.independent_check_active:
            return (ErrorCode.INDEPENDENT_CHECK_PROTECTED, ErrorCategory.PERMISSION,
                    "当前是未受助的独立验证，请先完成作答或确认求助", "course")

        course_id = arguments.get("course_id")
        if course_id is not None and ctx.course_id is not None and course_id != ctx.course_id:
            return ErrorCode.FORBIDDEN_SCOPE, ErrorCategory.PERMISSION, "动作超出本次课程范围", "action"
        if course_id is not None and ctx.course_id is None and definition.scope == ToolScope.CURRENT_STUDENT_COURSE:
            return ErrorCode.FORBIDDEN_SCOPE, ErrorCategory.PERMISSION, "动作缺少已授权课程", "action"

        section_uid = arguments.get("section_uid")
        if section_uid is not None and ctx.section_uid is not None and section_uid != ctx.section_uid:
            return ErrorCode.FORBIDDEN_SCOPE, ErrorCategory.PERMISSION, "动作超出本次小节范围", "action"
        if section_uid is not None and ctx.section_uid is None and definition.scope == ToolScope.CURRENT_STUDENT_COURSE:
            return ErrorCode.FORBIDDEN_SCOPE, ErrorCategory.PERMISSION, "动作缺少已授权小节", "action"

        node_uid = arguments.get("node_uid")
        if node_uid is not None and ctx.node_uids and node_uid not in ctx.node_uids:
            return ErrorCode.FORBIDDEN_SCOPE, ErrorCategory.PERMISSION, "动作超出已授权节点范围", "action"
        return None

    def _failure(
        self,
        call: ToolCall,
        started: float,
        code: ErrorCode,
        category: ErrorCategory,
        message: str,
        *,
        scope: str = "request",
        retryable: bool = False,
        model_correctable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> ToolResult:
        return ToolResult(
            tool_call_id=call.tool_call_id,
            name=call.name,
            version=call.version,
            ok=False,
            read_only=True,
            error=ToolError(
                code=code,
                category=category,
                message=message[:500],
                scope=scope,
                retryable=retryable,
                model_correctable=model_correctable,
                details=details or {},
            ),
            duration_ms=self._elapsed(started),
        )

    @staticmethod
    def _http_error(status_code: int) -> tuple[ErrorCode, ErrorCategory, bool]:
        if status_code == 401:
            return ErrorCode.AUTH_REQUIRED, ErrorCategory.AUTH, False
        if status_code == 403:
            return ErrorCode.FORBIDDEN_SCOPE, ErrorCategory.PERMISSION, False
        if status_code == 404:
            return ErrorCode.NOT_FOUND, ErrorCategory.NOT_FOUND, False
        if status_code == 409:
            return ErrorCode.INDEPENDENT_CHECK_PROTECTED, ErrorCategory.PERMISSION, False
        if status_code == 422:
            return ErrorCode.TOOL_INPUT_INVALID, ErrorCategory.INPUT, False
        if status_code == 503:
            return ErrorCode.MODEL_UNAVAILABLE, ErrorCategory.DEPENDENCY, True
        return ErrorCode.INTERNAL, ErrorCategory.INTERNAL, False

    @staticmethod
    def _validation_details(exc: ValidationError) -> list[dict[str, Any]]:
        return [
            {"loc": list(item.get("loc", ())), "type": item.get("type", ""), "msg": item.get("msg", "")}
            for item in exc.errors()[:8]
        ]

    @staticmethod
    def _elapsed(started: float) -> int:
        return max(0, int((time.perf_counter() - started) * 1000))
