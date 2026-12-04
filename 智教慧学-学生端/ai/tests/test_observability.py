"""AI 请求号继承与进程内基础指标。"""
from __future__ import annotations

import re

import httpx
import pytest

from app.config import settings
from app.observability import REQUEST_ID_HEADER, reset_metrics

GENERATED_REQUEST_ID = r"^[0-9a-f]{32}$"


@pytest.fixture(autouse=True)
def _reset_metrics_between_tests():
    reset_metrics()
    yield
    reset_metrics()


@pytest.mark.asyncio
async def test_request_id_is_generated_and_inherited():
    from app.main import app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test",
    ) as client:
        generated = await client.get("/health")
        assert generated.status_code == 200
        assert re.fullmatch(GENERATED_REQUEST_ID, generated.headers[REQUEST_ID_HEADER])

        inherited = await client.get(
            "/health", headers={REQUEST_ID_HEADER: "trace-ai-request-1"},
        )
        assert inherited.headers[REQUEST_ID_HEADER] == "trace-ai-request-1"


@pytest.mark.asyncio
async def test_metrics_requires_service_token_and_reports_requests():
    from app.main import app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test",
    ) as client:
        await client.get("/health")
        unauthorized = await client.get("/metrics")
        assert unauthorized.status_code == 403

        response = await client.get(
            "/metrics", headers={"X-Service-Token": settings.SERVICE_TOKEN},
        )
    assert response.status_code == 200, response.text
    assert "ai_requests_total" in response.text
    assert 'route="/health"' in response.text
    assert "ai_request_duration_ms_bucket" in response.text
