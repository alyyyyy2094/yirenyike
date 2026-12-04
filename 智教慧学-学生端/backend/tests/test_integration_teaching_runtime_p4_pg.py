# -*- coding: utf-8 -*-
"""P4 真实 PostgreSQL 集成：教学状态列、专家审计表、租约与多步回合。

设置 TEST_TEACHING_RUNTIME_POSTGRES_URL 或 INTEGRATION_DATABASE_URL 后运行；
默认使用随机 schema，不触碰业务表；SQLite 用例不能替代。
"""
from __future__ import annotations

import asyncio
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.database import Base
from app.core.config import settings
from app.models import Course, KgGraph, Student
from app.models.teaching_runtime import LearningExpertCall, LearningTurn
from app.schemas.teaching_runtime import AcceptRuntimeTurn, CreateRuntimeConversation, ResumeRuntimeWait
from app.services.teaching_runtime.p4.decisions import TeachingDecision
from app.services.teaching_runtime.p4.experts import FakeExpertPort
from app.services.teaching_runtime.p4.runtime import P4TeachingRuntime
from integration_guard import guarded_database_url

PG_URL = os.getenv("TEST_TEACHING_RUNTIME_POSTGRES_URL") or os.getenv("INTEGRATION_DATABASE_URL")
if PG_URL:
    PG_URL = guarded_database_url(PG_URL)


class FakeCoordinator:
    def __init__(self):
        self.decisions = [
            {"kind": "tool", "strategy": "recalculate", "rationale": "真实 PG 多步",
             "action": {"name": "simulate_example", "arguments": {
                 "algorithm": "bfs", "edges": [["A", "B"]], "start": "A"}}},
            {"kind": "expert", "strategy": "prerequisite", "rationale": "读取诊断建议",
             "expert": {"role": "diagnosis", "purpose": "explain_recent_error",
                        "input_refs": [], "question": "错因是什么？"}},
            {"kind": "finish", "strategy": "finish", "reply": "真实 PG 完成。"},
        ]

    async def decide(self, *, student_id: int, payload: dict):
        raw = self.decisions.pop(0) if self.decisions else {
            "kind": "finish", "strategy": "finish", "reply": "完成。"}
        return TeachingDecision.model_validate(raw), {"prompt_tokens": 1, "completion_tokens": 1}


@unittest.skipUnless(PG_URL, "需要 TEST_TEACHING_RUNTIME_POSTGRES_URL 或 INTEGRATION_DATABASE_URL 指向隔离 PostgreSQL")
class TeachingRuntimeP4PostgresTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.flag = patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True)
        self.flag.start()
        self.addCleanup(self.flag.stop)
        self.schema = "verify_p4_" + uuid4().hex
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
                KgGraph(id=920, graph_name="p4-fixture", original_filename="fixture.txt",
                        status="completed", is_public=True),
            ])
            await db.flush()
            db.add(Course(course_id=910, course_name="数据结构", kg_id=920, is_public=True))
            await db.commit()

    async def test_checkpoint_pilot_parallel_chats_reserve_distinct_questions(self):
        self.enterContext(patch.object(settings, "TEACHING_RUNTIME_CAPABILITIES_ENABLED", True))
        self.enterContext(patch.object(settings, "TEACHING_RUNTIME_CHECKPOINT_PILOT", "shadow"))

        async def issue(method, number):
            async with self.sessions() as db:
                runtime = P4TeachingRuntime(db, coordinator=FakeCoordinator(), experts=FakeExpertPort())
                chat = await runtime.create_conversation(901, CreateRuntimeConversation(course_id=910))
                accepted = await runtime.accept_turn(901, AcceptRuntimeTurn(
                    course_id=910, conversation_id=chat.id, request_id=f"pg-pilot-{number}",
                    message=f"{method}带练", capability="auto",
                ))
                snap = await runtime.run_turn(accepted.turn_id, owner=f"pg-pilot-instance-{number}")
                self.assertIsNotNone(snap.wait, snap.result)
                saved = await db.get(LearningTurn, snap.turn_id, populate_existing=True)
                return snap, saved.wait_payload["checkpoint_pilot"]["seen"][-1]

        for offset, method in ((0, "BFS"), (2, "快排")):
            first, second = await asyncio.wait_for(asyncio.gather(
                issue(method, offset), issue(method, offset + 1),
            ), timeout=15)
            self.assertNotEqual(first[1], second[1])
            async with self.sessions() as db:
                runtime = P4TeachingRuntime(db, coordinator=FakeCoordinator(), experts=FakeExpertPort())
                resumed = await runtime.resume_wait(901, first[0].wait.wait_id, ResumeRuntimeWait(
                    request_id=f"pg-pilot-resume-{offset}", answer="结束小测",
                ))
                result = await runtime.run_turn(resumed.turn_id, owner="pg-pilot-restart")
                self.assertEqual(result.status.value, "finished", result.result)
                self.assertIn("已结束这道题", result.result["response_text"])

    async def test_teaching_state_and_expert_audit_on_real_postgres(self):
        async with self.sessions() as db:
            runtime = P4TeachingRuntime(
                db, coordinator=FakeCoordinator(), experts=FakeExpertPort({"diagnosis": {
                    "proposal": {"summary": "暂定：入队标记混用", "hypotheses": [{"claim": "入队标记混用"}]},
                }}),
            )
            accepted = await runtime.accept_turn(901, AcceptRuntimeTurn(
                course_id=910, request_id="pg-p4-turn", message="按 BFS 复算并解释",
            ))
            snapshot = await runtime.run_turn(accepted.turn_id, owner="pg-p4-a")
            self.assertEqual(snapshot.status.value, "finished", snapshot.result)
            state = await runtime.teaching_state(901, 910)
            self.assertGreaterEqual(state["version"], 1)
            self.assertTrue(any(item["kind"] == "simulate_example" for item in state["evidence"]))
            self.assertTrue(any(item["kind"] == "expert:diagnosis" for item in state["evidence"]))
            rows = (await db.execute(
                select(LearningExpertCall).where(LearningExpertCall.turn_id == accepted.turn_id)
            )).scalars().all()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].status, "completed")
            self.assertEqual(rows[0].usage["model_requests"], 1)
            foreign = await runtime.teaching_state(902, 910)
            self.assertEqual(foreign["version"], 0)


if __name__ == "__main__":
    unittest.main()
