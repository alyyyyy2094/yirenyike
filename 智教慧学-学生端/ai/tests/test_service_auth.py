"""AI 服务令牌边界：缺失、空、短、错误和正确令牌。"""
from unittest.mock import patch

import httpx
import pytest


@pytest.mark.asyncio
async def test_kg_route_rejects_missing_empty_short_and_wrong_tokens():
    from app.config import settings
    from app.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        params = {"graph_name": "fixture_graph"}
        assert (await client.get("/kg/graph/data", params=params)).status_code == 403
        assert (await client.get("/kg/graph/data", params=params,
                                 headers={"X-Service-Token": ""})).status_code == 403
        assert (await client.get("/kg/graph/data", params=params,
                                 headers={"X-Service-Token": "short"})).status_code == 403
        assert (await client.get("/kg/graph/data", params=params,
                                 headers={"X-Service-Token": "wrong-" + "x" * 40})).status_code == 403

        with patch("app.api.kg.require_graph_access", return_value="fixture_graph"), \
                patch("app.api.kg.get_full_graph", return_value={"nodes": [], "edges": []}):
            response = await client.get(
                "/kg/graph/data",
                params=params,
                headers={"X-Service-Token": settings.SERVICE_TOKEN, "X-Student-ID": "101"},
            )
        assert response.status_code == 200


@pytest.mark.asyncio
async def test_empty_configured_token_fails_closed():
    from app.main import app

    with patch("app.dependencies.settings.SERVICE_TOKEN", ""):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/kg/graph/data", params={"graph_name": "fixture_graph"},
                                        headers={"X-Service-Token": ""})
    assert response.status_code == 503
