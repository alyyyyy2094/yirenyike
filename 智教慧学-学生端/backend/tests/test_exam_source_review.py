import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
import test_mastery_batch
import httpx
from fastapi import HTTPException
from app.main import app
from app.api import exam_gateway
from app.services import ai_client
from app.services.exam_source_review import requires_source_review
import test_exam


class SourceReviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_graph_questions_not_written_even_with_answers(self):
        fixture=test_exam.IngestTests()
        await fixture.asyncSetUp()
        try:
            paper=fixture.seed_paper()
            question=fixture.session.get(test_exam.ExamQuestion,12)
            question.content='求遍历【图1：A-B，自动转录】'
            fixture.session.commit()
            result=await fixture.service.ingest_paper_questions(paper,fixture.session.get(test_exam.Course,9),{},fixture.db)
            self.assertEqual(result['skipped_source_review'],1)
            self.assertEqual(result['ingested'],1)
        finally:await fixture.asyncTearDown()

    async def test_source_requires_authentication(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            self.assertIn((await client.get('/api/exam/papers/1/source')).status_code,(401,403))

    async def test_source_file_restricted_to_upload_root(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as other:
            inside=Path(root)/'paper.pdf';inside.write_bytes(b'%PDF-test')
            outside=Path(other)/'private.txt';outside.write_text('outside')
            service=SimpleNamespace(get_paper=AsyncMock(return_value=SimpleNamespace(file_path=str(inside),original_filename='paper.pdf')))
            with patch.object(exam_gateway,'EXAM_UPLOAD_DIR',root),patch.object(exam_gateway,'ExamService',return_value=service):
                result=await exam_gateway.get_paper_source(1,{'id':1},object())
                self.assertEqual(Path(result.path),inside)
                service.get_paper.return_value.file_path=str(outside)
                with self.assertRaises(HTTPException) as context:
                    await exam_gateway.get_paper_source(1,{'id':1},object())
                self.assertEqual(context.exception.status_code,404)
                service.get_paper.return_value.file_path=str(Path(root)/'missing.pdf')
                with self.assertRaises(HTTPException):
                    await exam_gateway.get_paper_source(1,{'id':1},object())
                private=Path(root)/'private.env';private.write_text('private')
                service.get_paper.return_value.file_path=str(private)
                with self.assertRaises(HTTPException):
                    await exam_gateway.get_paper_source(1,{'id':1},object())
                service.get_paper.return_value=None
                with self.assertRaises(HTTPException):
                    await exam_gateway.get_paper_source(1,{'id':1},object())

    def test_matrix_text_not_confused_with_unverified_graph_caption(self):
        self.assertFalse(requires_source_review('图G邻接矩阵：|∞|7|∞|'))
        self.assertTrue(requires_source_review('【图2：V7→V5】'))

    def test_formula_and_option_review_markers_block_ingestion(self):
        self.assertTrue(requires_source_review('【原题内容冲突，需原图核验】8个字母但有9项'))
        self.assertTrue(requires_source_review('【原题分值冲突，需原图核验】'))
        self.assertTrue(requires_source_review('【字符图需原图核验】'))
        self.assertTrue(requires_source_review('【公式需原图核验】n²'))
        self.assertTrue(requires_source_review('复杂度为？', '["A. n²【待核对】"]'))
        self.assertTrue(requires_source_review('求如下图遍历'))
        self.assertFalse(requires_source_review('由邻接矩阵求图G的最短路径'))
        self.assertTrue(requires_source_review('n²【扫描原卷自动转录：请核验】'))
        self.assertFalse(requires_source_review('人工文本卷的时间复杂度为O(n²)'))
        self.assertFalse(requires_source_review('求时间复杂度。【扫描原卷自动转录：请核验】'))

    async def test_formula_question_is_not_written_even_with_generated_answer(self):
        fixture=test_exam.IngestTests()
        await fixture.asyncSetUp()
        try:
            paper=fixture.seed_paper(with_answers=False)
            question=fixture.session.get(test_exam.ExamQuestion,12)
            question.content='【公式需原图核验】O(n² log₂ n)'
            fixture.session.commit()
            result=await fixture.service.ingest_paper_questions(paper,fixture.session.get(test_exam.Course,9),{'2':'答案'},fixture.db)
            self.assertEqual(result['skipped_source_review'],1)
            self.assertEqual(result['ingested'],0)
            self.assertEqual(await fixture.service.count_ingested(1,fixture.db),0)
        finally:await fixture.asyncTearDown()

    async def test_review_only_paper_never_calls_answer_generator(self):
        question=SimpleNamespace(question_no='1',question_type='fill_blank',content='【公式需原图核验】n²',options=None,kg_node_name='复杂度',answer=None)
        service=SimpleNamespace(get_paper=AsyncMock(return_value=SimpleNamespace(id=1,status='completed',kg_graph_id=12)),
            get_course_by_graph=AsyncMock(return_value=object()),list_questions=AsyncMock(return_value=[question]),
            ingest_paper_questions=AsyncMock(return_value={'ingested':0,'skipped_source_review':1}),count_ingested=AsyncMock(return_value=0))
        with patch.object(exam_gateway,'ExamService',return_value=service),patch.object(ai_client.httpx,'AsyncClient') as client:
            result=await exam_gateway.ingest_paper(1,{'id':1},object())
            client.assert_not_called()
            self.assertEqual(result['skipped_source_review'],1)

    async def test_answer_preview_skips_source_review_even_when_answer_exists(self):
        for answer in (None,'旧答案'):
            with self.subTest(answer=answer):
                question=SimpleNamespace(question_no='1',question_type='fill_blank',content='【公式需原图核验】n²',options=None,kg_node_name='复杂度',answer=answer)
                service=SimpleNamespace(get_paper=AsyncMock(return_value=SimpleNamespace(id=1,status='pending_confirm')),
                                        list_questions=AsyncMock(return_value=[question]),store_answers=AsyncMock())
                with patch.object(exam_gateway,'ExamService',return_value=service),patch.object(exam_gateway,'_generate_answers',new_callable=AsyncMock) as generate:
                    result=await exam_gateway.preview_paper_answers(1,{'id':1},object())
                    generate.assert_not_called()
                    service.store_answers.assert_not_called()
                    self.assertEqual(result.verified,0)
                    self.assertEqual(result.items,[])
