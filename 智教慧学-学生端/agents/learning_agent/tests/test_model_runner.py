"""统一模型调用层：预算、凭据、传输和错误事实。"""
import unittest
from dataclasses import replace

from pydantic import SecretStr

from learning_agent.execution import ExecutionBudget
from learning_agent.llm_planning import Completion
from learning_agent.llm_samples import load_model_sample
from learning_agent.metrics import record_route, render_metrics, reset_metrics
from learning_agent.model_runner import ModelCallSpec, ModelRunner
from learning_agent.settings import ModelSettings
from learning_agent.shared import CallBudget, RoleRejected


class FakeTransport:
    def __init__(self, completion=None, error=None):
        self.completion = completion or Completion(
            content="{}", prompt_tokens=3, completion_tokens=2, prompt_sha256="abc")
        self.error = error
        self.calls = []
        self.kwargs = []

    async def complete(self, messages, **kwargs):
        self.calls.append(messages)
        self.kwargs.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.completion


class ModelRunnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        reset_metrics()
        _, self.context = load_model_sample("normal")
        self.settings = ModelSettings(api_key=SecretStr("test-only-secret"))

    async def test_fresh_budget_counts_one_call_and_passes_tokens(self):
        transport = FakeTransport()
        outcome = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="d1"),
            context=self.context,
        )
        self.assertIsNone(outcome.error)
        self.assertEqual(outcome.completion.prompt_tokens, 3)
        self.assertEqual(outcome.usage.model_requests, 1)
        self.assertEqual(outcome.cumulative_usage.model_requests, 1)
        self.assertEqual(outcome.decision_id, "d1")
        self.assertEqual(transport.calls[0], [{"role": "user", "content": "hi"}])
        self.assertEqual(transport.kwargs[0], {})

    async def test_shared_budget_returns_delta_and_cumulative(self):
        transport = FakeTransport()
        budget = ExecutionBudget(self.context)
        budget.before_model(self.context)
        outcome = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="d2"),
            context=self.context, budget=budget,
        )
        self.assertEqual(outcome.usage.model_requests, 1)
        self.assertEqual(outcome.cumulative_usage.model_requests, 2)

    async def test_missing_key_does_not_call_transport(self):
        transport = FakeTransport()
        outcome = await ModelRunner(ModelSettings(), transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="d3"),
            context=self.context,
        )
        self.assertEqual(outcome.error.code, "MODEL_KEY_MISSING")
        self.assertEqual(outcome.usage.model_requests, 0)
        self.assertEqual(transport.calls, [])

    async def test_transport_error_counts_one_call(self):
        transport = FakeTransport(error=RoleRejected("MODEL_TIMEOUT", "超时"))
        outcome = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="d4"),
            context=self.context,
        )
        self.assertEqual(outcome.error.code, "MODEL_TIMEOUT")
        self.assertEqual(outcome.usage.model_requests, 1)
        self.assertEqual(outcome.cumulative_usage.model_requests, 1)

    async def test_budget_exceeded_does_not_call_transport(self):
        transport = FakeTransport()
        context = replace(self.context, budget=CallBudget(model_requests=1, tool_calls=0))
        budget = ExecutionBudget(context)
        budget.before_model(context)
        outcome = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="d5"),
            context=context, budget=budget,
        )
        self.assertEqual(outcome.error.code, "BUDGET_EXCEEDED")
        self.assertEqual(outcome.usage.model_requests, 0)
        self.assertEqual(outcome.cumulative_usage.model_requests, 1)
        self.assertEqual(transport.calls, [])

    async def test_context_mismatch_does_not_call_transport(self):
        transport = FakeTransport()
        budget = ExecutionBudget(replace(self.context, trace_id="other"))
        outcome = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="d6"),
            context=self.context, budget=budget,
        )
        self.assertEqual(outcome.error.code, "BUDGET_CONTEXT_MISMATCH")
        self.assertEqual(transport.calls, [])

    async def test_optional_temperature_and_max_tokens_are_forwarded(self):
        transport = FakeTransport()
        await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="d7",
                          temperature=0.0, max_tokens=128),
            context=self.context,
        )
        self.assertEqual(transport.kwargs[0], {"temperature": 0.0, "max_tokens": 128})

    async def test_require_key_false_can_call_without_key(self):
        transport = FakeTransport()
        outcome = await ModelRunner(ModelSettings(), transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="d8",
                          require_key=False),
            context=self.context,
        )
        self.assertIsNone(outcome.error)
        self.assertEqual(outcome.usage.model_requests, 1)

    async def test_zero_budget_context_is_rejected_by_before_model(self):
        transport = FakeTransport()
        context = replace(self.context, budget=CallBudget(model_requests=0, tool_calls=0))
        outcome = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="d9"),
            context=context,
        )
        self.assertEqual(outcome.error.code, "BUDGET_EXCEEDED")
        self.assertEqual(transport.calls, [])

    async def test_precheck_before_success_counts_one(self):
        transport = FakeTransport()
        context = replace(self.context, budget=CallBudget(model_requests=1, tool_calls=0))
        outcome = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="p1",
                          budget_mode="precheck", required_requests=1, required_tools=0,
                          count="before"),
            context=context,
        )
        self.assertIsNone(outcome.error)
        self.assertEqual(outcome.usage.model_requests, 1)
        self.assertEqual(outcome.cumulative_usage.model_requests, 1)

    async def test_precheck_after_success_transport_error_counts_zero(self):
        transport = FakeTransport(error=RoleRejected("MODEL_TIMEOUT", "超时"))
        context = replace(self.context, budget=CallBudget(model_requests=1, tool_calls=0))
        outcome = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="p2",
                          budget_mode="precheck", required_requests=1, required_tools=0,
                          count="after_success"),
            context=context,
        )
        self.assertEqual(outcome.error.code, "MODEL_TIMEOUT")
        self.assertEqual(outcome.usage.model_requests, 0)

    async def test_precheck_before_transport_error_counts_one(self):
        transport = FakeTransport(error=RoleRejected("MODEL_TIMEOUT", "超时"))
        context = replace(self.context, budget=CallBudget(model_requests=1, tool_calls=0))
        outcome = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="p3",
                          budget_mode="precheck", required_requests=1, required_tools=0,
                          count="before"),
            context=context,
        )
        self.assertEqual(outcome.error.code, "MODEL_TIMEOUT")
        self.assertEqual(outcome.usage.model_requests, 1)

    async def test_precheck_budget_first_returns_budget_error_before_key(self):
        transport = FakeTransport()
        context = replace(self.context, budget=CallBudget(model_requests=2, tool_calls=0))
        outcome = await ModelRunner(ModelSettings(), transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="p4",
                          budget_mode="precheck", required_requests=1, required_tools=0,
                          budget_first=True, budget_error_code="LOCAL_BUDGET_INVALID"),
            context=context,
        )
        self.assertEqual(outcome.error.code, "LOCAL_BUDGET_INVALID")
        self.assertEqual(transport.calls, [])

    async def test_precheck_key_first_returns_key_error(self):
        transport = FakeTransport()
        context = replace(self.context, budget=CallBudget(model_requests=2, tool_calls=0))
        outcome = await ModelRunner(ModelSettings(), transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="p5",
                          budget_mode="precheck", required_requests=1, required_tools=0,
                          budget_first=False, budget_error_code="DRAWING_BUDGET_INVALID"),
            context=context,
        )
        self.assertEqual(outcome.error.code, "MODEL_KEY_MISSING")
        self.assertEqual(transport.calls, [])

    async def test_precheck_at_least_and_tool_requirement(self):
        transport = FakeTransport()
        context = replace(self.context, budget=CallBudget(model_requests=2, tool_calls=0))
        outcome = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="p6",
                          budget_mode="precheck", required_requests=2, required_tools=0,
                          at_least=True, count="after_success"),
            context=context,
        )
        self.assertIsNone(outcome.error)
        self.assertEqual(outcome.usage.model_requests, 1)

        blocked = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="p7",
                          budget_mode="precheck", required_requests=2, required_tools=0,
                          at_least=True, budget_error_code="CUSTOM_BUDGET"),
            context=replace(self.context, budget=CallBudget(model_requests=1, tool_calls=0)),
        )
        self.assertEqual(blocked.error.code, "CUSTOM_BUDGET")

        tool_mismatch = await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}], decision_id="p8",
                          budget_mode="precheck", required_requests=1, required_tools=0),
            context=replace(self.context, budget=CallBudget(model_requests=1, tool_calls=1)),
        )
        self.assertEqual(tool_mismatch.error.code, "BUDGET_EXCEEDED")

    async def test_model_metrics_render_role_status_and_tokens(self):
        transport = FakeTransport()
        await ModelRunner(self.settings, transport).call(
            ModelCallSpec(messages=[{"role": "user", "content": "hi"}],
                          decision_id="m1", role="section_qa"),
            context=self.context,
        )
        lines = render_metrics()
        self.assertIn(
            'learning_agent_model_calls_total{role="section_qa",budget_mode="execution",status="ok"} 1',
            lines,
        )
        self.assertIn('learning_agent_model_tokens_total{role="section_qa",kind="prompt"} 3', lines)
        self.assertIn('learning_agent_model_tokens_total{role="section_qa",kind="completion"} 2', lines)

    def test_route_metrics_render_capability_and_rule_ids(self):
        record_route("practice", ["practice_guided_request", "current_example_present"])
        lines = render_metrics()
        self.assertIn('learning_agent_capability_routes_total{capability="practice"} 1', lines)
        self.assertIn('learning_agent_route_rules_total{rule_id="practice_guided_request"} 1', lines)
        self.assertIn('learning_agent_route_rules_total{rule_id="current_example_present"} 1', lines)


if __name__ == "__main__":
    unittest.main()
