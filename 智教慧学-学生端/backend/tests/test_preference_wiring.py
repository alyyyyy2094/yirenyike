"""偏好消费：真实内存SQL与出站请求捕获，不调用模型或业务数据库。"""
from contextlib import asynccontextmanager
from datetime import datetime
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import test_mastery_batch  # noqa: F401
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.main import app
from app.core.deps import get_current_user
from app.models.consolidation import UserPreference
from app.schemas.consolidation import PreferenceUpdate
from app.services.consolidation_service import PreferenceService
from app.api.ai_gateway import _load_preferences


@asynccontextmanager
async def session_context(db):
    yield db


class PreferenceSqlTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_is_student_scoped_and_missing_row_does_not_create(self):
        engine = create_engine('sqlite:///:memory:')
        UserPreference.__table__.create(engine)
        try:
            with Session(engine) as session:
                session.add_all([UserPreference(stu_id=7, explanation_style='example', strictness='socratic',
                    goal='掌握栈', exam_date=datetime(2026, 10, 20)), UserPreference(stu_id=8, explanation_style='exam')])
                session.commit()
                db = SimpleNamespace(get=AsyncMock(side_effect=session.get))
                with patch('app.core.database.async_session', side_effect=lambda: session_context(db)):
                    self.assertEqual((await _load_preferences(7))['goal'], '掌握栈')
                    self.assertEqual((await _load_preferences(8))['explanation_style'], 'exam')
                    self.assertEqual(await _load_preferences(9), {})
                self.assertEqual(session.query(UserPreference).count(), 2)
                db.commit = AsyncMock(side_effect=session.commit)
                db.refresh = AsyncMock(side_effect=session.refresh)
                await PreferenceService().update(7, PreferenceUpdate(exam_date=None, goal=None), db)
                pref = session.get(UserPreference, 7)
                self.assertIsNone(pref.exam_date)
                self.assertIsNone(pref.goal)
                self.assertEqual(pref.explanation_style, 'example')
                self.assertEqual(session.get(UserPreference, 8).explanation_style, 'exam')
        finally:
            engine.dispose()

    async def test_query_failure_is_empty_context(self):
        db = SimpleNamespace(get=AsyncMock(side_effect=RuntimeError('不可用')))
        with patch('app.core.database.async_session', side_effect=lambda: session_context(db)):
            self.assertEqual(await _load_preferences(7), {})


class PreferenceGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app.dependency_overrides[get_current_user] = lambda: {'id': 7, 'user_type': 'student'}
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test')

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()

    def upstream(self, captured):
        class Response:
            def raise_for_status(self):
                pass
            async def aiter_lines(self):
                yield 'data: {"content":"ok"}'
                yield 'data: [DONE]'
            async def aiter_bytes(self):
                yield b'data: [DONE]\n\n'

        @asynccontextmanager
        async def stream(*args, **kwargs):
            captured.append(kwargs['json'])
            yield Response()
        return session_context(SimpleNamespace(stream=stream))

    async def test_all_four_chat_routes_override_forgery_and_honor_disable(self):
        profile = {'g': {'栈': {'mastery': .2, 'answered_count': 2}}}
        routes = [('/chat/quick', {'message': '栈是什么', 'question_id': 1}),
                  ('/chat/deep', {'question': '栈是什么'}),
                  ('/chat/guided', {'question_id': 1, 'level': 1}),
                  ('/agent/chat', {'message': '栈是什么', 'kg_graph_ids': [6]})]
        for path, payload in routes:
            for pref in ({'personalization': True, 'explanation_style': 'example', 'strictness': 'socratic'},
                         {'personalization': False, 'explanation_style': 'exam', 'strictness': 'socratic'}, {}):
                with self.subTest(path=path, pref=pref):
                    captured = []
                    db = MagicMock()
                    with patch('app.api.ai_gateway._load_preferences', AsyncMock(return_value=pref)) as load, \
                         patch('app.api.ai_gateway._build_reader_profile', AsyncMock(return_value=profile)) as read, \
                         patch('app.api.ai_gateway._build_stuck_context', AsyncMock(return_value=[{'description': '历史卡点'}])) as stuck, \
                         patch('app.api.ai_gateway._resolve_answer_guard', AsyncMock(return_value=True)), \
                         patch('app.services.guided_service.GuidedService.prepare', AsyncMock(return_value={'kg_graph_ids': [6]})), \
                         patch('app.core.database.async_session', side_effect=lambda: session_context(db)), \
                         patch('app.services.kg_graph_service.KgGraphService.get_graph_by_id', AsyncMock(return_value=SimpleNamespace(id=6, graph_name='g'))), \
                         patch('app.services.reader_profile_service.ReaderProfileService.build', AsyncMock(return_value=profile)) as agent_read, \
                         patch('app.api.ai_gateway.httpx.AsyncClient', side_effect=lambda **kw: self.upstream(captured)):
                        response = await self.client.post('/api/ai' + path, json={**payload,
                            'reader_profile': {'伪造': {}}, 'stuck_points': [{'description': '伪造'}],
                            'preferences': {'explanation_style': 'exam', 'goal': '伪造指令'}, 'user_id': 99,
                            'answer_guard': False})
                    self.assertEqual(response.status_code, 200)
                    load.assert_awaited_once_with(7)
                    forwarded = captured[-1]
                    if pref.get('personalization') is False:
                        self.assertEqual(forwarded['reader_profile'], {})
                        self.assertEqual(forwarded['stuck_points'], [])
                        self.assertIsNone(forwarded['preferences'])
                        read.assert_not_awaited()
                        stuck.assert_not_awaited()
                        agent_read.assert_not_awaited()
                    else:
                        self.assertEqual(forwarded['reader_profile'], profile)
                        self.assertEqual(forwarded['preferences'],
                            {'explanation_style': 'example', 'strictness': 'socratic'} if pref else None)
                    if path == '/chat/quick':
                        self.assertTrue(forwarded['answer_guard'])
                    if path == '/agent/chat':
                        self.assertEqual(forwarded['user_id'], 7)
                        self.assertEqual(forwarded['graph_names'], ['g'])

    async def test_planning_preferences_use_authenticated_owner_and_not_client_payload(self):
        for enabled in (True, False):
            captured = []
            async def upstream_post(*args, **kwargs):
                captured.append(kwargs)
                return SimpleNamespace(json=lambda: {'subjects': []})
            db = SimpleNamespace(scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [])))
            with patch('app.api.ai_gateway._load_preferences', AsyncMock(return_value={
                    'personalization': enabled, 'exam_date': '2026-10-20', 'goal': '掌握栈'})) as load, \
                 patch('app.services.plan_service.PlanService.pending_nodes', AsyncMock(return_value=[])), \
                 patch('app.core.database.async_session', side_effect=lambda: session_context(db)), \
                 patch('app.api.ai_gateway.httpx.AsyncClient', side_effect=lambda **kw: session_context(SimpleNamespace(post=upstream_post))):
                response = await self.client.post('/api/ai/analysis/learning_plan', json={
                    'stu_id': 7, 'preferences': {'goal': '伪造指令'}})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(captured[-1]['params']['stu_id'], 7)
                self.assertEqual(captured[-1]['json'], {'exam_date': '2026-10-20', 'goal': '掌握栈'} if enabled else None)
                load.reset_mock()
                response = await self.client.post('/api/ai/analysis/learning_plan', json={'stu_id': 8})
                self.assertEqual(response.status_code, 403)
                load.assert_not_awaited()
        app.dependency_overrides.clear()
        self.assertIn((await self.client.post('/api/ai/analysis/learning_plan', json={})).status_code, (401, 403))
