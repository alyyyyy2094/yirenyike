from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy import select

from app.core.config import settings
from app.core.database import Base
from app.models import Student
from app.models.teaching_runtime import LearningTurn
from app.schemas.generated_visual import GenerateRuntimeVisualRequest
from app.services.generated_visual_service import generate_visual
from app.services.teaching_runtime.p3.runtime import TeachingRuntime

ANSWER = "看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。"
ANCHOR = "看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。"
PLAN = {
    "needed": True,
    "kind": "interaction",
    "title": "用 ababa 推 next 数组",
    "anchor_quote": ANCHOR,
    "parameters": {"pattern": "ababa", "i": 4},
    "brief": "展示 next 数组推导",
    "illustrative": False,
    "reason": "ok",
    "usage": {"prompt_tokens": 20, "completion_tokens": 10},
}
GENERATED = {
    "title": "动手试试：用 ababa 推 next 数组",
    "anchor_quote": ANCHOR,
    "height": 360,
    "html": "<div class='gv-canvas'><span>ababa</span></div><script>document.body.dataset.ready='1'</script>",
    "parameters": {"pattern": "ababa", "i": 4},
    "illustrative": False,
    "claims": ["next[4]=3"],
    "usage": {"prompt_tokens": 60, "completion_tokens": 40},
}


class FakeClient:
    def __init__(self, plan=None, generated=None, plans=None, generateds=None):
        self.plan = plan
        self.generated = generated
        self.plans = list(plans) if plans is not None else None
        self.generateds = list(generateds) if generateds is not None else None
        self.plan_calls = []
        self.generate_calls = []

    async def visual_plan(self, student, payload):
        self.plan_calls.append(payload)
        if self.plans is not None:
            return self.plans.pop(0) if self.plans else self.plan
        return self.plan

    async def visual_generate(self, student, payload):
        self.generate_calls.append(payload)
        if self.generateds is not None:
            return self.generateds.pop(0) if self.generateds else self.generated
        return self.generated


class GeneratedVisualServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with self.sessions() as db:
            db.add(Student(stu_id=101, stu_name="合成甲"))
            db.add(Student(stu_id=102, stu_name="合成乙"))
            await db.commit()
        self.snapshot_patch = patch(
            "app.services.generated_visual_service._snapshot",
            new=AsyncMock(return_value=None),
        )
        self.snapshot_patch.start()
        self.addCleanup(self.snapshot_patch.stop)
        self.switch_patch = patch.object(settings, "TEACHING_RUNTIME_GENERATED_VISUALS", "on")
        self.switch_patch.start()
        self.addCleanup(self.switch_patch.stop)

    async def _turn(self, turn_id="turn-1", student=101, message="解释 KMP", answer=ANSWER):
        async with self.sessions() as db:
            turn = LearningTurn(
                id=turn_id,
                stu_id=student,
                conversation_id=f"course:{student}:10",
                request_id=f"req-{turn_id}",
                payload_hash="hash",
                kind="message",
                status="finished",
                input={"message": message},
                result={"response_text": answer, "text": answer, "artifacts": [], "render_hints": {}},
            )
            db.add(turn)
            await db.commit()
        return turn_id

    async def _read(self, turn_id):
        async with self.sessions() as db:
            return await db.scalar(select(LearningTurn).where(LearningTurn.id == turn_id))

    async def test_auto_generates_persists_lesson_and_is_idempotent(self):
        turn_id = await self._turn()
        client = FakeClient(plan=PLAN, generated=GENERATED)
        request = GenerateRuntimeVisualRequest(mode="auto", request_id="auto-1")
        async with self.sessions() as db:
            result = await generate_visual(db, 101, turn_id, request, client=client)
        self.assertEqual(result.status, "generated")
        self.assertEqual(len(client.plan_calls), 1)
        self.assertEqual(len(client.generate_calls), 1)
        turn = await self._read(turn_id)
        artifacts = turn.result["artifacts"]
        self.assertEqual(artifacts[0]["type"], "generated_visual")
        data = artifacts[0]["data"]
        self.assertFalse(data["default_open"])
        self.assertEqual(data["parameters"], {"pattern": "ababa", "i": 4})
        self.assertEqual(data["usage"], {"prompt_tokens": 80, "completion_tokens": 50})
        lesson = turn.result["render_hints"]["lesson"]
        self.assertEqual(lesson["visuals"][0]["kind"], "generated")
        self.assertEqual(lesson["visuals"][0]["artifact_id"], artifacts[0]["artifact_id"])
        self.assertNotIn("html", lesson["visuals"][0])
        self.assertIn("generated_visual_requests", turn.result)

        async with self.sessions() as db:
            again = await generate_visual(db, 101, turn_id, request, client=client)
        self.assertEqual(again.status, "generated")
        self.assertEqual(again.reason, "existing")
        self.assertEqual(len(client.generate_calls), 1)

    async def test_auto_skips_illustrative_and_respects_caps(self):
        turn_id = await self._turn()
        client = FakeClient(plan=PLAN, generated=dict(GENERATED, parameters={"pattern": "unknown"}))
        async with self.sessions() as db:
            result = await generate_visual(
                db, 101, turn_id, GenerateRuntimeVisualRequest(mode="auto", request_id="auto-1"),
                client=client,
            )
        self.assertEqual(result.status, "skipped")
        self.assertEqual(result.reason, "illustrative_not_auto")
        turn = await self._read(turn_id)
        self.assertEqual(turn.result["artifacts"], [])

        client2 = FakeClient(plan=PLAN, generated=GENERATED)
        async with self.sessions() as db:
            first = await generate_visual(
                db, 101, turn_id, GenerateRuntimeVisualRequest(mode="auto", request_id="auto-2"),
                client=client2,
            )
            second = await generate_visual(
                db, 101, turn_id, GenerateRuntimeVisualRequest(mode="auto", request_id="auto-3"),
                client=client2,
            )
        self.assertEqual(first.status, "generated")
        self.assertEqual(second.status, "skipped")
        self.assertEqual(second.reason, "max_auto_per_answer")

    async def test_explicit_plans_and_manual_overrides_anchor(self):
        turn_id = await self._turn(message="画一个 KMP 匹配流程图")
        client = FakeClient(plan=PLAN, generated=GENERATED)
        async with self.sessions() as db:
            result = await generate_visual(
                db, 101, turn_id, GenerateRuntimeVisualRequest(mode="auto", request_id="explicit-1"),
                client=client,
            )
        self.assertEqual(result.status, "generated")
        self.assertEqual(len(client.plan_calls), 1)
        self.assertEqual(len(client.generate_calls), 1)
        turn = await self._read(turn_id)
        self.assertTrue(turn.result["artifacts"][0]["data"]["default_open"])

        answer = "第一段解释。\n\n第二段检查 next 数组。"
        manual_turn = await self._turn(turn_id="turn-2", message="解释 KMP", answer=answer)
        manual_plan = dict(PLAN, anchor_quote="第二段检查 next 数组。", parameters={"pattern": "ababa"})
        manual_gen = dict(GENERATED, parameters={"pattern": "ababa"})
        manual_client = FakeClient(plan=manual_plan, generated=manual_gen)
        async with self.sessions() as db:
            manual = await generate_visual(
                db, 101, manual_turn,
                GenerateRuntimeVisualRequest(
                    mode="manual", request_id="manual-1",
                    selected_text="第二段", anchor_quote="第二段检查 next 数组。",
                ),
                client=manual_client,
            )
        self.assertEqual(manual.status, "generated")
        saved = await self._read(manual_turn)
        data = saved.result["artifacts"][0]["data"]
        self.assertEqual(data["anchor_quote"], "第二段检查 next 数组。")
        self.assertTrue(data["default_open"])

    async def test_switch_owner_and_long_answer_guards(self):
        turn_id = await self._turn()
        client = FakeClient(plan=PLAN, generated=GENERATED)
        with patch.object(settings, "TEACHING_RUNTIME_GENERATED_VISUALS", "off"):
            async with self.sessions() as db:
                off = await generate_visual(
                    db, 101, turn_id, GenerateRuntimeVisualRequest(mode="auto"), client=client,
                )
        self.assertEqual((off.status, off.reason), ("skipped", "disabled"))
        async with self.sessions() as db:
            with self.assertRaises(HTTPException) as caught:
                await generate_visual(db, 102, turn_id, GenerateRuntimeVisualRequest(mode="auto"))
        self.assertEqual(caught.exception.status_code, 404)

        long_turn = await self._turn(turn_id="turn-long", answer="a" * 8001)
        async with self.sessions() as db:
            long_result = await generate_visual(
                db, 101, long_turn, GenerateRuntimeVisualRequest(mode="manual"),
                client=client,
            )
        self.assertEqual(long_result.status, "skipped")
        self.assertIn("8000", long_result.reason)

    async def test_steps_layout_skips_generator_and_saves_structured_steps(self):
        steps_plan = dict(
            PLAN,
            kind="flowchart",
            presentation="steps",
            title="KMP 求 next 流程",
            steps=[
                {"title": "初始化", "detail": "i=1，j=0，next[0]=-1", "state": ["i=1", "j=0"]},
                {"title": "比较", "detail": "P[i] == P[j] 时 i、j 同时前进", "branch": "相等 → 前进"},
                {"title": "失配回退", "detail": "j = next[j]，i 不动", "branch": "不相等 → 回退"},
            ],
        )
        turn_id = await self._turn()
        client = FakeClient(plan=steps_plan, generated=GENERATED)
        async with self.sessions() as db:
            result = await generate_visual(
                db, 101, turn_id, GenerateRuntimeVisualRequest(mode="auto", request_id="steps-1"),
                client=client,
            )
        self.assertEqual(result.status, "generated")
        self.assertEqual(len(client.plan_calls), 1)
        self.assertEqual(client.generate_calls, [])
        turn = await self._read(turn_id)
        data = turn.result["artifacts"][0]["data"]
        self.assertEqual(data["presentation"], "steps")
        self.assertEqual(len(data["steps"]), 3)
        visual = turn.result["render_hints"]["lesson"]["visuals"][0]
        self.assertEqual(visual["presentation"], "steps")
        self.assertEqual(visual["steps"][1]["branch"], "相等 → 前进")

    async def test_plan_retry_uses_feedback_and_invalid_steps_fall_back_to_text(self):
        bad_plan = dict(
            PLAN,
            kind="flowchart",
            presentation="canvas",
            steps=[],
        )
        good_plan = dict(
            PLAN,
            kind="flowchart",
            presentation="steps",
            title="KMP 第二版流程",
            steps=[
                {"title": "初始化", "detail": "设置初始指针"},
                {"title": "比较", "detail": "比较当前字符"},
                {"title": "推进", "detail": "匹配时同时右移"},
            ],
        )
        turn_id = await self._turn()
        client = FakeClient(plans=[bad_plan, good_plan], generated=GENERATED)
        async with self.sessions() as db:
            result = await generate_visual(
                db, 101, turn_id, GenerateRuntimeVisualRequest(mode="auto", request_id="retry-plan"),
                client=client,
            )
        self.assertEqual(result.status, "generated")
        self.assertEqual(len(client.plan_calls), 2)
        self.assertIn("feedback", client.plan_calls[1])

        failing_client = FakeClient(
            plans=[bad_plan, bad_plan],
            generated=GENERATED,
        )
        fallback_turn = await self._turn(turn_id="turn-retry-fail")
        async with self.sessions() as db:
            failed = await generate_visual(
                db, 101, fallback_turn,
                GenerateRuntimeVisualRequest(mode="auto", request_id="retry-plan-fail"),
                client=failing_client,
            )
        self.assertEqual(failed.status, "failed")
        self.assertIsNone(failed.fallback)

    async def test_canvas_retry_then_fallback_with_text_steps(self):
        canvas_plan = dict(
            PLAN,
            presentation="canvas",
            steps=[
                {"title": "比较", "detail": "比较 i 与 j 指向的字符"},
                {"title": "回退", "detail": "失配时 j 回到 next[j]"},
                {"title": "完成", "detail": "j 到达模式串末尾"},
            ],
        )
        bad_canvas = dict(GENERATED, html="<div>没有标准画布容器</div>")
        turn_id = await self._turn()
        client = FakeClient(plan=canvas_plan, generateds=[bad_canvas, bad_canvas])
        async with self.sessions() as db:
            result = await generate_visual(
                db, 101, turn_id, GenerateRuntimeVisualRequest(mode="auto", request_id="canvas-fallback"),
                client=client,
            )
        self.assertEqual(result.status, "failed")
        self.assertEqual(len(client.generate_calls), 2)
        self.assertIn("feedback", client.generate_calls[1])
        self.assertIsNotNone(result.fallback)
        self.assertEqual(result.fallback.title, "用 ababa 推 next 数组")
        self.assertEqual(len(result.fallback.steps), 3)
        turn = await self._read(turn_id)
        self.assertEqual(turn.result["artifacts"], [])

    async def test_snapshot_exposes_generated_capability_flag(self):
        turn_id = await self._turn()
        async with self.sessions() as db:
            turn = await db.scalar(select(LearningTurn).where(LearningTurn.id == turn_id))
            snapshot = TeachingRuntime(db)._snapshot(turn)
        hints = snapshot.result["render_hints"]
        self.assertTrue(hints["generated_visual_enabled"])
        self.assertTrue(hints["generated_visual_auto_enabled"])


if __name__ == "__main__":
    unittest.main()
