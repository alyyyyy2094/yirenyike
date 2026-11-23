# -*- coding: utf-8 -*-
"""Capability 层 P0/P1：显式能力、auto 路由、等待选项、随机示例、practice/demo 与 envelope。"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi import Request
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.deps import get_current_user
from app.main import app
from app.models import Course, KgGraph, Student
from app.models.learning_run import LearningRun
from app.schemas.teaching_runtime import AcceptRuntimeTurn, ResumeRuntimeWait, RuntimeCommand
from app.services.teaching_runtime.capabilities import (
    CAPABILITIES,
    get_capability,
    parse_route,
    public_capabilities,
    tools_for,
)
from app.services.teaching_runtime.p4.decisions import TeachingDecision
from app.services.teaching_runtime.p4.experts import FakeExpertPort
from app.services.teaching_runtime.p4.runtime import P4TeachingRuntime
from app.services.teaching_runtime.p4.state import add_evidence, dump_state, load_state


class FakeCoordinator:
    def __init__(self):
        self.payloads = []

    async def decide(self, *, student_id: int, payload: dict):
        self.payloads.append(payload)
        return TeachingDecision.model_validate({
            "kind": "respond", "strategy": "explain", "reply": "讲解完成。",
        }), {"prompt_tokens": 1, "completion_tokens": 1}


class FakeRouter:
    def __init__(self, capability: str, confidence: float = 0.9,
                 needs_clarification: bool = False):
        self.capability = capability
        self.confidence = confidence
        self.needs_clarification = needs_clarification
        self.calls = []

    async def route(self, **kwargs):
        self.calls.append(kwargs)
        return {"capability": self.capability, "confidence": self.confidence,
                "reason": "fixture", "needs_clarification": self.needs_clarification}


class CapabilityRegistryTests(unittest.TestCase):
    def test_registry_has_seven_core_capabilities_and_tools(self):
        self.assertEqual(set(CAPABILITIES), {
            "tutor", "practice", "demo", "diagnose", "plan", "review", "task",
        })
        self.assertEqual(get_capability(None).id, "tutor")
        self.assertIn("simulate_example", tools_for("practice"))
        self.assertNotIn("find_visible_source", tools_for("practice"))
        self.assertEqual(tools_for("practice", independent=True), ("compare_trace",))
        public = public_capabilities()
        self.assertEqual(len(public), 7)
        self.assertTrue(all(item["label"] for item in public))

    def test_route_parser_rejects_unknown_and_low_confidence(self):
        self.assertEqual(parse_route({"capability": "practice", "confidence": 0.8}).capability,
                         "practice")
        self.assertFalse(parse_route({"capability": "practice", "confidence": 0.4}).safe)
        self.assertEqual(parse_route({"capability": "unknown", "confidence": 1}).capability, "tutor")
        self.assertEqual(parse_route(None).capability, "tutor")


class CapabilityRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="合成甲"),
                KgGraph(id=20, graph_name="fixture", original_filename="fixture.txt",
                        status="completed", is_public=True),
                Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
            ])
            db.add(LearningRun(
                id="run-63", stu_id=101, course_id=10, goal="复习 BFS",
                scope="node:section-63", minutes=20, version=1, status="active",
                phase="activities", kg_id=20, node_name="图的遍历", node_uid="section-63",
            ))
            await db.commit()
        self.flag = patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True)
        self.flag.start()
        self.addCleanup(self.flag.stop)
        self.cap_flag = patch.object(settings, "TEACHING_RUNTIME_CAPABILITIES_ENABLED", True)
        self.cap_flag.start()
        self.addCleanup(self.cap_flag.stop)

    async def runtime(self, router=None):
        self.db = self.sessions()
        self.addAsyncCleanup(self.db.close)
        self.coordinator = FakeCoordinator()
        return P4TeachingRuntime(
            self.db, coordinator=self.coordinator, experts=FakeExpertPort(),
            capability_router=router or FakeRouter("tutor"),
        )

    async def accept(self, runtime, *, request_id: str, message: str,
                     capability: str | None = None, **kwargs):
        return await runtime.accept_turn(101, AcceptRuntimeTurn(
            course_id=10, request_id=request_id, message=message,
            capability=capability, run_id=kwargs.pop("run_id", "run-63"),
            section_uid=kwargs.pop("section_uid", "section-63"),
            command=RuntimeCommand(kind="auto", arguments={}), **kwargs,
        ))

    async def test_explicit_practice_wait_then_answer_gets_feedback_without_leak(self):
        runtime = await self.runtime()
        accepted = await self.accept(
            runtime, request_id="cap-practice",
            message="用无向边 A-B、A-C、B-D、C-D，从 A 开始画 BFS 图，带我做一道题。",
            capability="practice",
        )
        waiting = await runtime.run_turn(accepted.turn_id, owner="cap-test")
        self.assertEqual(waiting.status.value, "waiting", waiting.result)
        self.assertEqual(waiting.capability, "practice")
        self.assertTrue(waiting.wait.options)
        self.assertNotIn("ABCD", waiting.wait.prompt)
        self.assertFalse(waiting.capability_state.get("pending_arguments", {}).get("prediction"))
        self.assertIn("pending_question", waiting.capability_state)
        resumed = await runtime.resume_wait(
            101, waiting.wait.wait_id,
            ResumeRuntimeWait(request_id="cap-practice-answer", answer="ABCD"),
        )
        done = await runtime.run_turn(resumed.turn_id, owner="cap-test")
        self.assertEqual(done.status.value, "finished", done.result)
        feedback = next(item for item in done.artifacts if item.type == "simulate_example")
        self.assertTrue(feedback.data["feedback"]["correct"])
        self.assertIn("回答正确", done.result["response_text"])
        self.assertEqual(done.result["capability"], "practice")
        self.assertTrue(done.result["trace"])
        self.assertEqual(done.result["status"], "finished")
        self.assertIn("usage", done.result)

    async def test_auto_route_generic_practice_shows_options_not_answer(self):
        router = FakeRouter("practice", 0.92)
        runtime = await self.runtime(router)
        accepted = await self.accept(
            runtime, request_id="cap-auto-practice", message="带我做一道 BFS 题",
            capability="auto",
        )
        waiting = await runtime.run_turn(accepted.turn_id, owner="cap-test")
        self.assertEqual(waiting.status.value, "waiting", waiting.result)
        self.assertEqual(router.calls[0]["message"], "带我做一道 BFS 题")
        ids = [item.id for item in waiting.wait.options]
        self.assertEqual(ids, ["random_example", "canvas", "paste", "demo"])
        self.assertTrue(waiting.wait.allow_free_text)
        self.assertNotIn("步骤", waiting.wait.prompt)
        self.assertNotIn("答案", waiting.wait.prompt)

    async def test_tutor_low_confidence_followup_keeps_previous_context(self):
        runtime = await self.runtime(FakeRouter("tutor", 0.4, needs_clarification=True))
        context = await runtime._context(101, 10, lock=True)
        teaching = load_state(context.teaching_state)
        teaching.goal.text = "带我复习最短路径算法"
        teaching.goal.scope = "node:section-63"
        teaching.goal.status = "draft"
        add_evidence(teaching, kind="simulate_example", ref="tool:seed",
                     summary="上一轮演示了 Dijkstra", section_uid="section-63")
        context.teaching_state = dump_state(teaching)
        context.teaching_version = 1
        await self.db.commit()
        accepted = await self.accept(
            runtime, request_id="cap-followup", message="相关资料呢",
            capability="auto", run_id=None, section_uid=None,
        )
        done = await runtime.run_turn(accepted.turn_id, owner="cap-test")
        self.assertEqual(done.status.value, "finished", done.result)
        self.assertIsNone(done.wait)
        self.assertEqual(done.capability, "tutor")
        payload = self.coordinator.payloads[0]
        self.assertEqual(payload["capability"], "tutor")
        self.assertEqual(payload["section_uid"], "section-63")
        self.assertEqual(payload["teaching_state"]["goal"]["text"], "带我复习最短路径算法")
        self.assertNotIn("你希望我怎么继续", done.result["response_text"])

    async def test_choose_random_example_and_change_example(self):
        runtime = await self.runtime(FakeRouter("practice"))
        accepted = await self.accept(
            runtime, request_id="cap-random", message="带我做一道 BFS 题",
            capability="auto",
        )
        waiting = await runtime.run_turn(accepted.turn_id, owner="cap-test")
        resumed = await runtime.resume_wait(
            101, waiting.wait.wait_id,
            ResumeRuntimeWait(request_id="cap-random-pick", selected_option="random_example"),
        )
        practice = await runtime.run_turn(resumed.turn_id, owner="cap-test")
        self.assertEqual(practice.status.value, "waiting", practice.result)
        self.assertTrue(practice.wait.prompt.strip())
        first = practice.capability_state.get("pending_example_id")
        self.assertTrue(first)
        changed = await runtime.resume_wait(
            101, practice.wait.wait_id,
            ResumeRuntimeWait(request_id="cap-random-change", selected_option="change_example"),
        )
        second = await runtime.run_turn(changed.turn_id, owner="cap-test")
        self.assertEqual(second.status.value, "waiting", second.result)
        self.assertNotEqual(second.capability_state.get("pending_example_id"), first)
        self.assertEqual(second.capability, "practice")

    async def test_invalid_selected_option_returns_wait_option_invalid(self):
        runtime = await self.runtime(FakeRouter("practice"))
        accepted = await self.accept(
            runtime, request_id="cap-invalid-option", message="带我做一道 BFS 题",
            capability="auto",
        )
        waiting = await runtime.run_turn(accepted.turn_id, owner="cap-test")
        with self.assertRaises(Exception) as caught:
            await runtime.resume_wait(
                101, waiting.wait.wait_id,
                ResumeRuntimeWait(request_id="cap-invalid-resume", selected_option="not-an-option"),
            )
        self.assertEqual(getattr(caught.exception, "detail", {}).get("code"), "WAIT_OPTION_INVALID")

    async def test_demo_capability_returns_full_steps(self):
        runtime = await self.runtime()
        accepted = await self.accept(
            runtime, request_id="cap-demo",
            message="用无向边 A-B、A-C、B-D、C-D，从 A 开始画 BFS 图。",
            capability="demo",
        )
        done = await runtime.run_turn(accepted.turn_id, owner="cap-test")
        self.assertEqual(done.status.value, "finished", done.result)
        artifact = next(item for item in done.artifacts if item.type == "simulate_example")
        self.assertTrue(artifact.data["steps"])
        self.assertEqual(done.result["capability"], "demo")
        self.assertTrue(done.result["render_hints"].get("visual"))

    async def test_unknown_capability_is_rejected_and_omitted_defaults_tutor(self):
        runtime = await self.runtime()
        with self.assertRaises(Exception) as caught:
            await runtime.accept_turn(101, AcceptRuntimeTurn(
                course_id=10, request_id="cap-unknown", message="你好",
                capability="not-a-capability",
            ))
        self.assertEqual(getattr(caught.exception, "detail", {}).get("code"), "CAPABILITY_UNKNOWN")
        accepted = await self.accept(
            runtime, request_id="cap-default", message="讲讲 BFS。", capability=None)
        self.assertEqual(accepted.capability, "tutor")

    async def test_capabilities_disabled_forces_tutor(self):
        runtime = await self.runtime(FakeRouter("practice"))
        with patch.object(settings, "TEACHING_RUNTIME_CAPABILITIES_ENABLED", False):
            accepted = await self.accept(
                runtime, request_id="cap-disabled", message="带我做一道 BFS 题",
                capability="auto",
            )
        done = await runtime.run_turn(accepted.turn_id, owner="cap-test")
        self.assertEqual(done.capability, "tutor")
        self.assertEqual(self.coordinator.payloads[0]["capability"], "tutor")


class CapabilityApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="合成甲"),
                KgGraph(id=20, graph_name="fixture", original_filename="fixture.txt",
                        status="completed", is_public=True),
                Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
            ])
            await db.commit()

        async def db_override():
            async with self.sessions() as db:
                yield db

        async def current_user(request: Request):
            return {"id": 101}

        self.addCleanup(app.dependency_overrides.clear)
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = current_user
        import httpx
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    async def test_capabilities_and_examples_endpoints(self):
        caps = await self.client.get("/api/learning/workspace/runtime/capabilities")
        self.assertEqual(caps.status_code, 200, caps.text)
        self.assertEqual(caps.json()["default"], "tutor")
        self.assertEqual(len(caps.json()["caps"]), 7)
        random = await self.client.get("/api/learning/examples/random", params={
            "method": "bfs", "capability": "practice", "seed": 1,
        })
        self.assertEqual(random.status_code, 200, random.text)
        body = random.json()
        self.assertTrue(body["example_id"])
        self.assertNotIn("expected", body)
        validate = await self.client.post("/api/learning/examples/validate", json={
            "spec": {"kind": "graph", "algorithm": "bfs",
                     "nodes": ["A", "B", "C"], "edges": [["A", "B"], ["B", "C"]],
                     "start": "A"},
        })
        self.assertEqual(validate.status_code, 200, validate.text)
        self.assertTrue(validate.json()["ok"])
        bad = await self.client.post("/api/learning/examples/validate", json={
            "spec": {"kind": "graph", "algorithm": "shortest_path",
                     "nodes": ["A"], "edges": [], "start": "A"},
        })
        self.assertEqual(bad.status_code, 200, bad.text)
        self.assertFalse(bad.json()["ok"])
