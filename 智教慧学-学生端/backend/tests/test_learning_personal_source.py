"""复习项与计划项来源：名字唯一解析、权限、专题边界与不可自动完成的语义。"""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
import unittest
from fastapi import HTTPException
from sqlalchemy import func, select
from app.models import Course, Question, ReviewItem, ReviewGradeLog
from app.models.learning_run import LearningCommand, LearningTopic, LearningRun
from app.models.plan import LearningPlan, PlanItem
from app.schemas.learning_run import ControlRun, CreateRun
from app.services.learning_personal_source import plan_prepare, review_prepare
import test_learning_runs as fixtures


class PersonalSourceTests(unittest.IsolatedAsyncioTestCase):
    key = fixtures.LearningRunTests.key
    body = fixtures.LearningRunTests.body

    def setUp(self):
        fixtures.LearningRunTests.setUp(self)
        self.graph_data['nodes'].append(dict(id='s', name='栈', uid='fixture:stack'))
        self.graph_data['nodes'].append(dict(id='x', name='无专题', uid='fixture:none'))
        ReviewGradeLog.__table__.create(self.engine)
        self.scope = AsyncMock(side_effect=self._scope)
        scope = patch('app.services.learning_personal_source.load_scope', self.scope)
        scope.start(); self.addCleanup(scope.stop)
        self.session.add(LearningTopic(course_id=10, scope='stack.lifo', kg_id=20,
            node_name='栈', node_uid='fixture:stack', revision=1))
        self.session.commit()

    async def _scope(self, db, course_id=None, *, lock=False):
        return self.session.get(Course, course_id), self.graph_data, {
            n['name']: n for n in self.graph_data['nodes'] if n.get('name')}

    asyncSetUp = fixtures.LearningRunTests.asyncSetUp

    def review(self, *, name='中序遍历', target_type='node', question_id=None, stu=101):
        item = ReviewItem(stu_id=stu, target_type=target_type, kg_node_name=name,
            question_id=question_id, due_date=datetime.now(timezone.utc))
        self.session.add(item)
        self.session.commit()
        return item

    def plan(self, *, status='active', item_status='pending', name='中序遍历', kg_id=20, stu=101):
        plan = LearningPlan(stu_id=stu, course_id=10, kg_id=kg_id, week_label='2026-W45', status=status)
        self.session.add(plan)
        self.session.commit()
        item = PlanItem(plan_id=plan.id, kg_node_name=name, current_mastery=0.1, target_mastery=0.7,
            status=item_status)
        self.session.add(item)
        self.session.commit()
        return plan, item

    async def test_review_source_resolves_unique_name_without_grading(self):
        item = self.review()
        draft, binding = await review_prepare(self.db, 101, item.id)
        self.assertEqual(draft['source']['kind'], 'review_item')
        self.assertEqual((draft['course_id'], draft['scope'], draft['node_name']), (10, 'binary_tree.inorder', '中序遍历'))
        self.assertEqual(draft['goal'], '我想学会中序遍历。')
        self.assertTrue(draft['source']['version'].startswith('sha256:'))
        self.assertEqual(binding['target_type'], 'node')
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ReviewGradeLog)), 0)

    async def test_other_students_review_item_is_not_visible(self):
        item = self.review(stu=102)
        with self.assertRaises(HTTPException) as raised:
            await review_prepare(self.db, 101, item.id)
        self.assertEqual(raised.exception.status_code, 404)

    async def test_unknown_name_is_rejected_instead_of_guessed(self):
        item = self.review(name='不存在的知识点')
        with self.assertRaises(HTTPException) as raised:
            await review_prepare(self.db, 101, item.id)
        self.assertEqual(raised.exception.status_code, 422)

    async def test_review_item_outside_reviewed_topics_is_rejected(self):
        item = self.review(name='无专题')
        with self.assertRaises(HTTPException) as raised:
            await review_prepare(self.db, 101, item.id)
        self.assertEqual(raised.exception.status_code, 409)

    async def test_question_review_item_uses_question_node_name(self):
        self.session.add(Question(question_id=901, course_id=10, kg_id=20, kg_node_name='中序遍历',
            kg_node_uid='fixture:node', question_description='题干', question_answer='A',
            question_type='single', question_difficulty=1, is_public=True))
        self.session.commit()
        item = self.review(target_type='question', question_id=901, name=None)
        draft, _ = await review_prepare(self.db, 101, item.id)
        self.assertEqual(draft['node_name'], '中序遍历')
        gone = self.review(target_type='question', question_id=902, name=None)
        with self.assertRaises(HTTPException) as raised:
            await review_prepare(self.db, 101, gone.id)
        self.assertEqual(raised.exception.status_code, 409)

    async def test_plan_item_done_or_superseded_is_rejected(self):
        _, done = self.plan(item_status='done')
        with self.assertRaises(HTTPException) as raised:
            await plan_prepare(self.db, 101, done.id)
        self.assertEqual(raised.exception.status_code, 409)
        _, pending = self.plan(status='superseded')
        with self.assertRaises(HTTPException) as raised:
            await plan_prepare(self.db, 101, pending.id)
        self.assertEqual(raised.exception.status_code, 409)

    async def test_plan_item_graph_change_is_rejected(self):
        _, item = self.plan(kg_id=999)
        with self.assertRaises(HTTPException) as raised:
            await plan_prepare(self.db, 101, item.id)
        self.assertEqual(raised.exception.status_code, 409)

    async def test_create_with_review_source_binds_without_resolve_action(self):
        item = self.review()
        draft, _ = await review_prepare(self.db, 101, item.id)
        run = await self.service.create(self.db, 101, CreateRun(**dict(request_id=self.key(), course_id=10,
            goal=draft['goal'], scope=draft['scope'], scope_confirmed=True, minutes=20, source=draft['source'])))
        self.assertEqual(run['source']['kind'], 'review_item')
        self.assertFalse(run['source']['can_resolve'])
        self.assertEqual(run['source']['node_name'], '中序遍历')
        self.assertEqual(len(self.model.calls), 1)
        confirmed = await self.service.control(self.db, 101, run['id'], ControlRun(
            **self.body(run).model_dump(), action='confirm', decision_id=run['proposal']['decision_id']))
        self.assertEqual(confirmed['status'], 'active')
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ReviewGradeLog)), 0)

    async def test_review_source_change_marks_changed_and_blocks_controls(self):
        item = self.review()
        draft, _ = await review_prepare(self.db, 101, item.id)
        run = await self.service.create(self.db, 101, CreateRun(**dict(request_id=self.key(), course_id=10,
            goal=draft['goal'], scope=draft['scope'], scope_confirmed=True, minutes=20, source=draft['source'])))
        item.kg_node_name = '栈'
        self.session.commit()
        read = await self.service.read(self.db, 101, run['id'])
        self.assertEqual(read['source']['state'], 'changed')
        with self.assertRaises(HTTPException):
            await self.service.control(self.db, 101, run['id'], ControlRun(
                **self.body(run).model_dump(), action='confirm', decision_id=run['proposal']['decision_id']))
        self.assertEqual(len(self.model.calls), 1)

    async def test_plan_source_reports_resolved_after_mastery_writeoff(self):
        plan, item = self.plan()
        draft, _ = await plan_prepare(self.db, 101, item.id)
        run = await self.service.create(self.db, 101, CreateRun(**dict(request_id=self.key(), course_id=10,
            goal=draft['goal'], scope=draft['scope'], scope_confirmed=True, minutes=20, source=draft['source'])))
        self.assertEqual(run['source']['kind'], 'plan_item')
        self.assertFalse(run['source']['can_resolve'])
        item.status, item.done_reason = 'done', 'mastery_reached'
        self.session.commit()
        read = await self.service.read(self.db, 101, run['id'])
        self.assertEqual(read['source']['state'], 'resolved')
        self.assertEqual(self.session.scalar(select(func.count()).select_from(LearningCommand)), 1)

    async def test_create_rejects_source_from_another_course(self):
        item = self.review()
        draft, _ = await review_prepare(self.db, 101, item.id)
        with self.assertRaises(HTTPException) as raised:
            await self.service.create(self.db, 101, CreateRun(**dict(request_id=self.key(), course_id=10,
                goal=draft['goal'], scope='stack.lifo', scope_confirmed=True, minutes=20, source=draft['source'])))
        self.assertEqual(raised.exception.status_code, 409)
        self.assertFalse(self.model.calls)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(LearningRun)), 0)
