"""Auth Pydantic 请求/响应模型"""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, field_validator

MIN_PASSWORD_LENGTH = 6


def _validate_optional_password(value: Optional[str]) -> Optional[str]:
    """密码可留空（兼容无密码历史账号），一旦填写则至少 6 位。"""
    if value is None or value == "":
        return value
    if len(value) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"密码至少 {MIN_PASSWORD_LENGTH} 位")
    return value


class StudentRegisterRequest(BaseModel):
    stu_name: str
    stu_email: Optional[str] = None
    stu_pwd: Optional[str] = None
    stu_gender: Optional[str] = None

    @field_validator("stu_pwd")
    @classmethod
    def check_password(cls, value: Optional[str]) -> Optional[str]:
        return _validate_optional_password(value)


class LoginRequest(BaseModel):
    email: str
    password: str
    user_type: str = "student"  # 保留字段以兼容前端请求体；本平台仅支持 student


class StudentResponse(BaseModel):
    stu_id: int
    stu_name: str
    stu_gender: Optional[str] = None
    stu_email: Optional[str] = None
    stu_level: Optional[str] = None
    created_at: datetime
    class Config:
        from_attributes = True


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_type: str
    user_id: int
    user_name: str
    user_email: Optional[str] = None


class StudentUpdateRequest(BaseModel):
    """学生个人信息更新请求——所有字段可选，只更新传入的字段"""
    stu_name: Optional[str] = None
    stu_email: Optional[str] = None
    stu_pwd: Optional[str] = None
    stu_gender: Optional[str] = None

    @field_validator("stu_pwd")
    @classmethod
    def check_password(cls, value: Optional[str]) -> Optional[str]:
        return _validate_optional_password(value)
