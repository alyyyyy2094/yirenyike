"""基础题审核包预检：内存SQL与图夹具，不向真实题库或学生写入。"""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.question import Question
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery, StudentCourseMastery
from app.models.plan import LearningPlan, PlanItem
from app.models.consolidation import ReviewItem, ReviewGradeLog
from app.schemas.practice import ExerciseRecordCreate
from app.services.practice_service import PracticeService
from app.services.mastery_service import MasteryService
from app.services.plan_service import PlanService
from app.services.coverage_service import CoverageService
from test_review_cards import make_db


PACK_PATH = Path(__file__).resolve().parents[2] / 'content' / 'bst-foundation-drafts.json'


class FoundationDraftTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pack = json.loads(PACK_PATH.read_text(encoding='utf-8'))
        self.engine = create_engine('sqlite:///:memory:')
        for model in (Course, KgGraph, Question, ExerciseRecord, StudentKnowledgeMastery,
                      StudentCourseMastery, LearningPlan, PlanItem, ReviewItem, ReviewGradeLog):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(Course(course_id=1, course_name='数据结构', kg_id=6))
        self.session.add(KgGraph(id=6, graph_name='审核包隔离图', original_filename='fixture.md'))
        self.session.commit()
        # 仅验证审核包所涉九个节点身份；不是对真实318节点图的替代验收。
        nodes = {item['kg_node_name']: {'id': item['kg_node_uid'], 'uid': item['kg_node_uid'],
                 'name': item['kg_node_name'], 'type': 'KnowledgePoint'} for item in self.pack['items']}
        graph = patch('app.services.mastery_service.MasteryService._fetch_graph_data',
                      AsyncMock(return_value={'nodes': list(nodes.values()), 'edges': []}))
        graph.start()
        self.addCleanup(graph.stop)
        # 当日画像与本预检无关；判分、掌握度、复习入队和计划核销均走真实业务实现。
        daily = patch.object(PracticeService, '_invalidate_daily_profile', AsyncMock())
        daily.start()
        self.addCleanup(daily.stop)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_pack_ingests_at_exact_identities_and_is_drawable_at_every_station(self):
        self.assertIn(self.pack['status'], ('pending_human_review', 'approved_by_user'))
        items = self.pack['items']
        self.assertEqual(len(items), 18)
        self.assertEqual(len({q['draft_id'] for q in items}), 18)
        self.assertEqual(len({q['question_description'] for q in items}), 18)
        self.assertTrue(all(q['source_anchor'] and q['question_explanation'] for q in items))
        svc = PracticeService()
        result = await svc.ingest_questions(self.db, [SimpleNamespace(**q) for q in items], 1)
        self.assertEqual((result['ingested'], result['skipped'], result['warnings']), (18, [], []))
        self.assertEqual((await CoverageService().coverage(1, 1, self.db))['summary'],
                         {'total_nodes': 9, 'uncovered': 0, 'thin': 9, 'covered': 0})
        for name in {q['kg_node_name'] for q in items}:
            seen = []
            for _ in range(2):
                draw = await svc.get_next_question(1, 1, self.db, kg_node_names=[name],
                                                   prefer_easy=True, exclude_question_ids=seen)
                row = self.session.get(Question, draw['question'].question_id)
                self.assertEqual(row.kg_node_name, name)
                self.assertEqual(row.kg_node_uid, next(q['kg_node_uid'] for q in items if q['kg_node_name'] == name))
                seen.append(row.question_id)
            draw = await svc.get_next_question(1, 1, self.db, kg_node_names=[name],
                                               prefer_easy=True, exclude_question_ids=seen)
            self.assertIsNone(draw['question'])
            self.assertEqual(draw['reason_code'], 'session_exhausted')
        self.assertEqual(self.session.query(StudentKnowledgeMastery).count(), 0)

    async def test_draft_answers_score_and_plan_only_completes_after_live_mastery_reaches_target(self):
        svc = PracticeService()
        await svc.ingest_questions(self.db, [SimpleNamespace(**q) for q in self.pack['items']], 1)
        names = list(dict.fromkeys(q['kg_node_name'] for q in self.pack['items']))
        await PlanService().save_generated(1, [{'status': 'ok', 'course_id': 1, 'plan': {
            # 计划原有每科最多五项；技能树九站不冒充第二套计划。
            'plan_items': [{'node': name, 'target_mastery': .7} for name in names[:5]]}}], self.db)
        self.assertEqual(self.session.query(PlanItem).count(), 5)

        async def answer(q, value):
            return await svc.submit_exercise(1, ExerciseRecordCreate(question_id=q.question_id,
                course_id=1, kg_node_name=q.kg_node_name, question_type=q.question_type,
                question_difficulty=q.question_difficulty, do_stu_answer=value), self.db)

        questions = self.session.query(Question).order_by(Question.question_id).all()
        first = questions[0]
        self.assertFalse((await answer(first, 'A')).do_isTrue)  # 首题正确答案B
        plan_item = self.session.query(PlanItem).filter_by(kg_node_name=first.kg_node_name).one()
        # 首题难度 1 → 做对给 4.00（掌握度增强 P1 难度加权）；叠加此前一次做错，
        # 需 7 次做对才把均值推到 0.70 线（旧口径正确=5.0 时只需 3 次）。
        for expected in (.4, .53, .6, .64, .67, .69, .7):
            self.assertTrue((await answer(first, first.question_answer)).do_isTrue)
            latest = await MasteryService().get_mastery_batch(1, 1, [first.kg_node_name], self.db)
            self.assertEqual(latest['masteries'][first.kg_node_name], expected)
            self.assertEqual(plan_item.status, 'done' if expected >= .7 else 'pending')
        for q in questions[1:]:
            self.assertTrue((await answer(q, q.question_answer)).do_isTrue)
        self.assertEqual(self.session.query(PlanItem).filter_by(status='done').count(), 5)
        self.assertTrue(all(row.done_reason == 'mastery_reached' for row in self.session.query(PlanItem)))
        rows = self.session.query(StudentKnowledgeMastery).all()
        self.assertEqual(len(rows), 9)
        self.assertTrue(all(row.kg_id == 6 and row.kg_node_uid for row in rows))
        self.assertEqual(self.session.query(ExerciseRecord).count(), 18)
