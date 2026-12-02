# -*- coding: utf-8 -*-
"""P3：持久回合、执行快照、事件游标、等待恢复、取消与租约。"""
from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Course, KgGraph, Student
from app.models.teaching_runtime import LearningEvent, LearningExecution, LearningTurn
from app.schemas.teaching_runtime import (
    AcceptRuntimeTurn,
    CancelRuntimeExecution,
    ResumeRuntimeWait,
    RuntimeCommand,
)
from app.services.teaching_runtime.p3.runtime import TeachingRuntime, utcnow

LIBS = os.getenv("P2_CANDIDATE_LIBS") or os.getenv("TEACHING_RUNTIME_LIBS")
if LIBS:
    sys.path.insert(0, LIBS)
try:
    import langgraph  # noqa: F401
    LANGGRAPH_AVAILABLE = True
except Exception:
    LANGGRAPH_AVAILABLE = False


@unittest.skipUnless(LANGGRAPH_AVAILABLE, "需要 langgraph==1.2.22（P2_CANDIDATE_LIBS 或默认依赖）")
class TeachingRuntimeP3Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="合成甲"),
                Student(stu_id=102, stu_name="合成乙"),
                KgGraph(id=20, graph_name="fixture", original_filename="fixture.txt",
                        status="completed", is_public=True),
                Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
            ])
            await db.commit()

    async def runtime(self):
        self.db = self.sessions()
        self.addAsyncCleanup(self.db.close)
        return TeachingRuntime(self.db)

    def note(self, request_id="r1", text="只读骨架"):
        return AcceptRuntimeTurn(
            course_id=10, request_id=request_id, message=text,
            command=RuntimeCommand(kind="note", arguments={"text": text}),
        )

    async def test_note_turn_finishes_with_persistent_snapshot_and_events(self):
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, self.note())
        self.assertEqual(accepted.status.value, "accepted")
        turn = await self.db.get(LearningTurn, accepted.turn_id)
        self.assertEqual(turn.status, "accepted")
        snapshot = await runtime.run_turn(accepted.turn_id, owner="test-owner")
        self.assertEqual(snapshot.status.value, "finished")
        self.assertEqual(snapshot.result["text"], "只读骨架")
        page = await runtime.event_page(101, accepted.turn_id, 0)
        types = [event["type"] for event in page.events]
        self.assertEqual(types[0], "turn_accepted")
        self.assertIn("turn_started", types)
        self.assertIn("text_delta", types)
        self.assertEqual(types[-1], "turn_finished")
        seqs = [event["seq"] for event in page.events]
        self.assertEqual(seqs, sorted(seqs))
        execution = await self.db.get(LearningExecution, snapshot.execution_id)
        self.assertEqual(execution.status, "completed")
        self.assertIn("snapshot:", execution.checkpoint_ref)
        self.assertEqual(execution.snapshot["phase"], "finished")

    async def test_accept_is_idempotent_and_conflicts_on_different_payload(self):
        runtime = await self.runtime()
        body = self.note("same")
        first = await runtime.accept_turn(101, body)
        second = await runtime.accept_turn(101, body)
        self.assertTrue(second.idempotent)
        self.assertEqual(first.turn_id, second.turn_id)
        with self.assertRaises(Exception) as caught:
            await runtime.accept_turn(101, self.note("same", "另一个载荷"))
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.detail["code"], "CONFLICT_REQUEST_REPLAY")

    async def test_missing_argument_opens_wait_and_resume_creates_new_attempt(self):
        runtime = await self.runtime()
        body = AcceptRuntimeTurn(
            course_id=10, request_id="wait-1", message="帮我找资料",
            command=RuntimeCommand(kind="find_reference", arguments={}),
        )
        accepted = await runtime.accept_turn(101, body)
        waiting = await runtime.run_turn(accepted.turn_id, owner="test-owner")
        self.assertEqual(waiting.status.value, "waiting")
        self.assertIsNotNone(waiting.wait)
        self.assertEqual(waiting.wait.kind.value, "clarification")
        resumed = await runtime.resume_wait(
            101, waiting.wait.wait_id,
            ResumeRuntimeWait(request_id="resume-1", answer="BFS", expected_revision=waiting.revision),
        )
        self.assertFalse(resumed.idempotent)
        finished = await runtime.run_turn(resumed.turn_id, owner="test-owner")
        self.assertEqual(finished.status.value, "finished", finished.result)
        self.assertIn("公开资料索引", finished.result["text"])
        duplicate = await runtime.resume_wait(
            101, waiting.wait.wait_id,
            ResumeRuntimeWait(request_id="resume-1", answer="BFS"),
        )
        self.assertTrue(duplicate.idempotent)
        self.assertEqual(duplicate.turn_id, resumed.turn_id)
        with self.assertRaises(Exception) as changed_answer:
            await runtime.resume_wait(
                101, waiting.wait.wait_id,
                ResumeRuntimeWait(request_id="resume-1", answer="DFS"),
            )
        self.assertEqual(changed_answer.exception.detail["code"], "CONFLICT_REQUEST_REPLAY")

    async def test_resume_inherits_runtime_version_from_wait_turn(self):
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="wait-version", message="帮我找资料",
            command=RuntimeCommand(kind="find_reference", arguments={}),
        ))
        turn = await self.db.get(LearningTurn, accepted.turn_id)
        turn.input = {**(turn.input or {}), "_runtime_version": "p5"}
        await self.db.commit()
        waiting = await runtime.run_turn(accepted.turn_id, owner="test-owner")
        self.assertEqual(waiting.status.value, "waiting")
        resumed = await runtime.resume_wait(
            101, waiting.wait.wait_id,
            ResumeRuntimeWait(request_id="resume-version", answer="BFS"),
        )
        resumed_turn = await self.db.get(LearningTurn, resumed.turn_id)
        self.assertEqual(resumed_turn.input.get("_runtime_version"), "p5")

    async def test_cancel_waiting_turn_expires_wait_and_records_generation(self):
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="cancel-wait", message="找资料",
            command=RuntimeCommand(kind="find_reference", arguments={}),
        ))
        waiting = await runtime.run_turn(accepted.turn_id, owner="test-owner")
        result = await runtime.cancel_execution(
            101, waiting.execution_id,
            CancelRuntimeExecution(request_id="cancel-1", expected_generation=waiting.generation),
        )
        self.assertEqual(result.status.value, "cancelled")
        self.assertTrue(result.cancel_requested)
        after = await runtime.snapshot(101, accepted.turn_id)
        self.assertEqual(after.status.value, "cancelled")
        self.assertEqual(after.wait.status.value, "expired")
        page = await runtime.event_page(101, accepted.turn_id, 0)
        self.assertIn("cancel_requested", [event["type"] for event in page.events])

    async def test_conversation_lease_blocks_second_worker_until_expiry(self):
        runtime = await self.runtime()
        first = await runtime.accept_turn(101, self.note("lease-a"))
        self.assertTrue(await runtime.claim_turn(first.turn_id, owner="worker-a", lease_seconds=30))
        self.assertFalse(await runtime.claim_turn(first.turn_id, owner="worker-b", lease_seconds=30))

    async def test_reconnect_replays_only_events_after_last_seq(self):
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, self.note("reconnect"))
        await runtime.run_turn(accepted.turn_id, owner="test-owner")
        first = await runtime.event_page(101, accepted.turn_id, 0)
        self.assertGreaterEqual(len(first.events), 3)
        cursor = first.events[1]["seq"]
        replay = await runtime.event_page(101, accepted.turn_id, cursor)
        self.assertEqual([item["seq"] for item in replay.events],
                         [item["seq"] for item in first.events if item["seq"] > cursor])
        self.assertEqual(replay.events[-1]["type"], "turn_finished")
        self.assertTrue(replay.terminal)
        snapshot = await runtime.snapshot(101, accepted.turn_id)
        self.assertEqual(snapshot.status.value, "finished")

    async def test_event_cursor_expiry_and_cleanup_advance_floor(self):
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, self.note("retention"))
        await runtime.run_turn(accepted.turn_id, owner="test-owner")
        context = await runtime._context(101, 10)
        old = utcnow() - timedelta(days=40)
        events = (await self.db.execute(
            select(LearningEvent).where(LearningEvent.turn_id == accepted.turn_id)
        )).scalars().all()
        for event in events:
            event.created_at = old
        await self.db.commit()
        cleaned = await runtime.cleanup(event_retention_days=30, turn_retention_days=30)
        self.assertGreater(cleaned["events_deleted"], 0)
        await self.db.refresh(context)
        self.assertGreater(context.event_floor, 0)
        with self.assertRaises(Exception) as caught:
            await runtime.event_page(101, accepted.turn_id, 0)
        self.assertEqual(caught.exception.detail["code"], "CURSOR_EXPIRED")

    async def test_delete_tombstone_hides_turn_and_blocks_claim(self):
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, self.note("delete"))
        await runtime.run_turn(accepted.turn_id, owner="test-owner")
        deleted = await runtime.delete_turn(101, accepted.turn_id)
        self.assertTrue(deleted["deleted"])
        with self.assertRaises(Exception) as caught:
            await runtime.snapshot(101, accepted.turn_id)
        self.assertEqual(caught.exception.status_code, 404)
        self.assertFalse(await runtime.claim_turn(accepted.turn_id, owner="late-worker"))

    async def test_readonly_catalog_exposes_source_and_resumable_ports(self):
        from app.services.teaching_runtime.catalog import build_readonly_executor
        from app.services.teaching_runtime.contracts import ToolCall, ToolContext

        class FakeEvidence:
            async def read(self, ctx, args):
                return {"course_id": args.course_id, "status": "resolved", "section_uid": args.section_uid,
                        "section_name": "6.3 图的遍历"}

        class FakeSource:
            async def read(self, ctx, args):
                return {"course_id": args.course_id, "section_uid": args.section_uid,
                        "section_name": "6.3 图的遍历", "title": "教材", "chunk_id": "c1",
                        "version": "v1", "content": "可见摘录"}

        class FakeRuns:
            async def read(self, ctx, args):
                return {"course_id": args.course_id, "runs": [{"id": "run-1"}]}

        class FakeFact:
            async def read(self, ctx, args):
                return {
                    "found": True, "concept": args.concept,
                    "cards": [{"node": args.concept, "summary": "事实卡摘要"}],
                    "evidence": [{"chunk_id": 201, "quote": "教材原文"}],
                }

        executor = build_readonly_executor(
            FakeEvidence(), FakeSource(), FakeRuns(), fact_card_port=FakeFact(),
        )
        ctx = ToolContext(student_id=101, course_id=10, section_uid="fixture:node")
        source = await executor.execute(ToolCall(
            tool_call_id="c-source", name="read_visible_source", version="1.0.0",
            arguments={"course_id": 10, "section_uid": "fixture:node"},
        ), ctx)
        self.assertTrue(source.ok, source.error)
        self.assertEqual(source.data["content"], "可见摘录")
        runs = await executor.execute(ToolCall(
            tool_call_id="c-runs", name="list_resumable_runs", version="1.0.0",
            arguments={"course_id": 10},
        ), ctx)
        self.assertTrue(runs.ok, runs.error)
        self.assertEqual(runs.data["runs"][0]["id"], "run-1")
        trace = await executor.execute(ToolCall(
            tool_call_id="c-trace", name="compare_trace", version="1.0.0",
            arguments={
                "algorithm": "bfs", "edges": [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]],
                "start": "A", "checkpoints": [{"step": 3, "queue": ["D"]}],
            },
        ), ctx)
        self.assertTrue(trace.ok, trace.error)
        self.assertEqual((trace.data["status"], trace.data["expected"]), ("difference", ["C", "D"]))
        self.assertEqual(trace.data["rule"], "bfs.undirected.expansion.v1")
        denied = await executor.execute(ToolCall(
            tool_call_id="c-denied", name="read_visible_source", version="1.0.0",
            arguments={"course_id": 10, "section_uid": "other"},
        ), ctx)
        self.assertFalse(denied.ok)
        self.assertEqual(denied.error.code.value, "FORBIDDEN_SCOPE")
        fact = await executor.execute(ToolCall(
            tool_call_id="c-fact", name="read_fact_card", version="1.0.0",
            arguments={"course_id": 10, "concept": "快速排序"},
        ), ctx)
        self.assertTrue(fact.ok, fact.error)
        self.assertEqual(fact.data["concept"], "快速排序")
        self.assertEqual(fact.data["evidence"][0]["chunk_id"], 201)
        guarded = await executor.execute(ToolCall(
            tool_call_id="c-fact-guarded", name="read_fact_card", version="1.0.0",
            arguments={"course_id": 10, "concept": "快速排序"},
        ), ToolContext(student_id=101, course_id=10, independent_check_active=True))
        self.assertFalse(guarded.ok)
        self.assertEqual(guarded.error.code.value, "INDEPENDENT_CHECK_PROTECTED")

    async def test_snapshot_is_scoped_to_owner(self):
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, self.note("scope"))
        with self.assertRaises(Exception) as caught:
            await runtime.snapshot(102, accepted.turn_id)
        self.assertEqual(caught.exception.status_code, 404)

    async def test_deterministic_example_tool_produces_validated_artifact(self):
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="example", message="哈夫曼",
            command=RuntimeCommand(kind="simulate_example", arguments={
                "algorithm": "huffman", "weights": [5, 7, 10],
            }),
        ))
        snapshot = await runtime.run_turn(accepted.turn_id, owner="test-owner")
        self.assertEqual(snapshot.status.value, "finished")
        self.assertTrue(snapshot.artifacts)
        self.assertEqual(snapshot.artifacts[0].type, "simulate_example")
        self.assertEqual(snapshot.artifacts[0].status.value, "validated")
        self.assertIn("steps", snapshot.artifacts[0].data)

    async def test_model_step_is_optional_and_unavailable_is_explicit(self):
        from unittest.mock import patch
        from app.core.config import settings
        from app.services.teaching_runtime.model_step import ModelStepDecision

        class StubModel:
            async def decide(self, **kwargs):
                return ModelStepDecision(kind="tool", tool="find_reference", arguments={"query": "BFS"})

        class BrokenModel:
            async def decide(self, **kwargs):
                raise RuntimeError("provider down")

        runtime = await self.runtime()
        with patch.object(settings, "TEACHING_RUNTIME_MODEL_STEP_ENABLED", True):
            accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
                course_id=10, request_id="model-ok", message="BFS 怎么复习",
            ))
            snapshot = await (TeachingRuntime(self.db, model_step=StubModel())).run_turn(
                accepted.turn_id, owner="test-owner")
            self.assertEqual(snapshot.status.value, "finished")
            self.assertEqual(snapshot.artifacts[0].type, "find_reference")
            broken = await runtime.accept_turn(101, AcceptRuntimeTurn(
                course_id=10, request_id="model-broken", message="BFS 怎么复习",
            ))
            failed = await (TeachingRuntime(self.db, model_step=BrokenModel())).run_turn(
                broken.turn_id, owner="test-owner")
            self.assertEqual(failed.status.value, "failed")
            self.assertEqual(failed.error["code"], "MODEL_UNAVAILABLE")

    async def test_recovery_scan_run_accepted_turn_and_expired_lease(self):
        from app.models.teaching_runtime import LearningTurn
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, self.note("recover"))
        turn = await self.db.get(LearningTurn, accepted.turn_id)
        turn.status = "running"
        turn.lease_owner = "dead-worker"
        turn.lease_expires_at = utcnow() - timedelta(seconds=1)
        await self.db.commit()
        recovered = await runtime.recover_once()
        self.assertIn(accepted.turn_id, recovered)
        snapshot = await runtime.snapshot(101, accepted.turn_id)
        self.assertEqual(snapshot.status.value, "finished")
        self.assertGreaterEqual(snapshot.execution_id is not None, True)

    async def test_takeover_increments_generation_and_blocks_old_executor(self):
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, self.note("takeover", "接管测试"))
        self.assertTrue(await runtime.claim_turn(accepted.turn_id, owner="worker-a", lease_seconds=5))
        async with self.sessions() as other:
            stalled = TeachingRuntime(other)
            turn = await stalled._turn(101, accepted.turn_id)
            execution = await stalled._begin_execution(turn)
            old_execution_id = execution.id
            state = await stalled._initial_state(turn)
            state["partial_replies"] = ["A 已查到的资料"]
            await stalled._save_snapshot(turn, execution, state)
            turn = await stalled._turn(101, accepted.turn_id)
            turn.lease_expires_at = utcnow() - timedelta(seconds=1)
            await other.commit()
            self.assertTrue(await runtime.claim_turn(accepted.turn_id, owner="worker-b", lease_seconds=5))
            resumed = await runtime.run_turn(accepted.turn_id, owner="worker-b")
            self.assertEqual(resumed.status.value, "finished", resumed.result)
            self.assertEqual(resumed.generation, 2)
            with self.assertRaises(Exception) as late:
                await stalled._save_snapshot(turn, execution, {**state, "text": "旧执行器覆盖"})
            self.assertEqual(late.exception.__class__.__name__, "ExecutionLost")
        page = await runtime.event_page(101, accepted.turn_id, 0)
        types = [event["type"] for event in page.events]
        self.assertEqual(types.count("turn_finished"), 1)
        superseded = await runtime.db.get(LearningExecution, old_execution_id)
        self.assertEqual((superseded.status, superseded.error_code),
                         ("failed", "EXECUTION_SUPERSEDED"))

    async def test_cancel_then_takeover_has_one_cancelled_terminal(self):
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, self.note("cancel-takeover"))
        self.assertTrue(await runtime.claim_turn(accepted.turn_id, owner="worker-a", lease_seconds=5))
        async with self.sessions() as other:
            stalled = TeachingRuntime(other)
            turn = await stalled._turn(101, accepted.turn_id)
            execution = await stalled._begin_execution(turn)
            state = await stalled._initial_state(turn)
            await stalled._save_snapshot(turn, execution, state)
            cancelled = await runtime.cancel_execution(
                101, execution.id, CancelRuntimeExecution(request_id="cancel-takeover-1"),
            )
            self.assertEqual(cancelled.status.value, "running")
            turn = await stalled._turn(101, accepted.turn_id)
            turn.lease_expires_at = utcnow() - timedelta(seconds=1)
            await other.commit()
            final = await runtime.run_turn(accepted.turn_id, owner="worker-b")
            self.assertEqual(final.status.value, "cancelled")
        page = await runtime.event_page(101, accepted.turn_id, 0)
        self.assertEqual([item["type"] for item in page.events].count("turn_finished"), 1)

    async def test_snapshot_compaction_keeps_action_budget_and_refs(self):
        from unittest.mock import patch
        from app.core.config import settings
        runtime = await self.runtime()
        state = {
            "phase": "decided", "status": "running", "steps": 3,
            "current_action": {"capability": "practice", "instruction": "继续这道题"},
            "pending_actions": [{"capability": "tutor", "instruction": "答完再讲"}],
            "budget": {"model_calls": 2, "tool_calls": 1, "tokens": 99},
            "artifacts": [{"artifact_id": "a1", "type": "find_reference",
                           "source_refs": ["tool:find_reference:1.0.0"]}],
            "partial_replies": ["已完成前半段"],
            "teaching": {"huge": "x" * 5000},
            "message": "m" * 5000,
            "tool_result": {"huge": "y" * 5000},
        }
        with patch.object(settings, "TEACHING_RUNTIME_SNAPSHOT_MAX_BYTES", 1200):
            compact = runtime._compact_snapshot(state)
        self.assertEqual(compact["current_action"], state["current_action"])
        self.assertEqual(compact["pending_actions"], state["pending_actions"])
        self.assertEqual(compact["budget"], state["budget"])
        self.assertEqual(compact["artifacts"], state["artifacts"])
        self.assertNotIn("teaching", compact)
        self.assertLessEqual(len(json.dumps(compact, ensure_ascii=False).encode("utf-8")), 1200)

    async def test_turn_deadline_fails_with_partial_results(self):
        from unittest.mock import patch
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, self.note("deadline", "截止时间"))
        with patch.object(runtime, "_deadline_from_snapshot", return_value=1.0):
            snapshot = await runtime.run_turn(accepted.turn_id, owner="deadline-worker")
        self.assertEqual(snapshot.status.value, "failed")
        self.assertEqual(snapshot.error["code"], "TURN_DEADLINE_EXCEEDED")
        page = await runtime.event_page(101, accepted.turn_id, 0)
        self.assertEqual([item["type"] for item in page.events].count("turn_finished"), 1)

    async def test_cancel_running_generation_ignores_late_result(self):
        from sqlalchemy import select
        runtime = await self.runtime()
        accepted = await runtime.accept_turn(101, self.note("late"))
        await runtime._begin_execution(await runtime._turn(101, accepted.turn_id))
        result = await runtime.cancel_execution(
            101, (await self.db.execute(
                select(LearningExecution).where(LearningExecution.turn_id == accepted.turn_id)
            )).scalars().first().id,
            CancelRuntimeExecution(request_id="cancel-late", expected_generation=0),
        )
        self.assertEqual(result.status.value, "running")
        snapshot = await runtime.run_turn(accepted.turn_id, owner="test-owner")
        self.assertEqual(snapshot.status.value, "cancelled")
        page = await runtime.event_page(101, accepted.turn_id, 0)
        types = [event["type"] for event in page.events]
        self.assertIn("cancel_requested", types)
        self.assertIn("late_result_ignored", types)



if __name__ == "__main__":
    unittest.main()
