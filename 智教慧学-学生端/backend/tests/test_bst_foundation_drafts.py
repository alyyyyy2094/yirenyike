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
from app.models.consolidation import ReviewItem, ReviewGradeLog
from app.schemas.practice import ExerciseRecordCreate
from app.services.practice_service import PracticeService
from app.services.mastery_service import MasteryService
from app.services.coverage_service import CoverageService
from test_review_cards import make_db


PACK_PATH = Path(__file__).resolve().parents[2] / 'content' / 'bst-foundation-drafts.json'


class FoundationDraftTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pack = json.loads(PACK_PATH.read_text(encoding='utf-8'))
        self.engine = create_engine('sqlite:///:memory:')
        for model in (Course, KgGraph, Question, ExerciseRecord, StudentKnowledgeMastery,
                      StudentCourseMastery, ReviewItem, ReviewGradeLog):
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

