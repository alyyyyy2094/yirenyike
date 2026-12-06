"""用户认证路由"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.login_rate_limit import (
    check_login_allowed,
    clear_login_failures,
    login_rate_keys,
    record_login_failure,
)
from app.schemas.auth import (
    StudentRegisterRequest,
    LoginRequest, StudentResponse, TokenResponse,
    StudentUpdateRequest,
)
from app.schemas.learning_gateway_out import CurrentUser
from app.services.auth_service import AuthService, DuplicateEmailError

router = APIRouter()


@router.post("/register/student", response_model=StudentResponse)
async def register_student(data: StudentRegisterRequest, db: AsyncSession = Depends(get_db)):
    service = AuthService()
    try:
        return await service.register_student(data, db)
    except DuplicateEmailError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该邮箱已注册") from None


@router.post("/login", response_model=TokenResponse)
async def login(data: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    service = AuthService()
    keys = login_rate_keys(
        data.email,
        request.client.host if request.client else None,
    )
    retry_after = check_login_allowed(keys)
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"登录失败次数过多，请 {retry_after} 秒后重试",
            headers={"Retry-After": str(retry_after)},
        )
    result = await service.login(data.email, data.password, data.user_type, db)
    if result is None:
        record_login_failure(keys)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="邮箱或密码错误")
    # 只清该邮箱的失败窗口；保留 IP 窗口，避免攻击者用自己账号登录重置 IP 限流。
    clear_login_failures(keys[:1])
    return result


@router.get("/me", response_model=CurrentUser)
async def get_current_user_info(current_user: dict = Depends(get_current_user)):
    """获取当前登录用户的完整信息（姓名、邮箱、性别等）"""
    return current_user


@router.put("/profile", response_model=StudentResponse)
async def update_profile(
    data: StudentUpdateRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """更新当前登录学生的个人信息（姓名、邮箱、密码、性别）"""
    if current_user["user_type"] != "student":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅学生用户可以编辑个人信息")
    service = AuthService()
    updated = await service.update_student(current_user["id"], data, db)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    return updated
