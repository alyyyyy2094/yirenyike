"""P4 SM-2 复习自评回流掌握度：只调已存在账本、不动做题次数（answered_count）。"""
import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from app.models.learning import StudentKnowledgeMastery
from app.models.consolidation import ReviewItem, ReviewGradeLog
from app.models.question import Question
from app.schemas.consolidation import ReviewGradeRequest
from app.services.consolidation_service import ReviewService
from test_review_cards import make_db


class ReviewMasteryFeedbackTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        for model in (StudentKnowledgeMastery, ReviewItem, ReviewGradeLog, Question):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = ReviewService()

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def seed_mastery(self, node='栈', degree=4.0, answered=3):
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, course_id=1, kg_node_name=node, kg_degree=degree,
            answered_count=answered, correct_count=answered))
        self.session.commit()

    def seed_review(self, item_id=1, target_type='node', question_id=None, node='栈'):
        self.session.add(ReviewItem(id=item_id, stu_id=1, target_type=target_type,
                                    question_id=question_id, kg_node_name=node))
        self.session.commit()

    async def grade(self, item_id, rating):
        return await self.svc.grade(1, item_id, ReviewGradeRequest(rating=rating), self.db)

    async def test_node_target_ratings_adjust_mastery_and_review_count(self):
        self.seed_mastery(degree=4.0, answered=3)
        self.seed_review(node='栈')
        await self.grade(1, 'good')   # +0.3
        row = self.session.get(StudentKnowledgeMastery, (1, 1, '栈'))
        self.assertEqual(row.kg_degree, 4.3)
        self.assertEqual(row.review_count, 1)
        self.assertEqual(row.answered_count, 3)          # 做题次数不被复习污染
        await self.grade(1, 'hard')   # -0.5
        self.assertEqual(row.kg_degree, 3.8)
        self.assertEqual(row.review_count, 2)
        await self.grade(1, 'forget')  # ×0.8 → 3.04
        self.assertEqual(row.kg_degree, 3.04)
        self.assertEqual(row.review_count, 3)

    async def test_question_target_resolves_node(self):
        self.seed_mastery(node='队列', degree=4.0)
        self.session.add(Question(question_id=5, question_description='q', question_answer='A',
                                  question_type='single_choice', question_difficulty=1,
                                  course_id=1, kg_node_name='队列'))
        self.seed_review(item_id=2, target_type='question', question_id=5, node=None)
        await self.grade(2, 'forget')  # ×0.8 = 3.2（有节点身份才回流）
        self.assertEqual(self.session.get(StudentKnowledgeMastery, (1, 1, '队列')).kg_degree, 3.2)

    async def test_no_mastery_row_is_noop(self):
        self.seed_review(node='从未做过的知识点')
        item = await self.grade(1, 'good')
        self.assertIsNotNone(item)  # 评分本身照常
        self.assertIsNone(self.session.get(StudentKnowledgeMastery, (1, 1, '从未做过的知识点')))
