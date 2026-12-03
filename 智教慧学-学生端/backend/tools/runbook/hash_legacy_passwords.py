"""把历史明文密码一次性迁移为 bcrypt。默认 dry-run，只列出候选。

用法（backend 目录）：
    .venv/Scripts/python.exe tools/runbook/hash_legacy_passwords.py
    .venv/Scripts/python.exe tools/runbook/hash_legacy_passwords.py --apply

运行前请备份数据库，并在停写窗口执行。工具只读取 students.stu_pwd，
不会打印密码原文，也不修改其他字段。
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.core.database import async_session  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.user import Student  # noqa: E402


def is_bcrypt(value: str) -> bool:
    return value.startswith(("$2a$", "$2b$", "$2y$"))


async def migrate(apply: bool) -> int:
    async with async_session() as db:
        rows = (await db.execute(
            select(Student).where(Student.stu_pwd.is_not(None))
        )).scalars().all()
        legacy = [row for row in rows if row.stu_pwd and not is_bcrypt(row.stu_pwd)]
        for row in legacy:
            print(f"legacy student_id={row.stu_id} email={row.stu_email or '-'}")
        if apply and legacy:
            for row in legacy:
                row.stu_pwd = hash_password(row.stu_pwd)
            await db.commit()
        return len(legacy)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="实际写入 bcrypt；默认只预览")
    args = parser.parse_args()
    count = asyncio.run(migrate(args.apply))
    action = "已迁移" if args.apply else "待迁移（dry-run）"
    print(f"{action}：{count} 个账号")


if __name__ == "__main__":
    main()
