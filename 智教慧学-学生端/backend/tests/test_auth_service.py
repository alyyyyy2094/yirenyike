"""AuthService 回归：注册（密码哈希落库/重复邮箱）、登录成败契约（未知邮箱/非学生类型）、资料更新只动非空字段。不用本机业务数据。"""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import BigInteger, Integer, create_engine
from sqlalchemy import MetaData
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models.user import Student
from app.schemas.auth import LoginRequest, StudentRegisterRequest, StudentUpdateRequest
from app.services.auth_service import AuthService, DuplicateEmailError


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    # BigInteger 主键在 SQLite 不自增（rowid 别名仅认 INTEGER PRIMARY KEY）；
    # 用改过列类型的表副本建表，ORM 按表名映射 DML 不受影响（服务注册不显式给 id）
    meta = MetaData()
    t = Student.__table__.to_metadata(meta)
    for col in t.primary_key.columns:
        if isinstance(col.type, BigInteger):
            col.type = Integer()
    t.create(engine)
    return engine


def make_db(session: Session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        add=session.add,
        commit=AsyncMock(side_effect=session.commit),
        refresh=AsyncMock(side_effect=session.refresh),
    )


class AuthServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = AuthService()

    async def asyncTearDown(self):
        self.session.close()

    async def test_register_hashes_password(self):
        resp = await self.svc.register_student(
            StudentRegisterRequest(stu_name="测试", stu_email="a@test.com", stu_pwd="secret1"),
            self.db,
        )
        self.assertEqual(resp.stu_name, "测试")
        row = self.session.query(Student).filter_by(stu_email="a@test.com").one()
        self.assertNotEqual(row.stu_pwd, "secret1")          # 不落明文
        self.assertTrue(verify_password("secret1", row.stu_pwd))

    async def test_register_without_password_keeps_null(self):
        await self.svc.register_student(
            StudentRegisterRequest(stu_name="无密"), self.db,
        )
        row = self.session.query(Student).filter_by(stu_name="无密").one()
        self.assertIsNone(row.stu_pwd)

    async def test_login_success_and_failures(self):
        await self.svc.register_student(
            StudentRegisterRequest(stu_name="测试", stu_email="b@test.com", stu_pwd="secret1"),
            self.db,
        )
        ok = await self.svc.login("b@test.com", "secret1", "student", self.db)
        self.assertEqual(ok.user_type, "student")
        self.assertEqual(ok.user_email, "b@test.com")
        # JWT 可解码且携带 sub/user_type
        from app.core.security import decode_access_token
        payload = decode_access_token(ok.access_token)
        self.assertEqual(payload["user_type"], "student")

        self.assertIsNone(await self.svc.login("b@test.com", "wrong", "student", self.db))
        self.assertIsNone(await self.svc.login("ghost@test.com", "secret1", "student", self.db))
        self.assertIsNone(await self.svc.login("b@test.com", "secret1", "teacher", self.db))

    async def test_legacy_plaintext_password_no_longer_logs_in(self):
        # 明文回退已删除：历史行需先用 tools/hash_legacy_passwords.py 迁移
        self.session.add(Student(stu_name="旧号", stu_email="old@test.com", stu_pwd="plain"))
        self.session.commit()
        self.assertIsNone(await self.svc.login("old@test.com", "plain", "student", self.db))
        self.assertFalse(verify_password("plain", "plain"))

    async def test_duplicate_email_is_rejected(self):
        data = StudentRegisterRequest(stu_name="测试", stu_email="dup@test.com", stu_pwd="secret1")
        await self.svc.register_student(data, self.db)
        with self.assertRaises(DuplicateEmailError):
            await self.svc.register_student(data, self.db)
        self.assertEqual(self.session.query(Student).filter_by(stu_email="dup@test.com").count(), 1)

    def test_short_password_is_rejected_when_provided(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            StudentRegisterRequest(stu_name="短密码", stu_pwd="12345")
        with self.assertRaises(ValidationError):
            StudentUpdateRequest(stu_pwd="12345")

    async def test_register_api_maps_duplicate_email_to_409(self):
        from fastapi import HTTPException
        from app.api import auth as auth_api

        with patch.object(AuthService, "register_student", AsyncMock(side_effect=DuplicateEmailError())):
            with self.assertRaises(HTTPException) as caught:
                await auth_api.register_student(
                    StudentRegisterRequest(stu_name="重复", stu_email="dup@test.com", stu_pwd="secret1"),
                    db=None,
                )
        self.assertEqual(caught.exception.status_code, 409)

    async def test_login_api_blocks_after_five_failures(self):
        from fastapi import HTTPException
        from starlette.requests import Request
        from app.api import auth as auth_api
        from app.core.login_rate_limit import reset_login_rate_limit

        reset_login_rate_limit()
        request = Request({"type": "http", "client": ("127.0.0.1", 1234)})
        data = LoginRequest(email="limit@test.com", password="wrong", user_type="student")
        with patch.object(AuthService, "login", AsyncMock(return_value=None)):
            for _ in range(5):
                with self.assertRaises(HTTPException) as caught:
                    await auth_api.login(data, request, db=None)
                self.assertEqual(caught.exception.status_code, 401)
            with self.assertRaises(HTTPException) as caught:
                await auth_api.login(data, request, db=None)
        self.assertEqual(caught.exception.status_code, 429)
        self.assertIn("Retry-After", caught.exception.headers)

    async def test_update_only_touches_non_null_fields(self):
        await self.svc.register_student(
            StudentRegisterRequest(stu_name="原名", stu_email="c@test.com", stu_pwd="secret1", stu_gender="男"),
            self.db,
        )
        row = self.session.query(Student).filter_by(stu_email="c@test.com").one()
        old_pwd = row.stu_pwd

        updated = await self.svc.update_student(
            row.stu_id, StudentUpdateRequest(stu_name="新名"), self.db,
        )
        self.assertEqual(updated.stu_name, "新名")
        self.assertEqual(updated.stu_email, "c@test.com")    # 未传字段不动
        self.assertEqual(updated.stu_gender, "男")
        self.assertEqual(
            self.session.query(Student).get(row.stu_id).stu_pwd, old_pwd,  # 密码不被空串外的值冲掉
        )

        # 传新密码则重哈希
        await self.svc.update_student(
            row.stu_id, StudentUpdateRequest(stu_pwd="newpass1"), self.db,
        )
        self.assertTrue(verify_password("newpass1", self.session.query(Student).get(row.stu_id).stu_pwd))
        self.assertIsNone(await self.svc.update_student(9999, StudentUpdateRequest(stu_name="x"), self.db))


if __name__ == "__main__":
    unittest.main()
