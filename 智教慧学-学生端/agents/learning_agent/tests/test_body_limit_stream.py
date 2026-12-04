"""BodySizeLimitMiddleware 不能取消后续流式响应。"""
from __future__ import annotations

import unittest

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from starlette.testclient import TestClient

from learning_agent.body_limit import BodySizeLimitMiddleware


def _client() -> TestClient:
    app = FastAPI()

    @app.post("/stream")
    async def stream() -> StreamingResponse:
        async def frames():
            for item in ("a", "b", "c"):
                yield item

        return StreamingResponse(frames(), media_type="text/plain")

    app.add_middleware(BodySizeLimitMiddleware, max_bytes=1024)
    return TestClient(app)


class BodyLimitStreamTests(unittest.TestCase):
    def test_streaming_response_after_buffered_body_is_not_cancelled(self):
        response = _client().post("/stream", content=b"{}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, "abc")

    def test_oversized_body_still_rejected_before_streaming(self):
        response = _client().post("/stream", content=b"x" * 2048)
        self.assertEqual(response.status_code, 413)


if __name__ == "__main__":
    unittest.main()
