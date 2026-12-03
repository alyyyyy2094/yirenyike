"""统一的 AI 服务客户端：URL、服务令牌、超时和错误映射只维护一处。"""
from __future__ import annotations

import httpx
from fastapi import HTTPException

from app.core.config import settings


def ai_headers(student_id: int | None = None) -> dict[str, str]:
    """backend→ai 服务头；student_id 只由服务端身份传入。"""
    from app.core.account_scope import service_headers
    headers = service_headers()
    if student_id is not None:
        headers['X-Student-ID'] = str(student_id)
    return headers


def _error_detail(response: httpx.Response) -> str:
    detail = response.text
    try:
        payload = response.json()
        detail = payload.get("detail") or payload.get("error") or detail
    except ValueError:
        pass
    return str(detail)[:500]


async def ai_request(
    method: str,
    path: str,
    *,
    json: dict | None = None,
    params: dict | None = None,
    timeout: float = 30.0,
    student_id: int | None = None,
    client: httpx.AsyncClient | None = None,
) -> httpx.Response:
    owns_client = client is None
    client = client or httpx.AsyncClient(trust_env=False, timeout=timeout)
    try:
        response = await client.request(
            method, f"{settings.AI_SERVICE_URL}{path}", headers=ai_headers(student_id),
            json=json, params=params, timeout=timeout,
        )
    finally:
        if owns_client:
            await client.aclose()
    if response.status_code >= 400:
        raise HTTPException(status_code=response.status_code, detail=_error_detail(response))
    return response


async def ai_post(path: str, payload: dict, timeout: float = 60.0,
                  student_id: int | None = None) -> dict:
    response = await ai_request("POST", path, json=payload, timeout=timeout, student_id=student_id)
    return response.json()


async def ai_get(path: str, timeout: float = 60.0, student_id: int | None = None) -> dict:
    response = await ai_request("GET", path, timeout=timeout, student_id=student_id)
    return response.json()
