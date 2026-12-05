"""P3 过程信号：做题记录标注"是否用了提示/讲解"——仅标注，不改掌握度。"""
import unittest
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.question import Question
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery, StudentCourseMastery
from app.models.consolidation import ReviewItem, ReviewGradeLog
from app.schemas.practice import ExerciseRecordCreate
from app.services.practice_service import PracticeService
from test_review_cards import make_db


class AssistedAnnotationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        for model in (KgGraph, Course, Question, ExerciseRecord, StudentKnowledgeMastery,
                      StudentCourseMastery, ReviewItem, ReviewGradeLog):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(KgGraph(id=6, graph_name='g', original_filename='x'))
        self.session.add(Course(course_id=1, course_name='数据结构', kg_id=6))
        self.session.add(Question(question_id=1, question_description='栈后进先出？',
                                  question_answer='true', question_type='true_false',
                                  question_difficulty=1, course_id=1, kg_id=6,
                                  kg_node_name='栈', kg_node_uid='u1'))
        self.session.commit()
        graph = patch('app.services.mastery_service.MasteryService._fetch_graph_data',
                      AsyncMock(return_value={'nodes': [{'name': '栈', 'uid': 'u1', 'type': 'KnowledgePoint'}],
                                              'edges': []}))
        graph.start()
        self.addCleanup(graph.stop)
        daily = patch.object(PracticeService, '_invalidate_daily_profile', AsyncMock())
        daily.start()
        self.addCleanup(daily.stop)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def payload(self, **kw):
        base = dict(question_id=1, course_id=1, kg_node_name='栈', question_type='true_false',
                    question_difficulty=1, do_stu_answer='true')
        base.update(kw)
        return ExerciseRecordCreate(**base)

    async def test_hint_and_lecture_mark_assisted_without_affecting_mastery(self):
        await PracticeService().submit_exercise(
            1, self.payload(hint_level=2, used_lecture=True), self.db)
        record = self.session.query(ExerciseRecord).one()
        self.assertTrue(record.assisted)
        self.assertEqual(record.kg_node_uid, 'u1')
        mastery = self.session.get(StudentKnowledgeMastery, (1, 1, '栈'))
        self.assertEqual(mastery.kg_degree, 4.0)  # 难度1 做对=4.0；辅助对不减分（仅标注）

    async def test_without_hints_assisted_false(self):
        await PracticeService().submit_exercise(1, self.payload(), self.db)
        self.assertFalse(self.session.query(ExerciseRecord).one().assisted)
        # 重做且不带提示 → 仍为 false（assisted 反映本次作答）
        await PracticeService().submit_exercise(1, self.payload(), self.db)
        self.assertFalse(self.session.query(ExerciseRecord).one().assisted)

    async def test_lecture_only_also_marks_assisted(self):
        await PracticeService().submit_exercise(
            1, self.payload(used_lecture=True), self.db)
        self.assertTrue(self.session.query(ExerciseRecord).one().assisted)
