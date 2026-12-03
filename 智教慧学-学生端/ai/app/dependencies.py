"""AI 引擎公共依赖 — 服务间认证"""

import hmac

from fastapi import Depends, HTTPException, Request, status
from app.account_scope import current_student
from fastapi.security import APIKeyHeader

from app.config import settings

service_token_header = APIKeyHeader(name="X-Service-Token", auto_error=False)


async def verify_service_token(request: Request, token: str | None = Depends(service_token_header)):
    """验证 backend 发来的服务间认证 token

    Production: backend 在请求头中注入 X-Service-Token，AI 引擎校验。
    Testing:    通过 override dependency 跳过校验。
    """
    expected = settings.SERVICE_TOKEN.strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service token is not configured",
        )
    if not token or len(expected) < 32 or not hmac.compare_digest(token, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid service token",
        )
    raw = request.headers.get('X-Student-ID')
    if raw is not None and (not raw.isascii() or not raw.isdecimal() or len(raw) > 19 or not 0 < int(raw) < 2**63):
        raise HTTPException(403, 'Invalid student context')
    context = current_student.set(int(raw) if raw else None)
    try:
        yield
    finally:
        current_student.reset(context)
