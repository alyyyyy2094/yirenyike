# -*- coding: utf-8 -*-
"""AM-08 退场后旧 P4/P5 回合仍可读：快照扩展字段与教学状态从存储回填。"""
from __future__ import annotations

import unittest

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Course, KgGraph, Student
from app.models.learning_run import LearningWorkspaceContext
from app.models.teaching_runtime import (
    LearningConversation,
    LearningEvent,
    LearningExpertCall,
    LearningExecution,
    LearningTurn,
)
from app.schemas.teaching_runtime import TurnStatus
from app.services.teaching_runtime.p3.runtime import TeachingRuntime


async def _make_engine():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine


class LegacyP4ReadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = await _make_engine()
        self.addAsyncCleanup(self.engine.dispose)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=901, stu_name="旧回合甲"),
                KgGraph(id=920, graph_name="legacy-fixture", original_filename="f.txt",
                        status="completed", is_public=True),
            ])
            await db.flush()
            db.add(Course(course_id=910, course_name="数据结构", kg_id=920, is_public=True))
            await db.commit()

    async def _seed_p4_turn(self, db, *, conversation_id: str, teaching_state: dict | None):
        turn = LearningTurn(
            id="turn-legacy", stu_id=901, conversation_id=conversation_id,
            request_id="legacy-req", payload_hash="h", kind="auto",
            status=TurnStatus.FINISHED.value, revision=1, generation=1,
            input={"_runtime_version": "p4", "message": "旧回合"},
            result={}, last_event_seq=1,
        )
        execution = LearningExecution(
            id="exec-legacy", turn_id="turn-legacy", attempt_no=1, generation=1,
            status="completed", snapshot={"budget": {"model_calls": 2, "tool_calls": 1}},
        )
        expert = LearningExpertCall(
            id="exp-legacy", stu_id=901, conversation_id=conversation_id,
            turn_id="turn-legacy", role="diagnosis", purpose="核对 BFS",
            request_hash="rh", status="completed", latency_ms=12, output={},
        )
        db.add_all([turn, execution, expert])
        context = LearningWorkspaceContext(
            stu_id=901, course_id=910, revision=1,
            teaching_state=teaching_state or {}, teaching_version=3,
        )
        db.add(context)
        await db.commit()

    async def test_snapshot_includes_p4_fields_for_legacy_turn(self):
        async with self.sessions() as db:
            await self._seed_p4_turn(db, conversation_id="course:901:910", teaching_state={
                "schema_version": "teaching-state/1.0.0", "version": 2,
                "capability": "practice",
                "strategy": {"intent": "explain", "status": "active"},
                "hypotheses": [{"id": "h1", "claim": "队列状态不稳", "status": "proposed"}],
                "budget": {"model_calls": 1, "tool_calls": 2},
            })
            snapshot = await TeachingRuntime(db).snapshot(901, "turn-legacy")
        self.assertEqual(snapshot.capability, "practice")
        self.assertEqual(snapshot.strategy, "explain")
        self.assertEqual(snapshot.teaching_state_version, 3)
        self.assertEqual(snapshot.hypotheses[0]["id"], "h1")
        self.assertEqual(snapshot.budget["tool_calls"], 2)
        self.assertEqual(snapshot.turn_budget["model_calls"], 2)
        self.assertEqual([row["id"] for row in snapshot.expert_calls], ["exp-legacy"])

    async def test_p3_turn_keeps_base_snapshot(self):
        async with self.sessions() as db:
            turn = LearningTurn(
                id="turn-p3", stu_id=901, conversation_id="course:901:910",
                request_id="p3-req", payload_hash="h2", kind="auto",
                status=TurnStatus.FINISHED.value, revision=1, generation=1,
                input={"_runtime_version": "p3", "message": "新回合"}, result={},
            )
            db.add(turn)
            await db.commit()
            snapshot = await TeachingRuntime(db).snapshot(901, "turn-p3")
        self.assertEqual(snapshot.hypotheses, [])
        self.assertEqual(snapshot.expert_calls, [])
        self.assertEqual(snapshot.teaching_state_version, 0)


if __name__ == "__main__":
    unittest.main()
