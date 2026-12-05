"""图谱版本迁移回归（改善项 7）：plan 校验、confirm 改写（uid/图身份/角色交接）与越权拒绝。"""
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.main import app
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.models.question import Question
from app.models.consolidation import StuckPoint
from app.api.kg_migration import migration_confirm
from app.api.kg_migration import MigrationConfirmRequest
from fastapi import HTTPException

PLAN = {
    "old_graph_name": "kg_old",
    "new_graph_name": "kg_new",
    "mappings": [
        {"old_name": "链表", "old_uid": "u-old-list", "new_name": "链表", "new_uid": "u-new-list", "match_type": "exact"},
        {"old_name": "二叉排序树", "old_uid": "u-old-bst", "new_name": "BST", "new_uid": "u-new-bst", "match_type": "alias"},
    ],
    "unmatched": [{"old_name": "稀有知识点", "old_uid": "u-old-x"}],
}


TABLES = [t for t in (
    KgGraph.__table__, Course.__table__, StudentKnowledgeMastery.__table__,
    Question.__table__, ExerciseRecord.__table__, StuckPoint.__table__,
    __import__("app.models.exam", fromlist=["ExamPaper"]).ExamPaper.__table__,
)]


def _prepare(engine):
    for t in TABLES:
        t.create(engine)
    session = Session(engine)
    session.add(KgGraph(owner_id=7, id=1, graph_name="kg_old", original_filename="a.md", scope="base", status="completed"))
    session.add(KgGraph(owner_id=7, id=2, graph_name="kg_new", original_filename="b.md", scope="material", status="completed"))
    session.add(Course(owner_id=7, course_id=9, course_name="数据结构", kg_id=1))
    session.add(StudentKnowledgeMastery(stu_id=7, course_id=9, kg_node_name="链表", kg_degree=3.0, kg_node_uid="u-old-list", kg_id=1))
    session.add(StudentKnowledgeMastery(stu_id=7, course_id=9, kg_node_name="队列", kg_degree=1.0, kg_id=1))
    session.add(StudentKnowledgeMastery(stu_id=7, course_id=9, kg_node_name="二叉排序树", kg_degree=4.0, answered_count=2, kg_id=1))
    session.add(Question(owner_id=7, question_id=102, course_id=9, question_type="single_choice", question_difficulty=2,
                         question_description="改名题", question_answer="A", kg_node_name="二叉排序树", kg_id=1))
    session.add(ExerciseRecord(do_id=2, question_id=102, stu_id=7, course_id=9, kg_id=1, kg_node_name="二叉排序树",
                               do_stu_answer="B", do_isTrue=False))
    session.add(Question(owner_id=7, question_id=101, course_id=9, question_type="single_choice", question_difficulty=2,
                         question_description="题", question_answer="A", kg_node_name="链表", kg_node_uid="u-old-list", kg_id=1))
    session.add(ExerciseRecord(do_id=1, question_id=101, stu_id=7, course_id=9, kg_id=1, kg_node_name="链表",
                               do_stu_answer="B", do_isTrue=False, created_at=datetime(2026, 10, 9)))
    session.add(StuckPoint(id=1, stu_id=7, kg_id=1, kg_node_name="链表", description="卡", status="open", source="chat"))
    session.add(StuckPoint(id=2, stu_id=7, kg_id=1, kg_node_name="二叉排序树", kg_node_uid="u-old-bst", description="改名卡", source="chat"))
    session.add(StuckPoint(id=3, stu_id=7, kg_id=1, kg_node_name="未确认", description="历史卡", source="chat"))
    session.commit()
    return session


class MigrationConfirmTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # 本组只验证迁移事务，任务归属另由真实SQL账号专项覆盖。
        task_guard = patch('app.services.account_access.require_task', AsyncMock())
        task_guard.start()
        self.addCleanup(task_guard.stop)
        # 缓存消费是 Redis 副作用，单独由 MigrationCacheTests 覆盖。
        drop_guard = patch('app.api.kg_migration._drop_cached_plan', AsyncMock())
        self.drop_cached_plan = drop_guard.start()
        self.addCleanup(drop_guard.stop)
        self.engine = create_engine("sqlite:///:memory:")
        self.session = _prepare(self.engine)
        from app.core.account_scope import actor_id
        self.actor_token = actor_id.set(7)
        self.db = SimpleNamespace(
            execute=AsyncMock(side_effect=self.session.execute),
            scalars=AsyncMock(side_effect=self.session.scalars),
            add=self.session.add,
            commit=AsyncMock(side_effect=self.session.commit),
            refresh=AsyncMock(side_effect=self.session.refresh),
        )

    async def asyncTearDown(self):
        from app.core.account_scope import actor_id
        actor_id.reset(self.actor_token)
        self.session.close()
        self.engine.dispose()

    async def test_confirm_rewrites_and_hands_over_base(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override

        async def db_override():
            yield self.db
        app.dependency_overrides[get_db] = db_override
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        try:
            with patch("app.api.kg_migration._load_cached_plan", new=AsyncMock(return_value=PLAN)):
                resp = await client.post("/api/kg/migration/confirm/task-1", json={
                    "confirmed": [{"old_name": "链表", "new_name": "链表"},
                                  {"old_name": "二叉排序树", "new_name": "BST"}],
                })
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertEqual(body["pairs_executed"], 2)

            mastery = {m.kg_node_name: m for m in self.session.query(StudentKnowledgeMastery).all()}
            self.assertEqual(mastery["链表"].kg_node_uid, "u-new-list")
            self.assertEqual(mastery["链表"].kg_id, 2)
            self.assertNotIn("二叉排序树", mastery)
            self.assertEqual((mastery["BST"].kg_node_uid, mastery["BST"].answered_count), ("u-new-bst", 2))
            self.assertEqual(self.session.get(Question, 102).kg_node_name, "BST")
            record_2 = self.session.get(ExerciseRecord, 2)
            self.assertEqual(record_2.kg_node_name, "BST")
            self.assertEqual(record_2.kg_node_uid, "u-new-bst")
            # 未在确认对中的知识点（队列）只做图身份换绑，uid 不动
            self.assertEqual(mastery["队列"].kg_id, 2)
            self.assertIsNone(mastery["队列"].kg_node_uid)
            question = self.session.get(Question, 101)
            self.assertEqual(question.kg_node_uid, "u-new-list")
            self.assertEqual(question.kg_id, 2)
            record = self.session.get(ExerciseRecord, 1)
            self.assertEqual(record.kg_id, 2)
            self.assertEqual(record.kg_node_uid, "u-new-list")
            stuck = self.session.get(StuckPoint, 1)
            self.assertEqual(stuck.kg_id, 2)
            self.assertEqual(stuck.kg_node_uid, "u-new-list")
            renamed = self.session.get(StuckPoint, 2)
            self.assertEqual((renamed.kg_id, renamed.kg_node_name, renamed.kg_node_uid), (2, "BST", "u-new-bst"))
            self.assertEqual(self.session.get(StuckPoint, 3).kg_id, 1)
            course = self.session.get(Course, 9)
            self.assertEqual(course.kg_id, 2)
            g1 = self.session.get(KgGraph, 1)
            g2 = self.session.get(KgGraph, 2)
            self.assertEqual(g1.scope, "material")
            self.assertEqual(g2.scope, "base")
            # 确认成功后消费缓存：同一 task 不能再次执行
            self.drop_cached_plan.assert_awaited_once_with("task-1")
        finally:
            await client.aclose()
            app.dependency_overrides.clear()

    async def test_confirm_rejects_primary_key_collision_before_writes(self):
        self.session.add(StudentKnowledgeMastery(stu_id=7, course_id=9, kg_node_name="BST", kg_degree=1, kg_id=1))
        self.session.commit()
        request = MigrationConfirmRequest(confirmed=[{"old_name": "二叉排序树", "new_name": "BST"}])
        with patch("app.api.kg_migration._load_cached_plan", new=AsyncMock(return_value=PLAN)):
            with self.assertRaises(HTTPException) as error:
                await migration_confirm("task", request, {"id": 7}, self.db)
        self.assertEqual(error.exception.status_code, 409)
        self.db.commit.assert_not_awaited()
        self.drop_cached_plan.assert_not_awaited()
        self.assertEqual(self.session.get(Question, 102).kg_node_name, "二叉排序树")

    async def test_confirm_rejects_changed_target_name(self):
        request = MigrationConfirmRequest(confirmed=[{"old_name": "二叉排序树", "new_name": "客户端伪造"}])
        with patch("app.api.kg_migration._load_cached_plan", new=AsyncMock(return_value=PLAN)):
            with self.assertRaises(HTTPException) as error:
                await migration_confirm("task", request, {"id": 7}, self.db)
        self.assertEqual(error.exception.status_code, 400)
        self.db.execute.assert_not_awaited()
        self.drop_cached_plan.assert_not_awaited()

    async def test_confirm_rejects_unknown_pair(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override

        async def db_override():
            yield self.db
        app.dependency_overrides[get_db] = db_override
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        try:
            with patch("app.api.kg_migration._load_cached_plan", new=AsyncMock(return_value=PLAN)):
                resp = await client.post("/api/kg/migration/confirm/task-1", json={
                    "confirmed": [{"old_name": "缓存里没有", "new_name": "x"}],
                })
            self.assertEqual(resp.status_code, 400)
        finally:
            await client.aclose()
            app.dependency_overrides.clear()


class MigrationCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_expired_plan_returns_404_and_closes_client(self):
        from app.api import kg_migration
        client = SimpleNamespace(get=AsyncMock(return_value=None), aclose=AsyncMock())
        with patch("app.api.kg_migration.aioredis.from_url", return_value=client):
            with self.assertRaises(HTTPException) as error:
                await kg_migration._load_cached_plan("gone")
        self.assertEqual(error.exception.status_code, 404)
        client.get.assert_awaited_once_with("kg:migration:gone")
        client.aclose.assert_awaited_once()

    async def test_drop_uses_shared_key_prefix(self):
        from app.api import kg_migration
        client = SimpleNamespace(delete=AsyncMock(return_value=1), aclose=AsyncMock())
        with patch("app.api.kg_migration.aioredis.from_url", return_value=client):
            await kg_migration._drop_cached_plan("task-9")
        client.delete.assert_awaited_once_with("kg:migration:task-9")
        client.aclose.assert_awaited_once()


class MigrationPlanApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_plan_requires_base_source_and_distinct(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override

        async def db_override():
            yield MagicMock()
        app.dependency_overrides[get_db] = db_override
        graphs = {
            1: SimpleNamespace(id=1, graph_name="kg_old", scope="material", status="completed"),
            2: SimpleNamespace(id=2, graph_name="kg_new", scope="base", status="completed"),
        }
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        try:
            from app.services.kg_graph_service import KgGraphService
            with patch('app.core.account_scope.require_graph', AsyncMock(side_effect=lambda db, graph_id=None, **kw: graphs.get(graph_id))):
                resp = await client.post("/api/kg/migration/plan", json={"old_graph_id": 1, "new_graph_id": 2})
                self.assertEqual(resp.status_code, 400)
                self.assertIn("基准图", resp.json()["detail"])
                resp = await client.post("/api/kg/migration/plan", json={"old_graph_id": 2, "new_graph_id": 2})
                self.assertEqual(resp.status_code, 400)
        finally:
            await client.aclose()
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
