"""使用同一真实 Agent，比较关闭与启用工作台上下文的回合。"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlparse

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base
from app.models import Course, KgGraph, Student
from app.schemas.teaching_runtime import AcceptRuntimeTurn, CreateRuntimeConversation, ResumeRuntimeWait, RuntimeCommand
from app.services.learning_skill_diagnostics import observations
from app.services.learning_tool_service import simulate_example
from app.services.teaching_runtime.p5.runtime import P5TeachingRuntime
from live_workbench_intent import artifact, fixture_fact_card


def response(result) -> str:
    return str((result.result or {}).get("response_text") or "")


async def direct_weight(case):
    await case.send("原图", "无向边 A-B(2)、A-C(1)、B-C(17)、C-D(4)，从 A 开始演示 Dijkstra。", capability="demo")
    result = await case.send("核对直连边权", "刚才的图里 B 和 C 那条直连无向边权重是多少？只回答这个数。", capability="tutor")
    return re.findall(r"-?\d+", response(result)) == ["17"]


async def two_direct_weights(case):
    await case.send("原图", "无向边 A-B(1)、A-C(2)、A-D(3)、B-C(19)、B-D(28)，从 A 开始演示 Dijkstra。", capability="demo")
    result = await case.send("核对两条原始边权", "上一轮原图的 B–D 和 B–C 原始边权各是多少？按这个顺序只写两个数。", capability="tutor")
    return re.findall(r"-?\d+", response(result)) == ["28", "19"]


async def bfs_followup(case):
    await case.send("原图", "用无向边 A-B、A-C、B-D、C-D，从 A 开始演示 BFS。", capability="demo")
    result = await case.send("同图修改", "沿用刚才的图，把 A 的邻接顺序改成 C、B，给我再演示一遍 BFS。")
    data = artifact(result)
    return bool(data and data["steps"][1]["queue"] == ["C", "B"] and len(data["parameters"]["edges"]) == 4)


async def switch_wait(case):
    previous = await case.send("队列算例", "演示循环队列", capability="demo", visual_spec={
        "kind": "linear", "structure": "circular_queue", "capacity": 3, "operations": [3, 5, None, 8, 6],
    })
    waiting = await case.send("打开带练", "用这道算例练习", kind="practice_example",
                              arguments={"base_turn_id": previous.turn_id, "form": "state"})
    if not waiting.wait:
        return False
    result = await case.resume(waiting.wait.wait_id, "先不练了，给我讲一下堆排序")
    observed = await observations(case.db, case.student_id, 10)
    case.wrong_diagnostics = sum(row.get("turn_id") == result.turn_id and row.get("correct") is False for row in observed)
    return result.capability == "tutor" and "堆" in response(result) and not case.wrong_diagnostics


async def repair_mismatch(case):
    injected = False

    def inject_once(args):
        nonlocal injected
        if not injected:
            injected = True
            return {"algorithm": "multiway_merge", "description": "合成的错误结果", "steps": []}
        return simulate_example(args)

    with patch("app.services.teaching_runtime.catalog.simulate_example", side_effect=inject_once):
        result = await case.send("演算校验回环", "用 [6, 4, 9, 2] 画归并排序流程图", capability="demo")
    data = artifact(result)
    return bool(data and data["algorithm"] == "merge_sort_full" and data["process_steps"][-1]["array"] == [2, 4, 6, 9])


CASES = (direct_weight, two_direct_weights, bfs_followup, switch_wait, repair_mismatch)


class Fixture:
    def __init__(self, runtime, db, chat_id, student_id):
        self.runtime = runtime
        self.db = db
        self.chat_id = chat_id
        self.student_id = student_id
        self.turns = []
        self.wrong_diagnostics = 0

    async def _run(self, accepted, label):
        started = time.monotonic()
        result = await self.runtime.run_turn(accepted.turn_id, owner="context-ab")
        usage = (result.result or {}).get("usage", {})
        self.turns.append({"label": label, "status": result.status.value, "error": (result.result or {}).get("error"),
                           "ms": round((time.monotonic() - started) * 1000), "route_calls": usage.get("route_calls", 0),
                           "model_calls": usage.get("model_calls", 0), "prompt_tokens": usage.get("prompt_tokens", 0),
                           "completion_tokens": usage.get("completion_tokens", 0), "reply": response(result)[:180]})
        return result

    async def send(self, label, message, *, capability="auto", kind="auto", arguments=None, visual_spec=None):
        accepted = await self.runtime.accept_turn(self.student_id, AcceptRuntimeTurn(
            request_id=label, course_id=10, conversation_id=self.chat_id, capability=capability,
            message=message, command=RuntimeCommand(kind=kind, arguments=arguments or {}), visual_spec=visual_spec,
        ))
        return await self._run(accepted, label)

    async def resume(self, wait_id, answer):
        accepted = await self.runtime.resume_wait(
            self.student_id, wait_id, ResumeRuntimeWait(request_id="继续输入", answer=answer),
        )
        return await self._run(accepted, "等待恢复")


def summarize(arm, population, rows):
    turns = [turn for row in rows for turn in row["turns"]]
    return {"arm": arm, "population": population, "pass": sum(row["outcome"] == "pass" for row in rows),
            "total": len(rows), "unavailable": sum(row["outcome"] == "unavailable" for row in rows),
            "wrong_diagnostics": sum(row["wrong_diagnostics"] for row in rows),
            "median_turn_ms": statistics.median(row["ms"] for row in turns) if turns else None,
            "median_scored_turn_ms": statistics.median(row["turns"][-1]["ms"] for row in rows) if rows else None,
            **{key: sum(row[key] for row in turns) for key in (
                "route_calls", "model_calls", "prompt_tokens", "completion_tokens",
            )}}


async def main(args):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    records = []
    try:
        async with sessions() as db:
            db.add_all([KgGraph(id=20, graph_name="context_ab_fixture", original_filename="fixture.txt",
                                status="completed", is_public=True),
                        Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True)])
            await db.commit()
            with (patch.object(settings, "PLANNING_AGENT_URL", args.agent_url),
                  patch.object(settings, "TEACHING_RUNTIME_TEACHING_ENABLED", True),
                  patch.object(settings, "TEACHING_RUNTIME_CAPABILITIES_ENABLED", True),
                  patch.object(settings, "TEACHING_RUNTIME_CHECKPOINT_PILOT", "fixed"),
                  patch("app.services.teaching_runtime.catalog.ExistingFactCardPort.read",
                        new=AsyncMock(side_effect=fixture_fact_card))):
                for repetition in range(args.repeat):
                    for index, run in enumerate(CASES):
                        if args.case and run.__name__ not in args.case:
                            continue
                        for enabled in ((False, True) if (index + repetition) % 2 == 0 else (True, False)):
                            student = 100 + len(records)
                            db.add(Student(stu_id=student, stu_name="上下文对照合成学生"))
                            await db.commit()
                            with patch.object(settings, "TEACHING_RUNTIME_CONTEXT_ENRICHMENT_ENABLED", enabled):
                                runtime = P5TeachingRuntime(db)
                                runtime._ensure_goal_scope = AsyncMock(side_effect=lambda turn, state: state)
                                runtime._personalization_context = AsyncMock(return_value=None)
                                chat = await runtime.create_conversation(student, CreateRuntimeConversation(course_id=10))
                                fixture = Fixture(runtime, db, chat.id, student)
                                passed = await run(fixture)
                            decision = fixture.turns[-1] if fixture.turns else {}
                            actual_model = bool(decision.get("prompt_tokens"))
                            unavailable = not actual_model or (decision.get("error") or {}).get("code") == "MODEL_UNAVAILABLE"
                            record = {"case": run.__name__, "repeat": repetition + 1, "arm": "enriched" if enabled else "baseline",
                                      "outcome": "unavailable" if unavailable else "pass" if passed else "fail",
                                      "wrong_diagnostics": fixture.wrong_diagnostics, "turns": fixture.turns}
                            records.append(record)
                            print(json.dumps(record, ensure_ascii=False), flush=True)
    finally:
        await engine.dispose()
    unavailable = {(row["case"], row["repeat"]) for row in records if row["outcome"] == "unavailable"}
    for arm in ("baseline", "enriched"):
        group = [row for row in records if row["arm"] == arm]
        paired = [row for row in group if (row["case"], row["repeat"]) not in unavailable]
        print(json.dumps(summarize(arm, "attempted", group), ensure_ascii=False), flush=True)
        print(json.dumps(summarize(arm, "paired", paired), ensure_ascii=False), flush=True)
    return int(any(row["outcome"] != "pass" for row in records if row["arm"] == "enriched"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent-url", required=True)
    parser.add_argument("--repeat", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--case", action="append", choices=tuple(case.__name__ for case in CASES))
    options = parser.parse_args()
    if urlparse(options.agent_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        parser.error("请使用本机 Agent 地址")
    raise SystemExit(asyncio.run(main(options)))
