"""Auth 业务逻辑层"""
from typing import Optional
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import hash_password, verify_password, create_access_token
from app.core.unit_of_work import commit_or_flush
from app.models.user import Student
from app.schemas.auth import (
    StudentRegisterRequest,
    StudentResponse, TokenResponse,
    StudentUpdateRequest,
)


class DuplicateEmailError(Exception):
    """注册邮箱已被占用；由 API 层映射为 409。"""


class AuthService:
    async def register_student(self, data: StudentRegisterRequest, db: AsyncSession) -> StudentResponse:
        if data.stu_email:
            existing = (await db.execute(
                select(Student.stu_id).where(Student.stu_email == data.stu_email)
            )).scalar_one_or_none()
            if existing is not None:
                raise DuplicateEmailError()
        hashed = hash_password(data.stu_pwd) if data.stu_pwd else None
        student = Student(
            stu_name=data.stu_name,
            stu_email=data.stu_email,
            stu_pwd=hashed,
            stu_gender=data.stu_gender,
        )
        db.add(student)
        try:
            await commit_or_flush(db)
        except IntegrityError:
            rollback = getattr(db, "rollback", None)
            if rollback is not None:
                await rollback()
            raise DuplicateEmailError() from None
        await db.refresh(student)
        return StudentResponse.model_validate(student)

    async def login(self, email: str, password: str, user_type: str, db: AsyncSession) -> Optional[TokenResponse]:
        if user_type == "student":
            result = await db.execute(select(Student).where(Student.stu_email == email))
            user = result.scalar_one_or_none()
            if user is None or user.stu_pwd is None:
                return None
            if not verify_password(password, user.stu_pwd):
                return None
            token = create_access_token(data={"sub": str(user.stu_id), "user_type": user_type})
            return TokenResponse(
                access_token=token,
                user_type=user_type,
                user_id=user.stu_id,
                user_name=user.stu_name,
                user_email=user.stu_email,
            )
        else:
            return None

    async def get_student_by_id(self, stu_id: int, db: AsyncSession) -> Optional[StudentResponse]:
        result = await db.execute(select(Student).where(Student.stu_id == stu_id))
        student = result.scalar_one_or_none()
        if student is None:
            return None
        return StudentResponse.model_validate(student)

    async def update_student(self, stu_id: int, data: StudentUpdateRequest, db: AsyncSession) -> Optional[StudentResponse]:
        """更新学生个人信息，只更新传入的非空字段"""
        result = await db.execute(select(Student).where(Student.stu_id == stu_id))
        student = result.scalar_one_or_none()
        if student is None:
            return None

        if data.stu_name is not None:
            student.stu_name = data.stu_name
        if data.stu_email is not None:
            student.stu_email = data.stu_email
        if data.stu_pwd is not None and data.stu_pwd != "":
            student.stu_pwd = hash_password(data.stu_pwd)
        if data.stu_gender is not None:
            student.stu_gender = data.stu_gender

        await commit_or_flush(db)
        await db.refresh(student)
        return StudentResponse.model_validate(student)
