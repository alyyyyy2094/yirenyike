"""AM-03 事务边界：UnitOfWork 提交、回滚、保存点与阶段提交。"""
from __future__ import annotations

import unittest

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.unit_of_work import (UnitOfWork, UnitOfWorkError, checkpoint_or_commit,
                                   commit_or_flush, reset_session_after_error)


class UnitOfWorkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.execute(text(
                "CREATE TABLE uow_probe (id INTEGER PRIMARY KEY, note TEXT NOT NULL)"
            ))
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def _count(self) -> int:
        async with self.sessions() as db:
            return int(await db.scalar(text("SELECT COUNT(*) FROM uow_probe")) or 0)

    async def _insert(self, db, row_id: int, note: str = "probe") -> None:
        await db.execute(
            text("INSERT INTO uow_probe (id, note) VALUES (:id, :note)"),
            {"id": row_id, "note": note},
        )

    async def test_success_commits_once(self):
        async with self.sessions() as db:
            async with UnitOfWork(db) as uow:
                await self._insert(db, 1)
                self.assertEqual(uow.checkpoints, 0)
        self.assertEqual(await self._count(), 1)

    async def test_exception_rolls_back_whole_unit(self):
        with self.assertRaises(RuntimeError):
            async with self.sessions() as db:
                async with UnitOfWork(db):
                    await self._insert(db, 1)
                    raise RuntimeError("模拟中途失败")
        self.assertEqual(await self._count(), 0)

    async def test_deferred_commit_only_flushes(self):
        with self.assertRaises(RuntimeError):
            async with self.sessions() as db:
                async with UnitOfWork(db) as uow:
                    await self._insert(db, 1)
                    await uow.deferred.commit()
                    raise RuntimeError("延迟提交后失败")
        self.assertEqual(await self._count(), 0)

    async def test_savepoint_rolls_back_only_one_effect(self):
        async with self.sessions() as db:
            async with UnitOfWork(db) as uow:
                await self._insert(db, 1)
                with self.assertRaises(RuntimeError):
                    async with uow.savepoint():
                        await self._insert(db, 2)
                        raise RuntimeError("单个效果失败")
                await self._insert(db, 3)
        self.assertEqual(await self._count(), 2)

    async def test_checkpoint_is_durable_before_later_failure(self):
        with self.assertRaises(RuntimeError):
            async with self.sessions() as db:
                async with UnitOfWork(db) as uow:
                    await self._insert(db, 1)
                    await uow.checkpoint()
                    self.assertEqual(uow.checkpoints, 1)
                    await self._insert(db, 2)
                    raise RuntimeError("阶段提交后失败")
        async with self.sessions() as db:
            rows = (await db.execute(text("SELECT id FROM uow_probe ORDER BY id"))).scalars().all()
        self.assertEqual(rows, [1])

    async def test_nested_unit_of_work_is_rejected(self):
        async with self.sessions() as db:
            async with UnitOfWork(db) as outer:
                with self.assertRaises(UnitOfWorkError):
                    async with UnitOfWork(db):
                        pass
                await self._insert(db, 1)
            self.assertIsNotNone(outer.session)
        self.assertEqual(await self._count(), 1)

    async def test_reused_unit_of_work_is_rejected(self):
        async with self.sessions() as db:
            uow = UnitOfWork(db)
            async with uow:
                pass
            with self.assertRaises(UnitOfWorkError):
                async with uow:
                    pass

    async def test_commit_or_flush_defers_to_outer_unit_of_work(self):
        with self.assertRaises(RuntimeError):
            async with self.sessions() as db:
                async with UnitOfWork(db):
                    await self._insert(db, 1)
                    await commit_or_flush(db)
                    raise RuntimeError("外层失败必须回滚")
        self.assertEqual(await self._count(), 0)

    async def test_commit_or_flush_keeps_standalone_commit(self):
        async with self.sessions() as db:
            await self._insert(db, 1)
            await commit_or_flush(db)
        self.assertEqual(await self._count(), 1)

    async def test_checkpoint_or_commit_keeps_stage_boundary(self):
        with self.assertRaises(RuntimeError):
            async with self.sessions() as db:
                async with UnitOfWork(db) as uow:
                    await self._insert(db, 1)
                    await checkpoint_or_commit(db)
                    self.assertEqual(uow.checkpoints, 1)
                    await self._insert(db, 2)
                    raise RuntimeError("阶段提交后失败")
        async with self.sessions() as db:
            rows = (await db.execute(text("SELECT id FROM uow_probe ORDER BY id"))).scalars().all()
        self.assertEqual(rows, [1])

    async def test_join_reuses_outer_unit_of_work(self):
        async with self.sessions() as db:
            async with UnitOfWork(db) as outer:
                async with UnitOfWork.join(db) as inner:
                    self.assertIs(inner, outer)
                    await self._insert(db, 1)
            self.assertIsNotNone(outer.session)
        self.assertEqual(await self._count(), 1)

    async def test_join_creates_standalone_unit_of_work(self):
        async with self.sessions() as db:
            async with UnitOfWork.join(db) as uow:
                await self._insert(db, 1)
                self.assertEqual(uow.checkpoints, 0)
        self.assertEqual(await self._count(), 1)

    async def test_reset_session_after_error_rolls_back_standalone(self):
        async with self.sessions() as db:
            await self._insert(db, 1)
            await reset_session_after_error(db)
        self.assertEqual(await self._count(), 0)

    async def test_reset_session_after_error_rejects_inside_unit_of_work(self):
        async with self.sessions() as db:
            async with UnitOfWork(db):
                with self.assertRaises(UnitOfWorkError):
                    await reset_session_after_error(db)

    async def test_join_rejects_cross_session(self):
        async with self.sessions() as first, self.sessions() as second:
            async with UnitOfWork(first):
                with self.assertRaises(UnitOfWorkError):
                    async with UnitOfWork.join(second):
                        pass

    async def test_commit_failure_rolls_back_for_reuse(self):
        class FailingSession:
            def __init__(self):
                self.rollbacks = 0

            async def commit(self):
                raise RuntimeError("模拟提交失败")

            async def rollback(self):
                self.rollbacks += 1

        db = FailingSession()
        with self.assertRaises(RuntimeError):
            async with UnitOfWork(db):
                pass
        self.assertEqual(db.rollbacks, 1)
