"""卡点提炼网关回归：身份强制、已有卡点服务端注入与失败降级。"""
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

import httpx
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app

EXTRACT_PATH = "/api/ai/analysis/stuck_extract"


class StuckExtractGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def db_override():
            yield MagicMock()
        app.dependency_overrides[get_db] = db_override
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()

    def _db_session(self, rows):
        """构造 async_session 替身：db.execute 返回 scalars().all()=rows"""
        result = MagicMock()
        result.scalars.return_value.all.return_value = rows
        db = MagicMock()
        db.execute = AsyncMock(return_value=result)
        db_context = MagicMock()
        db_context.__aenter__ = AsyncMock(return_value=db)
        db_context.__aexit__ = AsyncMock(return_value=False)
        return db_context, db

    def _ai_client(self, captured):
        """构造 httpx.AsyncClient 替身：捕获转发体并返回固定响应"""
        resp = MagicMock()
        resp.json.return_value = {"stuck_points": [{"description": "候选", "evidence": "e"}]}

        async def post(*args, **kwargs):
            captured.append(kwargs.get("json"))
            return resp

        client = MagicMock()
        client.post = post
        client_context = MagicMock()
        client_context.__aenter__ = AsyncMock(return_value=client)
        client_context.__aexit__ = AsyncMock(return_value=False)
        return client_context

    async def test_stuck_extract_requires_login(self):
        response = await self.client.post(EXTRACT_PATH, json={"chat_history": []})
        self.assertIn(response.status_code, (401, 403))

    async def test_existing_points_injected_and_client_value_overridden(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        db_context, db = self._db_session(["已有卡点一", "已有卡点二"])
        captured = []
        payload = {
            "kg_node_name": "B树",
            "question_context": "【题目】…",
            "chat_history": [{"role": "user", "content": "B树叶子存数据吗"}],
            "existing_points": ["客户端伪造"],
        }
        with patch("app.core.database.async_session", return_value=db_context), \
             patch("app.services.ai_client.httpx.AsyncClient", return_value=self._ai_client(captured)):
            response = await self.client.post(EXTRACT_PATH, json=payload)
        self.assertEqual(response.status_code, 200)
        forwarded = captured[-1]
        # 服务端按登录身份查已有卡点，客户端伪造值被覆盖
        self.assertEqual(forwarded["existing_points"], ["已有卡点一", "已有卡点二"])
        self.assertEqual(forwarded["kg_node_name"], "B树")

    async def test_no_node_name_skips_db_query(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        db_context, db = self._db_session(["不该被查到"])
        captured = []
        with patch("app.core.database.async_session", return_value=db_context), \
             patch("app.services.ai_client.httpx.AsyncClient", return_value=self._ai_client(captured)):
            response = await self.client.post(EXTRACT_PATH, json={"chat_history": []})
        self.assertEqual(response.status_code, 200)
        db.execute.assert_not_awaited()
        self.assertEqual(captured[-1]["existing_points"], [])

    async def test_db_failure_still_extracts(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        db_context, db = self._db_session([])
        db.execute = AsyncMock(side_effect=RuntimeError("db down"))
        captured = []
        with patch("app.core.database.async_session", return_value=db_context), \
             patch("app.services.ai_client.httpx.AsyncClient", return_value=self._ai_client(captured)):
            response = await self.client.post(EXTRACT_PATH, json={"kg_node_name": "栈", "chat_history": []})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(captured[-1]["existing_points"], [])

    async def test_ai_failure_returns_empty_candidates(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        client_context = MagicMock()
        client_context.__aenter__ = AsyncMock(side_effect=RuntimeError("ai down"))
        client_context.__aexit__ = AsyncMock(return_value=False)
        with patch("app.core.database.async_session", return_value=self._db_session([])[0]), \
             patch("app.services.ai_client.httpx.AsyncClient", return_value=client_context):
            response = await self.client.post(EXTRACT_PATH, json={"chat_history": []})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"stuck_points": []})


if __name__ == "__main__":
    unittest.main()
