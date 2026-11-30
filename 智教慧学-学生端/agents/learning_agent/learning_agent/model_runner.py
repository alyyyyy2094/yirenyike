"""模型调用统一层：预算、凭据、传输和错误事实。

只负责一次模型请求的公共事实，不负责提示词、JSON 解析、领域校验或
各能力的 Run/记录 Schema。这样各能力类保留原有契约，只把重复的
`key 检查 → budget.before_model → transport.complete → RoleRejected 映射`
收敛到一处。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .execution import ExecutionBudget
from .llm_planning import Completion, DeepSeekTransport, ModelRunError
from .settings import ModelSettings
from .shared import CallUsage, RoleRejected, TrustedContext


@dataclass(frozen=True)
class ModelCallSpec:
    messages: list[dict[str, Any]]
    decision_id: str
    require_key: bool = True
    temperature: float | None = None
    max_tokens: int | None = None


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
        context: TrustedContext,
        budget: ExecutionBudget | None = None,
    ) -> ModelCallOutcome:
        """执行一次模型请求；失败只返回事实，不抛 RoleRejected。

        预算对象可选：不传时新建，usage 返回本次增量、cumulative 返回累计。
        当前各能力类都传新建或共享预算，语义与原来一致。
        """
        active = budget or ExecutionBudget(context)
        before = active.usage
        if spec.require_key and not self.settings.api_key.get_secret_value():
            return ModelCallOutcome(
                completion=None,
                error=ModelRunError(code="MODEL_KEY_MISSING", message="尚未配置模型凭据"),
                usage=_delta(active.usage, before),
                cumulative_usage=active.usage,
                decision_id=spec.decision_id,
            )
        try:
            active.before_model(context)
            transport = self.transport or DeepSeekTransport(self.settings)
            extra: dict[str, Any] = {}
            if spec.temperature is not None:
                extra["temperature"] = spec.temperature
            if spec.max_tokens is not None:
                extra["max_tokens"] = spec.max_tokens
            completion = (await transport.complete(spec.messages, **extra)
                          if extra else await transport.complete(spec.messages))
        except RoleRejected as caught:
            return ModelCallOutcome(
                completion=None,
                error=ModelRunError(code=caught.code, message=caught.message),
                usage=_delta(active.usage, before),
                cumulative_usage=active.usage,
                decision_id=spec.decision_id,
            )
        return ModelCallOutcome(
            completion=completion,
            error=None,
            usage=_delta(active.usage, before),
            cumulative_usage=active.usage,
            decision_id=spec.decision_id,
        )
