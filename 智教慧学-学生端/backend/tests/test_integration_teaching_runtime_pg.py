# -*- coding: utf-8 -*-
"""P3 真实 PostgreSQL 集成：迁移后的表、行锁租约、等待恢复与事件保留。

设置 TEST_TEACHING_RUNTIME_POSTGRES_URL 或 INTEGRATION_DATABASE_URL 后运行；
默认使用随机 schema，不触碰业务表；否则跳过，SQLite 用例不能替代。
"""
from __future__ import annotations

import asyncio
import os
import sys
import unittest
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.database import Base
from unittest.mock import AsyncMock, patch

from app.models import Course, KgGraph, Student
from app.models.teaching_runtime import LearningEvent, LearningExecution, LearningTurn, LearningTurnEffect
from app.schemas.teaching_runtime import (
    AcceptRuntimeTurn,
    CancelRuntimeExecution,
    CreateRuntimeConversation,
    ResumeRuntimeWait,
    RuntimeCommand,
)
from app.services.teaching_runtime.p3.runtime import ExecutionLost, TeachingRuntime, utcnow
from app.services.teaching_runtime.p5.formal import FormalCommandAdapter
from integration_guard import guarded_database_url

PG_URL = os.getenv("TEST_TEACHING_RUNTIME_POSTGRES_URL") or os.getenv("INTEGRATION_DATABASE_URL")
if PG_URL:
    PG_URL = guarded_database_url(PG_URL)
LIBS = os.getenv("P2_CANDIDATE_LIBS") or os.getenv("TEACHING_RUNTIME_LIBS")
if LIBS:
    sys.path.insert(0, LIBS)


@unittest.skipUnless(PG_URL, "需要 TEST_TEACHING_RUNTIME_POSTGRES_URL 或 INTEGRATION_DATABASE_URL 指向隔离 PostgreSQL")
class TeachingRuntimeP3PostgresTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.schema = "verify_p3_" + uuid4().hex
        self.engine = create_async_engine(
            PG_URL, connect_args={"server_settings": {"search_path": self.schema}}
        )
        self.addAsyncCleanup(self.engine.dispose)

        async def cleanup():
            async with self.engine.begin() as conn:
                await conn.execute(DropSchema(self.schema, cascade=True, if_exists=True))

        self.addAsyncCleanup(cleanup)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.engine.begin() as conn:
            await conn.execute(CreateSchema(self.schema))
            await conn.run_sync(Base.metadata.create_all)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=901, stu_name="PG合成甲"),
                Student(stu_id=902, stu_name="PG合成乙"),
                KgGraph(id=920, graph_name="p3-fixture", original_filename="fixture.txt",
                        status="completed", is_public=True),
            ])
            await db.flush()
            db.add(Course(course_id=910, course_name="数据结构", kg_id=920, is_public=True))
            await db.commit()

    async def test_persistent_turns_waits_and_event_cursor_on_real_postgres(self):
        async with self.sessions() as db:
            runtime = TeachingRuntime(db)
            accepted = await runtime.accept_turn(901, AcceptRuntimeTurn(
                course_id=910, request_id="pg-note", message="PG",
                command=RuntimeCommand(kind="note", arguments={"text": "真实 PG 完成"}),
            ))
            lease_probe = await runtime.accept_turn(902, AcceptRuntimeTurn(
                course_id=910, request_id="pg-lease", message="租约探针",
                command=RuntimeCommand(kind="note", arguments={"text": "lease"}),
            ))
            self.assertTrue(await runtime.claim_turn(lease_probe.turn_id, owner="pg-a", lease_seconds=30))
            self.assertFalse(await runtime.claim_turn(lease_probe.turn_id, owner="pg-b", lease_seconds=30))
            snapshot = await runtime.run_turn(accepted.turn_id, owner="pg-a")
            self.assertEqual(snapshot.status.value, "finished", snapshot.result)
            page = await runtime.event_page(901, accepted.turn_id, 0)
            self.assertEqual(page.events[0]["type"], "turn_accepted")
            self.assertEqual(page.events[-1]["type"], "turn_finished")

            waiting = await runtime.accept_turn(901, AcceptRuntimeTurn(
                course_id=910, request_id="pg-wait", message="找资料",
                command=RuntimeCommand(kind="find_reference", arguments={}),
            ))
            snapshot = await runtime.run_turn(waiting.turn_id, owner="pg-a")
            self.assertEqual(snapshot.status.value, "waiting")
            resumed = await runtime.resume_wait(901, snapshot.wait.wait_id, ResumeRuntimeWait(
                request_id="pg-resume", answer="BFS", expected_revision=snapshot.revision,
            ))
            done = await runtime.run_turn(resumed.turn_id, owner="pg-a")
            self.assertEqual(done.status.value, "finished")
            self.assertIn("公开资料索引", done.result["text"])

            turn = await db.get(LearningTurn, accepted.turn_id)
            events = (await db.execute(
                select(LearningEvent).where(LearningEvent.turn_id == turn.id))).scalars().all()
            for event in events:
                event.created_at = utcnow() - timedelta(days=40)
            await db.commit()
            cleaned = await runtime.cleanup(event_retention_days=30, turn_retention_days=7)
            self.assertGreater(cleaned["events_deleted"], 0)
            with self.assertRaises(Exception) as caught:
                await runtime.event_page(901, accepted.turn_id, 0)
            self.assertEqual(caught.exception.detail["code"], "CURSOR_EXPIRED")

    async def test_independent_conversations_have_separate_cursors_and_leases(self):
        async with self.sessions() as db:
            runtime = TeachingRuntime(db)
            first = await runtime.create_conversation(901, CreateRuntimeConversation(course_id=910))
            second = await runtime.create_conversation(901, CreateRuntimeConversation(course_id=910))
            command = RuntimeCommand(kind="note", arguments={"text": "验证"})
            one = await runtime.accept_turn(901, AcceptRuntimeTurn(
                conversation_id=first.id, request_id="same", command=command,
            ))
            two = await runtime.accept_turn(901, AcceptRuntimeTurn(
                conversation_id=second.id, request_id="same", command=command,
            ))
            self.assertEqual((one.revision, two.revision), (1, 1))
            self.assertEqual((one.last_event_seq, two.last_event_seq), (2, 2))
            self.assertTrue(await runtime.claim_turn(one.turn_id, owner="first"))
            self.assertTrue(await runtime.claim_turn(two.turn_id, owner="second"))
            self.assertFalse(await runtime.claim_turn(one.turn_id, owner="other"))
            page = await runtime.event_page(901, two.turn_id, 0)
            self.assertTrue(page.events)
            self.assertEqual({event["conversation_id"] for event in page.events}, {second.id})

    async def test_wait_can_only_be_consumed_once_when_both_sessions_preloaded_it(self):
        async with self.sessions() as db:
            runtime = TeachingRuntime(db)
            chat = await runtime.create_conversation(901, CreateRuntimeConversation(course_id=910))
            accepted = await runtime.accept_turn(901, AcceptRuntimeTurn(
                conversation_id=chat.id, request_id="competing-wait",
                command=RuntimeCommand(kind="find_reference", arguments={}),
            ))
            waiting = await runtime.run_turn(accepted.turn_id, owner="pg")
        async with self.sessions() as first, self.sessions() as second:
            # 模拟 HTTP 层为了选择执行版本提前读取同一个等待项。
            preloaded = [
                await session.scalar(select(LearningTurn).where(LearningTurn.wait_id == waiting.wait.wait_id))
                for session in (first, second)
            ]
            self.assertEqual([turn.wait_status for turn in preloaded], ["open", "open"])
            results = await asyncio.gather(*(
                TeachingRuntime(session).resume_wait(901, waiting.wait.wait_id, ResumeRuntimeWait(
                    request_id=f"consume-{index}", answer="BFS", expected_revision=waiting.revision,
                ))
                for index, session in enumerate((first, second))
            ), return_exceptions=True)
            errors = [item for item in results if isinstance(item, Exception)]
            self.assertEqual(len(errors), 1, results)
            self.assertIsInstance(errors[0], HTTPException)
            self.assertEqual(errors[0].detail["code"], "WAIT_CONSUMED")


    async def test_expired_lease_takeover_has_one_terminal_and_old_writer_cannot_commit(self):
        async with self.sessions() as first:
            runtime = TeachingRuntime(first)
            accepted = await runtime.accept_turn(901, AcceptRuntimeTurn(
                course_id=910, request_id="pg-takeover", message="接管",
                command=RuntimeCommand(kind="note", arguments={"text": "接管后完成"}),
            ))
            self.assertTrue(await runtime.claim_turn(accepted.turn_id, owner="pg-a", lease_seconds=5))
            turn = await runtime._turn(901, accepted.turn_id)
            execution = await runtime._begin_execution(turn)
            old_execution_id = execution.id
            state = await runtime._initial_state(turn)
            state["partial_replies"] = ["A 查到的资料"]
            await runtime._save_snapshot(turn, execution, state)
            turn.lease_expires_at = utcnow() - timedelta(seconds=1)
            await first.commit()
        async with self.sessions() as second:
            runtime = TeachingRuntime(second)
            done = await runtime.run_turn(accepted.turn_id, owner="pg-b")
            self.assertEqual(done.status.value, "finished", done.result)
            self.assertEqual(done.generation, 2)
            page = await runtime.event_page(901, accepted.turn_id, 0)
            self.assertEqual([event["type"] for event in page.events].count("turn_finished"), 1)
            old = await second.get(LearningExecution, old_execution_id)
            self.assertEqual((old.status, old.error_code), ("failed", "EXECUTION_SUPERSEDED"))
        async with self.sessions() as first:
            runtime = TeachingRuntime(first)
            turn = await first.get(LearningTurn, accepted.turn_id)
            old = await first.get(LearningExecution, old_execution_id)
            with self.assertRaises(ExecutionLost):
                await runtime._save_snapshot(turn, old, {
                    "phase": "decided", "text": "旧执行器迟到结果",
                })

    async def test_cancel_and_takeover_interleave_has_one_cancelled_terminal(self):
        async with self.sessions() as first:
            runtime = TeachingRuntime(first)
            accepted = await runtime.accept_turn(901, AcceptRuntimeTurn(
                course_id=910, request_id="pg-cancel-takeover", message="取消接管",
                command=RuntimeCommand(kind="note", arguments={"text": "取消"}),
            ))
            self.assertTrue(await runtime.claim_turn(accepted.turn_id, owner="pg-a", lease_seconds=5))
            turn = await runtime._turn(901, accepted.turn_id)
            execution = await runtime._begin_execution(turn)
            execution_id = execution.id
            await runtime._save_snapshot(turn, execution, await runtime._initial_state(turn))
            await runtime.cancel_execution(
                901, execution_id, CancelRuntimeExecution(request_id="pg-cancel-1"),
            )
            turn.lease_expires_at = utcnow() - timedelta(seconds=1)
            await first.commit()
        async with self.sessions() as second:
            runtime = TeachingRuntime(second)
            done = await runtime.run_turn(accepted.turn_id, owner="pg-b")
            self.assertEqual(done.status.value, "cancelled")
            page = await runtime.event_page(901, accepted.turn_id, 0)
            self.assertEqual([event["type"] for event in page.events].count("turn_finished"), 1)

    async def test_formal_effect_receipt_survives_interrupt_before_turn_finishes(self):
        async with self.sessions() as db:
            runtime = TeachingRuntime(db)
            accepted = await runtime.accept_turn(901, AcceptRuntimeTurn(
                course_id=910, request_id="pg-effect", message="正式结束",
                command=RuntimeCommand(kind="note", arguments={"text": "effect"}),
            ))
            turn = await runtime._turn(901, accepted.turn_id)
            adapter = FormalCommandAdapter(db)
            arguments = {"action": "end", "run_id": "run-pg", "expected_version": 1}
            with patch.object(
                FormalCommandAdapter, "_dispatch",
                new=AsyncMock(return_value={"run": {"id": "run-pg", "status": "ended"}}),
            ) as dispatch:
                first = await adapter.execute(student=901, turn=turn, arguments=arguments)
                self.assertEqual(first["status"], "applied")
                await db.commit()
            # 模拟回执已写入、回合尚未结束就中断：新会话重放必须返回同一回执。
            async with self.sessions() as second:
                replay_turn = await second.get(LearningTurn, accepted.turn_id)
                replay = await FormalCommandAdapter(second).execute(
                    student=901, turn=replay_turn, arguments=arguments,
                )
                self.assertEqual(replay["effect_id"], first["effect_id"])
                self.assertEqual(replay["status"], "applied")
                count = await second.scalar(select(LearningTurnEffect).where(
                    LearningTurnEffect.id == first["effect_id"],
                ))
                self.assertIsNotNone(count)


if __name__ == "__main__":
    unittest.main()
