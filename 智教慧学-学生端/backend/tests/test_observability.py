# -*- coding: utf-8 -*-
"""请求号、访问日志与进程内基础指标。"""
from __future__ import annotations

import unittest

import httpx
from fastapi import FastAPI

from app.core.account_scope import service_headers
from app.core.config import settings
from app.core.observability import (
    REQUEST_ID_HEADER, TRACEPARENT_HEADER, RequestContextMiddleware,
    get_request_id, get_trace_context, reset_metrics,
)
from app.main import app

GENERATED_REQUEST_ID = r"^[0-9a-f]{32}$"


class ObservabilityMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        reset_metrics()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        reset_metrics()

    async def test_health_generates_request_id_header(self):
        response = await self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.headers[REQUEST_ID_HEADER], GENERATED_REQUEST_ID)

    async def test_valid_request_id_is_inherited(self):
        response = await self.client.get(
            "/health", headers={REQUEST_ID_HEADER: "trace-abc.123:1"},
        )
        self.assertEqual(response.headers[REQUEST_ID_HEADER], "trace-abc.123:1")

    async def test_invalid_request_id_is_replaced(self):
        response = await self.client.get(
            "/health", headers={REQUEST_ID_HEADER: "bad id with spaces"},
        )
        self.assertNotEqual(response.headers[REQUEST_ID_HEADER], "bad id with spaces")
        self.assertRegex(response.headers[REQUEST_ID_HEADER], GENERATED_REQUEST_ID)

    async def test_traceparent_inherits_trace_id_and_generates_span(self):
        incoming = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
        response = await self.client.get(
            "/health", headers={TRACEPARENT_HEADER: incoming},
        )
        self.assertEqual(
            response.headers[TRACEPARENT_HEADER].split("-")[1],
            "4bf92f3577b34da6a3ce929d0e0e4736",
        )
        self.assertNotEqual(
            response.headers[TRACEPARENT_HEADER].split("-")[2],
            "00f067aa0ba902b7",
        )
        self.assertRegex(
            response.headers[TRACEPARENT_HEADER],
            r"^00-[0-9a-f]{32}-[0-9a-f]{16}-01$",
        )

    async def test_invalid_traceparent_is_replaced(self):
        response = await self.client.get(
            "/health", headers={TRACEPARENT_HEADER: "00-xyz-invalid"},
        )
        self.assertRegex(
            response.headers[TRACEPARENT_HEADER],
            r"^00-[0-9a-f]{32}-[0-9a-f]{16}-01$",
        )
        self.assertNotIn("xyz", response.headers[TRACEPARENT_HEADER])

    async def test_metrics_requires_service_token_and_reports_requests(self):
        await self.client.get("/health")

        unauthorized = await self.client.get("/metrics")
        self.assertEqual(unauthorized.status_code, 401, unauthorized.text)

        response = await self.client.get(
            "/metrics", headers={"X-Service-Token": settings.SERVICE_TOKEN},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("backend_requests_total", response.text)
        self.assertIn('route="/health"', response.text)
        self.assertIn("backend_request_duration_ms_bucket", response.text)


class RequestContextPropagationTests(unittest.IsolatedAsyncioTestCase):
    async def test_service_headers_reuse_current_request_id(self):
        test_app = FastAPI()
        test_app.add_middleware(RequestContextMiddleware)

        @test_app.get("/echo")
        async def echo():
            trace_id, span_id = get_trace_context()
            return {
                "request_id": get_request_id(),
                "trace_id": trace_id,
                "span_id": span_id,
                "headers": service_headers(),
            }

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=test_app), base_url="http://test",
        ) as client:
            response = await client.get(
                "/echo", headers={
                    REQUEST_ID_HEADER: "unit-test-request-1",
                    TRACEPARENT_HEADER: "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["request_id"], "unit-test-request-1")
        self.assertEqual(body["headers"][REQUEST_ID_HEADER], "unit-test-request-1")
        self.assertEqual(
            body["headers"][TRACEPARENT_HEADER],
            f"00-{body['trace_id']}-{body['span_id']}-01",
        )
        self.assertEqual(response.headers[REQUEST_ID_HEADER], "unit-test-request-1")
        self.assertEqual(
            response.headers[TRACEPARENT_HEADER],
            f"00-{body['trace_id']}-{body['span_id']}-01",
        )


if __name__ == "__main__":
    unittest.main()
