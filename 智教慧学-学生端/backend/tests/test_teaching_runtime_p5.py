# -*- coding: utf-8 -*-
"""P5：显式正式命令、效果账本、统一策略与运行时节点。"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base
from app.models import Course, KgGraph, Student
from app.models.learning_run import LearningCommand, LearningRun
from app.models.teaching_runtime import LearningTurnEffect
from app.schemas.teaching_runtime import AcceptRuntimeTurn, RuntimeCommand
from app.services.teaching_runtime.catalog import FIND_EXERCISE, FIND_REFERENCE, SIMULATE_EXAMPLE
from app.services.teaching_runtime.contracts import GuardPolicy
from app.services.learning_run_service import LearningRunService
from app.services.teaching_runtime.p4.coordinator import build_step_input
from app.services.teaching_runtime.p4.state import empty_state
from app.services.teaching_runtime.p5.formal import FormalCommand, FormalCommandAdapter
from app.services.teaching_runtime.p5.runtime import P5TeachingRuntime
from app.services.teaching_runtime.policy import allows_during_independent_check


class P5TeachingRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="P5 甲"),
                Student(stu_id=102, stu_name="P5 乙"),
                KgGraph(id=20, graph_name="fixture", original_filename="fixture.txt",
                        status="completed", is_public=True),
                Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
            ])
            await db.commit()
        self.flags = [
            patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True),
            patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", True),
        ]
        for flag in self.flags:
            flag.start()
            self.addCleanup(flag.stop)

    async def seed_run(self, *, run_id="run-p5", student=101, version=3, status="active"):
        async with self.sessions() as db:
            db.add(LearningRun(
                id=run_id, stu_id=student, course_id=10, goal="复习中序遍历",
                scope="binary_tree.inorder", minutes=20, version=version, status=status,
                phase="activities", kg_id=20, node_name="中序遍历", node_uid="node-5.3",
            ))
            await db.commit()

    async def runtime(self):
        self.db = self.sessions()
        self.addAsyncCleanup(self.db.close)
        return P5TeachingRuntime(self.db)

    async def accept_formal(self, runtime, *, action="end", run_id="run-p5", version=3,
                            request_id="p5-formal-1"):
        return await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id=request_id, message="结束当前任务",
            command=RuntimeCommand(kind="formal", arguments={
                "action": action, "run_id": run_id, "expected_version": version,
            }),
        ))

    async def test_policy_is_shared_and_conservative_in_independent_check(self):
        self.assertTrue(allows_during_independent_check("read_learning_evidence"))
        self.assertTrue(allows_during_independent_check("find_reference"))
        self.assertFalse(allows_during_independent_check("find_exercise"))
        self.assertFalse(allows_during_independent_check("simulate_example"))
        self.assertEqual(FIND_REFERENCE.guard_policy, GuardPolicy.ALLOW_DURING_INDEPENDENT_CHECK)
        self.assertEqual(FIND_EXERCISE.guard_policy, GuardPolicy.DENY_DURING_INDEPENDENT_CHECK)
        self.assertEqual(SIMULATE_EXAMPLE.guard_policy, GuardPolicy.DENY_DURING_INDEPENDENT_CHECK)
        payload = build_step_input(
            state=empty_state(), message="解释 BFS", last_observation=None,
            student_id=101, course_id=10, section_uid="node-6.3",
            independent_check=False, remaining={"model_calls": 3, "expert_calls": 1,
                                                "tool_calls": 4, "steps": 5},
            personalization_enabled=False,
        )
        self.assertFalse(payload["permissions"]["personalization"])

    async def test_formal_end_applies_once_and_ledger_is_idempotent(self):
        await self.seed_run(version=3)
        runtime = await self.runtime()
        accepted = await self.accept_formal(runtime, action="end", version=3)
        snapshot = await runtime.run_turn(accepted.turn_id, owner="p5-test")
        self.assertEqual(snapshot.status.value, "finished", snapshot.result)
        effect = snapshot.result["formal_effect"]
        self.assertEqual(effect["status"], "applied")
        self.assertEqual(effect["action"], "end")
        async with self.sessions() as db:
            run = await db.get(LearningRun, "run-p5")
            self.assertEqual(run.status, "ended")
            self.assertEqual(run.version, 4)
            count = await db.scalar(select(func.count()).select_from(LearningCommand))
            self.assertEqual(count, 1)

        # 同一个 turn/参数重放：返回原效果，不新增业务命令。
        async with self.sessions() as db:
            turn = await runtime._turn(101, accepted.turn_id)
            again = await FormalCommandAdapter(db).execute(
                student=101, turn=turn,
                arguments={"action": "end", "run_id": "run-p5", "expected_version": 3},
            )
            self.assertEqual(again["status"], "applied")
        async with self.sessions() as db:
            count = await db.scalar(select(func.count()).select_from(LearningCommand))
            self.assertEqual(count, 1)
            rows = await db.scalar(select(func.count()).select_from(LearningTurnEffect))
            self.assertEqual(rows, 1)

    async def test_version_conflict_fails_without_writing_effect(self):
        await self.seed_run(version=3)
        runtime = await self.runtime()
        accepted = await self.accept_formal(runtime, action="end", version=2)
        snapshot = await runtime.run_turn(accepted.turn_id, owner="p5-test")
        self.assertEqual(snapshot.status.value, "failed", snapshot.result)
        self.assertEqual(snapshot.error["code"], "BUSINESS_COMMAND_FAILED")
        async with self.sessions() as db:
            run = await db.get(LearningRun, "run-p5")
            self.assertEqual(run.status, "active")
            effect = await db.get(LearningTurnEffect, f"rt-{accepted.turn_id}-end")
            self.assertEqual(effect.status, "failed")

    async def test_formal_command_is_rejected_when_switch_is_off(self):
        await self.seed_run(version=3)
        runtime = await self.runtime()
        with patch.object(settings, "TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED", False):
            with self.assertRaises(HTTPException) as raised:
                await self.accept_formal(runtime, action="end", version=3)
        self.assertEqual(raised.exception.status_code, 403)
        self.assertEqual(raised.exception.detail["code"], "WRITE_NOT_ENABLED")

    async def test_formal_command_schema_requires_target_and_version(self):
        with self.assertRaises(ValueError):
            FormalCommand.model_validate({"action": "end"})
        with self.assertRaises(ValueError):
            FormalCommand.model_validate({"action": "submit", "attempt_id": "a", "expected_version": 1})
        command = FormalCommand.model_validate({
            "action": "submit", "attempt_id": "attempt-1", "expected_version": 2, "answer": "C",
        })
        self.assertEqual(command.target_ref(), "attempt:attempt-1")
        start = FormalCommand.model_validate({
            "action": "start", "goal_session_id": "goal-1", "expected_turn": 2,
        })
        self.assertEqual(start.target_ref(), "goal:goal-1:2")

    async def test_formal_submit_dispatches_answer_and_expected_version(self):
        command = FormalCommand.model_validate({
            "action": "submit", "attempt_id": "attempt-1", "expected_version": 7, "answer": "C",
        })
        async with self.sessions() as db:
            adapter = FormalCommandAdapter(db)
            with patch.object(LearningRunService, "submit",
                              new=AsyncMock(return_value={
                                  "run": {"id": "run-p5", "status": "active", "version": 8},
                                  "receipt": {"attempt_id": "attempt-1", "status": "synced", "correct": True},
                                  "explanation": "已保存",
                              })) as submit:
                result = await adapter._dispatch(101, SimpleNamespace(), command, "effect-submit")
            body = submit.await_args.args[3]
            self.assertEqual(body.answer, "C")
            self.assertEqual(body.expected_version, 7)
            self.assertEqual(result["receipt"]["correct"], True)

    async def test_formal_start_uses_confirmed_route_and_original_goal(self):
        session = SimpleNamespace(id="goal-1", course_id=10, original_goal="复习中序遍历")
        confirmed = object()
        step = SimpleNamespace(state="start", scope="node:6.3")
        binding = SimpleNamespace(route=SimpleNamespace(next_step=step))
        command = FormalCommand.model_validate({
            "action": "start", "goal_session_id": "goal-1", "expected_turn": 2,
            "action_option_id": "opt-1", "method": "inorder",
        })
        async with self.sessions() as db:
            adapter = FormalCommandAdapter(db)
            with patch("app.services.teaching_runtime.p5.formal.owned_session",
                       new=AsyncMock(return_value=session)), \
                 patch("app.services.teaching_runtime.p5.formal.current_confirmation",
                       new=AsyncMock(return_value=confirmed)), \
                 patch("app.services.teaching_runtime.p5.formal.bind_confirmed_route",
                       new=AsyncMock(return_value=binding)), \
                 patch.object(LearningRunService, "create",
                              new=AsyncMock(return_value={"id": "run-new"})) as create:
                result = await adapter._dispatch(101, SimpleNamespace(), command, "effect-start")
            body = create.await_args.args[2]
            self.assertEqual(result, {"id": "run-new"})
            self.assertEqual(body.scope, "node:6.3")
            self.assertEqual(body.goal, "复习中序遍历")
            self.assertEqual(body.confirmed_goal.session_id, "goal-1")
            self.assertEqual(body.confirmed_goal.version, 2)
            self.assertEqual(body.confirmed_goal.action_option_id, "opt-1")

    async def test_cross_account_cannot_reuse_effect_id(self):
        await self.seed_run(version=3)
        runtime = await self.runtime()
        accepted = await self.accept_formal(runtime, action="end", version=3)
        await runtime.run_turn(accepted.turn_id, owner="p5-test")
        async with self.sessions() as db:
            turn = await runtime._turn(101, accepted.turn_id)
            adapter = FormalCommandAdapter(db)
            with self.assertRaises(Exception) as raised:
                await adapter.execute(
                    student=102, turn=turn,
                    arguments={"action": "end", "run_id": "run-p5", "expected_version": 3},
                )
            self.assertEqual(getattr(raised.exception, "status_code", None), 404)


if __name__ == "__main__":
    unittest.main()
