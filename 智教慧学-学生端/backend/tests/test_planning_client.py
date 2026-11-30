"""Agent 委托：超时必须大于 Agent 内部模型超时，且共享连接可被替换。"""
import asyncio

import httpx

from app.core.config import settings
from app.services.planning_client import PlanningClient, set_shared_http_client


def test_agent_timeouts_are_above_model_timeout():
    # Agent 默认模型超时 30 秒；后端必须留出余量，避免提前断开后重复调用。
    assert settings.PLANNING_AGENT_TIMEOUT_SECONDS > 30
    assert settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS > 30
    assert settings.TEACHING_RUNTIME_EXPERT_TIMEOUT_SECONDS > 30


def test_workspace_step_uses_shared_client_and_validates_decision():
    async def run():
        seen = []

        def handler(request):
            seen.append(request)
            return httpx.Response(200, json={"decision": {"action": "clarify", "args": {"reason": "question"}}})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        set_shared_http_client(client)
        try:
            result = await PlanningClient().workspace_step(66, {"role": "tutoring", "messages": ["下一步"],
                                                               "tools": [], "observations": []})
            assert result["decision"]["action"] == "clarify"
            assert str(seen[0].url).endswith("/workspace/step")
            assert seen[0].headers["x-student-id"] == "66"
        finally:
            set_shared_http_client(None)
            await client.aclose()

    asyncio.run(run())
