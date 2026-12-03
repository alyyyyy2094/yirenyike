"""错题共性入账回归：确认制 CRUD、active 幂等、按账号隔离、对话注入与图过滤。

全部使用内存 SQLite / ASGI 与显式替身，不连接业务库，不调用模型。
"""
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from datetime import datetime, timezone
from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.orm import Session

from app.api.ai_gateway import _build_mistake_context
from app.core.account_scope import actor_id
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.mistake_pattern import MistakePattern
from app.models.user import Student
from app.schemas.mistake_pattern import MistakePatternCreate, MistakePatternPatch
from app.services.mistake_pattern_service import MistakePatternService


def async_db(session):
    return SimpleNamespace(execute=AsyncMock(side_effect=session.execute),
        scalars=AsyncMock(side_effect=session.scalars), get=AsyncMock(side_effect=session.get),
        scalar=AsyncMock(side_effect=session.scalar), add=session.add,
        delete=AsyncMock(side_effect=session.delete), flush=AsyncMock(side_effect=session.flush),
        commit=AsyncMock(side_effect=session.commit), refresh=AsyncMock(side_effect=session.refresh))


class MistakePatternServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        for model in (Student, KgGraph, Course, MistakePattern):
            model.__table__.create(self.engine)

    async def asyncTearDown(self):
        self.engine.dispose()

    @asynccontextmanager
    async def session(self):
        with Session(self.engine) as session:
            yield async_db(session)

    def payload(self, **over):
        base = dict(confirmed=True, description="混淆了队满与队空的判断条件", suggestion="手画环形数组推一遍",
                    evidence="队列：当前有 2 道错题", question_type="single_choice",
                    kg_id=None, node_name=None, course_id=None)
        base.update(over)
        return MistakePatternCreate(**base)

    async def test_create_then_list_only_owner(self):
        token = actor_id.set(7)
        try:
            async with self.session() as db:
                await MistakePatternService().create(7, self.payload(), db)
            async with self.session() as db:
                self.assertEqual(MistakePatternService().list.__name__, "list")
                own = await MistakePatternService().list(7, db)
                other = await MistakePatternService().list(8, db)
            self.assertEqual(own["total"], 1)
            self.assertEqual(other["total"], 0)
        finally:
            actor_id.reset(token)

    async def test_active_entry_is_idempotent_upsert(self):
        token = actor_id.set(7)
        try:
            with patch("app.services.mistake_pattern_service.resolve_graph_node",
                       new=AsyncMock(return_value=("队列", "uid-1"))):
                async with self.session() as db:
                    first = await MistakePatternService().create(
                        7, self.payload(kg_id=6, node_name="队列", description="旧描述"), db)
                async with self.session() as db:
                    second = await MistakePatternService().create(
                        7, self.payload(kg_id=6, node_name="队列", description="新描述"), db)
                with Session(self.engine) as db:
                    rows = list(db.scalars(select(MistakePattern)))
            self.assertEqual(first.id, second.id)          # 同一 active 条目刷新，不堆积
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].description, "新描述")
            self.assertEqual(rows[0].kg_node_uid, "uid-1")  # 服务端核对写入 UID
        finally:
            actor_id.reset(token)

    async def test_resolved_does_not_block_new_active(self):
        token = actor_id.set(7)
        try:
            async with self.session() as db:
                item = await MistakePatternService().create(7, self.payload(), db)
            async with self.session() as db:
                await MistakePatternService().patch(7, item.id, MistakePatternPatch(status="resolved"), db)
            async with self.session() as db:
                again = await MistakePatternService().create(7, self.payload(), db)
            self.assertNotEqual(item.id, again.id)
            with Session(self.engine) as db:
                self.assertEqual(db.scalar(select(func.count()).select_from(MistakePattern)), 2)
        finally:
            actor_id.reset(token)

    async def test_active_entries_excludes_resolved_and_filters_graph(self):
        # 直接建库（不经过 ORM 请求防线），验证服务查询口径与账号隔离。
        with Session(self.engine) as db:
            db.add(KgGraph(id=6, graph_name='g6', original_filename='a.md', status='completed'))
            db.add(KgGraph(id=9, graph_name='g9', original_filename='b.md', status='completed'))
            db.add_all([
                MistakePattern(stu_id=7, kg_id=6, kg_node_name="队列", question_type="single_choice",
                               description="活跃队列", status="active"),
                MistakePattern(stu_id=7, kg_id=9, kg_node_name="栈", question_type="single_choice",
                               description="活跃栈", status="active"),
                MistakePattern(stu_id=7, kg_id=6, kg_node_name="树", question_type="single_choice",
                               description="已解决", status="resolved", resolved_at=datetime.now(timezone.utc)),
                MistakePattern(stu_id=8, kg_id=6, kg_node_name="队列", question_type="single_choice",
                               description="别人的", status="active"),
            ])
            db.commit()
        async with self.session() as db:
            entries = await MistakePatternService().active_entries(7, db)
        async with self.session() as db:
            scoped = await MistakePatternService().active_entries(7, db, graph_ids=[6])
        self.assertEqual({e["kg_node_name"] for e in entries}, {"队列", "栈"})
        self.assertEqual([e["kg_node_name"] for e in scoped], ["队列"])


class MistakePatternScopeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        for model in (Student, KgGraph, Course, MistakePattern):
            model.__table__.create(self.engine)
        with Session(self.engine) as db:
            db.add_all([
                MistakePattern(id=1, stu_id=7, description="七号的", status="active"),
                MistakePattern(id=2, stu_id=8, description="八号的", status="active"),
            ])
            db.commit()

    def tearDown(self):
        self.engine.dispose()

    def test_orm_reads_and_writes_are_account_scoped(self):
        token = actor_id.set(7)
        try:
            with Session(self.engine) as db:
                self.assertEqual(list(db.scalars(select(MistakePattern.id))), [1])
                self.assertEqual(db.execute(update(MistakePattern).where(MistakePattern.id == 2)
                                            .values(description='越权')).rowcount, 0)
                self.assertEqual(db.execute(delete(MistakePattern).where(MistakePattern.id == 2)).rowcount, 0)
                foreign = db.get(MistakePattern, 2)   # 读过滤下不可见
                self.assertIsNone(foreign)
        finally:
            actor_id.reset(token)

    def test_before_flush_rejects_foreign_stu(self):
        with Session(self.engine) as db:
            token = actor_id.set(7)
            try:
                db.add(MistakePattern(stu_id=8, description="伪装成别人", status="active"))
                with self.assertRaises(Exception):
                    db.flush()
                db.rollback()
            finally:
                actor_id.reset(token)


class MistakePatternApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        for model in (Student, KgGraph, Course, MistakePattern):
            model.__table__.create(self.engine)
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

    async def test_create_requires_confirmed_and_returns_owned(self):
        body = {'description': '把 LIFO 与 FIFO 用反', 'confirmed': True}
        resp = await self.client.post('/api/mistake-patterns', json=body)
        self.assertEqual(resp.status_code, 201)
        created = resp.json()
        self.assertEqual(created['kg_node_name'], None)   # 未关联，不参与对话注入

        missing = await self.client.post('/api/mistake-patterns', json={'description': 'x'})
        self.assertEqual(missing.status_code, 422)

        listing = await self.client.get('/api/mistake-patterns')
        self.assertEqual(listing.json()['total'], 1)

        # 换成另一个账号：清单不含他人条目，猜 ID 删除/修改拒绝
        self.uid = 8
        self.assertEqual((await self.client.get('/api/mistake-patterns')).json()['total'], 0)
        self.assertEqual((await self.client.delete(f"/api/mistake-patterns/{created['id']}")).status_code, 404)
        self.assertEqual((await self.client.patch(f"/api/mistake-patterns/{created['id']}",
                                                  json={'status': 'resolved'})).status_code, 404)

    async def test_unauthenticated_is_rejected(self):
        app.dependency_overrides.pop(get_current_user)
        self.assertIn((await self.client.get('/api/mistake-patterns')).status_code, (401, 403))


class MistakeContextTests(unittest.IsolatedAsyncioTestCase):
    def _ctx(self, rows):
        db = MagicMock()
        db.execute = AsyncMock(return_value=SimpleNamespace(all=lambda: rows))
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(return_value=db)
        ctx.__aexit__ = AsyncMock(return_value=False)
        return ctx

    async def test_build_context_returns_entries(self):
        rows = [("队列", "混淆队满与队空", "手画环形数组"), ("栈", "LIFO 用反", None)]
        with patch("app.core.database.async_session", return_value=self._ctx(rows)):
            patterns = await _build_mistake_context(7)
        self.assertEqual(patterns, [{"kg_node_name": "队列", "description": "混淆队满与队空",
                                     "suggestion": "手画环形数组"},
                                    {"kg_node_name": "栈", "description": "LIFO 用反", "suggestion": None}])

    async def test_db_failure_degrades_to_empty(self):
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(side_effect=RuntimeError("db down"))
        ctx.__aexit__ = AsyncMock(return_value=False)
        with patch("app.core.database.async_session", return_value=ctx):
            self.assertEqual(await _build_mistake_context(7), [])

    async def test_quick_deep_forward_server_mistake_patterns(self):
        async def user_override():
            return {'id': 7, 'user_type': 'student'}
        app.dependency_overrides[get_current_user] = user_override
        patterns = [{"kg_node_name": "队列", "description": "混淆队满与队空", "suggestion": ""}]
        captured = []

        class Response:
            async def aiter_bytes(self):
                yield b"data: [DONE]\n\n"
        stream_ctx = MagicMock()
        stream_ctx.__aenter__ = AsyncMock(return_value=Response())
        stream_ctx.__aexit__ = AsyncMock(return_value=False)

        def stream(*args, **kwargs):
            captured.append(kwargs['json'])
            return stream_ctx
        client_ctx = MagicMock()
        client_ctx.__aenter__ = AsyncMock(return_value=SimpleNamespace(stream=stream))
        client_ctx.__aexit__ = AsyncMock(return_value=False)

        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test')
        with patch('app.api.ai_gateway._load_preferences', new=AsyncMock(return_value={})), \
             patch('app.api.ai_gateway._build_reader_profile', new=AsyncMock(return_value={})), \
             patch('app.api.ai_gateway._build_stuck_context', new=AsyncMock(return_value=[])), \
             patch('app.api.ai_gateway._build_mistake_context', new=AsyncMock(return_value=patterns)) as build, \
             patch('app.services.ai_client.httpx.AsyncClient', return_value=client_ctx):
            try:
                for path, payload in (
                    ('/api/ai/chat/quick', {'message': '队列怎么判满', 'mistake_patterns': [{'kg_node_name': '伪造'}]}),
                    ('/api/ai/chat/deep', {'question': '队列怎么判满'}),
                ):
                    resp = await client.post(path, json=payload)
                    self.assertEqual(resp.status_code, 200)
                    self.assertEqual(captured[-1]['mistake_patterns'], patterns)
            finally:
                await client.aclose()
        app.dependency_overrides.pop(get_current_user, None)
        self.assertEqual(build.call_args.args, (7,))


if __name__ == '__main__':
    unittest.main()
