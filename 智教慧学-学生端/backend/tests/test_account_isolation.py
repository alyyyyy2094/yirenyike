"""账号范围真实SQL与实际ASGI路由回归；不连接业务库或调用模型。"""
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401
import httpx
from fastapi import HTTPException
from sqlalchemy import create_engine, select, func, update, delete
from sqlalchemy.orm import Session, aliased
from app.main import app
from app.core.account_scope import actor_id
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.kg_graph import KgGraph
from app.models.course import Course
from app.models.question import Question
from app.models.exam import ExamPaper, ExamQuestion
from app.models.source_document import SourceDocument
from app.models.personal_attachment import PersonalKgAttachment
from app.models.account_task import AccountTask
from app.services.account_access import remember_task, require_task


def async_db(session):
    return SimpleNamespace(execute=AsyncMock(side_effect=session.execute),
        scalars=AsyncMock(side_effect=session.scalars), get=AsyncMock(side_effect=session.get),
        add=session.add, delete=AsyncMock(side_effect=session.delete), flush=AsyncMock(side_effect=session.flush),
        commit=AsyncMock(side_effect=session.commit), refresh=AsyncMock(side_effect=session.refresh))


class AccountIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        for model in (KgGraph, Course, Question, ExamPaper, ExamQuestion, SourceDocument, PersonalKgAttachment, AccountTask):
            model.__table__.create(self.engine)
        with Session(self.engine) as db:
            db.add_all([KgGraph(id=i, graph_name='g' + str(i), original_filename='book.md',
                               status='completed', owner_id=i if i in (7, 8) else None, is_public=i == 1)
                        for i in (1, 7, 8, 9)])
            db.add(Course(course_id=1, course_name='数据结构', kg_id=1, is_public=True))
            for uid in (7, 8):
                db.add(ExamPaper(id=uid, original_filename='相同名字.md', file_path='unused',
                                 kg_graph_id=1, owner_id=uid, status='completed'))
                db.add(ExamQuestion(id=uid, paper_id=uid, question_no='1', content='私人卷' + str(uid)))
                db.add(SourceDocument(id=uid, kg_graph_id=1, filename='相同名字.md', content='私人正文' + str(uid), owner_id=uid))
                db.add(Question(question_id=uid, course_id=1, question_description='私题' + str(uid),
                    question_type='single_choice', question_difficulty=1, question_answer='A', owner_id=uid))
            db.add(Question(question_id=1, course_id=1, question_description='公共题',
                question_type='single_choice', question_difficulty=1, question_answer='A', is_public=True))
            db.add(AccountTask(kind='ocr', task_id='private-task', owner_id=7))
            db.commit()
        self.uid = 7
        app.dependency_overrides[get_current_user] = lambda: {'id': self.uid, 'user_type': 'student'}
        async def db_dependency():
            with Session(self.engine) as session:
                yield async_db(session)
        app.dependency_overrides[get_db] = db_dependency
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test')

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()
        self.engine.dispose()

    @asynccontextmanager
    async def session_factory(self):
        with Session(self.engine) as session:
            yield async_db(session)

    def test_scope_covers_columns_aliases_counts_parents_and_switches(self):
        for uid in (7, 8, 7):
            token = actor_id.set(uid)
            try:
                with Session(self.engine) as db:
                    self.assertEqual(set(db.scalars(select(KgGraph.id))), {1, uid})
                    self.assertEqual(db.scalar(select(func.count()).select_from(Question)), 2)
                    alias = aliased(Question)
                    self.assertEqual(set(db.scalars(select(alias.question_id))), {1, uid})
                    self.assertEqual(list(db.scalars(select(ExamQuestion.id))), [uid])
                    self.assertEqual(list(db.scalars(select(SourceDocument.content))), ['私人正文' + str(uid)])
                    nested = select(Question.question_id).subquery()
                    self.assertEqual(set(db.scalars(select(nested.c.question_id))), {1, uid})
            finally:
                actor_id.reset(token)

    def test_bulk_and_loaded_object_writes_cannot_touch_others_or_public(self):
        with Session(self.engine) as db:
            foreign = db.get(KgGraph, 8)
            public = db.get(KgGraph, 1)
            token = actor_id.set(7)
            try:
                self.assertEqual(db.execute(update(KgGraph).where(KgGraph.id == 8).values(status='failed')).rowcount, 0)
                self.assertEqual(db.execute(delete(KgGraph).where(KgGraph.id == 1)).rowcount, 0)
                for row in (foreign, public):
                    row.status = 'failed'
                    with self.assertRaises(HTTPException):
                        db.flush()
                    db.rollback()
                created = KgGraph(id=20, graph_name='new', original_filename='private.md', owner_id=8, is_public=True)
                db.add(created)
                db.commit()
                self.assertEqual((created.owner_id, created.is_public), (7, False))
            finally:
                actor_id.reset(token)

    async def test_material_list_read_and_delete_are_owned_even_with_same_filename(self):
        response = await self.client.get('/api/materials')
        self.assertEqual([m['id'] for m in response.json()['items']], [7])
        for method in (self.client.get, self.client.delete):
            self.assertEqual((await method('/api/materials/8')).status_code, 404)
        self.uid = 8
        self.assertEqual((await self.client.get('/api/materials/8')).json()['content'], '私人正文8')
        self.assertEqual((await self.client.get('/api/materials/7')).status_code, 404)

    async def test_private_questions_and_exam_questions_cannot_be_guessed(self):
        self.assertEqual((await self.client.get('/api/practice/questions/8')).status_code, 404)
        self.assertEqual((await self.client.get('/api/exam/papers/8')).status_code, 404)
        response = await self.client.put('/api/exam/questions/8/answer', json={'answer': 'B'})
        self.assertEqual(response.status_code, 404)
        self.assertEqual((await self.client.get('/api/practice/questions/1')).status_code, 200)

    async def test_analysis_rejects_forged_student_before_upstream_or_writes(self):
        with patch('app.services.ai_client.httpx.AsyncClient') as upstream:
            for path in ('question',):
                response = await self.client.post('/api/ai/analysis/' + path,
                    json={'stu_id': 8, 'question_id': 1})
                self.assertEqual(response.status_code, 403)
            upstream.assert_not_called()

    async def test_task_ownership_checked_before_upstream_and_missing_never_falls_back(self):
        token = actor_id.set(7)
        try:
            with patch('app.services.account_access.async_session', self.session_factory):
                await require_task('ocr', 'private-task')
                await remember_task('ocr', 'new-task')
        finally:
            actor_id.reset(token)
        self.uid = 8
        with patch('app.services.account_access.async_session', self.session_factory), \
             patch('app.services.ai_client.httpx.AsyncClient') as upstream:
            for task in ('private-task', 'new-task', 'unknown'):
                self.assertEqual((await self.client.get('/api/ocr/tasks/' + task)).status_code, 404)
            upstream.assert_not_called()

    async def test_graph_edit_checks_json_target_not_only_query_string(self):
        with patch('app.api.kg_gateway.async_session', self.session_factory), \
             patch('app.services.ai_client.httpx.AsyncClient') as upstream:
            for name in ('g8', 'g1', 'g9'):
                response = await self.client.post('/api/kg/graph/node?graph_name=g7',
                    json={'graph_name': name, 'name': '伪造目标', 'type': 'Concept'})
                self.assertEqual(response.status_code, 404)
            upstream.assert_not_called()

    async def test_task_cannot_be_rebound_or_write_after_graph_becomes_shared(self):
        token = actor_id.set(7)
        try:
            with patch('app.services.account_access.async_session', self.session_factory):
                await remember_task('kg_merge', 'merge-task', 7)
                with self.assertRaises(HTTPException):
                    await remember_task('kg_merge', 'merge-task', 8)
                await require_task('kg_merge', 'merge-task')
                with self.engine.begin() as conn:
                    conn.execute(KgGraph.__table__.update().where(KgGraph.id == 7).values(is_public=True))
                with self.assertRaises(HTTPException):
                    await require_task('kg_merge', 'merge-task')
        finally:
            actor_id.reset(token)

    async def test_every_business_router_requires_login(self):
        app.dependency_overrides.pop(get_current_user)
        for path in ('/api/materials', '/api/practice/questions', '/api/knowledge/graphs',
                     '/api/ocr/tasks/guess', '/api/video/notes', '/api/exam/papers'):
            self.assertIn((await self.client.get(path)).status_code, (401, 403))
        self.assertIn((await self.client.post('/api/ai/analysis/question', json={})).status_code, (401, 403))
