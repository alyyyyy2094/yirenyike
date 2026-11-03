"""规划事实读取：真实内存 SQL、JWT 路由和跨包投影；不连接真实库/模型。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # 复用测试环境占位值
import httpx
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import create_access_token
from app.main import app
from app.models.consolidation import UserPreference
from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.kg_graph import KgGraph
from app.models.question import Question
from app.models.source_document import SourceDocument
from app.models.user import Student
from app.services.agent_facts_service import AgentFactsService


def question(key, **changes):
    values = dict(question_id=key, question_description=f"合成题目 {key}", question_answer="禁止返回答案",
                  question_explanation="禁止返回解析", question_options={"A": "禁止返回选项"},
                  question_type="single_choice", question_difficulty=2, course_id=10, kg_id=20,
                  kg_node_name="中序遍历", kg_node_uid="fixture:node", is_public=True)
    values.update(changes)
    return Question(**values)


class AgentFactsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for model in (Student, Course, KgGraph, Question, ExerciseRecord, SourceDocument, UserPreference):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.course = Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True)
        self.graph = KgGraph(id=20, graph_name="fixture:graph", original_filename="fixture.txt",
                             status="completed", is_public=True)
        self.session.add_all([
            Student(stu_id=101, stu_name="合成学生甲", stu_email="private-a@example.invalid"),
            Student(stu_id=102, stu_name="合成学生乙", stu_email="private-b@example.invalid"),
            self.course, self.graph,
            question(11), question(12, is_public=False, owner_id=101),
            question(13, is_public=False, owner_id=102),
            question(14, kg_node_uid=None), question(15, kg_node_uid="other:uid"),
            question(16, kg_id=21),
            SourceDocument(id=21, kg_graph_id=20, filename="合成共享教材", content="禁止返回资料正文", is_public=True),
            SourceDocument(id=22, kg_graph_id=20, filename="甲的资料", content=" ", owner_id=101, is_public=False),
            SourceDocument(id=23, kg_graph_id=20, filename="乙的资料", content="禁止读取乙资料", owner_id=102, is_public=False),
            UserPreference(stu_id=101, personalization=False), UserPreference(stu_id=102, personalization=True),
            ExerciseRecord(do_id=1, question_id=11, stu_id=101, course_id=10, assisted=True, do_stu_answer="禁止返回学生答案"),
            ExerciseRecord(do_id=2, question_id=11, stu_id=102, course_id=10, assisted=False, do_stu_answer="禁止读取乙作答"),
            ExerciseRecord(do_id=3, question_id=12, stu_id=101, course_id=None, assisted=None, do_stu_answer="旧记录"),
            ExerciseRecord(do_id=4, question_id=13, stu_id=101, course_id=10, do_stu_answer="私人不可读题目"),
            ExerciseRecord(do_id=5, question_id=11, stu_id=101, course_id=99, do_stu_answer="其他课程"),
        ])
        self.session.commit()
        self.db = SimpleNamespace(execute=AsyncMock(side_effect=self.session.execute),
                                  get=AsyncMock(side_effect=self.session.get), commit=AsyncMock(), flush=AsyncMock())
        self.nodes = {"中序遍历": {"uid": "fixture:node"}}
        self.scope = patch("app.services.agent_facts_service.load_scope", new=AsyncMock(
            return_value=(self.course, {}, self.nodes)))
        self.scope.start()
        self.addCleanup(self.scope.stop)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.session.close)

    async def read(self, student=101, course=10):
        return await AgentFactsService().read(student, course, self.db)

    async def test_real_sql_isolates_resources_histories_and_preferences(self):
        a, b = await self.read(), await self.read(102)
        self.assertEqual([r.question_id for r in a.rows.questions], [11, 12])
        self.assertEqual([r.question_id for r in b.rows.questions], [11, 13])
        self.assertEqual([r.id for r in a.rows.materials], [21, 22])
        self.assertEqual([r.id for r in b.rows.materials], [21, 23])
        self.assertEqual([r.do_id for r in a.rows.history.records], [1, 3])
        self.assertEqual([r.do_id for r in b.rows.history.records], [2])
        self.assertFalse(a.rows.preference.personalization)
        self.assertTrue(b.rows.preference.personalization)
        self.assertFalse(a.rows.materials[1].content_available)
        self.db.commit.assert_not_awaited()
        self.db.flush.assert_not_awaited()
        self.assertFalse(self.session.new or self.session.dirty or self.session.deleted)

    async def test_minimum_projection_does_not_return_answers_or_personal_fields(self):
        response = await self.read()
        text = response.model_dump_json()
        for forbidden in ("禁止", "private-a", "question_answer", "question_options", "question_explanation", "do_stu_answer", "do_score", '"content":', "stu_email"):
            self.assertNotIn(forbidden, text)
        # SQL 本身也未选取答案列，资料正文仅用于可读性判断。
        statements = [str(call.args[0]) for call in self.db.execute.call_args_list]
        self.assertFalse(any("question_answer" in sql or "do_stu_answer" in sql for sql in statements))

    async def test_no_fabricated_versions_admission_or_history(self):
        data = await self.read()
        self.assertFalse(data.adoption_ready)
        self.assertIsNone(data.rows.based_on)
        self.assertIsNone(data.rows.binding)
        self.assertEqual(data.rows.metadata, [])
        self.assertEqual(data.rows.history.coverage, "submissions_only")
        self.assertFalse(data.rows.history.help_history_complete)
        self.assertIn("QUESTION_IDENTITY_UNVERIFIED", data.gaps)
        self.assertIn("EXPOSURE_HISTORY_INCOMPLETE", data.gaps)

    async def test_wire_rows_validate_in_agent_package_and_remain_blocked(self):
        source = str(Path(__file__).resolve().parents[2] / "agents" / "learning_agent")
        sys.path.insert(0, source)
        try:
            from learning_agent.adapters.backend_rows import BackendRows
            from learning_agent.adapters.planning import PlanningInputAdapter
            from learning_agent.shared import Goal, TrustedContext
            context = TrustedContext(student_id="101", course_id="10", command_request_id="fixture:command", learning_run_id=None,
                                     task_version=0, goal_version=1, snapshot_version=3, evidence_version=4,
                                     catalog_version=5, trace_id="fixture:trace")
            rows = BackendRows.model_validate((await self.read()).rows.model_dump())
            result = PlanningInputAdapter().adapt(Goal(text="中序遍历", scope="binary_tree.inorder", scope_confirmed=True), context, rows)
            self.assertEqual(result.status, "blocked")
            self.assertIn("VERSIONS_UNAVAILABLE", {gap.code for gap in result.gaps})
        finally:
            sys.path.remove(source)

    async def test_course_and_graph_privacy_are_checked_before_resources(self):
        for row in (self.course, self.graph):
            with self.subTest(row=type(row).__name__):
                row.is_public, row.owner_id = False, 102
                self.session.commit()
                with self.assertRaises(HTTPException) as caught:
                    await self.read()
                self.assertEqual(caught.exception.status_code, 404)
                row.is_public, row.owner_id = True, None
                self.session.commit()

    async def test_unready_graph_and_unavailable_scope_fail_explicitly(self):
        self.graph.status = "pending"
        with self.assertRaises(HTTPException) as caught:
            await self.read()
        self.assertEqual(caught.exception.status_code, 409)
        self.graph.status = "completed"
        with patch("app.services.agent_facts_service.load_scope", new=AsyncMock(side_effect=RuntimeError("unavailable"))):
            with self.assertRaises(HTTPException) as caught:
                await self.read()
            self.assertEqual(caught.exception.status_code, 503)

    async def test_uid_missing_in_graph_or_duplicated_is_not_verified(self):
        for nodes in ({"中序遍历": {}}, {"中序遍历": {"uid": "fixture:node"}, "另一个节点": {"uid": "fixture:node"}}):
            with patch("app.services.agent_facts_service.load_scope", new=AsyncMock(return_value=(self.course, {}, nodes))):
                self.assertEqual((await self.read()).rows.questions, [])

    async def test_resource_and_history_limits_are_declared(self):
        self.session.add_all(question(key) for key in range(100, 165))
        self.session.add_all(SourceDocument(id=key, kg_graph_id=20, filename=f"合成 {key}", content="资料", is_public=True) for key in range(100, 145))
        self.session.add_all(ExerciseRecord(do_id=key, question_id=11, stu_id=101, course_id=10, do_stu_answer="合成") for key in range(100, 1102))
        self.session.commit()
        result = await self.read()
        self.assertLessEqual(len(result.rows.questions), 60)
        self.assertEqual(len(result.rows.materials), 40)
        self.assertEqual(len(result.rows.history.records), 1000)
        self.assertEqual(result.rows.history.coverage, "partial")
        self.assertTrue(result.resource_page_limited)
        self.assertIn("RESOURCE_PAGE_LIMITED", result.gaps)

    async def test_default_preference_is_not_persisted(self):
        self.session.delete(self.session.get(UserPreference, 101))
        self.session.commit()
        self.assertTrue((await self.read()).rows.preference.personalization)
        self.assertIsNone(self.session.get(UserPreference, 101))
        self.assertFalse(self.session.new)

    async def test_route_uses_real_jwt_and_ignores_forged_student_selector(self):
        async def db_override():
            yield self.db
        app.dependency_overrides[get_db] = db_override
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                unauth = await client.get("/api/learning/agent-facts", params={"course_id": 10})
                self.assertIn(unauth.status_code, (401, 403))
                invalid = await client.get("/api/learning/agent-facts?course_id=10", headers={"Authorization": "Bearer invalid"})
                self.assertEqual(invalid.status_code, 401)
                for student in (101, 102):
                    token = create_access_token({"sub": str(student), "user_type": "student"})
                    result = await client.get("/api/learning/agent-facts?course_id=10&student_id=999", headers={"Authorization": "Bearer " + token})
                    self.assertEqual(result.status_code, 200, result.text)
                    data = result.json()
                    self.assertEqual(data["rows"]["history"]["student_id"], student)
                    self.assertTrue(all(row["stu_id"] == student for row in data["rows"]["history"]["records"]))
                for value in (0, -1, 2**63):
                    invalid_course = await client.get(f"/api/learning/agent-facts?course_id={value}", headers={"Authorization": "Bearer " + token})
                    self.assertEqual(invalid_course.status_code, 422)
                token = create_access_token({"sub": "999", "user_type": "student"})
                missing = await client.get("/api/learning/agent-facts?course_id=10", headers={"Authorization": "Bearer " + token})
                self.assertEqual(missing.status_code, 401)
        finally:
            app.dependency_overrides.pop(get_db, None)
