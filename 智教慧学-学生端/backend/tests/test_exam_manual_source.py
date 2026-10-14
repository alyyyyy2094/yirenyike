"""题面人工核验的真实内存SQL及接口边界，不读取用户试卷。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_exam
import httpx
from fastapi import HTTPException
from app.main import app
from app.api import exam_gateway as gateway
from app.schemas.exam import QuestionSourceReviewRequest
from app.services.exam_source_review import source_fingerprint, source_reviewed, question_requires_review


class ManualSourceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = test_exam.IngestTests()
        await self.fixture.asyncSetUp()
        self.paper = self.fixture.seed_paper()
        self.question = self.fixture.session.get(test_exam.ExamQuestion, 12)
        self.service = self.fixture.service

    async def asyncTearDown(self):
        await self.fixture.asyncTearDown()

    def draft(self, **values):
        payload = dict(content=self.question.content, options=[], question_type='Q_A',
                       expected_fingerprint=source_fingerprint(self.question), reviewed=False)
        payload.update(values)
        return QuestionSourceReviewRequest(**payload)

    async def save(self, draft):
        with patch.object(gateway, 'ExamService', return_value=self.service), patch.object(gateway, 'get_paper_source', new_callable=AsyncMock):
            return await gateway.review_question_source(self.question.id, draft, {'id': 7}, self.fixture.db)

    async def test_edit_invalidates_old_answer_link_and_review(self):
        self.question.source_review_hash = source_fingerprint(self.question)
        self.fixture.session.commit()
        result = await self.save(self.draft(content='人工校对后的完整题干', reviewed=True))
        self.assertTrue(result['source_reviewed'])
        self.assertIsNone(self.question.answer)
        self.assertIsNone(self.question.kg_node_name)
        self.assertFalse(self.question.confirmed)
        self.assertEqual(self.question.source_reviewed_by, 7)
        self.question.content += '再次变化'
        self.assertFalse(source_reviewed(self.question))
        self.assertTrue(question_requires_review(self.question))

    async def test_removing_warning_without_attestation_stays_blocked(self):
        self.question.content = '【公式需原图核验】求n²。'
        self.fixture.session.commit()
        await self.save(self.draft(content='求n³。', reviewed=False))
        self.assertTrue(question_requires_review(self.question))
        self.assertFalse(source_reviewed(self.question))

    async def test_stale_editor_and_ingested_paper_cannot_overwrite(self):
        old = self.draft(content='新题干')
        self.question.content += '另一编辑已保存'
        self.fixture.session.commit()
        with self.assertRaises(HTTPException) as error:
            await self.save(old)
        self.assertEqual(error.exception.status_code, 409)
        with patch.object(self.service, 'count_ingested', return_value=1):
            with self.assertRaises(HTTPException) as error:
                await self.save(self.draft())
            self.assertEqual(error.exception.status_code, 409)

    async def test_placeholders_cannot_be_acknowledged_and_missing_source_blocks(self):
        with self.assertRaises(HTTPException) as error:
            await self.save(self.draft(content='【图1：需原图核验】', reviewed=True))
        self.assertEqual(error.exception.status_code, 422)
        with patch.object(gateway, 'ExamService', return_value=self.service), patch.object(gateway, 'get_paper_source', side_effect=HTTPException(404)):
            with self.assertRaises(HTTPException) as error:
                await gateway.review_question_source(self.question.id, self.draft(reviewed=True), {'id': 7}, self.fixture.db)
            self.assertEqual(error.exception.status_code, 404)

    async def test_human_review_releases_guard_and_explicit_uncheck_revokes_it(self):
        self.question.content = '求如下图的遍历。顶点A、B，唯一有向边A到B。'
        self.fixture.session.commit()
        self.assertTrue(question_requires_review(self.question))
        await self.save(self.draft(reviewed=True))
        self.assertFalse(question_requires_review(self.question))
        await self.save(self.draft(reviewed=False))
        self.assertTrue(question_requires_review(self.question))

    async def test_review_authentication(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await client.put('/api/exam/questions/1/source-review', json=self.draft().model_dump())
            self.assertIn(response.status_code, (401, 403))

    async def test_manual_link_rejects_names_outside_bound_graph(self):
        graph = SimpleNamespace(get_graph_by_id=AsyncMock(return_value=SimpleNamespace(graph_name='bound')))
        before = self.question.kg_node_name
        with patch.object(gateway, 'ExamService', return_value=self.service), patch.object(gateway, 'KgGraphService', return_value=graph), patch.object(gateway, '_ai_get', return_value={'results': []}):
            with self.assertRaises(HTTPException) as error:
                await gateway.relink_question(self.question.id, gateway.QuestionRelinkRequest(kg_node_name='伪造节点'), {'id': 7}, self.fixture.db)
            self.assertEqual(error.exception.status_code, 422)
        self.assertEqual(self.question.kg_node_name, before)
