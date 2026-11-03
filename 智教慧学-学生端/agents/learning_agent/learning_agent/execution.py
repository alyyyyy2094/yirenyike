"""一次可信委托内共用的实际请求预算；失败请求也计入，不负责业务落库。"""
from dataclasses import dataclass, field

from .shared import CallUsage, ProposalBasis, RoleRejected, TrustedContext, validate_basis


@dataclass
class ExecutionBudget:
    context: TrustedContext = field(repr=False)
    _model_requests: int = field(default=0, init=False)
    _tool_calls: int = field(default=0, init=False)

    @property
    def usage(self) -> CallUsage:
        return CallUsage(model_requests=self._model_requests, tool_calls=self._tool_calls)

    def check_context(self, context: TrustedContext):
        basis = ProposalBasis(**{name: getattr(self.context, name) for name in ProposalBasis.model_fields})
        validate_basis(basis, context)
        if self.context.trace_id != context.trace_id or self.context.budget != context.budget:
            raise RoleRejected("BUDGET_CONTEXT_MISMATCH", "预算对象不属于当前可信委托")

    def before_model(self, context: TrustedContext):
        self.check_context(context)
        if self._model_requests >= context.budget.model_requests:
            raise RoleRejected("BUDGET_EXCEEDED", "本次委托的模型请求预算已用完")
        self._model_requests += 1

    def before_tool(self, context: TrustedContext):
        self.check_context(context)
        if self._tool_calls >= context.budget.tool_calls:
            raise RoleRejected("BUDGET_EXCEEDED", "本次委托的工具请求预算已用完")
        self._tool_calls += 1
