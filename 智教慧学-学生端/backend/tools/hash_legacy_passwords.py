r"""一次性迁移历史明文密码为 bcrypt 哈希（默认 dry-run）。

背景：2026-12-03 起 `verify_password` 不再回退明文比较。若旧库仍有明文行，
先运行本工具预览，确认后加 `--apply` 落库；不会打印密码或哈希。

  cd backend
  .venv/Scripts/python.exe -B tools/hash_legacy_passwords.py
  .venv/Scripts/python.exe -B tools/hash_legacy_passwords.py --apply
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.core.database import async_session  # noqa: E402
from app.core.security import hash_password, pwd_context  # noqa: E402
from app.models.user import Student  # noqa: E402


def is_hashed(value: str | None) -> bool:
    return bool(value) and pwd_context.identify(value) is not None


async def run(apply: bool) -> int:
    async with async_session() as db:
        rows = (await db.scalars(
            select(Student).where(Student.stu_pwd.is_not(None)).order_by(Student.stu_id)
        )).all()
        legacy = [row for row in rows if not is_hashed(row.stu_pwd)]
        print(f"扫描学生 {len(rows)} 人，发现待迁移明文/非法哈希 {len(legacy)} 人")
        if not legacy:
            return 0
        preview = ", ".join(str(row.stu_id) for row in legacy[:20])
        suffix = " …" if len(legacy) > 20 else ""
        print(f"学生 ID：{preview}{suffix}")
        if not apply:
            print("dry-run：未写入。确认后加 --apply 重新运行。")
            return 0
        for row in legacy:
            row.stu_pwd = hash_password(row.stu_pwd)
        await db.commit()
        print(f"已迁移 {len(legacy)} 人；请用原密码登录抽检。")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="迁移历史明文密码为 bcrypt 哈希")
    parser.add_argument("--apply", action="store_true", help="实际写库；默认只预览")
    args = parser.parse_args()
    return asyncio.run(run(args.apply))


if __name__ == "__main__":
    raise SystemExit(main())
