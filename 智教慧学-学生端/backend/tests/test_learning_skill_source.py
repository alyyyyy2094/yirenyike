"""技能树来源持久绑定、权限、版本与旧账本兼容；模型/结构读口为明确替身。"""
from copy import deepcopy
from unittest.mock import AsyncMock, patch
import unittest
import httpx
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, func
from app.models import Course, KgGraph
from app.models.learning_run import LearningCommand, LearningRun
from app.schemas.learning_entry_out import LearningSourceDraft
from app.schemas.learning_run import CreateRun, ControlRun, ResolveRunSource
from app.services.learning_skill_source import prepare, load_facts
from app.services.learning_run_source import resolve_source
import test_learning_runs as fixtures


class SkillSourceTests(unittest.IsolatedAsyncioTestCase):
    key = fixtures.LearningRunTests.key
    body = fixtures.LearningRunTests.body
    current = fixtures.LearningRunTests.current
    finish_current = fixtures.LearningRunTests.finish_current

    def setUp(self):
        fixtures.LearningRunTests.setUp(self)
        self.facts = dict(target=dict(id='goal', uid='uid:goal', name='原最终目标', type='Algorithm'),
            node=dict(id='n', uid='fixture:node', name='中序遍历', type='Algorithm'), path_version='sha256:'+'1'*64)
        self.reader = AsyncMock(side_effect=lambda *args: deepcopy(self.facts))
        source = patch('app.services.learning_skill_source.load_facts', self.reader)
        source.start(); self.addCleanup(source.stop)

    asyncSetUp = fixtures.LearningRunTests.asyncSetUp

    async def create(self, **changes):
        draft, _ = await prepare(self.db, 101, 10, 20, 'uid:goal', 'fixture:node')
        body = dict(request_id=self.key(), course_id=10, goal=draft['goal'], scope='binary_tree.inorder',
                    scope_confirmed=True, minutes=20, source=draft['source'])
        body.update(changes)
        return await self.service.create(self.db, 101, CreateRun(**body))

    async def test_preview_persistence_and_replay_do_not_add_tasks_or_calls(self):
        draft, _ = await prepare(self.db, 101, 10, 20, 'uid:goal', 'fixture:node')
        LearningSourceDraft.model_validate(draft)
        self.assertEqual(draft['target_name'], '原最终目标')
        self.assertFalse(self.model.calls)
        request_id = self.key()
        run = await self.create(request_id=request_id)
        self.assertEqual(run['source']['target_uid'], 'uid:goal')
        self.assertFalse(run['source']['can_resolve'])
        self.assertEqual(await self.create(request_id=request_id), run)
        self.assertEqual(len(self.model.calls), 1)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(LearningRun)), 1)

    async def test_same_target_and_current_station_are_allowed(self):
        self.facts['target'] = dict(self.facts['node'])
        draft, _ = await prepare(self.db, 101, 10, 20, 'fixture:node', 'fixture:node')
        self.assertEqual(draft['target_name'], draft['node_name'])

    async def test_stale_source_rejected_before_model_and_command(self):
        draft, _ = await prepare(self.db, 101, 10, 20, 'uid:goal', 'fixture:node')
        self.facts['path_version'] = 'sha256:'+'2'*64
        with self.assertRaises(HTTPException):
            await self.create(source=draft['source'])
        self.assertFalse(self.model.calls)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(LearningCommand)), 0)

    async def test_changed_path_blocks_confirm_and_replan_without_model(self):
        run = await self.create()
        self.facts['path_version'] = 'sha256:'+'2'*64
        read = await self.service.read(self.db, 101, run['id'])
        self.assertEqual(read['source']['state'], 'changed')
        for action in ('confirm', 'replan'):
            with self.assertRaises(HTTPException):
                await self.service.control(self.db, 101, run['id'], ControlRun(**self.body(run).model_dump(), action=action, decision_id=run['proposal']['decision_id']))
        self.assertEqual(len(self.model.calls), 1)

    async def test_deleted_or_unreadable_source_retains_task_history(self):
        run = await self.create()
        self.reader.side_effect = HTTPException(409, '原目标已删除')
        read = await self.service.read(self.db, 101, run['id'])
        self.assertEqual(read['source']['state'], 'unavailable')
        self.assertEqual(read['proposal'], run['proposal'])

    async def test_private_course_and_graph_are_checked_before_structure_request(self):
        for model, key in ((Course, 10), (KgGraph, 20)):
            row = self.session.get(model, key); row.is_public = False; row.owner_id = 101
        self.session.commit()
        await prepare(self.db, 101, 10, 20, 'uid:goal', 'fixture:node')
        before = self.reader.await_count
        with self.assertRaises(HTTPException) as error:
            await prepare(self.db, 102, 10, 20, 'uid:goal', 'fixture:node')
        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(self.reader.await_count, before)

    async def test_wrong_graph_unsupported_station_or_catalog_name_does_not_guess(self):
        for graph, node in ((99, 'fixture:node'), (20, 'unsupported')):
            with self.assertRaises(HTTPException):
                await prepare(self.db, 101, 10, graph, 'uid:goal', node)
        self.assertFalse(self.reader.called)
        self.facts['node']['name'] = '同名猜测'
        with self.assertRaises(HTTPException):
            await prepare(self.db, 101, 10, 20, 'uid:goal', 'fixture:node')
        self.assertFalse(self.model.calls)

    async def test_completed_skill_task_has_no_stuck_resolve_action_or_extra_commands(self):
        run = await self.create()
        run = await self.service.control(self.db, 101, run['id'], ControlRun(**self.body(run).model_dump(), action='confirm', decision_id=run['proposal']['decision_id']))
        for _ in range(4):
            run = await self.finish_current(run)
        self.assertEqual(run['status'], 'completed')
        self.assertFalse(run['source']['can_resolve'])
        before = self.session.scalar(select(func.count()).select_from(LearningCommand))
        with self.assertRaises(HTTPException):
            await resolve_source(self.db, 101, run['id'], ResolveRunSource(**self.body(run).model_dump(), confirmed=True))
        self.assertEqual(before, self.session.scalar(select(func.count()).select_from(LearningCommand)))

    async def test_source_schema_forbids_mixed_kinds_and_client_completion(self):
        for extra in ({'id': 12}, {'completed': True}, {'kind': 'other'}):
            with self.assertRaises(ValidationError):
                await self.create(source=dict(kind='skill_tree', graph_id=20, target_uid='uid:goal', node_uid='fixture:node', version='sha256:'+'1'*64) | extra)


class SkillFactsClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_service_headers_identity_validation_and_failure_mapping(self):
        facts = dict(target=dict(id='goal', uid='t', name='目标', type='Algorithm'),
            node=dict(id='n', uid='n', name='当前站', type='Concept'), path_version='sha256:'+'a'*64)
        client = AsyncMock(); client.__aenter__.return_value = client
        def response(code, data):
            return httpx.Response(code, json=data, request=httpx.Request('GET', 'http://fixture'))
        with patch('app.services.learning_skill_source.httpx.AsyncClient', return_value=client):
            client.get.return_value = response(200, facts)
            self.assertEqual(await load_facts(101, 'registered_graph', 't', 'n'), facts)
            self.assertEqual(client.get.call_args.kwargs['headers']['X-Student-ID'], '101')
            for code, data, expected in ((200, dict(facts, node=dict(facts['node'], uid='other')), 503), (200, {}, 503), (403, {}, 503), (409, {}, 409)):
                client.get.return_value = response(code, data)
                with self.assertRaises(HTTPException) as error:
                    await load_facts(101, 'registered_graph', 't', 'n')
                self.assertEqual(error.exception.status_code, expected)
