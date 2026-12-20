"""Agent 委托：超时必须大于 Agent 内部模型超时，且共享连接可被替换。"""
import asyncio

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from app.core.config import settings
from app.services.agent_signing import compute_signature
from app.services.planning_client import PlanningClient, set_shared_http_client


def test_agent_timeouts_are_above_model_timeout():
    # Agent 默认模型超时 30 秒；后端必须留出余量，避免提前断开后重复调用。
    assert settings.PLANNING_AGENT_TIMEOUT_SECONDS > 30
    assert settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS > 30
    assert settings.TEACHING_RUNTIME_EXPERT_TIMEOUT_SECONDS > 30


def test_plan_only_sends_v02_and_rejects_legacy_payload_without_request():
    async def run():
        seen = []

        def handler(request):
            seen.append(request)
            return httpx.Response(200, json={"success": True})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        set_shared_http_client(client)
        try:
            result = await PlanningClient().plan({
                "model_input": {"schema_version": "learning-planning-model.v0.2"},
                "context": {"student_id": 101},
            })
            assert result["success"] is True
            assert str(seen[0].url).endswith("/v2/plan")

            with pytest.raises(HTTPException) as caught:
                await PlanningClient().plan({
                    "model_input": {"schema_version": "learning-planning-model.v0.1"},
                    "context": {"student_id": 101},
                })
            assert caught.value.status_code == 410
            assert len(seen) == 1
        finally:
            set_shared_http_client(None)
            await client.aclose()

    asyncio.run(run())


def test_plan_signs_request_body_and_path_when_secret_configured(monkeypatch):
    captured = {}

    def handler(request):
        captured["headers"] = request.headers
        captured["body"] = request.content
        return httpx.Response(200, json={"success": True})

    async def run():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        set_shared_http_client(client)
        try:
            return await PlanningClient().plan({
                "model_input": {"schema_version": "learning-planning-model.v0.2"},
                "context": {"student_id": 101},
            })
        finally:
            set_shared_http_client(None)
            await client.aclose()

    monkeypatch.setattr(settings, "PLANNING_AGENT_SIGNING_SECRET", SecretStr("fixture-signing-secret"))
    result = asyncio.run(run())

    assert result["success"] is True
    headers = captured["headers"]
    assert headers["x-agent-timestamp"]
    assert headers["x-agent-nonce"]
    assert headers["x-agent-signature"] == compute_signature(
        "fixture-signing-secret", "POST", "/v2/plan",
        headers["x-agent-timestamp"], headers["x-agent-nonce"], captured["body"],
    )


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


@pytest.mark.parametrize("path,marker,typed", [
    ("/visual-apps/compose", "invalid_output", True),
    ("/visual-apps/review", "unexpected", False),
    ("/visual-apps/plan", "", False),
    ("/v2/plan", "invalid_output", False),
])
def test_only_marked_visual_output_can_be_retried(path, marker, typed):
    from app.services.planning_client import InvalidVisualOutput

    async def run():
        def handler(request):
            return httpx.Response(503, headers={"X-Visual-Error": marker})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            set_shared_http_client(client)
            try:
                with pytest.raises(HTTPException) as caught:
                    await PlanningClient()._post(path, {}, student=1, timeout=5, max_bytes=64, label="测试")
                assert caught.value.status_code == 503
                assert isinstance(caught.value, InvalidVisualOutput) is typed
            finally:
                set_shared_http_client(None)

    asyncio.run(run())
