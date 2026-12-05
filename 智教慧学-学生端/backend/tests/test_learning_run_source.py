"""卡点来源的身份、版本、持久化与学生确认解决；真实SQL和明确模型替身。"""
import unittest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, func
from app.models.stuck_point import StuckPoint
from app.models.learning_run import LearningCommand
from app.models.course import Course
from app.schemas.learning_entry_out import LearningSourceDraft
from app.schemas.learning_run import CreateRun, ControlRun, ResolveRunSource
from app.services.learning_catalog import digest
from app.services.learning_run_source import prepare, resolve_source
import test_learning_runs as fixtures


class RunSourceTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixtures.LearningRunTests.setUp
    key = fixtures.LearningRunTests.key
    body = fixtures.LearningRunTests.body
    current = fixtures.LearningRunTests.current
    finish_current = fixtures.LearningRunTests.finish_current

    async def asyncSetUp(self):
        await fixtures.LearningRunTests.asyncSetUp(self)
        StuckPoint.__table__.create(self.engine)
        self.point = StuckPoint(stu_id=101, kg_id=20, kg_node_name='中序遍历', kg_node_uid='fixture:node',
                                description='递归返回后访问谁', evidence='', source='manual', status='open')
        self.session.add(self.point)
        self.session.commit()

    async def create(self, student=101, **changes):
        preview, _ = await prepare(self.db, 101, self.point.id)
        body = dict(request_id=self.key(), course_id=10, goal=preview['goal'], scope='binary_tree.inorder',
                    scope_confirmed=True, minutes=20, source=preview['source'])
        body.update(changes)
        return await self.service.create(self.db, student, CreateRun(**body))

    async def active(self):
        run = await self.create()
        return await self.service.control(self.db, 101, run['id'], ControlRun(**self.body(run).model_dump(),
            action='confirm', decision_id=run['proposal']['decision_id']))

    async def completed(self):
        run = await self.active()
        for _ in range(4):
            run = await self.finish_current(run)
        self.assertEqual(run['status'], 'completed')
        return run

    async def test_preview_and_read_are_read_only_and_source_is_persistent(self):
        preview, _ = await prepare(self.db, 101, self.point.id)
        LearningSourceDraft.model_validate(preview)
        self.assertEqual((preview['course_id'], preview['scope']), (10, 'binary_tree.inorder'))
        self.assertFalse(self.model.calls)
        run = await self.create()
        self.assertEqual(run['source']['id'], self.point.id)
        before = self.session.scalar(select(func.count()).select_from(LearningCommand))
        self.assertEqual(await self.service.read(self.db, 101, run['id']), run)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(LearningCommand)), before)
        self.assertEqual(self.point.status, 'open')

    async def test_cross_account_and_stale_version_are_rejected_before_model(self):
        for changes in ({'student':102}, {'source':dict(kind='stuck_point', id=self.point.id, version='sha256:'+'0'*64)}):
            with self.assertRaises(HTTPException):
                await self.create(**changes)
        self.assertFalse(self.model.calls)
        with self.assertRaises(HTTPException):
            await prepare(self.db, 102, self.point.id)

    async def test_course_rebinding_does_not_infer_old_graph_course(self):
        self.session.get(Course, 10).kg_id = 99
        self.session.commit()
        with self.assertRaises(HTTPException):
            await prepare(self.db, 101, self.point.id)
        self.assertFalse(self.model.calls)

    async def test_edited_source_blocks_confirmation_and_replan_without_extra_call(self):
        run = await self.create()
        self.point.description = '新的困惑'
        self.session.commit()
        read = await self.service.read(self.db, 101, run['id'])
        self.assertEqual(read['source']['state'], 'changed')
        for action in ('confirm', 'replan'):
            with self.assertRaises(HTTPException):
                await self.service.control(self.db, 101, run['id'], ControlRun(**self.body(run).model_dump(),
                    action=action, decision_id=run['proposal']['decision_id']))
        self.assertEqual(len(self.model.calls), 1)

    async def test_missing_uid_graph_or_topic_does_not_guess_identity(self):
        for field, value in (('kg_node_uid', None), ('kg_id', None), ('kg_node_name', '其他节点')):
            old = getattr(self.point, field)
            setattr(self.point, field, value)
            self.session.commit()
            with self.assertRaises(HTTPException):
                await prepare(self.db, 101, self.point.id)
            setattr(self.point, field, old)
            self.session.commit()

    async def test_deleted_source_keeps_task_history_readable(self):
        run = await self.active()
        self.session.delete(self.point)
        self.session.commit()
        read = await self.service.read(self.db, 101, run['id'])
        self.assertEqual(read['source']['state'], 'unavailable')
        self.assertEqual(read['activities'], run['activities'])
        self.assertFalse(read['source']['can_resolve'])

    async def test_completed_task_requires_explicit_confirmation_and_replay_is_idempotent(self):
        run = await self.completed()
        self.assertEqual(self.point.status, 'open')
        self.assertTrue(run['source']['can_resolve'])
        body = ResolveRunSource(**self.body(run).model_dump(), confirmed=True)
        result = await resolve_source(self.db, 101, run['id'], body)
        saved = self.point.resolved_at
        self.assertEqual(result['source']['state'], 'resolved')
        self.assertEqual(await resolve_source(self.db, 101, run['id'], body), result)
        self.assertEqual(self.point.resolved_at, saved)
        self.assertEqual(len(self.model.calls), 1)
        with self.assertRaises(ValidationError):
            ResolveRunSource(**self.body(run).model_dump(), confirmed=False)

    async def test_active_ended_changed_and_other_account_cannot_resolve(self):
        run = await self.active()
        for student in (101, 102):
            with self.assertRaises(HTTPException):
                await resolve_source(self.db, student, run['id'], ResolveRunSource(**self.body(run).model_dump(), confirmed=True))
        self.assertEqual(self.point.status, 'open')
        ended = await self.service.control(self.db, 101, run['id'], ControlRun(**self.body(run).model_dump(), action='end'))
        with self.assertRaises(HTTPException):
            await resolve_source(self.db, 101, run['id'], ResolveRunSource(**self.body(ended).model_dump(), confirmed=True))

    async def test_resolved_source_and_changed_command_do_not_trigger_new_planning(self):
        preview, _ = await prepare(self.db, 101, self.point.id)
        request_id = self.key()
        run = await self.create(request_id=request_id)
        self.point.status = 'resolved'
        from datetime import datetime, timezone
        self.point.resolved_at = datetime.now(timezone.utc)
        self.session.commit()
        with self.assertRaises(HTTPException):
            await self.create()
        self.assertEqual((await self.service.read(self.db, 101, run['id']))['source']['state'], 'resolved')
        changed = CreateRun(request_id=request_id, course_id=10, goal='中序遍历', scope='binary_tree.inorder',
            scope_confirmed=True, source=preview['source'])
        with self.assertRaises(HTTPException):
            await self.service.create(self.db, 101, changed)
        self.assertEqual(len(self.model.calls), 1)

    async def test_completion_does_not_resolve_modified_card(self):
        run = await self.completed()
        self.point.description = '完成后编辑的新问题'
        self.session.commit()
        with self.assertRaises(HTTPException):
            await resolve_source(self.db, 101, run['id'], ResolveRunSource(**self.body(run).model_dump(), confirmed=True))
        self.assertEqual(self.point.status, 'open')

    async def test_legacy_create_fingerprint_and_idempotency_are_unchanged(self):
        body = CreateRun(request_id=self.key(), course_id=10, goal='中序遍历', scope='binary_tree.inorder', scope_confirmed=True)
        old = body.model_dump(include={'request_id', 'course_id', 'goal', 'scope', 'scope_confirmed', 'minutes'})
        run = await self.service.create(self.db, 101, body)
        command = self.session.get(LearningCommand, (101, body.request_id))
        self.assertEqual(command.payload_hash, digest(dict(run_id=None, kind='create', body=old)))
        self.assertIsNone(run['source'])
        self.assertEqual(await self.service.create(self.db, 101, body), run)
