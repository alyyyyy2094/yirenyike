"""教材勘误的单资源版本更新、历史保留及活动引用保护。"""
import unittest
from fastapi import HTTPException
from sqlalchemy import select
import test_learning_framework as framework
from app.models.learning_run import LearningResource, LearningRun, LearningActivity
from app.schemas.learning_run import CreateRun, ControlRun
from app.services.stack_resources import install_stack
from tools.archive.review_stack_capacity import OLD, NEW, lesson, review, resources


class StackCapacityReviewTests(unittest.IsolatedAsyncioTestCase):
    setUp = framework.FrameworkTests.setUp
    key = framework.FrameworkTests.key
    body = framework.FrameworkTests.body
    stack = framework.FrameworkTests.stack

    async def asyncSetUp(self):
        await framework.FrameworkTests.asyncSetUp(self)
        run = await self.stack()
        await self.service.control(self.db, 101, run['id'], ControlRun(**self.body(run).model_dump(), action='end'))
        await install_stack(self.db, 10, 'fixture:stack', lesson().replace(NEW, OLD), 500)
        self.original = await resources(self.db, 10)
        self.material = next(r for r in self.original.values() if r['code'] == 'stack-reading-v1')

    async def test_preview_apply_idempotency_and_only_target_changes(self):
        preview = await review(self.db, 10, 'fixture:stack', self.material['version'], lesson())
        self.assertEqual(preview['changes'], [self.material['id']])
        self.assertEqual(await resources(self.db, 10), self.original)
        applied = await review(self.db, 10, 'fixture:stack', self.material['version'], lesson(), True)
        self.assertEqual(applied['result']['changed'], 1)
        self.assertEqual(applied['history_before'], applied['history_after'])
        self.assertIn(NEW, applied['after'][self.material['id']]['content']['body'])
        again = await review(self.db, 10, 'fixture:stack', self.material['version'], lesson(), True)
        self.assertEqual(again['result']['changed'], 0)
        self.assertEqual(again['result']['catalog_version'], applied['result']['catalog_version'])

    async def test_wrong_expected_version_and_extra_text_cannot_apply(self):
        for version, body in (('sha256:other', lesson()), (self.material['version'], lesson() + '\n额外改写')):
            with self.subTest(version=version), self.assertRaises(ValueError):
                await review(self.db, 10, 'fixture:stack', version, body, True)
        self.assertEqual(await resources(self.db, 10), self.original)

    async def test_independent_question_change_is_not_overwritten(self):
        row = (await self.db.execute(select(LearningResource).where(LearningResource.code == 'stack-check-01'))).scalar_one()
        row.title = '独立变化不得覆盖'
        self.session.commit()
        with self.assertRaises(ValueError):
            await review(self.db, 10, 'fixture:stack', self.material['version'], lesson(), True)
        self.assertEqual(row.title, '独立变化不得覆盖')
        self.assertEqual((await resources(self.db, 10))[self.material['id']], self.material)

    async def test_active_reference_blocks_update_and_ended_history_stays_frozen(self):
        run = await self.service.create(self.db, 101, CreateRun(request_id=self.key(), course_id=10,
            goal='独立推演栈的入栈出栈顺序', scope='stack.lifo', scope_confirmed=True, minutes=40))
        # 尚无活动行的待确认提案也冻结旧资料，不能漏掉。
        with self.assertRaises(ValueError):
            await review(self.db, 10, 'fixture:stack', self.material['version'], lesson(), True)
        run = await self.service.control(self.db, 101, run['id'], ControlRun(**self.body(run).model_dump(),
            action='confirm', decision_id=run['proposal']['decision_id']))
        activity = (await self.db.execute(select(LearningActivity).where(LearningActivity.run_id == run['id'])
            .order_by(LearningActivity.position))).scalars().first()
        with self.assertRaises(ValueError):
            await review(self.db, 10, 'fixture:stack', self.material['version'], lesson(), True)
        self.assertEqual(await resources(self.db, 10), self.original)
        await self.service.control(self.db, 101, run['id'], ControlRun(**self.body(run).model_dump(), action='end'))
        await review(self.db, 10, 'fixture:stack', self.material['version'], lesson(), True)
        self.assertEqual(activity.resource_version, self.material['version'])
        with self.assertRaises(HTTPException) as caught:
            await self.service._resource(self.db, self.session.get(LearningRun, run['id']), activity)
        self.assertEqual(caught.exception.status_code, 409)
