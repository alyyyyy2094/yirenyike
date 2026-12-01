"""模型调用统一层：预算、凭据、传输和错误事实。

只负责一次模型请求的公共事实，不负责提示词、JSON 解析、领域校验或
各能力的 Run/记录 Schema。这样各能力类保留原有契约，只把重复的
`key 检查 → budget.before_model → transport.complete → RoleRejected 映射`
收敛到一处。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from .execution import ExecutionBudget
from .metrics import record_model_call
from .settings import ModelSettings
from .shared import CallUsage, RoleRejected

if TYPE_CHECKING:
    from .llm_planning import Completion, DeepSeekTransport, ModelRunError


@dataclass(frozen=True)
class ModelCallSpec:
    messages: list[dict[str, Any]]
    decision_id: str
    role: str = "unknown"
    require_key: bool = True
    temperature: float | None = None
    max_tokens: int | None = None
    # execution: 新建/共享 ExecutionBudget；precheck: 只校验 context.budget，不扣减
    budget_mode: Literal["execution", "precheck"] = "execution"
    required_requests: int | None = None
    required_tools: int | None = None
    at_least: bool = False
    count: Literal["before", "after_success"] = "before"
    budget_first: bool = False
    budget_error_code: str = "BUDGET_EXCEEDED"
    budget_error_message: str = "模型请求预算不符合委托"
    key_error_message: str = "尚未配置模型凭据"


@dataclass(frozen=True)
class ModelCallOutcome:
    completion: Completion | None
    error: ModelRunError | None
    usage: CallUsage
    cumulative_usage: CallUsage
    decision_id: str


def _delta(after: CallUsage, before: CallUsage) -> CallUsage:
    return CallUsage(
        model_requests=after.model_requests - before.model_requests,
        tool_calls=after.tool_calls - before.tool_calls,
    )


@dataclass(frozen=True)
class ModelRunner:
    settings: ModelSettings = field(repr=False)
    transport: DeepSeekTransport | None = field(default=None, repr=False)

    async def call(
        self,
        spec: ModelCallSpec,
        *,
        context: Any,
        budget: ExecutionBudget | None = None,
    ) -> ModelCallOutcome:
        """执行一次模型请求；失败只返回事实，不抛 RoleRejected。

        - execution 模式（默认）：使用/新建 ExecutionBudget，before_model 扣减，
          usage 返回本次增量、cumulative 返回累计。
        - precheck 模式：只校验 context.budget 的精确/至少要求，不扣减；
          usage/cumulative 返回本次请求计数（0 或 1）。
        """
        from .llm_planning import DeepSeekTransport, ModelRunError

        if spec.budget_mode == "precheck":
            return await self._call_precheck(spec, context, ModelRunError)

        active = budget or ExecutionBudget(context)
        before = active.usage
        if spec.require_key and not self.settings.api_key.get_secret_value():
            record_model_call(spec.role, "execution", "MODEL_KEY_MISSING")
            return ModelCallOutcome(
                completion=None,
                error=ModelRunError(code="MODEL_KEY_MISSING", message=spec.key_error_message),
                usage=_delta(active.usage, before),
                cumulative_usage=active.usage,
                decision_id=spec.decision_id,
            )
        try:
            active.before_model(context)
            completion = await self._complete(spec, DeepSeekTransport)
        except RoleRejected as caught:
            record_model_call(spec.role, "execution", caught.code)
            return ModelCallOutcome(
                completion=None,
                error=ModelRunError(code=caught.code, message=caught.message),
                usage=_delta(active.usage, before),
                cumulative_usage=active.usage,
                decision_id=spec.decision_id,
            )
        record_model_call(
            spec.role, "execution", "ok",
            prompt_tokens=completion.prompt_tokens, completion_tokens=completion.completion_tokens,
        )
        return ModelCallOutcome(
            completion=completion,
            error=None,
            usage=_delta(active.usage, before),
            cumulative_usage=active.usage,
            decision_id=spec.decision_id,
        )

    async def _call_precheck(self, spec: ModelCallSpec, context: Any, error_cls) -> ModelCallOutcome:
        from .llm_planning import DeepSeekTransport

        def budget_error() -> ModelCallOutcome:
            record_model_call(spec.role, "precheck", spec.budget_error_code)
            return ModelCallOutcome(
                completion=None,
                error=error_cls(code=spec.budget_error_code, message=spec.budget_error_message),
                usage=CallUsage(),
                cumulative_usage=CallUsage(),
                decision_id=spec.decision_id,
            )

        def key_error() -> ModelCallOutcome:
            record_model_call(spec.role, "precheck", "MODEL_KEY_MISSING")
            return ModelCallOutcome(
                completion=None,
                error=error_cls(code="MODEL_KEY_MISSING", message=spec.key_error_message),
                usage=CallUsage(),
                cumulative_usage=CallUsage(),
                decision_id=spec.decision_id,
            )

        def budget_ok() -> bool:
            budget = context.budget
            if spec.required_requests is not None:
                if spec.at_least:
                    if budget.model_requests < spec.required_requests:
                        return False
                elif budget.model_requests != spec.required_requests:
                    return False
            if spec.required_tools is not None and budget.tool_calls != spec.required_tools:
                return False
            return True

        if spec.budget_first:
            if not budget_ok():
                return budget_error()
            if spec.require_key and not self.settings.api_key.get_secret_value():
                return key_error()
        else:
            if spec.require_key and not self.settings.api_key.get_secret_value():
                return key_error()
            if not budget_ok():
                return budget_error()

        counted = CallUsage(model_requests=1 if spec.count == "before" else 0, tool_calls=0)
        try:
            completion = await self._complete(spec, DeepSeekTransport)
        except RoleRejected as caught:
            record_model_call(spec.role, "precheck", caught.code)
            return ModelCallOutcome(
                completion=None,
                error=error_cls(code=caught.code, message=caught.message),
                usage=counted,
                cumulative_usage=counted,
                decision_id=spec.decision_id,
            )
        record_model_call(
            spec.role, "precheck", "ok",
            prompt_tokens=completion.prompt_tokens, completion_tokens=completion.completion_tokens,
        )
        usage = CallUsage(model_requests=1, tool_calls=0) if spec.count == "after_success" else counted
        return ModelCallOutcome(
            completion=completion,
            error=None,
            usage=usage,
            cumulative_usage=usage,
            decision_id=spec.decision_id,
        )

    async def _complete(self, spec: ModelCallSpec, transport_cls):
        transport = self.transport or transport_cls(self.settings)
        extra: dict[str, Any] = {}
        if spec.temperature is not None:
            extra["temperature"] = spec.temperature
        if spec.max_tokens is not None:
            extra["max_tokens"] = spec.max_tokens
        return (await transport.complete(spec.messages, **extra)
                if extra else await transport.complete(spec.messages))
