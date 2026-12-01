"""FastAPI 公共依赖注入"""
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.services.auth_service import AuthService

security_scheme_strict = HTTPBearer()


async def verify_service_token(x_service_token: str = Header(default="")) -> None:
    """服务间认证：与 AI/Agent 共享的 SERVICE_TOKEN。"""
    if x_service_token != settings.SERVICE_TOKEN:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的服务令牌")


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security_scheme_strict),
    db: AsyncSession = Depends(get_db),
):
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的认证凭据")
    user_id = payload.get("sub")
    user_type = payload.get("user_type")
    if user_id is None or user_type is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的认证凭据")

    auth_service = AuthService()
    try:
        user_id_int = int(user_id)
        if not 0 < user_id_int < 2**63:
            raise ValueError()
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='无效的认证身份')

    if user_type == "student":
        user = await auth_service.get_student_by_id(user_id_int, db)
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")
        return {
            "id": user_id_int,
            "user_type": user_type,
            "name": user.stu_name,
            "email": user.stu_email,
            "gender": user.stu_gender,
            "stu_level": user.stu_level,
        }
    else:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未知的用户类型")
