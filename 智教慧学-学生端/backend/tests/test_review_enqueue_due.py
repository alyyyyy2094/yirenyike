"""复习新题到期规则回归：新错今天、新对明天；已有答对不动、答错提前今天；事务/非事务一致。"""
import unittest
from datetime import timedelta

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy.orm import Session

from app.models.consolidation import ReviewItem
from app.schemas.consolidation import CardSkipItem, ReviewCardGenerateResponse
from app.services.consolidation_service import ReviewService, _utcnow
from test_review_cards import make_db, make_engine


class ReviewEnqueueDueTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.svc = ReviewService()

    def _fresh(self):
        engine = make_engine()
        session = Session(engine)
        return engine, session, make_db(session)

    @staticmethod
    def _close(engine, session):
        session.close()
        engine.dispose()

    async def test_new_item_wrong_due_today_both_paths(self):
        for transactional in (False, True):
            with self.subTest(transactional=transactional):
                engine, db_session, db = self._fresh()
                try:
                    await self.svc.enqueue(
                        7, db, question_id=101, kg_node_name="栈",
                        wrong=True, transactional=transactional)
                    row = db_session.query(ReviewItem).one()
                    self.assertAlmostEqual((row.due_date - _utcnow()).total_seconds(), 0, delta=5)
                finally:
                    self._close(engine, db_session)

    async def test_new_item_correct_due_tomorrow_both_paths(self):
        for transactional in (False, True):
            with self.subTest(transactional=transactional):
                engine, db_session, db = self._fresh()
                try:
                    await self.svc.enqueue(
                        7, db, question_id=102, kg_node_name="栈",
                        wrong=False, transactional=transactional)
                    row = db_session.query(ReviewItem).one()
                    self.assertAlmostEqual(
                        (row.due_date - _utcnow()).total_seconds(),
                        timedelta(days=1).total_seconds(), delta=5,
                    )
                finally:
                    self._close(engine, db_session)

    async def test_existing_item_correct_keeps_due_both_paths(self):
        original_due = _utcnow() + timedelta(days=6)
        for transactional in (False, True):
            with self.subTest(transactional=transactional):
                engine, db_session, db = self._fresh()
                try:
                    db_session.add(ReviewItem(
                        stu_id=7, target_type="question", question_id=201,
                        kg_node_name="栈", due_date=original_due))
                    db_session.commit()
                    await self.svc.enqueue(
                        7, db, question_id=201, kg_node_name="栈",
                        wrong=False, transactional=transactional)
                    rows = db_session.query(ReviewItem).all()
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0].due_date, original_due)
                finally:
                    self._close(engine, db_session)

    async def test_existing_item_wrong_advances_to_today_both_paths(self):
        original_due = _utcnow() + timedelta(days=6)
        for transactional in (False, True):
            with self.subTest(transactional=transactional):
                engine, db_session, db = self._fresh()
                try:
                    db_session.add(ReviewItem(
                        stu_id=7, target_type="question", question_id=301,
                        kg_node_name="栈", due_date=original_due))
                    db_session.commit()
                    await self.svc.enqueue(
                        7, db, question_id=301, kg_node_name="栈",
                        wrong=True, transactional=transactional)
                    rows = db_session.query(ReviewItem).all()
                    self.assertEqual(len(rows), 1)
                    self.assertAlmostEqual((rows[0].due_date - _utcnow()).total_seconds(), 0, delta=5)
                finally:
                    self._close(engine, db_session)


class CardSkipReasonSchemaTests(unittest.TestCase):
    def test_ambiguous_or_missing_node_accepted(self):
        skip = CardSkipItem(kg_node_name="未知节点", reason="ambiguous_or_missing_node")
        self.assertEqual(skip.reason, "ambiguous_or_missing_node")
        response = ReviewCardGenerateResponse.model_validate({
            "created": [],
            "skipped": [{"kg_node_name": "未知节点", "reason": "ambiguous_or_missing_node"}],
            "omitted": 0,
        })
        self.assertEqual(response.skipped[0].reason, "ambiguous_or_missing_node")


if __name__ == "__main__":
    unittest.main()
