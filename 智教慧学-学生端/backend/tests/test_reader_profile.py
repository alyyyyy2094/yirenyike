"""Agent 画像回归：真实内存 SQL、双画像、冷启动与网关身份覆盖。"""
import importlib.util
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

# 复用测试配置，避免引入生产配置或 AI 大型依赖。
import test_mastery_batch
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.services.reader_profile_service import ReaderProfileService

source = Path(__file__).resolve().parents[2] / "ai/app/agent/reader_profile.py"
spec = importlib.util.spec_from_file_location("reader_profile_pure", source)
helpers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helpers)


class ProfileTests(unittest.TestCase):
    def test_cold_start_and_scope(self):
        self.assertEqual(helpers.profile_prompt({}), "")
        self.assertEqual(helpers.mastery_note({"name": "栈", "graph_name": "g"}, {}), "")
        self.assertIn("未评估", helpers.mastery_note({"name": "队列", "graph_name": "g"},
                                                 {"g": {"栈": {"mastery": 0, "answered_count": 1}}}))

    def test_two_profiles_same_question(self):
        node = {"name": "栈", "graph_name": "g", "uid": "uid1"}
        weak = {"g": {"栈": {"mastery": 0, "answered_count": 2, "uid": "uid1"}}}
        strong = {"g": {"栈": {"mastery": .9, "answered_count": 5, "uid": "uid1"}}}
        self.assertIn("薄弱档", helpers.mastery_note(node, weak))
        self.assertIn("已掌握档", helpers.mastery_note(node, strong))
        self.assertNotEqual(helpers.profile_prompt(weak), helpers.profile_prompt(strong))
        self.assertIn("不得代替当前知识点", helpers.profile_prompt(weak))

    def test_uid_conflict_and_graph_isolation(self):
        profile = {"g": {"栈": {"mastery": .9, "answered_count": 5, "uid": "old"}}}
        self.assertIn("身份待核对", helpers.mastery_note({"name": "栈", "graph_name": "g", "uid": "new"}, profile))
        self.assertEqual(helpers.mastery_note({"name": "栈", "graph_name": "other"}, profile), "")


class ProfileSqlTests(unittest.IsolatedAsyncioTestCase):
    async def test_student_and_selected_graph_scope(self):
        engine = create_engine("sqlite:///:memory:")
        try:
            for model in [KgGraph, Course, StudentKnowledgeMastery]:
                model.__table__.create(engine)
            with Session(engine) as session:
                session.add_all([KgGraph(id=12, graph_name="g", original_filename="test"),
                    KgGraph(id=13, graph_name="other", original_filename="test"),
                    Course(course_id=9, course_name="数据结构", kg_id=12),
                    Course(course_id=10, course_name="另一教材", kg_id=13)])
                for student, course, degree, count in [(7, 9, 0, 1), (8, 9, 5, 4), (7, 10, 5, 3)]:
                    session.add(StudentKnowledgeMastery(stu_id=student, course_id=course, kg_node_name="栈",
                        kg_id=12 if course == 9 else 13,
                        kg_degree=degree, answered_count=count, correct_count=0))
                session.add(StudentKnowledgeMastery(stu_id=7, course_id=9, kg_node_name="队列",
                    kg_degree=5, answered_count=0, correct_count=0))
                session.add_all([
                    StudentKnowledgeMastery(stu_id=7, course_id=9, kg_node_name="旧图记录",
                        kg_id=13, kg_degree=5, answered_count=4, correct_count=4),
                    StudentKnowledgeMastery(stu_id=7, course_id=9, kg_node_name="来源不明",
                        kg_degree=5, answered_count=4, correct_count=4),
                ])
                session.commit()
                db = SimpleNamespace(execute=AsyncMock(side_effect=session.execute))
                service = ReaderProfileService()
                self.assertEqual(await service.build(7, [], db), {})
                self.assertEqual(await service.build(7, [12], db),
                    {"g": {"栈": {"mastery": 0.0, "confidence": "low",
                                  "answered_count": 1, "uid": None}}})
                self.assertEqual((await service.build(8, [12], db))["g"]["栈"]["mastery"], 1)
                self.assertEqual(await service.build(99, [12], db), {})
        finally:
            engine.dispose()

    async def test_stale_mastery_is_decayed(self):
        engine = create_engine("sqlite:///:memory:")
        try:
            for model in [KgGraph, Course, StudentKnowledgeMastery]:
                model.__table__.create(engine)
            with Session(engine) as session:
                from datetime import timedelta
                from app.services.mastery_service import _utcnow
                session.add_all([KgGraph(id=12, graph_name="g", original_filename="test"),
                    Course(course_id=9, course_name="数据结构", kg_id=12)])
                # 30 天前答对（难度无关，直接给 5.0）→ P2 衰减到 3.25 → 归一 0.65
                session.add(StudentKnowledgeMastery(stu_id=7, course_id=9, kg_node_name="栈", kg_id=12,
                    kg_degree=5, answered_count=4, correct_count=4,
                    last_answered_at=_utcnow() - timedelta(days=30)))
                session.commit()
                db = SimpleNamespace(execute=AsyncMock(side_effect=session.execute))
                profile = await ReaderProfileService().build(7, [12], db)
                self.assertEqual(profile["g"]["栈"]["mastery"], round(3.25 / 5, 2))
        finally:
            engine.dispose()


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def db_override():
            yield MagicMock()
        app.dependency_overrides[get_db] = db_override
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()

    async def test_agent_requires_login(self):
        response = await self.client.post("/api/ai/agent/chat", json={"message": "栈是什么"})
        self.assertIn(response.status_code, (401, 403))

    async def test_identity_profile_and_failure_fallback(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        captured = []
        class Response:
            async def aiter_bytes(self):
                yield b"data: [DONE]\n\n"
        stream_context = MagicMock()
        stream_context.__aenter__ = AsyncMock(return_value=Response())
        stream_context.__aexit__ = AsyncMock(return_value=False)
        def stream(*args, **kwargs):
            captured.append(kwargs["json"])
            return stream_context
        client_context = MagicMock()
        client_context.__aenter__ = AsyncMock(return_value=SimpleNamespace(stream=stream))
        client_context.__aexit__ = AsyncMock(return_value=False)
        db_context = MagicMock()
        db_context.__aenter__ = AsyncMock(return_value=MagicMock())
        db_context.__aexit__ = AsyncMock(return_value=False)
        actual = {"g": {"栈": {"mastery": 0, "answered_count": 1}}}
        with patch("app.core.database.async_session", return_value=db_context), \
             patch("app.services.kg_graph_service.KgGraphService.get_graph_by_id", new=AsyncMock(
                 return_value=SimpleNamespace(graph_name="g"))), \
             patch("app.services.ai_client.httpx.AsyncClient", return_value=client_context), \
             patch.object(ReaderProfileService, "build", new=AsyncMock(return_value=actual)) as build:
            payload = {"message": "栈是什么", "kg_graph_ids": [12], "user_id": 999,
                       "reader_profile": {"伪造": {}}}
            response = await self.client.post("/api/ai/agent/chat", json=payload)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(captured[-1]["user_id"], 7)
            self.assertEqual(captured[-1]["reader_profile"], actual)
            self.assertEqual(build.call_args.args[:2], (7, [12]))
            build.side_effect = RuntimeError("测试查询失败")
            response = await self.client.post("/api/ai/agent/chat", json=payload)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(captured[-1]["reader_profile"], {})
            self.assertEqual(captured[-1]["graph_names"], ["g"])
            self.assertEqual(captured[-1]["kg_graph_ids"], [12])

            # 画像实际超时：保留已核实的教材范围，不信客户端画像。
            async def delayed_profile(*args):
                await asyncio.sleep(10)
            build.side_effect = delayed_profile
            response = await self.client.post("/api/ai/agent/chat", json=payload)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(captured[-1]["reader_profile"], {})
            self.assertEqual(captured[-1]["graph_names"], ["g"])

            # 两段查询各自不到2秒，但合计超过预算，仍应降级。
            async def slow_graph(*args):
                await asyncio.sleep(1.2)
                return SimpleNamespace(graph_name="g")
            async def slow_profile(*args):
                await asyncio.sleep(1.2)
                return actual
            build.side_effect = slow_profile
            with patch("app.services.kg_graph_service.KgGraphService.get_graph_by_id",
                       new=AsyncMock(side_effect=slow_graph)):
                response = await self.client.post("/api/ai/agent/chat", json=payload)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(captured[-1]["reader_profile"], {})
            self.assertEqual(captured[-1]["graph_names"], ["g"])

    async def test_graph_resolution_failure_does_not_forward(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        db_context = MagicMock()
        db_context.__aenter__ = AsyncMock(return_value=MagicMock())
        db_context.__aexit__ = AsyncMock(return_value=False)
        async def delayed_graph(*args):
            await asyncio.sleep(10)
        with patch("app.core.database.async_session", return_value=db_context), \
             patch("app.services.kg_graph_service.KgGraphService.get_graph_by_id", new=AsyncMock()) as lookup, \
             patch("app.services.kg_graph_service.KgGraphService.list_graphs", new=AsyncMock(
                 side_effect=RuntimeError("内部连接细节"))), \
             patch("app.services.ai_client.httpx.AsyncClient") as upstream:
            lookup.return_value = None
            response = await self.client.post("/api/ai/agent/chat", json={"kg_graph_ids": [999]})
            self.assertEqual(response.status_code, 404)
            lookup.side_effect = delayed_graph
            response = await self.client.post("/api/ai/agent/chat", json={"kg_graph_ids": [12]})
            self.assertEqual(response.status_code, 503)
            response = await self.client.post("/api/ai/agent/chat", json={"kg_graph_ids": []})
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("内部连接细节", response.text)
            upstream.assert_not_called()
