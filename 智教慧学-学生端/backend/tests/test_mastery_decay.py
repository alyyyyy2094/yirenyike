"""掌握度时间衰减（P2）回归：纯函数 + 写入/读取路径。

口径（决策记录 2026-10-15）：R = 0.5**(Δt_days/HL)，HL=30、地板 F=1.5；
decayed = degree(≤F) 否则 F+(degree−F)*R；无锚点不衰减。
"""
import unittest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.learning import StudentKnowledgeMastery
from app.services.mastery_service import MasteryService, _apply_decay, _utcnow
from test_review_cards import make_db


class DecayFuncTests(unittest.TestCase):
    def test_no_anchor_no_decay(self):
        self.assertEqual(_apply_decay(5.0, None, _utcnow()), 5.0)

    def test_zero_elapsed_unchanged(self):
        now = datetime(2026, 10, 15, 12, 0, 0)
        self.assertEqual(_apply_decay(5.0, now, now), 5.0)

    def test_half_life_halves_the_gap_to_floor(self):
        now = datetime(2026, 10, 15, 12, 0, 0)
        last = now - timedelta(days=30)  # HL=30 → R=0.5
        self.assertAlmostEqual(_apply_decay(5.0, last, now), 3.25, places=3)  # 1.5+(5-1.5)*0.5

    def test_at_or_below_floor_never_raised(self):
        now = datetime(2026, 10, 15, 12, 0, 0)
        last = now - timedelta(days=3650)
        self.assertEqual(_apply_decay(1.0, last, now), 1.0)
        self.assertEqual(_apply_decay(1.5, last, now), 1.5)

    def test_asymptote_approaches_floor_not_zero(self):
        now = datetime(2026, 10, 15, 12, 0, 0)
        value = _apply_decay(5.0, now - timedelta(days=180), now)  # 1.5+3.5*0.5**6 ≈ 1.5547
        self.assertGreater(value, 1.5)
        self.assertLess(value, 1.65)
        # 极长时间后趋近地板且绝不低于地板（不归零）
        self.assertGreaterEqual(_apply_decay(5.0, now - timedelta(days=3650), now), 1.5)


class DecayPathTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        StudentKnowledgeMastery.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.service = MasteryService()
        self.service.sync_course_mastery = AsyncMock()

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def seed(self, degree=5, days_ago=30, answered_count=1):
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, course_id=1, kg_node_name='栈', kg_id=7, kg_node_uid='u1',
            kg_degree=degree, answered_count=answered_count, correct_count=1,
            last_answered_at=_utcnow() - timedelta(days=days_ago)))
        self.session.commit()

    async def test_write_decays_old_value_before_weighting(self):
        self.seed(degree=5, days_ago=30)
        await self.service.update_knowledge_mastery(
            1, 1, '栈', 'true_false', None, True, self.db, kg_id=7, kg_node_uid='u1', difficulty=5)
        row = self.session.get(StudentKnowledgeMastery, (1, 1, '栈'))
        # base = 1.5+(5-1.5)*0.5 = 3.25；new = (3.25*1 + 5)/2 = 4.125 → 4.12
        self.assertEqual(row.kg_degree, 4.12)
        self.assertEqual(row.answered_count, 2)
        self.assertGreater(row.last_answered_at, _utcnow() - timedelta(minutes=1))

    async def test_fresh_answer_no_decay_matches_old_formula(self):
        self.seed(degree=4.0, days_ago=0)
        await self.service.update_knowledge_mastery(
            1, 1, '栈', 'true_false', None, True, self.db, kg_id=7, kg_node_uid='u1', difficulty=5)
        row = self.session.get(StudentKnowledgeMastery, (1, 1, '栈'))
        self.assertEqual(row.kg_degree, round((4.0 * 1 + 5.0) / 2, 2))  # 4.5

    async def test_batch_read_shows_decayed_value(self):
        self.seed(degree=5, days_ago=30, answered_count=4)
        data = await self.service.get_mastery_batch(1, 1, ['栈'], self.db)
        self.assertEqual(data['masteries']['栈'], round(3.25 / 5, 2))  # 0.65
        self.assertEqual(data['node_states']['栈']['answered_count'], 4)

    async def test_batch_read_applies_confidence_cap(self):
        self.seed(degree=5, days_ago=0, answered_count=1)
        data = await self.service.get_mastery_batch(1, 1, ['栈'], self.db)
        self.assertEqual(data['masteries']['栈'], 0.5)  # 1 次作答封顶 2.5/5
        self.assertEqual(data['node_states']['栈']['confidence'], 'low')

    async def test_no_anchor_row_not_decayed(self):
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, course_id=1, kg_node_name='队列', kg_id=7,
            kg_degree=5, answered_count=4, correct_count=4, last_answered_at=None))
        self.session.commit()
        data = await self.service.get_mastery_batch(1, 1, ['队列'], self.db)
        self.assertEqual(data['masteries']['队列'], 1.0)
