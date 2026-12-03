"""AI 服务令牌与题目分析账号边界；不依赖真实数据库或模型。"""
from __future__ import annotations

import os
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings, settings


def test_service_token_is_required_and_at_least_32_chars():
    with patch.dict(os.environ, {"SERVICE_TOKEN": "short"}, clear=True):
        with pytest.raises(ValidationError):
            Settings(_env_file=None)
    with patch.dict(os.environ, {"SERVICE_TOKEN": "x" * 32}, clear=True):
        assert Settings(_env_file=None).SERVICE_TOKEN == "x" * 32


@pytest.mark.asyncio
async def test_service_token_rejects_missing_empty_and_short_tokens():
    from app.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        path = "/kg/graph/fact-card"
        params = {"concept": "快速排序"}
        assert (await client.get(path, params=params)).status_code == 403
        assert (await client.get(path, params=params, headers={"X-Service-Token": ""})).status_code == 403
        assert (await client.get(path, params=params, headers={"X-Service-Token": "short"})).status_code == 403
        headers = {"X-Service-Token": settings.SERVICE_TOKEN, "X-Student-ID": "101"}
        with patch("app.api.kg.require_graph_access", AsyncMock(return_value="fixture_graph")), \
             patch("app.api.kg.get_fact_card", return_value={"found": False}):
            assert (await client.get(path, params=params, headers=headers)).status_code == 200


@pytest.mark.asyncio
async def test_question_analysis_uses_only_trusted_student_context():
    from app.main import app

    headers = {"X-Service-Token": settings.SERVICE_TOKEN, "X-Student-ID": "7"}
    with patch("app.api.question_analysis.analyze_question", AsyncMock(return_value={"status": "ok"})) as analyze:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # 缺受信任学生头：即使带合法服务令牌也不能分析
            response = await client.post(
                "/analysis/question?question_id=1",
                headers={"X-Service-Token": settings.SERVICE_TOKEN},
            )
            assert response.status_code == 403
            # 伪造其他学生
            response = await client.post(
                "/analysis/question?question_id=1&stu_id=8", headers=headers,
            )
            assert response.status_code == 403
            # 与受信任学生一致时只使用服务端身份
            response = await client.post(
                "/analysis/question?question_id=1&stu_id=7", headers=headers,
            )
            assert response.status_code == 200
    analyze.assert_awaited_once_with(1, do_stu_answer=None, stu_id=7)
