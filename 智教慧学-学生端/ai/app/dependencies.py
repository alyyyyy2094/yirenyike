"""AI 引擎公共依赖 — 服务间认证"""

import hmac
import logging

from fastapi import Depends, HTTPException, Request, status
from app.account_scope import current_student
from fastapi.security import APIKeyHeader

from app.config import settings

logger = logging.getLogger(__name__)
service_token_header = APIKeyHeader(name="X-Service-Token", auto_error=False)


async def verify_service_token(request: Request, token: str | None = Depends(service_token_header)):
    """验证 backend 发来的服务间认证 token

    Production: backend 在请求头中注入 X-Service-Token，AI 引擎校验。
    Testing:    通过 override dependency 跳过校验。
    """
    expected = settings.SERVICE_TOKEN.strip()
    # 空配置、空请求头、短令牌一律拒绝；不能让空值互相“匹配”通过。
    if not expected or len(expected) < 32 or not token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid service token",
        )
    if not hmac.compare_digest(token.strip().encode("utf-8"), expected.encode("utf-8")):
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
