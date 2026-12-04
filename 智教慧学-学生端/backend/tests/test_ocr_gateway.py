"""OCR 网关的限制、页码和错误透传专项（不调用真实 OCR）。"""

import io
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException
from starlette.datastructures import UploadFile
from app.api.ocr_gateway import create_ocr_task, get_ocr_limits, _check_response
from app.core.config import settings


class OcrGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def test_limits_reflect_configuration(self):
        with patch.object(settings, "DOCUMENT_UPLOAD_MAX_MB", 321):
            self.assertEqual((await get_ocr_limits())["max_file_mb"], 321)

    async def test_invalid_range_rejected_before_upstream(self):
        with self.assertRaises(HTTPException) as ctx:
            await create_ocr_task([], start_page_id=3, end_page_id=2)
        self.assertEqual(ctx.exception.status_code, 422)

    async def test_oversize_rejected_without_reading_full_file(self):
        file = UploadFile(io.BytesIO(b"test"), filename="a.pdf", size=201 * 1024 * 1024)
        with patch.object(settings, "DOCUMENT_UPLOAD_MAX_MB", 200):
            with self.assertRaises(HTTPException) as ctx:
                await create_ocr_task([file], start_page_id=0, end_page_id=-1)
        self.assertEqual(ctx.exception.status_code, 413)
        await file.close()

    async def test_upstream_validation_message_is_preserved(self):
        with self.assertRaises(HTTPException) as ctx:
            _check_response(httpx.Response(400, json={"detail": "PDF 已加密"}))
        self.assertEqual(ctx.exception.detail, "PDF 已加密")

    async def test_upload_forwards_real_form_fields_and_file_stream(self):
        calls = []
        async def respond(request):
            body = await request.aread()
            self.assertIn(b'name="lang"\r\n\r\nch', body)
            self.assertIn(b'name="end_page_id"\r\n\r\n-1', body)
            self.assertIn(b'OCR file content', body)
            calls.append(request.url.path)
            return httpx.Response(202, json={"task_id": "test-task"})
        client_class = httpx.AsyncClient
        def fake_client(**kwargs):
            return client_class(transport=httpx.MockTransport(respond))
        file = UploadFile(io.BytesIO(b"OCR file content"), filename="a.pdf")
        with patch('app.services.account_access.remember_task', AsyncMock()), patch('app.services.ai_client.httpx.AsyncClient', fake_client):
            result = await create_ocr_task([file], lang="ch", formula_enable=True, table_enable=True, start_page_id=0, end_page_id=-1)
        self.assertEqual(result["task_id"], "test-task")
        self.assertEqual(calls, ["/ocr/tasks"])
        await file.close()
