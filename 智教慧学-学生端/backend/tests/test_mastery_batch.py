"""B 掌握度契约与记账回归；固定数据隔离外部 AI 和真实业务数据库。"""
import os
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

# 缺少本机配置时提供测试专用占位值，不落盘、不读取或输出密钥。
for key, value in {
    "AI_SERVICE_URL": "http://127.0.0.1:1", "AI_SERVICE_TOKEN": "test-only",
    "LOCAL_MODEL_URL": "http://127.0.0.1:1", "LOCAL_MODEL_NAME": "test",
    "REMOTE_MODEL_API_KEY": "", "REMOTE_MODEL_BASE_URL": "http://127.0.0.1:1",
    "REMOTE_MODEL_NAME": "test", "AGE_HOST": "127.0.0.1", "AGE_PORT": "5432",
    "AGE_DB": "test", "AGE_USER": "test", "AGE_PASSWORD": "test",
    "AGE_GRAPH_NAME": "test", "SERVICE_TOKEN": "test-only",
}.items():
    os.environ.setdefault(key, value)

import httpx
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models.learning import StudentKnowledgeMastery
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.schemas.learning import MasteryBatchRequest, MasteryBatchResponse
from app.services.mastery_service import MasteryService


def row(name="栈", degree=0.0, count=1, correct=0, uid=None):
    return SimpleNamespace(kg_node_name=name, kg_degree=degree, answered_count=count,
        correct_count=correct, kg_id=12, kg_node_uid=uid, updated_at=datetime(2026, 10, 5))


def database(rows):
    db = MagicMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    db.execute = AsyncMock(return_value=result)
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    return db


class BatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_sql_filters_in_memory(self):
        # 使用内存 SQLite 实际执行查询；不连接、不修改本机 PostgreSQL。
        engine = create_engine("sqlite:///:memory:")
        try:
            StudentKnowledgeMastery.__table__.create(engine)
            with Session(engine) as session:
                session.add_all([
                    StudentKnowledgeMastery(stu_id=7, course_id=9, kg_node_name="栈", kg_degree=0,
                                            answered_count=1, correct_count=0),
                    StudentKnowledgeMastery(stu_id=7, course_id=9, kg_node_name="队列", kg_degree=5,
                                            answered_count=0, correct_count=0),
                    StudentKnowledgeMastery(stu_id=8, course_id=9, kg_node_name="栈", kg_degree=5,
                                            answered_count=3, correct_count=3),
                    StudentKnowledgeMastery(stu_id=7, course_id=10, kg_node_name="栈", kg_degree=5,
                                            answered_count=3, correct_count=3),
                ])
                session.commit()
                db = SimpleNamespace(execute=AsyncMock(side_effect=session.execute))
                service = MasteryService()
                self.assertEqual((await service.get_mastery_batch(7, 9, None, db))["masteries"], {"栈": 0})
                # 3 次作答封顶 4.5/5 = 0.9，不再直接显示满掌握
                self.assertEqual((await service.get_mastery_batch(8, 9, None, db))["masteries"], {"栈": 0.9})
                self.assertEqual((await service.get_mastery_batch(7, 9, [], db))["masteries"], {})
                self.assertEqual((await service.get_mastery_batch(7, 9, ["不存在"], db))["masteries"], {})
        finally:
            engine.dispose()

    async def test_response_retains_zero_and_uid(self):
        db = database([row(), row("队列", 3.5, 3, 2, "stable-uid")])
        data = await MasteryService().get_mastery_batch(7, 9, None, db)
        payload = MasteryBatchResponse.model_validate(data).model_dump()
        self.assertEqual(payload["masteries"], {"栈": 0.0, "队列": 0.7})
        self.assertEqual(payload["node_states"]["栈"]["mastery_status"], "weak")
        self.assertEqual(payload["node_states"]["队列"]["kg_node_uid"], "stable-uid")
        self.assertEqual(payload["node_states"]["队列"]["correct_count"], 2)
        self.assertEqual(payload["node_states"]["队列"]["confidence"], "medium")  # 3 次作答 → 中
        self.assertEqual(payload["node_states"]["栈"]["confidence"], "low")       # 1 次作答 → 低
        db.commit.assert_not_awaited()

    async def test_query_scopes_student_course_and_assessed(self):
        db = database([])
        await MasteryService().get_mastery_batch(7, 9, ["栈"], db)
        statement = db.execute.call_args.args[0].compile(dialect=postgresql.dialect())
        self.assertIn("student_knowledge_mastery.stu_id =", str(statement))
        self.assertIn("student_knowledge_mastery.course_id =", str(statement))
        self.assertIn("student_knowledge_mastery.answered_count >", str(statement))
        self.assertIn(7, statement.params.values())
        self.assertIn(9, statement.params.values())
        self.assertIn(["栈"], statement.params.values())

    async def test_explicit_empty_filter_is_not_all(self):
        db = database([])
        data = await MasteryService().get_mastery_batch(7, 9, [], db)
        db.execute.assert_not_awaited()
        self.assertEqual(data["node_states"], {})
        self.assertEqual(data["masteries"], {})

    async def test_cold_start(self):
        data = await MasteryService().get_mastery_batch(7, 9, None, database([]))
        self.assertEqual(data, {"course_id": 9, "masteries": {}, "answered_counts": {}, "node_states": {}})

    async def test_hierarchy_reads_course_once(self):
        # 课程与掌握度各查一次；已有课程对象传给图谱解析，不重复读课程。
        course = SimpleNamespace(course_name="数据结构", kg_id=12)
        graph = SimpleNamespace(graph_name="kg_data_structure")
        course_result, graph_result = MagicMock(), MagicMock()
        course_result.scalar_one_or_none.return_value = course
        graph_result.scalar_one_or_none.return_value = graph
        mastery_result = MagicMock()
        mastery_result.scalars.return_value.all.return_value = []
        db = database([])
        db.execute.side_effect = [course_result, mastery_result, graph_result]
        service = MasteryService()
        service._fetch_graph_data = AsyncMock(return_value={"nodes": [], "edges": []})
        result = await service.get_mastery_hierarchy(7, 9, db)
        self.assertEqual(result["course_name"], "数据结构")
        self.assertEqual(db.execute.await_count, 3)
        service._fetch_graph_data.assert_awaited_once_with("kg_data_structure")

    async def test_hierarchy_without_graph_skips_graph_query(self):
        course_result = MagicMock()
        course_result.scalar_one_or_none.return_value = SimpleNamespace(course_name="数据结构", kg_id=None)
        mastery_result = MagicMock()
        mastery_result.scalars.return_value.all.return_value = []
        db = database([])
        db.execute.side_effect = [course_result, mastery_result]
        service = MasteryService()
        service._fetch_graph_data = AsyncMock()
        self.assertEqual((await service.get_mastery_hierarchy(7, 9, db))["chapters"], [])
        self.assertEqual(db.execute.await_count, 1)
        service._fetch_graph_data.assert_not_awaited()

    async def test_hierarchy_reuses_gateway_graph(self):
        course_result, graph_result, mastery_result = MagicMock(), MagicMock(), MagicMock()
        course_result.scalar_one_or_none.return_value = SimpleNamespace(course_name="数据结构", kg_id=12)
        graph_result.scalar_one_or_none.return_value = SimpleNamespace(graph_name="kg_data_structure")
        mastery_result.scalars.return_value.all.return_value = [row(degree=5, count=4)]
        db = database([])
        db.execute.side_effect = [course_result, mastery_result, graph_result]
        service = MasteryService()
        service._fetch_graph_data = AsyncMock()
        data = {"nodes": [{"id": "chapter", "type": "Chapter", "name": "栈与队列"},
                          {"id": "stack", "type": "DataStructure", "name": "栈"}],
                "edges": [{"source": "chapter", "target": "stack", "relationship_name": "包含"}]}
        result = await service.get_mastery_hierarchy(7, 9, db, graph_data=data)
        self.assertEqual(result["course_degree"], 5)
        self.assertEqual(result["course_process"], 1)
        service._fetch_graph_data.assert_not_awaited()

    async def test_existing_answer_update_preserves_uid(self):
        existing = row(degree=5, count=1, correct=1, uid="stable-uid")
        db = database([])
        db.execute.return_value.scalar_one_or_none.return_value = existing
        service = MasteryService()
        service.sync_course_mastery = AsyncMock()
        await service.update_knowledge_mastery(7, 9, "栈", "single_choice", None, False, db, kg_id=12)
        self.assertEqual(existing.answered_count, 2)
        self.assertEqual(existing.correct_count, 1)
        self.assertEqual(existing.kg_degree, 2.5)
        self.assertEqual(existing.kg_node_uid, "stable-uid")
        db.commit.assert_awaited_once()

    async def test_new_answer_writes_uid(self):
        db = database([])
        db.execute.return_value.scalar_one_or_none.return_value = None
        service = MasteryService()
        service.sync_course_mastery = AsyncMock()
        await service.update_knowledge_mastery(7, 9, "队列", "single_choice", None, True, db,
                                               kg_id=12, kg_node_uid="queue-uid")
        created = db.add.call_args.args[0]
        self.assertEqual(created.kg_node_uid, "queue-uid")
        self.assertEqual(created.kg_degree, 4.5)  # 缺省难度 d=3 → 4.50（掌握度增强 P1 难度加权）
        self.assertEqual(created.answered_count, 1)
        self.assertEqual(created.correct_count, 1)


class PolicyTests(unittest.TestCase):
    def test_manual_mastery_overwrite_routes_removed(self):
        paths = app.openapi()["paths"]
        self.assertNotIn("/api/learning/mastery/course", paths)
        self.assertNotIn("/api/learning/mastery/knowledge", paths)
        for path in ("/api/learning/progress", "/api/learning/dashboard-progress",
                     "/api/learning/mastery/hierarchy", "/api/learning/mastery/batch"):
            self.assertIn(path, paths)

    def test_thresholds_match_graph(self):
        for value, expected in [(0, "weak"), (.29, "weak"), (.3, "learning"),
                                (.69, "learning"), (.7, "mastered"), (1, "mastered")]:
            self.assertEqual(MasteryService._mastery_status(value), expected)

    def test_request_limits(self):
        for payload in [{"course_id": 0}, {"course_id": 9, "node_names": ["栈"] * 501}]:
            with self.assertRaises(ValidationError):
                MasteryBatchRequest(**payload)


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def db_override():
            yield database([])
        app.dependency_overrides[get_db] = db_override
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()

    async def test_no_login_and_invalid_token(self):
        url = "/api/learning/mastery/batch"
        self.assertIn((await self.client.post(url, json={"course_id": 9})).status_code, (401, 403))
        response = await self.client.post(url, json={"course_id": 9},
                                          headers={"Authorization": "Bearer invalid"})
        self.assertEqual(response.status_code, 401)

    async def test_logged_in_identity_not_request_identity(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        result = {"course_id": 9, "masteries": {}, "answered_counts": {}, "node_states": {}}
        with patch.object(MasteryService, "get_mastery_batch", new=AsyncMock(return_value=result)) as method:
            response = await self.client.post("/api/learning/mastery/batch",
                json={"course_id": 9, "student_id": 999, "node_names": []})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(method.call_args.args[:3], (7, 9, []))
            self.assertEqual(response.json(), result)

    async def test_invalid_request_is_422(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        self.assertEqual((await self.client.post("/api/learning/mastery/batch",
                                                json={"course_id": -1})).status_code, 422)


if __name__ == "__main__":
    unittest.main()
