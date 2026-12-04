"""AI 服务就绪端点：服务令牌与 Redis 可用性。"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.config import settings


@pytest.mark.asyncio
async def test_ready_requires_service_token_and_reports_redis():
    from app.main import app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test",
    ) as client:
        assert (await client.get("/ready")).status_code == 403

        fake = AsyncMock()
        with patch("app.main.aioredis.from_url", return_value=fake):
            response = await client.get(
                "/ready", headers={"X-Service-Token": settings.SERVICE_TOKEN},
            )
        assert response.status_code == 200, response.text
        assert response.json() == {"status": "ready", "redis": "ok"}
        fake.ping.assert_awaited_once()
        fake.aclose.assert_awaited_once()


@pytest.mark.asyncio
async def test_ready_returns_503_when_redis_is_down():
    from app.main import app

    fake = AsyncMock()
    fake.ping.side_effect = RuntimeError("redis down")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test",
    ) as client:
        with patch("app.main.aioredis.from_url", return_value=fake):
            response = await client.get(
                "/ready", headers={"X-Service-Token": settings.SERVICE_TOKEN},
            )
    assert response.status_code == 503, response.text
    assert response.json()["detail"]["redis"] == "error"
