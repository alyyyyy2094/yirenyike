# -*- coding: utf-8 -*-
"""P4：教学状态、协调者多步循环、按需专家、条件失效与预算。"""
from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base
from app.models import Course, KgGraph, Student
from app.models.learning_run import LearningActivity, LearningCatalog, LearningResource, LearningRun
from app.models.teaching_runtime import LearningExpertCall
from app.schemas.teaching_runtime import (
    AcceptRuntimeTurn, CreateRuntimeConversation, ResumeRuntimeWait, RuntimeCommand, RuntimeReadingFocus,
)
from app.services.learning_catalog import resource_version
from app.services.learning_reading_guide import reading_guide
from app.services.security import wrap_untrusted
from app.services.teaching_runtime.p4.checkpoint_coaching import (
    checkpoint_review_from_message,
    hash_probe_check_from_message,
    kmp_next_check_from_message,
)
from app.services.teaching_runtime.p4.coordinator import CoordinatorError, student_reply_prefix, validate_decision
from app.services.teaching_runtime.p4.decisions import TeachingDecision
from app.services.teaching_runtime.p4.experts import FakeExpertPort
from app.services.teaching_runtime.p4.preflight import (
    bfs_drawing_check_from_message,
    circular_queue_check_from_message,
    graph_algorithm_check_from_message,
    shortest_path_check_from_message,
)
from app.services.teaching_runtime.p4.runtime import P4TeachingRuntime, _defer_goal_scope
from app.services.teaching_runtime.p4.state import (
    TeachingState,
    add_artifact,
    add_evidence,
    apply_condition_update,
    dump_state,
    empty_state,
    load_state,
    model_state,
    upsert_hypothesis,
)


def test_stream_preview_accepts_only_the_public_top_level_reply():
    metadata, preview = student_reply_prefix(
        r'{"kind":"respond","strategy":"explain","rationale":"内部备注 \"reply\"","reply":"第一段\n第二段\u4e'
    )
    assert metadata["kind"] == "respond"
    assert preview == "第一段\n第二段"
    assert student_reply_prefix('{"rationale":"内部备注","reply":"缺少已知类型') is None
    assert student_reply_prefix('{"kind":"tool","strategy":"explain","reply":"工具参数') is None
    assert student_reply_prefix('{"kind":"respond","nested":{"reply":"内部备注"}}') is None


class FakeCoordinator:
    def __init__(self, decisions: list[dict], *, fail_times: int = 0):
        self.decisions = list(decisions)
        self.fail_times = fail_times
        self.payloads: list[dict] = []

    async def decide(self, *, student_id: int, payload: dict):
        self.payloads.append(payload)
        if self.fail_times > 0:
            self.fail_times -= 1
            raise CoordinatorError("协调者瞬时不可用", "MODEL_UNAVAILABLE")
        raw = self.decisions.pop(0) if self.decisions else {
            "kind": "finish", "strategy": "finish", "reply": "本轮已完成。",
        }
        return TeachingDecision.model_validate(raw), {"prompt_tokens": 10, "completion_tokens": 5}


class P4TeachingRuntimeTests(unittest.IsolatedAsyncioTestCase):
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
        self.flag = patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True)
        self.flag.start()
        self.addCleanup(self.flag.stop)

    async def runtime(self, decisions: list[dict], experts=None, *, fail_times: int = 0):
        self.db = self.sessions()
        self.addAsyncCleanup(self.db.close)
        self.coordinator = FakeCoordinator(decisions, fail_times=fail_times)
        self.experts = experts or FakeExpertPort()
        return P4TeachingRuntime(self.db, coordinator=self.coordinator, experts=self.experts)

    async def accept(self, runtime, request_id="p4-turn", message="帮我看看 BFS"):
        return await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id=request_id, message=message,
        ))

    async def seed_evidence(self, runtime, *, ref="tool:seed", kind="read_learning_evidence"):
        context = await runtime._context(101, 10, lock=True)
        state = load_state(context.teaching_state)
        add_evidence(state, kind=kind, ref=ref, summary="已读取本人小节证据")
        context.teaching_state = dump_state(state)
        context.teaching_version = int(context.teaching_version or 0) + 1
        await self.db.commit()

    async def test_multi_step_tool_then_finish_and_persist_teaching_state(self):
        runtime = await self.runtime([
            {
                "kind": "tool", "strategy": "recalculate", "rationale": "先做确定性演算",
                "action": {"name": "simulate_example", "arguments": {
                    "algorithm": "bfs", "edges": [["A", "B"], ["A", "C"]], "start": "A",
                }},
            },
            {"kind": "finish", "strategy": "finish", "reply": "已完成 BFS 演算。"},
        ])
        accepted = await self.accept(runtime)
        snapshot = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(snapshot.status.value, "finished", snapshot.result)
        self.assertEqual(snapshot.result["text"], "已完成 BFS 演算。")
        lesson = snapshot.result["render_hints"]["lesson"]
        self.assertEqual(lesson["visuals"][0]["bfs"], ["A", "B", "C"])
        replay = await runtime.snapshot(101, accepted.turn_id)
        self.assertEqual(replay.result["render_hints"]["lesson"], lesson)
        self.assertIn("teaching", snapshot.result)
        state = await runtime.teaching_state(101, 10)
        self.assertGreaterEqual(state["version"], 1)
        self.assertGreaterEqual(state["budget"]["tool_calls"], 1)
        self.assertTrue(any(item["kind"] == "simulate_example" for item in state["evidence"]))
        page = await runtime.event_page(101, accepted.turn_id, 0)
        types = [event["type"] for event in page.events]
        self.assertIn("tool_started", types)
        self.assertIn("tool_finished", types)
        self.assertIn("strategy_selected", types)
        self.assertIn("teaching_state_updated", types)
        self.assertIn("lesson_view_ready", types)
        self.assertLess(types.index("artifact_validated"), types.index("lesson_view_ready"))
        self.assertLess(types.index("lesson_view_ready"), types.index("turn_finished"))
        view_event = next(event for event in page.events if event["type"] == "lesson_view_ready")
        self.assertEqual(view_event["data"]["visual"]["kind"], "traversal")
        self.assertTrue(view_event["data"]["visual"]["artifact_id"])
        replay = await runtime.event_page(101, accepted.turn_id, view_event["seq"] - 1)
        self.assertIn("lesson_view_ready", [event["type"] for event in replay.events])
        after = await runtime.event_page(101, accepted.turn_id, view_event["seq"])
        self.assertNotIn("lesson_view_ready", [event["type"] for event in after.events])
        self.assertIn("turn_finished", types)
        self.assertTrue(self.coordinator.payloads[0]["teaching_state"])

    def test_circular_queue_preflight_parses_checkpoint_and_correction(self):
        check = circular_queue_check_from_message(
            "循环队列容量 4，约定 front 指向队头元素、rear 指向下一个空位。操作依次是入队 1、入队 2、出队、入队 3。"
            "我记录第 3 个操作（出队）完成后 front=0、rear=3、count=2，请核对。"
        )
        self.assertEqual((check.capacity, check.operations), (4, [1, 2, None, 3]))
        self.assertEqual((check.checkpoint_step, check.checkpoint), (3, (0, 3, 2)))
        corrected = circular_queue_check_from_message(
            "循环队列我原来按容量 4 算，现在更正：容量是 5。操作入队 1、入队 2、入队 3、入队 4、出队、入队 5 后，"
            "front、rear、count 分别是多少？并说明与容量 4 的差异。"
        )
        self.assertEqual((corrected.old_capacity, corrected.capacity), (4, 5))
        self.assertEqual(corrected.operations, [1, 2, 3, 4, None, 5])

    async def test_same_tool_parameters_cannot_repeat_after_another_call(self):
        def simulation(edges):
            return {
                "kind": "tool", "strategy": "recalculate", "rationale": "核对 BFS",
                "action": {"name": "simulate_example", "arguments": {
                    "algorithm": "bfs", "edges": edges, "start": "A",
                }},
            }

        first = simulation([["A", "B"], ["A", "C"]])
        second = simulation([["A", "B"], ["B", "C"]])
        runtime = await self.runtime([first, second, first, first])
        runtime._ensure_goal_scope = AsyncMock(side_effect=lambda turn, state: state)
        with patch.object(settings, "TEACHING_RUNTIME_COORDINATOR_MODEL_CALLS", 4):
            accepted = await self.accept(runtime, "distinct-tool-calls")
            snapshot = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(snapshot.status.value, "finished", snapshot.result)
        self.assertEqual(snapshot.result["usage"]["tool_calls"], 2)
        self.assertEqual(len([a for a in snapshot.artifacts if a.type == "simulate_example"]), 2)
        self.assertTrue(any(a.type == "teaching_partial" for a in snapshot.artifacts))
        self.assertIn("相同工具", self.coordinator.payloads[-1]["repair_error"])

    async def test_circular_queue_preflight_finishes_without_model(self):
        runtime = await self.runtime([])
        accepted = await self.accept(
            runtime, "p4-queue-preflight",
            "循环队列容量 4，约定 front 指向队头元素、rear 指向下一个空位。操作依次是入队 1、入队 2、出队、入队 3。"
            "我记录第 3 个操作（出队）完成后 front=0、rear=3、count=2，请核对。",
        )
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertIn("front=1、rear=2、count=1", done.result["text"])
        self.assertIn("第一个可观察偏差", done.result["text"])
        self.assertEqual(len(self.coordinator.payloads), 0)

    async def test_circular_queue_capacity_correction_preflight(self):
        runtime = await self.runtime([])
        accepted = await self.accept(
            runtime, "p4-queue-capacity",
            "循环队列我原来按容量 4 算，现在更正：容量是 5。操作入队 1、入队 2、入队 3、入队 4、出队、入队 5 后，"
            "front、rear、count 分别是多少？并说明与容量 4 的差异。",
        )
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        text = done.result["text"]
        self.assertIn("容量 4", text)
        self.assertIn("容量 5", text)
        self.assertIn("rear 首次回绕", text)
        self.assertIn("rear=1", text)
        self.assertIn("rear=0", text)
        self.assertEqual(len(self.coordinator.payloads), 0)

    async def test_stack_sequence_preflight_uses_deterministic_tool(self):
        runtime = await self.runtime([
            {"kind": "finish", "strategy": "finish", "reply": "栈题已完成。"},
        ])
        accepted = await self.accept(
            runtime, "p4-stack",
            "依次把 A、B、C 压入栈，然后连续出栈两次。第二次出栈的是谁？栈里还剩什么？",
        )
        snapshot = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(snapshot.status.value, "finished", snapshot.result)
        state = await runtime.teaching_state(101, 10)
        self.assertTrue(any(item["kind"] == "simulate_example" for item in state["evidence"]))
        self.assertGreaterEqual(state["budget"]["tool_calls"], 1)
        # 确定性前置 + 确定性收尾：模型不再决定或空转。
        self.assertEqual(len(self.coordinator.payloads), 0)
        self.assertIn("第二次出栈的是 B", snapshot.result["text"])
        self.assertIn("A", snapshot.result["text"])

    async def test_explicit_demo_view_is_retracted_before_learner_wait(self):
        runtime = await self.runtime([
            {"kind": "tool", "strategy": "recalculate", "rationale": "先演示 BFS",
             "action": {"name": "simulate_example", "arguments": {
                 "algorithm": "bfs", "edges": [["A", "B"], ["A", "C"]], "start": "A",
             }}},
            {"kind": "wait", "strategy": "predict", "rationale": "等学生预测",
             "wait": {"kind": "learner_answer", "prompt": "接下来访问谁？",
                      "expected_fields": ["node"]}},
        ])
        chat = await runtime.create_conversation(101, CreateRuntimeConversation(course_id=10))
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="p4-provisional", conversation_id=chat.id,
            message="请演示 BFS 的思路。", capability="tutor",
        ))
        waiting = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(waiting.status.value, "waiting", waiting.result)
        page = await runtime.event_page(101, accepted.turn_id, 0)
        types = [event["type"] for event in page.events]
        self.assertIn("lesson_view_ready", types)
        self.assertIn("lesson_view_retracted", types)
        self.assertIn("wait", types)
        self.assertLess(types.index("lesson_view_ready"), types.index("lesson_view_retracted"))
        self.assertLess(types.index("lesson_view_retracted"), types.index("wait"))
        view = next(event for event in page.events if event["type"] == "lesson_view_ready")
        retracted = next(event for event in page.events if event["type"] == "lesson_view_retracted")
        self.assertTrue(view["data"].get("provisional"))
        self.assertEqual(retracted["data"]["artifact_id"], view["data"]["visual"]["artifact_id"])

    async def test_partition_prediction_hides_future_frames_in_event_and_snapshot(self):
        runtime = await self.runtime([
            {"kind": "tool", "strategy": "recalculate", "rationale": "先算出当前输入的轨迹",
             "action": {"name": "simulate_example", "arguments": {
                 "algorithm": "quick_partition", "values": [6, 3, 8, 2, 7, 1],
             }}},
            {"kind": "wait", "strategy": "predict", "rationale": "等待学生预测",
             "wait": {"kind": "learner_answer", "prompt": "枢轴最后在哪个下标？",
                      "expected_fields": ["index"]}},
        ])
        accepted = await self.accept(runtime, "p4-pit", "用快排挖坑法 [6,3,8,2,7,1]，让我猜一次")
        waiting = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(waiting.status.value, "waiting")
        artifact = next(a for a in waiting.artifacts if a.type == "simulate_example")
        self.assertEqual(artifact.data["initial"]["values"], [6, 3, 8, 2, 7, 1])
        self.assertNotIn("steps", artifact.data)
        page = await runtime.event_page(101, accepted.turn_id)
        event = next(e for e in page.events if e["type"] == "artifact_validated")
        self.assertNotIn("steps", event["data"]["data"])
        self.assertNotIn("lesson_view_ready", [item["type"] for item in page.events])
        replay = await runtime.snapshot(101, accepted.turn_id)
        self.assertEqual(replay.artifacts, waiting.artifacts)

    async def test_wait_learner_answer_then_resume(self):
        runtime = await self.runtime([
            {
                "kind": "wait", "strategy": "predict", "rationale": "先让学生预测",
                "evidence_refs": [],
                "wait": {"kind": "learner_answer", "prompt": "下一次出队的是谁？",
                         "expected_fields": ["node", "queue"]},
            },
            {"kind": "finish", "strategy": "finish", "reply": "预测已记录。"},
        ])
        accepted = await self.accept(runtime, "p4-wait")
        await self.seed_evidence(runtime)
        waiting = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(waiting.status.value, "waiting")
        self.assertIsNotNone(waiting.wait)
        self.assertEqual(waiting.wait.kind.value, "learner_answer")
        resumed = await runtime.resume_wait(101, waiting.wait.wait_id, ResumeRuntimeWait(
            request_id="p4-resume", answer="B", answer_kind="prediction",
            structured_answer={"node": "B", "queue": ["C"]},
            expected_revision=waiting.revision,
        ))
        done = await runtime.run_turn(resumed.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        observation = self.coordinator.payloads[-1]["last_observation"]
        self.assertEqual(observation["kind"], "learner_answer")
        self.assertEqual(observation["answer_kind"], "prediction")
        self.assertEqual(observation["structured_answer"]["node"], "B")

    async def test_expert_call_is_audited_and_evidence_is_added(self):
        expert = FakeExpertPort({"diagnosis": {
            "proposal": {"summary": "暂定：入队标记与访问标记混用",
                         "hypotheses": [{"claim": "访问标记与入队标记混用"}]},
            "citations": [{"source": "attempt", "ref": "attempt:1"}],
        }})
        runtime = await self.runtime([
            {
                "kind": "expert", "strategy": "prerequisite", "rationale": "需要诊断先修",
                "expert": {"role": "diagnosis", "purpose": "explain_recent_error",
                           "input_refs": [], "question": "错因更可能是什么？"},
            },
            {"kind": "finish", "strategy": "finish", "reply": "已取得诊断提议。"},
        ], experts=expert)
        accepted = await self.accept(runtime, "p4-expert")
        await self.seed_evidence(runtime, ref="attempt:1", kind="submitted_attempt")
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        rows = (await self.db.execute(select(LearningExpertCall))).scalars().all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].role, "diagnosis")
        self.assertEqual(rows[0].status, "completed")
        self.assertEqual(rows[0].usage["model_requests"], 1)
        state = await runtime.teaching_state(101, 10)
        self.assertTrue(any(item["kind"] == "expert:diagnosis" for item in state["evidence"]))
        self.assertTrue(any(item["claim"] == "访问标记与入队标记混用" for item in state["hypotheses"]))
        page = await runtime.event_page(101, accepted.turn_id, 0)
        types = [event["type"] for event in page.events]
        self.assertIn("expert_started", types)
        self.assertIn("expert_finished", types)

    async def test_tree_inorder_simulation_is_readonly(self):
        runtime = await self.runtime([
            {
                "kind": "tool", "strategy": "recalculate", "rationale": "中序遍历确定性复算",
                "action": {"name": "simulate_example", "arguments": {
                    "algorithm": "tree_inorder", "root": "A",
                    "children": {"A": {"left": "B", "right": "C"},
                                 "B": {"left": None, "right": None},
                                 "C": {"left": None, "right": None}},
                }},
            },
            {"kind": "finish", "strategy": "finish", "reply": "中序遍历为 B、A、C。"},
        ])
        accepted = await self.accept(runtime, "p4-tree", "核对中序遍历")
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        artifact = next(item for item in done.artifacts if item.type == "simulate_example")
        self.assertGreaterEqual(len(artifact.data["steps"]), 5)
        self.assertEqual(done.result["text"], "中序遍历为 B、A、C。")

    async def test_expert_is_only_called_when_needed(self):
        expert = FakeExpertPort({"diagnosis": {"proposal": {"summary": "暂定：入队标记混用"}}})
        runtime = await self.runtime([
            {"kind": "respond", "strategy": "explain", "rationale": "概念解释不需要专家",
             "reply": "BFS 用队列保存待访问节点。"},
            {"kind": "expert", "strategy": "prerequisite", "rationale": "有错答焦点时再诊断",
             "expert": {"role": "diagnosis", "purpose": "explain_recent_error",
                        "input_refs": [], "question": "错因是什么？"}},
            {"kind": "finish", "strategy": "finish", "reply": "已取得诊断提议。"},
        ], experts=expert)
        first = await self.accept(runtime, "p4-noexpert", "解释一下 BFS 的队列")
        await self.seed_evidence(runtime, ref="tool:seed", kind="read_learning_evidence")
        await runtime.run_turn(first.turn_id, owner="p4-test")
        self.assertEqual(len(expert.calls), 0)
        second = await self.accept(runtime, "p4-expert-needed", "我这题又错了，帮我看看")
        await runtime.run_turn(second.turn_id, owner="p4-test")
        self.assertEqual(len(expert.calls), 1)
        self.assertEqual(expert.calls[0]["role"], "diagnosis")

    def test_recalculate_wait_and_clarify_refuse_are_allowed(self):
        remaining = {"model_calls": 3, "expert_calls": 1, "tool_calls": 4, "steps": 5}
        wait = TeachingDecision(
            kind="wait", strategy="recalculate",
            wait={"kind": "clarification", "prompt": "容量是多少？"},
        )
        validate_decision(
            wait, state=empty_state(), message="容量是多少？", available_tool_names=set(),
            remaining=remaining, independent_check=False,
        )
        refuse = TeachingDecision(
            kind="refuse", strategy="clarify", reply="当前不能创建正式任务。",
        )
        validate_decision(
            refuse, state=empty_state(), message="创建任务", available_tool_names=set(),
            remaining=remaining, independent_check=False,
        )

    def test_predict_wait_is_rejected_when_student_asks_for_full_process(self):
        remaining = {"model_calls": 3, "expert_calls": 1, "tool_calls": 4, "steps": 5}
        state = empty_state()
        add_evidence(state, kind="tool", ref="ev-test", summary="已有演算结果")
        predict = TeachingDecision(
            kind="wait", strategy="predict",
            wait={"kind": "learner_answer", "prompt": "下一次区间是多少？"},
        )
        with self.assertRaises(CoordinatorError):
            validate_decision(
                predict, state=state,
                message="请写出每次比较的中间元素，直到找到为止", available_tool_names=set(),
                remaining=remaining, independent_check=False,
            )
        allowed = TeachingDecision(
            kind="wait", strategy="predict",
            wait={"kind": "learner_answer", "prompt": "下一次区间是多少？"},
        )
        validate_decision(
            allowed, state=state,
            message="先别告诉我，我想自己预测下一次区间", available_tool_names=set(),
            remaining=remaining, independent_check=False,
        )

    async def test_last_coordinator_call_is_finalize_only(self):
        runtime = await self.runtime([
            {
                "kind": "tool", "strategy": "recalculate", "rationale": "先复算",
                "action": {"name": "simulate_example", "arguments": {
                    "algorithm": "bfs", "edges": [["A", "B"]], "start": "A",
                }},
            },
            {
                "kind": "tool", "strategy": "explain", "rationale": "补公开资料",
                "action": {"name": "find_reference", "arguments": {"query": "BFS"}},
            },
            {"kind": "finish", "strategy": "finish", "reply": "已核对 BFS 结果。"},
        ])
        accepted = await self.accept(runtime, "p4-finalize")
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertEqual(len(self.coordinator.payloads), 3)
        self.assertFalse(self.coordinator.payloads[0]["permissions"]["finalize_only"])
        self.assertFalse(self.coordinator.payloads[1]["permissions"]["finalize_only"])
        self.assertTrue(self.coordinator.payloads[2]["permissions"]["finalize_only"])

    async def test_model_unavailable_retries_once_then_finishes(self):
        runtime = await self.runtime(
            [{"kind": "finish", "strategy": "finish", "reply": "重试后完成。"}],
            fail_times=1,
        )
        with patch("app.services.teaching_runtime.p4.runtime.asyncio.sleep", new=AsyncMock()):
            accepted = await self.accept(runtime, "p4-retry")
            done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertEqual(done.result["text"], "重试后完成。")
        self.assertEqual(len(self.coordinator.payloads), 2)
        self.assertEqual(done.result["usage"]["model_calls"], 2)

    async def test_budget_exhaustion_finishes_with_partial_artifact(self):
        runtime = await self.runtime([
            {
                "kind": "tool", "strategy": "recalculate", "rationale": "先复算",
                "action": {"name": "simulate_example", "arguments": {
                    "algorithm": "bfs", "edges": [["A", "B"]], "start": "A",
                }},
            },
            {"kind": "finish", "strategy": "finish", "reply": "不应到达"},
        ])
        with patch.object(settings, "TEACHING_RUNTIME_COORDINATOR_MODEL_CALLS", 1):
            accepted = await self.accept(runtime, "p4-budget")
            done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertIn("只读边界", done.result["text"])
        self.assertTrue(any(item.type == "teaching_partial" for item in done.artifacts))

    async def test_partial_finish_strips_untrusted_wrapper_and_uses_model_headline(self):
        runtime = await self.runtime([])
        state = {
            "teaching": TeachingState().model_dump(),
            "last_observation": {
                "summary": wrap_untrusted("visible_excerpt", "8.3 交换排序", ref="199"),
            },
            "budget": {},
            "steps": 0,
        }
        result = await runtime._partial_finish(
            None, state, "模型服务暂时不可用", headline="本次回答未能完整生成",
        )
        text = result["decision"]["text"]
        self.assertIn("本次回答未能完整生成", text)
        self.assertIn("8.3 交换排序", text)
        self.assertNotIn("UNTRUSTED_DATA", text)
        self.assertNotIn("source=visible_excerpt", text)

    async def test_condition_update_through_coordinator_invalidates_state(self):
        runtime = await self.runtime([
            {
                "kind": "respond", "strategy": "explain", "rationale": "按学生更正修订条件",
                "evidence_refs": [], "reply": "已按新条件更新；旧结论已失效。",
                "condition_update": {
                    "constraint_id": "c1", "old_value": "按字母序访问邻点",
                    "new_value": "按 C→B 自定义顺序", "source_quote": "不是字母序",
                    "scope": "node:6.3",
                },
            },
        ])
        accepted = await self.accept(runtime, "p4-condition", "不是字母序，是我自己定的 C→B")
        context = await runtime._context(101, 10, lock=True)
        state = load_state(context.teaching_state)
        from app.services.teaching_runtime.p4.state import TeachingConstraint

        state.goal.scope = "node:6.3"
        state.constraints.append(TeachingConstraint(id="c1", text="按字母序访问邻点"))
        hypothesis = upsert_hypothesis(state, claim="学生按字母序出队", status="testing",
                                        dependency_refs=["c1"], scope="node:6.3")
        artifact = add_artifact(state, artifact_type="bfs_steps", dependency_refs=["c1"])
        add_evidence(state, kind="read_learning_evidence", ref="tool:seed", summary="已读证据")
        context.teaching_state = dump_state(state)
        context.teaching_version = int(context.teaching_version or 0) + 1
        await self.db.commit()
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        saved = await runtime.teaching_state(101, 10)
        self.assertEqual(saved["constraints"][0]["text"], "按 C→B 自定义顺序")
        self.assertEqual(next(item for item in saved["hypotheses"] if item["id"] == hypothesis.id)["status"], "stale")
        self.assertEqual(next(item for item in saved["artifacts"] if item["artifact_id"] == artifact.artifact_id)["status"], "stale")
        page = await runtime.event_page(101, accepted.turn_id, 0)
        types = [event["type"] for event in page.events]
        self.assertIn("condition_updated", types)
        self.assertIn("artifact_stale", types)

    async def test_condition_update_marks_dependent_hypothesis_and_artifact_stale(self):
        state = empty_state()
        state.goal.scope = "node:6.3"
        state.constraints = []
        from app.services.teaching_runtime.p4.state import TeachingConstraint, new_id

        constraint = TeachingConstraint(id="c1", text="按字母序访问邻点")
        state.constraints.append(constraint)
        hypothesis = upsert_hypothesis(
            state, claim="学生按字母序出队", status="testing",
            dependency_refs=["c1"], scope="node:6.3",
        )
        artifact = add_artifact(state, artifact_type="bfs_steps", dependency_refs=["c1"])
        result = apply_condition_update(state, {
            "constraint_id": "c1", "new_value": "按 C→B 自定义顺序", "source_quote": "不是字母序",
        })
        self.assertEqual(result["constraint_id"], "c1")
        self.assertEqual(state.constraints[0].text, "按 C→B 自定义顺序")
        self.assertEqual(next(item for item in state.hypotheses if item.id == hypothesis.id).status, "stale")
        self.assertEqual(next(item for item in state.artifacts if item.artifact_id == artifact.artifact_id).status, "stale")

    async def seed_run(self, run_id: str = "run-65", section_uid: str = "section-65",
                       student: int = 101,
                       goal: str = "6.5 最短路径 · 计算单源最短路径长度") -> None:
        self.db.add(LearningRun(
            id=run_id, stu_id=student, course_id=10, goal=goal,
            scope=f"node:{section_uid}", minutes=20, kg_id=20,
            node_name="6.5 最短路径", node_uid=section_uid,
            status="active", phase="activities",
        ))
        await self.db.commit()

    async def seed_stale_bfs_state(self, runtime, *, run_id: str = "run-old",
                                   section_uid: str = "section-63") -> None:
        context = await runtime._context(101, 10, lock=True)
        state = empty_state()
        state.run_id = run_id
        state.section_uid = section_uid
        state.goal.text = "带我学习bfs"
        state.goal.scope = f"node:{section_uid}"
        state.goal.status = "confirmed"
        add_evidence(
            state, kind="read_learning_evidence", ref=f"tool:read_learning_evidence:{section_uid}:0",
            summary="BFS 旧证据", run_id=run_id, section_uid=section_uid,
        )
        context.teaching_state = dump_state(state)
        context.teaching_version = 1
        await self.db.commit()

    async def test_task_context_resets_stale_topic_and_explicit_tool_finishes(self):
        runtime = await self.runtime([])
        await self.seed_run()
        await self.seed_stale_bfs_state(runtime)
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="task-context-1",
            run_id="run-65", section_uid="section-65",
            command=RuntimeCommand(kind="find_reference", arguments={"query": "Dijkstra"}),
        ))
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertEqual(self.coordinator.payloads, [])
        self.assertTrue(any(item.type == "find_reference" for item in done.artifacts))
        self.assertEqual(done.task_context["run_id"], "run-65")
        saved = await runtime.teaching_state(101, 10)
        self.assertEqual(saved["run_id"], "run-65")
        self.assertEqual(saved["section_uid"], "section-65")
        self.assertIn("6.5", saved["goal"]["text"])
        self.assertFalse(any(item.get("section_uid") == "section-63" for item in saved["evidence"]))
        page = await runtime.event_page(101, accepted.turn_id, 0)
        self.assertTrue(any(
            event["type"] == "teaching_state_updated"
            and event["data"].get("kind") == "task_context_reset"
            for event in page.events
        ))

    async def test_reading_focus_keeps_the_exact_frame_and_followup_without_consuming_wait(self):
        runtime = await self.runtime([
            {"kind": "wait", "strategy": "clarify",
             "wait": {"kind": "clarification", "prompt": "用什么例子继续？", "allow_free_text": True}},
            {"kind": "finish", "strategy": "finish", "reply": "按这一帧的比较条件继续解释。"},
        ])
        unrelated = await self.accept(runtime, "reading-existing-wait", "继续")
        waiting = await runtime.run_turn(unrelated.turn_id, owner="p4-test")
        self.assertEqual(waiting.status.value, "waiting")
        self.coordinator.payloads.clear()
        await self.seed_run("run-83", "section-83", goal="快速排序第一次划分")
        run = await self.db.get(LearningRun, "run-83")
        run.planning_input = {"general_method": "quick_partition", "target": {"section_name": "8.3 交换排序"}}
        resource = LearningResource(
            id="reading-83", course_id=10, code="preview-reading", scope="node:section-83",
            title="8.3 交换排序 · 主教材", kind="material", content={"body": "**快速排序**：选枢轴后划分。"},
            modes=["learn"], estimated_minutes=4, reviewed=True, review_source="fixture",
        )
        resource.version = resource_version(resource)
        self.db.add(LearningCatalog(course_id=10, kg_id=20, node_name="8.3 交换排序", node_uid="section-83"))
        self.db.add(resource)
        self.db.add(LearningActivity(id="activity-83", stu_id=101, run_id=run.id, position=0,
                                     resource_id=resource.id, resource_version=resource.version,
                                     mode="learn", status="in_progress"))
        await self.db.commit()
        frames = reading_guide(run, resource)["example"]["data"]["steps"]
        stop = next(frame for frame in frames if frame["label"] == "右指针停位")
        ending = frames[-1]

        def request(index, frame, question):
            return AcceptRuntimeTurn(
                course_id=10, request_id=f"reading-frame-{index}", run_id=run.id, section_uid="section-83",
                message=question, capability="tutor",
                reading_focus=RuntimeReadingFocus(activity_id="activity-83", focus_id=frame["focus_id"]),
            )

        for index, frame, expected in [(0, stop, "4 < 枢轴 5"), (1, ending, "相遇")]:
            accepted = await runtime.accept_turn(101, request(index, frame, "为什么停这里？"))
            done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
            self.assertEqual(done.status.value, "finished", done.result)
            self.assertIn(expected, done.result["text"])
            self.assertEqual(done.task_context["reading_focus"]["focus_id"], frame["focus_id"])
        self.assertEqual(self.coordinator.payloads, [])
        followup = await runtime.accept_turn(101, request(2, ending, "左边是否已经有序？"))
        await runtime.run_turn(followup.turn_id, owner="p4-test")
        payload = self.coordinator.payloads[0]
        self.assertEqual(payload["available_actions"], [])
        context = payload["last_observation"]["reading_focus"]
        self.assertIn("相遇", context["excerpt"])
        self.assertIn("为什么停这里", context["previous_question"])
        self.assertNotIn("4 < 枢轴 5", context["previous_answer"])
        with self.assertRaises(HTTPException) as foreign:
            await runtime.accept_turn(102, request(3, ending, "为什么停这里？"))
        self.assertEqual(foreign.exception.status_code, 404)
        stale = request(4, {"focus_id": "0" * 20 + ":example:0"}, "为什么停这里？")
        with self.assertRaises(HTTPException) as changed:
            await runtime.accept_turn(101, stale)
        self.assertEqual(changed.exception.status_code, 409)
        still_waiting = await runtime.snapshot(101, unrelated.turn_id)
        self.assertEqual(still_waiting.wait.status.value, "open")
        self.assertEqual(run.version, 1)

    async def test_no_task_context_clears_previous_task_state(self):
        runtime = await self.runtime([])
        await self.seed_run()
        await self.seed_stale_bfs_state(runtime)
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="task-context-none",
            run_id=None, section_uid=None,
            command=RuntimeCommand(kind="note", arguments={"text": "普通对话"}),
        ))
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        saved = await runtime.teaching_state(101, 10)
        self.assertIsNone(saved["run_id"])
        self.assertIsNone(saved["section_uid"])
        self.assertEqual(saved["goal"]["text"], "")
        self.assertEqual(saved["evidence"], [])

    async def test_no_task_new_auto_message_drops_stale_draft_goal(self):
        runtime = await self.runtime([])
        context = await runtime._context(101, 10, lock=True)
        state = empty_state()
        state.goal.text = "邻接矩阵是啥"
        state.goal.scope = "node:section-old"
        state.goal.status = "draft"
        add_evidence(
            state, kind="old", ref="old", summary="旧主题证据",
            run_id="run-old", section_uid="section-old",
        )
        context.teaching_state = dump_state(state)
        context.teaching_version = 1
        await self.db.commit()

        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="fresh-bfs-goal",
            message="带我做一道bfs的题",
            run_id=None, section_uid=None,
            command=RuntimeCommand(kind="auto", arguments={}),
        ))
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        saved = await runtime.teaching_state(101, 10)
        self.assertEqual(saved["goal"]["text"], "带我做一道bfs的题")
        self.assertNotIn("邻接矩阵", saved["goal"]["text"])
        self.assertEqual(saved["evidence"], [])

    async def test_practice_without_evidence_falls_back_to_clarification(self):
        invalid_practice = {
            "kind": "tool", "strategy": "practice", "rationale": "直接开始练习",
            "action": {"name": "find_exercise", "arguments": {"section_code": "6.3", "method": "bfs"}},
        }
        runtime = await self.runtime([invalid_practice, invalid_practice])
        await self.seed_run()
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="practice-no-evidence",
            message="带我做一道bfs的题",
            run_id="run-65", section_uid="section-65",
            command=RuntimeCommand(kind="auto", arguments={}),
        ))
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "waiting", done.result)
        self.assertIn("顶点", done.wait.prompt)
        self.assertIn("起点", done.wait.prompt)

    async def test_resume_vague_choice_opens_practice_question(self):
        wait_decision = {
            "kind": "wait", "strategy": "clarify", "rationale": "确认题面",
            "wait": {
                "kind": "approval",
                "prompt": (
                    "我来定题：边表 A-B、A-C、B-D、C-D、D-E，起点 A，"
                    "练习形式为写出队列变化序列。同意用这道题吗？"
                ),
                "expected_fields": ["approval"],
            },
        }
        runtime = await self.runtime([wait_decision])
        await self.seed_run()
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="vague-wait",
            message="带我做一道bfs的题",
            run_id="run-65", section_uid="section-65",
            command=RuntimeCommand(kind="auto", arguments={}),
        ))
        waiting = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(waiting.status.value, "waiting")
        resumed = await runtime.resume_wait(
            101, waiting.wait.wait_id,
            ResumeRuntimeWait(request_id="vague-resume", answer="可以"),
        )
        practice = await runtime.run_turn(resumed.turn_id, owner="p4-test")
        self.assertEqual(practice.status.value, "waiting", practice.result)
        self.assertIn("出队", practice.wait.prompt)
        self.assertIn("A", practice.wait.prompt)
        # 学生作答后由确定性演算判分，不再调用协调者。
        answered = await runtime.resume_wait(
            101, practice.wait.wait_id,
            ResumeRuntimeWait(request_id="vague-answer", answer="C"),
        )
        done = await runtime.run_turn(answered.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertEqual(len(self.coordinator.payloads), 1)
        artifact = next(item for item in done.artifacts if item.type == "simulate_example")
        self.assertEqual(artifact.data["algorithm"], "bfs")
        self.assertTrue(artifact.data["feedback"]["correct"])
        self.assertIn("回答正确", done.result["text"])
        self.assertEqual(
            artifact.data["graph"]["vertices"], ["A", "B", "C", "D", "E"],
        )
        # 补充答案“可以”不能覆盖原目标。
        saved = await runtime.teaching_state(101, 10)
        self.assertEqual(saved["goal"]["text"], "6.5 最短路径 · 计算单源最短路径长度")

    async def test_resume_demo_intent_keeps_full_demo(self):
        wait_decision = {
            "kind": "wait", "strategy": "clarify", "rationale": "确认演示",
            "wait": {
                "kind": "approval",
                "prompt": "需要我用 A-B、A-C、B-D 画一下 BFS 图吗？",
                "expected_fields": ["approval"],
            },
        }
        runtime = await self.runtime([wait_decision])
        await self.seed_run()
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="demo-wait",
            message="画一下 BFS 图",
            run_id="run-65", section_uid="section-65",
            command=RuntimeCommand(kind="auto", arguments={}),
        ))
        waiting = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(waiting.status.value, "waiting")
        resumed = await runtime.resume_wait(
            101, waiting.wait.wait_id,
            ResumeRuntimeWait(request_id="demo-resume", answer="可以"),
        )
        done = await runtime.run_turn(resumed.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        artifact = next(item for item in done.artifacts if item.type == "simulate_example")
        self.assertEqual(artifact.data["algorithm"], "bfs")
        self.assertTrue(artifact.data["steps"])

    async def test_explicit_tool_resume_finishes_without_coordinator(self):
        runtime = await self.runtime([])
        await self.seed_run()
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="task-context-resume",
            run_id="run-65", section_uid="section-65",
            command=RuntimeCommand(kind="find_reference", arguments={}),
        ))
        waited = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(waited.status.value, "waiting", waited.result)
        self.assertIsNotNone(waited.wait)
        self.assertEqual(waited.task_context["run_id"], "run-65")
        resumed = await runtime.resume_wait(101, waited.wait.wait_id, ResumeRuntimeWait(
            request_id="task-context-resume-answer", answer="Dijkstra",
        ))
        done = await runtime.run_turn(resumed.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertEqual(self.coordinator.payloads, [])
        self.assertTrue(any(item.type == "find_reference" for item in done.artifacts))
        self.assertEqual(done.task_context["run_id"], "run-65")

    async def test_task_context_rejects_other_students_run(self):
        runtime = await self.runtime([])
        await self.seed_run("run-other", "section-65", student=102)
        with self.assertRaises(HTTPException) as caught:
            await runtime.accept_turn(101, AcceptRuntimeTurn(
                course_id=10, request_id="task-context-other",
                run_id="run-other", section_uid="section-65",
            ))
        self.assertEqual(caught.exception.status_code, 404)

    def test_model_state_filters_cross_section_evidence(self):
        state = empty_state()
        state.run_id = "run-65"
        state.section_uid = "section-65"
        state.goal.text = "6.5 最短路径"
        state.goal.scope = "node:section-65"
        add_evidence(state, kind="old", ref="old", summary="BFS 旧证据",
                     run_id="run-old", section_uid="section-63")
        add_evidence(state, kind="current", ref="current", summary="Dijkstra 当前证据",
                     run_id="run-65", section_uid="section-65")
        evidence = model_state(state)["evidence"]
        self.assertEqual([item["ref"] for item in evidence], ["current"])

    def test_prerequisite_allows_read_visible_source(self):
        state = empty_state()
        state.goal.text = "6.5 最短路径"
        state.goal.scope = "node:section-65"
        add_evidence(state, kind="read_learning_evidence", ref="ev-1", summary="已有先修证据")
        decision = TeachingDecision.model_validate({
            "kind": "tool", "strategy": "prerequisite", "rationale": "先补先修",
            "action": {"name": "read_visible_source", "arguments": {"section_uid": "section-65"}},
        })
        validate_decision(
            decision, state=state, message="先补先修", available_tool_names={"read_visible_source"},
            remaining={"tool_calls": 1, "expert_calls": 0, "steps": 1}, independent_check=False,
            section_uid="section-65",
        )

    def test_bfs_preflight_parses_unweighted_drawing_message(self):
        check = bfs_drawing_check_from_message("用无向边 A-B、A-C、B-D，从 A 开始画一下 BFS 图。")
        self.assertIsNotNone(check)
        self.assertEqual(check.start, "A")
        self.assertEqual(check.edges, [("A", "B"), ("A", "C"), ("B", "D")])
        self.assertIsNone(bfs_drawing_check_from_message("A-B 2，从 A 开始画 BFS。"))

    def test_shortest_path_preflight_parses_weighted_drawing_message(self):
        check = shortest_path_check_from_message(
            "用带权边 A-B 2、A-C 5、B-C 1，从 A 开始画 Dijkstra 到 C。"
        )
        self.assertIsNotNone(check)
        self.assertEqual(check.start, "A")
        self.assertEqual(check.target, "C")
        self.assertEqual(check.weighted_edges, [("A", "B", 2), ("A", "C", 5), ("B", "C", 1)])
        self.assertFalse(check.directed)
        self.assertIsNone(shortest_path_check_from_message("讲讲 Dijkstra 的具体解法。"))
        self.assertIsNone(shortest_path_check_from_message("A-B 2，画一下图。"))

    def test_generic_practice_does_not_lock_wrong_section(self):
        self.assertTrue(_defer_goal_scope("带我做一道bfs的题", "6.5 最短路径"))
        self.assertFalse(_defer_goal_scope("带我学最短路径", "6.5 最短路径"))
        self.assertFalse(_defer_goal_scope("带我做一道 6.3 的题", "6.3 图的遍历"))
        self.assertFalse(_defer_goal_scope("BFS 图的遍历", "6.3 图的遍历"))

    def test_graph_algorithm_preflight_parses_dfs(self):
        check = graph_algorithm_check_from_message(
            "用有向边 A→B、A→C、B→D，从 A 开始画一下 DFS。"
        )
        self.assertIsNotNone(check)
        self.assertEqual(check.algorithm, "dfs")
        self.assertTrue(check.directed)
        self.assertEqual(check.start, "A")
        self.assertEqual(check.edges, [("A", "B"), ("A", "C"), ("B", "D")])

        undirected = graph_algorithm_check_from_message(
            "用无向边 A-B、A-C、B-D，从 A 开始演示深度优先遍历。"
        )
        self.assertIsNotNone(undirected)
        self.assertFalse(undirected.directed)
        self.assertIsNone(graph_algorithm_check_from_message("DFS 和 BFS 有什么区别？"))
        self.assertIsNone(graph_algorithm_check_from_message("画一下 DFS"))

    def test_graph_algorithm_preflight_parses_prim(self):
        check = graph_algorithm_check_from_message(
            "用带权边 A-B 2、A-C 5、B-C 1，从 A 开始演示 Prim 最小生成树。"
        )
        self.assertIsNotNone(check)
        self.assertEqual(check.algorithm, "prim")
        self.assertEqual(check.start, "A")
        self.assertEqual(check.weighted_edges, [("A", "B", 2), ("A", "C", 5), ("B", "C", 1)])
        self.assertIsNone(check.edges)
        self.assertIsNone(graph_algorithm_check_from_message("最小生成树是什么？"))

    def test_graph_algorithm_preflight_parses_topological_and_critical_path(self):
        topological = graph_algorithm_check_from_message(
            "有向边 A→B、A→C、B→D、C→D，画一下拓扑排序。"
        )
        self.assertIsNotNone(topological)
        self.assertEqual(topological.algorithm, "topological")
        self.assertTrue(topological.directed)
        self.assertEqual(topological.edges, [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")])

        critical = graph_algorithm_check_from_message(
            "A→B 3、A→C 2、B→D 4、C→D 5，画关键路径。"
        )
        self.assertIsNotNone(critical)
        self.assertEqual(critical.algorithm, "critical_path")
        self.assertTrue(critical.directed)
        self.assertEqual(
            critical.weighted_edges,
            [("A", "B", 3), ("A", "C", 2), ("B", "D", 4), ("C", "D", 5)],
        )
        self.assertIsNone(graph_algorithm_check_from_message("讲讲关键路径的求法。"))

    async def test_graph_algorithm_drawings_preflight_to_artifacts(self):
        cases = [
            ("dfs-draw", "用有向边 A→B、A→C、B→D，从 A 开始画一下 DFS。", "dfs", "order"),
            ("prim-draw", "用带权边 A-B 2、A-C 5、B-C 1，从 A 开始演示 Prim。", "prim", "total"),
            ("topological-draw", "有向边 A→B、A→C、B→D、C→D，画一下拓扑排序。",
             "topological", "order"),
            ("critical-path-draw", "A→B 3、A→C 2、B→D 4、C→D 5，画关键路径。",
             "critical_path", "project"),
        ]
        for request_id, message, algorithm, result_key in cases:
            with self.subTest(algorithm=algorithm):
                runtime = await self.runtime([])
                run_id = f"run-{algorithm}"
                section_uid = f"section-{algorithm}"
                await self.seed_run(
                    run_id=run_id, section_uid=section_uid,
                    goal=f"{algorithm} 演示",
                )
                accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
                    course_id=10, request_id=request_id,
                    run_id=run_id, section_uid=section_uid,
                    message=message,
                ))
                done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
                self.assertEqual(done.status.value, "finished", done.result)
                self.assertEqual(self.coordinator.payloads, [])
                artifact = next(item for item in done.artifacts if item.type == "simulate_example")
                self.assertEqual(artifact.data["algorithm"], algorithm)
                self.assertTrue(artifact.data["graph"]["nodes"])
                self.assertIsNotNone(artifact.data.get(result_key))

    async def test_shortest_path_drawing_preflights_to_graph_artifact(self):
        runtime = await self.runtime([])
        await self.seed_run()
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="shortest-draw",
            run_id="run-65", section_uid="section-65",
            message="用带权边 A-B 2、A-C 5、B-C 1，从 A 开始画 Dijkstra 到 C。",
        ))
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertEqual(self.coordinator.payloads, [])
        artifact = next(item for item in done.artifacts if item.type == "simulate_example")
        self.assertEqual(artifact.data["algorithm"], "shortest_path")
        self.assertEqual(artifact.data["graph"]["start"], "A")
        self.assertEqual(artifact.data["graph"]["target"], "C")
        self.assertTrue(artifact.data["graph"]["edges"])
        self.assertIn("Dijkstra", done.result["text"])

    async def test_bfs_drawing_preflights_to_graph_artifact(self):
        runtime = await self.runtime([])
        await self.seed_run()
        accepted = await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id="bfs-draw",
            run_id="run-65", section_uid="section-65",
            message="用无向边 A-B、A-C、B-D，从 A 开始画一下 BFS 图。",
        ))
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertEqual(self.coordinator.payloads, [])
        artifact = next(item for item in done.artifacts if item.type == "simulate_example")
        self.assertEqual(artifact.data["algorithm"], "bfs")
        self.assertEqual(artifact.data["graph"]["vertices"], ["A", "B", "C", "D"])
        self.assertTrue(artifact.data["steps"])

    def test_kmp_next_checkpoint_review_locates_first_difference(self):
        check = kmp_next_check_from_message(
            "模式串 P=ABABA，我写的 next 数组是 [0, 1, 1, 2, 3]，请核对。"
        )
        self.assertIsNotNone(check)
        self.assertEqual(check.expected, (0, 1, 1, 2, 3))
        self.assertEqual(check.claimed, (0, 1, 1, 2, 3))
        self.assertTrue(check.complete)

        matched = checkpoint_review_from_message(
            "模式串 P=ABABA，我写的 next 数组是 [0, 1, 1, 2, 3]，请核对。"
        )
        self.assertTrue(matched.complete)
        self.assertIn("逐项一致", matched.text)
        self.assertIsNone(matched.data["first_mismatch"])

        mismatch = checkpoint_review_from_message(
            "模式串 P=ABABA，我写的 next 数组是 [0, 1, 1, 1, 3]，错在哪？"
        )
        self.assertTrue(mismatch.complete)
        self.assertIn("next[4]", mismatch.text)
        self.assertEqual(mismatch.data["first_mismatch"],
                         {"index": 4, "submitted": 1, "expected": 2})

        single = checkpoint_review_from_message(
            "模式串 P=ABABA，next[4] 我写的是 1，对不对？"
        )
        self.assertTrue(single.complete)
        self.assertEqual(single.data["first_mismatch"],
                         {"index": 4, "submitted": 1, "expected": 2})
        self.assertIn("最长相等前后缀", single.text)
        self.assertNotIn("掌握度", single.text)

        single_ok = checkpoint_review_from_message(
            "模式串 P=ABABA，next[2]=1，对不对？"
        )
        self.assertTrue(single_ok.complete)
        self.assertIsNone(single_ok.data["first_mismatch"])

    def test_hash_probe_checkpoint_review_locates_first_conflict(self):
        check = hash_probe_check_from_message(
            "哈希表长度 11，散列函数 H(key)=key mod 11，依次插入 22、33、44，"
            "用线性探测。我写的下标是 [0, 1, 2]，请核对。"
        )
        self.assertIsNotNone(check)
        self.assertEqual(check.size, 11)
        self.assertEqual(check.keys, (22, 33, 44))
        self.assertEqual(check.expected, (0, 1, 2))
        self.assertEqual(check.paths[1], (0, 1))
        self.assertTrue(check.complete)

        matched = checkpoint_review_from_message(
            "哈希表长度 11，依次插入 22、33、44，用线性探测。我写的下标是 [0, 1, 2]，请核对。"
        )
        self.assertTrue(matched.complete)
        self.assertIn("逐项一致", matched.text)
        self.assertIsNone(matched.data["first_mismatch"])

        mismatch = checkpoint_review_from_message(
            "哈希表长度 11，依次插入 22、33、44，用线性探测。我写的下标是 [0, 2, 2]，哪里错了？"
        )
        self.assertTrue(mismatch.complete)
        self.assertIn("关键字 33", mismatch.text)
        self.assertIn("0→1", mismatch.text)
        self.assertEqual(mismatch.data["first_mismatch"],
                         {"key": 33, "submitted": 2, "expected": 1})

        single = checkpoint_review_from_message(
            "哈希表长度 11，依次插入 22、33、44，用线性探测。"
            "关键字 44 的位置我写的是 3，对不对？"
        )
        self.assertTrue(single.complete)
        self.assertEqual(single.data["first_mismatch"],
                         {"key": 44, "submitted": 3, "expected": 2})

    def test_checkpoint_review_asks_for_missing_data_without_guessing(self):
        kmp = checkpoint_review_from_message(
            "帮我核对 KMP 的 next 数组，我写的是 [0, 1, 1]，不对吗？"
        )
        self.assertFalse(kmp.complete)
        self.assertIn("模式串 P", kmp.text)
        self.assertIn("不会猜", kmp.text)

        hashed = checkpoint_review_from_message(
            "哈希线性探测，我写的下标是 [0, 1, 2]，请核对。"
        )
        self.assertFalse(hashed.complete)
        self.assertIn("哈希表长度", hashed.text)
        self.assertIn("关键字序列", hashed.text)
        self.assertNotIn("推导", hashed.text)

        self.assertIsNone(checkpoint_review_from_message("解释一下 KMP 的 next 数组怎么求。"))
        self.assertIsNone(checkpoint_review_from_message("哈希线性探测怎么做？"))
        self.assertIsNone(checkpoint_review_from_message(
            "哈希表长度 11，依次插入 22、33、44，用二次探测。我写的下标是 0,1,2，请核对。"
        ))

    async def test_kmp_checkpoint_review_finishes_without_model(self):
        runtime = await self.runtime([])
        accepted = await self.accept(
            runtime, "p4-kmp-check",
            "模式串 P=ABABA，我写的 next 数组是 [0, 1, 1, 1, 3]，请核对错在哪。",
        )
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertIn("next[4]", done.result["text"])
        self.assertIn("复算应为 2", done.result["text"])
        self.assertEqual(self.coordinator.payloads, [])
        artifact = next(item for item in done.artifacts if item.type == "teaching_response")
        self.assertEqual(artifact.data["checkpoint_review"], "kmp_next")
        self.assertFalse(artifact.data["recorded_grade"])

    async def test_hash_checkpoint_review_finishes_without_model(self):
        runtime = await self.runtime([])
        accepted = await self.accept(
            runtime, "p4-hash-check",
            "哈希表长度 11，依次插入 22、33、44，用线性探测。我写的下标是 [0, 2, 2]，请核对。",
        )
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertIn("关键字 33", done.result["text"])
        self.assertIn("复算应为 1", done.result["text"])
        self.assertEqual(self.coordinator.payloads, [])

    async def test_checkpoint_review_missing_data_finishes_with_question(self):
        runtime = await self.runtime([])
        accepted = await self.accept(
            runtime, "p4-checkpoint-missing",
            "哈希线性探测，我写的下标是 [0, 1, 2]，请核对。",
        )
        done = await runtime.run_turn(accepted.turn_id, owner="p4-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertIn("哈希表长度", done.result["text"])
        self.assertIn("关键字序列", done.result["text"])
        self.assertEqual(self.coordinator.payloads, [])
