"""统一 AI 服务客户端：URL、服务令牌、超时、错误映射与 SSE 状态检查。"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from app.core.account_scope import service_headers
from app.core.config import settings

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def headers(student_id: int | None = None) -> dict[str, str]:
    values = dict(service_headers())
    if student_id is not None:
        values["X-Student-ID"] = str(student_id)
    return values


def _url(path: str) -> str:
    return f"{settings.AI_SERVICE_URL}{path}"


def error_detail(response: httpx.Response) -> str:
    payload = None
    try:
        payload = response.json()
    except (AttributeError, ValueError):
        pass
    if isinstance(payload, dict) and payload.get("detail") is not None:
        return str(payload["detail"])
    return getattr(response, "text", "")


def raise_for_status(response: httpx.Response) -> None:
    status = getattr(response, "status_code", 200)
    if status >= 400:
        raise HTTPException(status_code=status, detail=error_detail(response))


async def request(
    method: str,
    path: str,
    *,
    student_id: int | None = None,
    timeout: float = 60.0,
    params: dict | None = None,
    json: dict | None = None,
    content: bytes | None = None,
    data: dict | None = None,
    files: list | None = None,
    headers_extra: dict[str, str] | None = None,
) -> httpx.Response:
    values = headers(student_id)
    if headers_extra:
        values.update(headers_extra)
    kwargs = {"headers": values, "params": params, "json": json,
              "content": content, "data": data, "files": files}
    async with httpx.AsyncClient(trust_env=False, timeout=timeout) as client:
        if method.upper() == "GET":
            response = await client.get(_url(path), **kwargs)
        elif method.upper() == "POST":
            response = await client.post(_url(path), **kwargs)
        elif method.upper() == "DELETE":
            response = await client.delete(_url(path), **kwargs)
        else:
            response = await client.request(method, _url(path), **kwargs)
    raise_for_status(response)
    return response


async def get_json(path: str, *, student_id: int | None = None, timeout: float = 60.0,
                   params: dict | None = None) -> dict:
    response = await request("GET", path, student_id=student_id, timeout=timeout, params=params)
    return response.json()


async def post_json(path: str, payload: dict, *, student_id: int | None = None,
                    timeout: float = 60.0, params: dict | None = None) -> dict:
    response = await request("POST", path, student_id=student_id, timeout=timeout,
                             params=params, json=payload)
    return response.json()


async def delete_json(path: str, payload: dict, *, student_id: int | None = None,
                      timeout: float = 60.0) -> dict:
    response = await request("DELETE", path, student_id=student_id, timeout=timeout, json=payload)
    return response.json()


@asynccontextmanager
async def stream(
    method: str,
    path: str,
    *,
    student_id: int | None = None,
    timeout: float = 120.0,
    json: dict | None = None,
    params: dict | None = None,
    headers_extra: dict[str, str] | None = None,
) -> AsyncIterator[httpx.Response]:
    values = headers(student_id)
    if headers_extra:
        values.update(headers_extra)
    async with httpx.AsyncClient(trust_env=False, timeout=timeout) as client:
        async with client.stream(method, _url(path), headers=values, json=json, params=params) as response:
            raise_for_status(response)
            yield response


async def stream_sse(
    method: str,
    path: str,
    *,
    student_id: int | None = None,
    timeout: float = 120.0,
    body: dict | None = None,
    error_message: str = "AI 服务暂不可用，请稍后重试",
) -> AsyncIterator[bytes]:
    """透传上游 SSE；非 2xx 时输出标准 error 帧并以 DONE 收尾。"""
    try:
        async with stream(method, path, student_id=student_id, timeout=timeout, json=body) as response:
            async for chunk in response.aiter_bytes():
                yield chunk
    except httpx.RemoteProtocolError:
        return
    except (HTTPException, httpx.HTTPError):
        message = error_message
        yield f'data: {json.dumps({"error": message}, ensure_ascii=False)}\n\n'.encode()
        yield b"data: [DONE]\n\n"


def sse_response(source: AsyncIterator[bytes]) -> StreamingResponse:
    return StreamingResponse(source, media_type="text/event-stream", headers=SSE_HEADERS)
