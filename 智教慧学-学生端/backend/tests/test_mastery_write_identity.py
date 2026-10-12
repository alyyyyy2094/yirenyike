"""掌握度写入身份回归：真实内存SQL，拒绝冲突保留历史，不调用图或模型。"""
import unittest
from unittest.mock import AsyncMock
import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models.learning import StudentKnowledgeMastery
from app.services.mastery_service import MasteryService
from test_review_cards import make_db


class MasteryWriteIdentityTests(unittest.IsolatedAsyncioTestCase):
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

    def seed(self, graph=7, uid='old-uid'):
        row = StudentKnowledgeMastery(stu_id=1, course_id=1, kg_node_name='栈', kg_id=graph,
            kg_node_uid=uid, kg_degree=5, answered_count=1, correct_count=1)
        self.session.add(row)
        self.session.commit()
        return row

    async def write(self, graph, uid):
        await self.service.update_knowledge_mastery(1, 1, '栈', 'single_choice', None, False,
            self.db, kg_id=graph, kg_node_uid=uid)

    async def test_other_graph_rejected_without_relabelling_history(self):
        row = self.seed()
        with self.assertRaisesRegex(ValueError, 'mastery_identity_conflict'):
            await self.write(8, 'new-uid')
        self.assertEqual((row.kg_id,row.kg_node_uid,row.kg_degree,row.answered_count,row.correct_count),
                         (7,'old-uid',5,1,1))
        self.db.flush.assert_not_awaited()
        self.db.commit.assert_not_awaited()
        self.service.sync_course_mastery.assert_not_awaited()

    async def test_same_graph_rebuilt_uid_rejected(self):
        row = self.seed()
        with self.assertRaisesRegex(ValueError, 'mastery_identity_conflict'):
            await self.write(7, 'new-uid')
        self.session.expire_all()
        self.assertEqual((row.kg_node_uid,row.kg_degree,row.answered_count),('old-uid',5,1))
        self.db.commit.assert_not_awaited()

    async def test_unknown_graph_not_promoted_or_downgraded(self):
        row = self.seed(graph=None)
        with self.assertRaisesRegex(ValueError, 'mastery_identity_conflict'):
            await self.write(7, 'old-uid')
        row.kg_id = 7
        self.session.commit()
        with self.assertRaisesRegex(ValueError, 'mastery_identity_conflict'):
            await self.write(None, 'old-uid')
        self.assertEqual((row.kg_id,row.kg_degree,row.answered_count),(7,5,1))

    async def test_same_graph_missing_uid_compatible_and_dual_writes(self):
        row = self.seed(uid=None)
        await self.write(7, 'known-uid')
        self.assertEqual((row.kg_node_uid,row.kg_degree,row.answered_count,row.correct_count),
                         ('known-uid',2.5,2,1))
        await self.write(7, None)
        self.assertEqual((row.kg_node_uid,row.answered_count),('known-uid',3))

    async def test_same_identity_and_unbound_history_still_aggregate(self):
        row = self.seed(graph=None, uid=None)
        await self.write(None, None)
        self.assertEqual((row.kg_id,row.kg_node_uid,row.kg_degree,row.answered_count),(None,None,2.5,2))
