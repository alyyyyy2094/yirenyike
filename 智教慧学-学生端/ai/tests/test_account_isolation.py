"""账号上下文、私有检索SQL与工具暴露防线；不调用真实模型或数据库。"""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import ValidationError
from app.account_scope import current_student
from app.agent.router import agent_chat_stream
from app.agent.schemas import AgentChatRequest
from app.agent.tool_registry import ToolRegistry
from app.engines.rag.pipeline import RagPipeline
from app.engines.rag.ingestion import DocIngestion


class AccountScopeTests(unittest.IsolatedAsyncioTestCase):
    async def test_agent_stream_identity_required_isolated_and_reset(self):
        with self.assertRaises(ValidationError):
            AgentChatRequest(message='缺身份')
        seen = []
        class Agent:
            async def run(self, message, *args):
                await asyncio.sleep(0)
                seen.append((message, current_student.get()))
                if message == 'error':
                    raise RuntimeError('验收故障')
                yield {'event': 'message', 'content': 'ok'}
        async def call(uid, message):
            response = await agent_chat_stream(AgentChatRequest(user_id=uid, message=message))
            _ = [part async for part in response.body_iterator]
            self.assertIsNone(current_student.get())
        with patch('app.agent.router.LLMClient'), patch('app.agent.router.AgentOrchestrator', return_value=Agent()):
            await asyncio.gather(call(7, 'A'), call(8, 'B'), call(7, 'error'))
        self.assertEqual(set(seen), {('A', 7), ('B', 8), ('error', 7)})

    async def test_rag_primary_and_course_fallback_both_keep_owner_condition(self):
        calls = []
        async def fetch(query, *args):
            calls.append((query, args))
            return []
        conn = SimpleNamespace(fetch=fetch, close=AsyncMock())
        token = current_student.set(7)
        try:
            with patch('app.db.pgvector.asyncpg.connect', AsyncMock(return_value=conn)):
                await RagPipeline(pg_dsn='unused')._vector_search([0.0], course_id=1, kg_graph_ids=[6], source_names=['同名笔记.md'])
        finally:
            current_student.reset(token)
        self.assertEqual(len(calls), 2)
        for query, args in calls:
            self.assertIn('is_public=true OR owner_id=', query)
            self.assertEqual(args[-1], 7)

    async def test_ingestion_and_source_idempotence_include_actor(self):
        captured = []
        @asynccontextmanager
        async def transaction():
            yield
        async def insert(query, rows):
            captured.append((query, rows))
        conn = SimpleNamespace(transaction=transaction, executemany=insert, close=AsyncMock(), fetchval=AsyncMock(return_value=0))
        ingestion = DocIngestion(pg_dsn='unused')
        token = current_student.set(8)
        try:
            with patch('app.db.pgvector.asyncpg.connect', AsyncMock(return_value=conn)):
                await ingestion._batch_insert([{'text':'私有片段','entities':[], 'heading_path':[], 'sub_index':0,'parent_index':0}], [[0.0]], 6, 1, '同名笔记.md')
                self.assertFalse(await ingestion.has_source(6, '同名笔记.md'))
        finally:
            current_student.reset(token)
        self.assertEqual(captured[0][1][0][-1], 8)
        self.assertIn('owner_id, is_public', captured[0][0])
        self.assertEqual(conn.fetchval.call_args.args[-1], 8)

    async def test_database_mcp_is_hidden_and_cannot_be_called_by_forged_tool_name(self):
        previous = dict(ToolRegistry._tools)
        try:
            ToolRegistry.register_mcp_tool('query_postgresql', '通用SQL', {})
            ToolRegistry.register_mcp_tool('search_web', '公开搜索', {})
            names = {d['function']['name'] for d in ToolRegistry.get_definitions()}
            self.assertNotIn('query_postgresql', names)
            self.assertIn('search_web', names)
            with patch('app.agent.mcp_client.mcp_client.call_tool', AsyncMock()) as remote:
                result = await ToolRegistry.execute('query_postgresql', {'query':'SELECT * FROM students'}, 7)
            remote.assert_not_awaited()
            self.assertFalse(result.success)
        finally:
            ToolRegistry._tools = previous

    async def test_actual_ai_ocr_router_is_not_an_auth_bypass(self):
        from app.main import app
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await client.get('/ocr/tasks/guessed-task/result')
        self.assertEqual(response.status_code, 403)

    async def test_same_source_delete_uses_real_dsn_function_and_only_owned_private_rows(self):
        from app.api.exam import delete_paper_chunks
        conn = SimpleNamespace(fetchval=AsyncMock(return_value=1), close=AsyncMock())
        token = current_student.set(7)
        try:
            with patch('app.config.get_pgvector_dsn', return_value='test-dsn') as dsn, \
                 patch('asyncpg.connect', AsyncMock(return_value=conn)):
                result = await delete_paper_chunks(6, '同名.md')
        finally:
            current_student.reset(token)
        dsn.assert_called_once()
        self.assertEqual(result, {'chunks_deleted':1})
        self.assertIn('owner_id = $3 AND is_public=false', conn.fetchval.call_args.args[0])
        self.assertEqual(conn.fetchval.call_args.args[1:], (6, '同名.md', 7))

    async def test_worker_propagates_each_actor_and_rejects_unowned_legacy_jobs(self):
        from app.tasks.worker import start_worker
        import json
        seen = []
        async def handler(data):
            await asyncio.sleep(0)
            seen.append(current_student.get())
        jobs = [{'type':'fixture','student_id':7}, {'type':'fixture','student_id':8},
                {'type':'fixture','output_key':'kg:result:legacy'}]
        queue = SimpleNamespace(
            brpop=AsyncMock(side_effect=[('q', json.dumps(j)) for j in jobs] + [asyncio.CancelledError()]),
            set=AsyncMock(),
            aclose=AsyncMock(),
        )
        with patch('app.tasks.worker.registry.discover'), \
             patch('app.tasks.worker.registry.get', return_value=SimpleNamespace(handler=handler)), \
             patch('app.tasks.worker.get_redis', return_value=queue), \
             patch('app.tasks.worker.close_redis', AsyncMock()):
            with self.assertRaises(asyncio.CancelledError):
                await start_worker()
        self.assertEqual(seen, [7,8])
        self.assertIsNone(current_student.get())
        self.assertIn('缺少账号归属', json.loads(queue.set.call_args.args[1])['error'])
