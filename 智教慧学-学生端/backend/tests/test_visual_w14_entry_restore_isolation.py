"""W14-AE 并行任务 D：四入口、保存恢复、账号隔离的离线集成验证。

真实执行：FastAPI 视觉路由、visual_sources.resolve/enrich（知识小包服务被固定
替身拦截，不连接图谱）、visual_pipeline.generate、visual_store.run_one/prepare/
publish、visual_apps 的保存/读取/恢复/列表接口，以及 visual_archive、
visual_w14_contracts、visual_teaching_spec 的生产函数。
模拟依赖：PlanningClient._post 固定模型回复、inspect_browser 合成四宽浏览器行、
KnowledgePackService.build_for_turn 返回 None、SQLite 内存库与两个完全虚构学生。
全程不连接业务库、模型、网络、容器或已有服务，不读取 .env 或密钥文件。
"""
import asyncio
import copy
import json
from contextlib import asynccontextmanager
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import visual_apps as api
from app.core.config import settings
from app.models.exercise_record import ExerciseRecord
from app.models.learning_run import (
    LearningActivity,
    LearningAttempt,
    LearningDiagnosis,
    LearningRun,
)
from app.models.question import Question
from app.models.source_document import SourceDocument
from app.models.teaching_runtime import LearningTurn
from app.models.visual_apps import App, Job, Preference, Version
from app.services import visual_pipeline as pipeline
from app.services import visual_sources
from app.services import visual_store as store
from app.services import visual_teaching_spec
from app.services import visual_w14_contracts as contracts
from app.services.kg_knowledge_pack import KnowledgePackService
from app.services.visual_archive import archive_from_detail, merge_requirements
from app.services.visual_experiment_contract import EXPERIMENT_CONTRACT_SCHEMA

STUDENT_A = 900101
STUDENT_B = 900202
COURSE_ID = 7001
TOPIC = "双端队列"
NODE_UID = "synthetic:deque"
INSTRUCTION = "请生成双端队列双端操作教学实验"
WIDTHS = (960, 360, 390, 768)
SCHEMA_COMPACT = "compact.deque.v1"
SCHEMA_OLD = "compact.deque.old.v1"
SCHEMA_NEW = "compact.deque.new.v1"
MODELS = (
    Question,
    ExerciseRecord,
    LearningRun,
    LearningDiagnosis,
    LearningActivity,
    LearningAttempt,
    LearningTurn,
    SourceDocument,
    App,
    Job,
    Preference,
    Version,
)


def intent():
    return {
        "goal": "双端队列双端操作演示",
        "required": ["两端入队与出队"],
        "excluded": [],
        "data_policy": "exact",
        "givens": [],
        "convention": "左端为队首、右端为队尾，两端均可入出",
        "assumptions": [],
        "supersedes": [],
    }


def slot(schema=SCHEMA_COMPACT):
    return {
        "id": "s1",
        "section_id": "main",
        "delivery": "canvas",
        "form": "双端队列实验",
        "required_actions": ["点击"],
        "acceptance": [{"id": "a", "check": "双端队列操作与状态一致"}],
        "evidence_refs": [],
        "state_schema": schema,
        "risk": "low",
    }


def fields_basic():
    return {
        "items": {"kind": "array", "item_kind": "string", "meaning": "队首到队尾元素"},
        "size": {"kind": "number", "meaning": "当前元素个数"},
    }


def fields_compact():
    return {
        "items": {"kind": "array", "item_kind": "string", "meaning": "队首到队尾元素"},
        "size": {"kind": "number", "meaning": "当前元素个数"},
        "last_result": {"kind": "mixed", "nullable": True, "meaning": "最近一次操作结果"},
    }


def cases_basic():
    return [
        {
            "name": "deque-terminal",
            "steps": [{"action": "click", "selector": "#go"}],
            "expected": {"items": ["A"], "size": 1},
        }
    ]


def cases_compact():
    return [
        {
            "name": "deque-terminal",
            "steps": [{"action": "click", "selector": "#go"}],
            "expected": {"items": ["A"], "size": 1, "last_result": None},
        }
    ]


def compact_teaching_spec():
    spec = copy.deepcopy(visual_teaching_spec.example_teaching_specs()["linear_deque"])
    for key in ("invariants", "acceptance", "presentation", "compatibility"):
        spec.pop(key, None)
    return spec


def compact_contract(spec, action):
    trace = visual_teaching_spec.evaluate_teaching_spec(spec, [copy.deepcopy(action)])
    fields = fields_compact()
    initial = {name: copy.deepcopy(trace["initial_state"][name]) for name in fields}
    return {
        "schema": EXPERIMENT_CONTRACT_SCHEMA,
        "topic": TOPIC,
        "topic_id": "linear_deque",
        "spec_digest": contracts.teaching_spec_digest(spec),
        "snapshot_fields": copy.deepcopy(fields),
        "initial_snapshot": initial,
        "allowed_expected_fields": list(fields),
        "semantic_cases": [{"name": "deque-terminal", "description": "左端压入 A 后的终态"}],
    }


def product(payload, html, fields):
    return {
        "slot_id": "s1",
        "title": "双端队列实验",
        "plan_hash": payload["plan_hash"],
        "state_schema": payload["slot"]["state_schema"],
        "runtime_version": "2",
        "html": html,
        "snapshot_fields": copy.deepcopy(fields),
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }


def model_handler(calls, *, cases=cases_basic, fields=fields_basic, wrong_tests=False,
                  html="<div>双端队列实验 #go</div>"):
    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        calls.append({"phase": phase, "payload": copy.deepcopy(payload)})
        usage = {"prompt_tokens": 10, "completion_tokens": 5}
        if phase == "plan":
            return {"intent": intent(), "plan": {"slots": [slot()]}, "usage": copy.deepcopy(usage)}
        if phase == "compose":
            return product(payload, html, fields())
        if phase == "tests":
            value = copy.deepcopy(cases())
            if wrong_tests:
                for case in value:
                    case["expected"]["items"] = ["B"]
            return {"cases": value, "usage": copy.deepcopy(usage)}
        if phase == "review":
            return {
                "verdict": "pass",
                "checks": [{"id": "a", "status": "pass", "reason": "状态一致"}],
                "usage": copy.deepcopy(usage),
            }
        if phase == "explain":
            return {"answer": "状态已恢复。"}
        raise AssertionError(f"未知模型阶段 {phase}")

    return post


def browser_ok(initial=None):
    initial_value = {"items": [], "size": 0} if initial is None else initial

    async def inspect(html, cases):
        if cases is None:
            return {"controls": [{"id": "go"}], "initial": copy.deepcopy(initial_value)}
        rows = []
        for width in WIDTHS:
            for case in cases:
                rows.append(
                    {
                        "name": case["name"],
                        "width": width,
                        "ok": True,
                        "matched": True,
                        "after": "b" * 64,
                        "layout": {},
                        "mismatches": [],
                    }
                )
        return rows

    return inspect


def browser_wrong(initial=None):
    initial_value = {"items": [], "size": 0, "last_result": None} if initial is None else initial

    async def inspect(html, cases):
        if cases is None:
            return {"controls": [{"id": "go"}], "initial": copy.deepcopy(initial_value)}
        rows = []
        for width in WIDTHS:
            for case in cases:
                rows.append(
                    {
                        "name": case["name"],
                        "width": width,
                        "ok": False,
                        "matched": False,
                        "after": "a" * 64,
                        "layout": {},
                        "mismatches": [
                            {
                                "index": 1,
                                "key": "items",
                                "expected": json.dumps(case["expected"]["items"]),
                                "actual": json.dumps(["A"]),
                            }
                        ],
                    }
                )
        return rows

    return inspect


def forwarding_generate(real_generate, spec, action, semantic_cases, contract, captured):
    async def generate(payload, progress=None):
        captured.append(
            {
                key: copy.deepcopy(payload.get(key))
                for key in ("stu_id", "source", "context", "instruction", "mode", "selection")
            }
        )
        context = dict(payload["context"])
        context["experiment_contract"] = copy.deepcopy(contract)
        forwarded = {
            **payload,
            "context": context,
            "experiment_spec": copy.deepcopy(spec),
            "experiment_actions": [copy.deepcopy(action)],
            "experiment_semantic_cases": copy.deepcopy(semantic_cases),
        }
        return await real_generate(forwarded, progress)

    return generate


def capture_generate(real_generate, captured):
    async def generate(payload, progress=None):
        captured.append(
            {
                key: copy.deepcopy(payload.get(key))
                for key in ("stu_id", "source", "context", "instruction", "mode", "selection")
            }
        )
        return await real_generate(payload, progress)

    return generate


@asynccontextmanager
async def environment(monkeypatch, *, route="a", generate=None, browser=None, model=None,
                      user_id=STUDENT_A):
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model_cls in MODELS:
            await conn.run_sync(model_cls.__table__.create)
    session = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(store, "async_session", session)
    monkeypatch.setattr(api.settings, "TEACHING_RUNTIME_GENERATED_VISUALS", "on")
    monkeypatch.setattr(api.settings, "AGENTARTS_WORKSPACE_RUNTIME", False)
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", route)

    async def no_pack(self, db, uid, **kwargs):
        return None

    async def forbidden(*args, **kwargs):
        raise AssertionError("离线用例不得调用隔离执行器")

    monkeypatch.setattr(KnowledgePackService, "build_for_turn", no_pack)
    monkeypatch.setattr(pipeline, "isolated_report", forbidden)
    if browser is not None:
        monkeypatch.setattr(pipeline, "inspect_browser", browser)
    if model is not None:
        monkeypatch.setattr(pipeline.PlanningClient, "_post", model)
    if generate is not None:
        monkeypatch.setattr(pipeline, "generate", generate)

    user = {"id": user_id}

    async def database():
        async with session() as db:
            yield db

    app = FastAPI()
    app.include_router(api.router, prefix="/a")
    app.dependency_overrides[api.get_current_user] = lambda: user
    app.dependency_overrides[api.get_db] = database
    env = SimpleNamespace(session=session, user=user, engine=engine, client=None)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            env.client = client
            yield env
    finally:
        await engine.dispose()


async def seed_workspace(db, uid, turn_id, message):
    db.add(
        LearningTurn(
            id=turn_id,
            stu_id=uid,
            conversation_id="workspace",
            request_id=f"request-{turn_id}",
            payload_hash=f"hash-{turn_id}",
            status="finished",
            input={"course_id": COURSE_ID, "message": message},
        )
    )


async def seed_question(db, question_id, *, owner_id=None, is_public=True,
                        description="共享教材题：双端队列两端入出"):
    db.add(
        Question(
            question_id=question_id,
            course_id=COURSE_ID,
            owner_id=owner_id,
            is_public=is_public,
            question_type="选择",
            question_description=description,
            question_answer="A",
            question_options=["左端队首", "右端队首"],
            question_difficulty=1,
            question_explanation="双端队列允许两端入出",
            kg_node_name=TOPIC,
            kg_node_uid=NODE_UID,
        )
    )


async def seed_wrong(db, do_id, uid, question_id, *, submitted="B"):
    db.add(
        ExerciseRecord(
            do_id=do_id,
            question_id=question_id,
            stu_id=uid,
            course_id=COURSE_ID,
            kg_id=1,
            kg_node_name=TOPIC,
            kg_node_uid=NODE_UID,
            do_stu_answer=submitted,
            do_isTrue=False,
        )
    )


async def seed_diagnosis(db, run_id, diagnosis_id, uid, result=None):
    db.add(
        LearningRun(
            id=run_id,
            stu_id=uid,
            course_id=COURSE_ID,
            goal="掌握双端队列双端操作",
            scope="章",
            minutes=15,
            kg_id=1,
            node_name=TOPIC,
            node_uid=NODE_UID,
            status="completed",
        )
    )
    db.add(
        LearningDiagnosis(
            id=diagnosis_id,
            stu_id=uid,
            run_id=run_id,
            attempt_id=f"attempt-{diagnosis_id}",
            status="completed",
            evidence_digest=f"digest-{diagnosis_id}",
            started_at=datetime(2026, 12, 23),
            result=result
            or {"summary": "双端队列出队顺序错误", "observations": [{"answer": "B"}], "private": "不应投影"},
        )
    )


async def seed_document(db, doc_id, uid, content, filename="双端队列讲义.md"):
    db.add(
        SourceDocument(
            id=doc_id,
            owner_id=uid,
            kg_graph_id=1,
            filename=filename,
            content=content,
        )
    )


async def seed_entry_sources(db, uid):
    message = "请演示双端队列的双端操作"
    await seed_workspace(db, uid, "turn-a", message)
    await seed_question(db, 501, owner_id=None, is_public=True)
    await seed_wrong(db, 601, uid, 501)
    await seed_diagnosis(db, "run-a", "diag-a", uid)
    await seed_document(db, 701, uid, "双端队列允许在队首或队尾入队和出队。")
    await db.commit()
    return message


async def submit_job(client, *, request_id, source_kind, source_id, instruction=INSTRUCTION,
                     **extra):
    body = {
        "request_id": request_id,
        "mode": "explicit",
        "instruction": instruction,
        "source": {"kind": source_kind, "id": source_id},
    }
    body.update(extra)
    response = await client.post("/a/jobs", json=body)
    assert response.status_code == 202, response.text
    return response.json()["job_id"]


async def create_ready_app(env, source_kind, source_id, *, request_id):
    job_id = await submit_job(
        env.client,
        request_id=request_id,
        source_kind=source_kind,
        source_id=source_id,
    )
    assert await store.run_one()
    summary = (await env.client.get(f"/a/jobs/{job_id}")).json()
    assert summary["status"] == "ready", summary
    assert summary["slots"] and len(summary["slots"]) == 1
    return job_id, summary["slots"][0]["app_id"]


def new_verification(schema):
    return {
        "scope": "limited",
        "validator": "browser-v3",
        "digest": "d" * 64,
        "checks": [{"id": "a", "status": "pass", "reason": "状态一致"}],
        "screenshots": [],
        "intent": intent(),
        "slot": {
            "id": "s1",
            "section_id": "main",
            "delivery": "canvas",
            "form": "双端队列实验",
            "required_actions": ["点击"],
            "acceptance": [{"id": "a", "check": "双端队列操作与状态一致"}],
            "evidence_refs": [],
            "state_schema": schema,
            "risk": "low",
        },
        "oracle": {
            "scope": "limited",
            "sha256": "a" * 64,
            "case_count": 1,
            "reference_count": 0,
            "basis": "observations_only",
        },
    }


def projection(archive):
    return {
        "required": list(archive["required"]),
        "excluded": list(archive["excluded"]),
        "convention": archive["convention"],
        "required_actions": list(archive["required_actions"]),
    }


def test_four_entries_forward_consistent_topic_source_student_and_teaching_spec(monkeypatch):
    asyncio.run(_four_entries(monkeypatch))


async def _four_entries(monkeypatch):
    spec = compact_teaching_spec()
    action = {"action": "push_front", "args": {"value": "A"}}
    semantic_cases = {"deque-terminal": [copy.deepcopy(action)]}
    contract = compact_contract(spec, action)
    digest = contracts.teaching_spec_digest(spec)
    preflight = visual_teaching_spec.independent_property_checks(
        spec, visual_teaching_spec.evaluate_teaching_spec(spec, [action])
    )
    calls, captured = [], []
    real_generate = pipeline.generate
    generate = forwarding_generate(real_generate, spec, action, semantic_cases, contract, captured)
    entries = (
        ("workspace", "turn-a"),
        ("wrong", "601"),
        ("diagnosis", "diag-a"),
        ("material", "701"),
    )

    async with environment(
        monkeypatch,
        route="c",
        generate=generate,
        browser=browser_ok(initial={"items": [], "size": 0, "last_result": None}),
        model=model_handler(calls, cases=cases_compact, fields=fields_compact),
    ) as env:
        async with env.session() as db:
            message = await seed_entry_sources(db, STUDENT_A)

        for kind, source_id in entries:
            before_calls = len(calls)
            before_payloads = len(captured)
            async with env.session() as db:
                expected_source = await visual_sources.resolve(
                    db, STUDENT_A, {"kind": kind, "id": source_id}
                )
            job_id = await submit_job(
                env.client,
                request_id=f"entry-{kind}",
                source_kind=kind,
                source_id=source_id,
            )
            assert await store.run_one()
            summary = (await env.client.get(f"/a/jobs/{job_id}")).json()
            assert summary["status"] == "ready", summary
            aid = summary["slots"][0]["app_id"]
            detail = (await env.client.get(f"/a/{aid}/versions/1")).json()
            assert detail["source"]["kind"] == kind
            assert detail["source"]["id"] == source_id
            assert detail["artifact"]["state_schema"] == SCHEMA_COMPACT
            assert detail["artifact"]["snapshot_fields"] == fields_compact()
            assert detail["verification"]["intent"] == intent()
            assert detail["verification"]["slot"]["state_schema"] == SCHEMA_COMPACT
            audit = detail["verification"]["w14_experiment"]
            assert audit["spec_digest"] == digest
            assert audit["all_hold"] is True
            assert audit["property_count"] == len(preflight)
            assert audit["arbitrations"] == []

            forwarded = captured[before_payloads]
            assert len(captured) == before_payloads + 1
            assert forwarded["stu_id"] == STUDENT_A
            assert forwarded["mode"] == "explicit"
            assert forwarded["instruction"] == INSTRUCTION
            assert forwarded["source"]["kind"] == kind
            assert forwarded["source"]["id"] == source_id
            assert forwarded["source"]["revision"] == expected_source["revision"]
            context = forwarded["context"]
            if kind == "workspace":
                assert context["original"] == message
                assert TOPIC in context["original"]
                assert context["course_id"] == COURSE_ID
            elif kind == "wrong":
                assert context["topic"] == TOPIC
                assert context["question"] == "共享教材题：双端队列两端入出"
                assert context["submitted"] == "B"
                assert context["answer"] == "A"
                assert "推测" in context["requirement"]
            elif kind == "diagnosis":
                assert context["topic"] == TOPIC
                assert context["diagnosis"] == {
                    "summary": "双端队列出队顺序错误",
                    "observations": [{"answer": "B"}],
                }
                assert "private" not in json.dumps(context, ensure_ascii=False)
            else:
                assert context["filename"] == "双端队列讲义.md"
                assert TOPIC in context["filename"]
                assert context["excerpt"] == "双端队列允许在队首或队尾入队和出队。"
                assert context["excerpt_truncated"] is False
                assert len(context["content_digest"]) == 64

            job_calls = calls[before_calls:]
            assert [call["phase"] for call in job_calls] == ["plan", "compose", "tests", "review"]
            for call in job_calls:
                payload = call["payload"]
                assert payload["student_id"] == str(STUDENT_A)
                assert payload["source"] == {"kind": kind}
                assert payload["instruction"] == INSTRUCTION
            plan_context = job_calls[0]["payload"]["context"]
            compose_context = job_calls[1]["payload"]["context"]
            tests_context = job_calls[2]["payload"]["context"]
            assert plan_context["experiment_contract"] == contract
            assert compose_context["experiment_contract"] == contract
            assert set(tests_context) == {"experiment_contract"}
            assert tests_context["experiment_contract"] == contract
            assert "experiment_contract" not in job_calls[3]["payload"]["context"]
            if kind == "workspace":
                assert plan_context["original"] == message
            elif kind in {"wrong", "diagnosis"}:
                assert plan_context["topic"] == TOPIC
            else:
                assert plan_context["filename"] == "双端队列讲义.md"

            saved_snapshot = {"items": ["A"], "size": 1, "last_result": None}
            reset_snapshot = {"items": [], "size": 0, "last_result": None}
            saved = await env.client.put(
                f"/a/{aid}/versions/1/state",
                json={"schema": SCHEMA_COMPACT, "revision": 0, "last_seq": 1,
                      "snapshot": saved_snapshot},
            )
            assert saved.status_code == 200, saved.text
            assert saved.json()["revision"] == 1
            reset = await env.client.put(
                f"/a/{aid}/versions/1/state",
                json={"schema": SCHEMA_COMPACT, "revision": 1, "last_seq": 2,
                      "snapshot": reset_snapshot},
            )
            assert reset.status_code == 200, reset.text
            assert reset.json()["revision"] == 2
            reread = (await env.client.get(f"/a/{aid}/versions/1")).json()
            assert reread["state"]["revision"] == 2
            assert reread["state"]["snapshot"] == reset_snapshot
            assert reread["artifact"] == detail["artifact"]
            assert reread["verification"] == detail["verification"]
            restored = await env.client.post(
                f"/a/{aid}/restore",
                json={"request_id": f"restore-{kind}", "target_version": 1, "expected_head": 1},
            )
            assert restored.status_code == 200, restored.text
            body = restored.json()
            assert body["version"] == 2
            assert body["parent"] == 1
            assert body["state"]["revision"] == 2
            assert body["state"]["snapshot"] == reset_snapshot
            assert body["artifact"] == detail["artifact"]
            assert body["verification"] == detail["verification"]
            assert body["verification"]["intent"] == intent()
            assert body["verification"]["w14_experiment"]["spec_digest"] == digest
            assert (await env.client.get(f"/a/{aid}/versions/2")).json()["state"] == body["state"]
            assert (await env.client.get(f"/a/{aid}/versions/1")).json()["state"] == body["state"]
            history = (await env.client.get(f"/a/{aid}/versions")).json()["items"]
            assert [item["version"] for item in history] == [2, 1]
        assert len(captured) == 4


def test_history_restore_idempotency_conflicts_and_version_state_isolation(monkeypatch):
    asyncio.run(_history_restore_idempotency(monkeypatch))


async def _history_restore_idempotency(monkeypatch):
    calls, captured = [], []
    real_generate = pipeline.generate
    generate = capture_generate(real_generate, captured)
    async with environment(
        monkeypatch,
        route="a",
        generate=generate,
        browser=browser_ok(),
        model=model_handler(calls),
    ) as env:
        async with env.session() as db:
            await seed_document(db, 801, STUDENT_A, "双端队列讲义：队首在左。")
            await db.commit()
        job_id, aid = await create_ready_app(env, "material", "801", request_id="history-job")
        first_snapshot = (await env.client.get(f"/a/jobs/{job_id}")).json()
        replay = await env.client.post(
            "/a/jobs",
            json={
                "request_id": "history-job",
                "mode": "explicit",
                "instruction": INSTRUCTION,
                "source": {"kind": "material", "id": "801"},
            },
        )
        assert replay.status_code == 202, replay.text
        assert replay.json()["job_id"] == job_id
        assert replay.json()["slots"] == first_snapshot["slots"]
        conflict = await env.client.post(
            "/a/jobs",
            json={
                "request_id": "history-job",
                "mode": "explicit",
                "instruction": "另一条指令",
                "source": {"kind": "material", "id": "801"},
            },
        )
        assert conflict.status_code == 409
        cached = await env.client.post(
            "/a/jobs",
            json={
                "request_id": "history-cache",
                "mode": "explicit",
                "instruction": INSTRUCTION,
                "source": {"kind": "material", "id": "801"},
            },
        )
        assert cached.status_code == 202, cached.text
        assert cached.json()["status"] == "ready"
        assert cached.json()["code"] == "cache_hit"
        assert cached.json()["slots"] == first_snapshot["slots"]

        state_a = {"items": ["A"], "size": 1, "last_result": None}
        state_b = {"items": ["B"], "size": 1, "last_result": None}
        saved = await env.client.put(
            f"/a/{aid}/versions/1/state",
            json={"schema": SCHEMA_COMPACT, "revision": 0, "last_seq": 1, "snapshot": state_a},
        )
        assert saved.status_code == 200 and saved.json()["revision"] == 1
        restore = {"request_id": "restore-a", "target_version": 1, "expected_head": 1}
        restored = await env.client.post(f"/a/{aid}/restore", json=restore)
        assert restored.status_code == 200, restored.text
        assert restored.json()["version"] == 2
        assert restored.json()["state"] == {
            "schema": SCHEMA_COMPACT,
            "revision": 1,
            "last_seq": 1,
            "snapshot": state_a,
        }
        repeated = await env.client.post(f"/a/{aid}/restore", json=restore)
        assert repeated.status_code == 200
        assert repeated.json()["version"] == 2
        assert repeated.json()["state"] == restored.json()["state"]
        stale = await env.client.post(
            f"/a/{aid}/restore",
            json={"request_id": "restore-stale", "target_version": 1, "expected_head": 1},
        )
        assert stale.status_code == 409

        saved_b = await env.client.put(
            f"/a/{aid}/versions/2/state",
            json={"schema": SCHEMA_COMPACT, "revision": 1, "last_seq": 2, "snapshot": state_b},
        )
        assert saved_b.status_code == 200 and saved_b.json()["revision"] == 2
        stale_revision = await env.client.put(
            f"/a/{aid}/versions/2/state",
            json={"schema": SCHEMA_COMPACT, "revision": 0, "last_seq": 3, "snapshot": state_a},
        )
        assert stale_revision.status_code == 409
        assert (await env.client.get(f"/a/{aid}/versions/1")).json()["state"]["snapshot"] == state_a
        assert (await env.client.get(f"/a/{aid}/versions/2")).json()["state"]["snapshot"] == state_b

        restored_again = await env.client.post(
            f"/a/{aid}/restore",
            json={"request_id": "restore-b", "target_version": 1, "expected_head": 2},
        )
        assert restored_again.status_code == 200, restored_again.text
        assert restored_again.json()["version"] == 3
        assert restored_again.json()["parent"] == 1
        assert restored_again.json()["state"]["snapshot"] == state_a
        assert (await env.client.get(f"/a/{aid}/versions/2")).json()["state"]["snapshot"] == state_b
        history = (await env.client.get(f"/a/{aid}/versions")).json()["items"]
        assert [item["version"] for item in history] == [3, 2, 1]
        assert [item["parent"] for item in history] == [1, 1, None]


def test_two_fictional_students_isolate_same_topic_sources_and_states(monkeypatch):
    asyncio.run(_two_student_isolation(monkeypatch))


async def _two_student_isolation(monkeypatch):
    calls = []
    async with environment(
        monkeypatch,
        route="a",
        browser=browser_ok(),
        model=model_handler(calls),
    ) as env:
        async with env.session() as db:
            await seed_document(db, 911, STUDENT_A, "A 的私有讲义：左端为队首，先入先出。")
            await seed_document(db, 912, STUDENT_B, "B 的私有讲义：右端为队尾，先入先出。")
            await seed_question(db, 921, owner_id=None, is_public=True,
                                description="共享教材题：双端队列")
            await seed_question(db, 922, owner_id=STUDENT_B, is_public=False,
                                description="B 的私有双端队列题")
            await seed_wrong(db, 931, STUDENT_B, 922)
            await db.commit()

        env.user["id"] = STUDENT_A
        job_a_id = await submit_job(
            env.client, request_id="same-name-topic", source_kind="material", source_id="911"
        )
        assert await store.run_one()
        summary_a = (await env.client.get(f"/a/jobs/{job_a_id}")).json()
        assert summary_a["status"] == "ready", summary_a
        aid_a = summary_a["slots"][0]["app_id"]
        saved_a = await env.client.put(
            f"/a/{aid_a}/versions/1/state",
            json={"schema": SCHEMA_COMPACT, "revision": 0, "last_seq": 1,
                  "snapshot": {"items": ["A"], "size": 1}},
        )
        assert saved_a.status_code == 200

        env.user["id"] = STUDENT_B
        job_b_id = await submit_job(
            env.client, request_id="same-name-topic", source_kind="wrong", source_id="931"
        )
        assert job_b_id != job_a_id
        assert await store.run_one()
        summary_b = (await env.client.get(f"/a/jobs/{job_b_id}")).json()
        assert summary_b["status"] == "ready", summary_b
        aid_b = summary_b["slots"][0]["app_id"]
        assert aid_b != aid_a
        saved_b = await env.client.put(
            f"/a/{aid_b}/versions/1/state",
            json={"schema": SCHEMA_COMPACT, "revision": 0, "last_seq": 1,
                  "snapshot": {"items": ["B"], "size": 1}},
        )
        assert saved_b.status_code == 200

        plans = [call["payload"] for call in calls if call["phase"] == "plan"]
        assert [item["student_id"] for item in plans] == [str(STUDENT_A), str(STUDENT_B)]
        assert plans[0]["context"]["filename"] == "双端队列讲义.md"
        assert plans[0]["context"]["excerpt"].startswith("A 的私有讲义")
        assert plans[1]["context"]["topic"] == TOPIC
        assert plans[1]["context"]["question"] == "B 的私有双端队列题"
        assert [item["source"] for item in plans] == [{"kind": "material"}, {"kind": "wrong"}]

        blocked_requests = [
            ("get", f"/a/{aid_a}/versions", None),
            ("get", f"/a/{aid_a}/versions/1", None),
            ("put", f"/a/{aid_a}/versions/1/state",
             {"schema": SCHEMA_COMPACT, "revision": 1, "last_seq": 2, "snapshot": {"items": []}}),
            ("post", f"/a/{aid_a}/restore",
             {"request_id": "cross-restore", "target_version": 1, "expected_head": 1}),
            ("put", f"/a/{aid_a}/favorite", {"version": 1, "favorite": True}),
            ("post", f"/a/{aid_a}/versions/1/explain", {"question": "还能读吗", "revision": 1}),
            ("get", f"/a/jobs/{job_a_id}", None),
            ("post", f"/a/jobs/{job_a_id}/cancel", None),
            ("get", f"/a/jobs/{job_a_id}/events", None),
        ]
        for method, path, body in blocked_requests:
            response = await getattr(env.client, method)(path, json=body) if body else \
                await getattr(env.client, method)(path)
            assert response.status_code == 404, (method, path, response.text)

        cross_job = await env.client.post(
            "/a/jobs",
            json={
                "request_id": "cross-source",
                "mode": "explicit",
                "instruction": INSTRUCTION,
                "source": {"kind": "material", "id": "911"},
            },
        )
        assert cross_job.status_code == 404
        assert (await env.client.get("/a")).json()["items"][0]["app_id"] == aid_b
        assert (await env.client.get("/a?kind=material&source_id=911")).json()["items"] == []
        assert (await env.client.get("/a?kind=wrong&source_id=931")).json()["items"][0]["app_id"] == aid_b
        detail_b = (await env.client.get(f"/a/{aid_b}/versions/1")).json()
        assert detail_b["state"]["snapshot"] == {"items": ["B"], "size": 1}

        async with env.session() as db:
            data_a = await visual_sources.resolve(db, STUDENT_A, {"kind": "material", "id": "911"})
            data_b = await visual_sources.resolve(db, STUDENT_B, {"kind": "material", "id": "912"})
            assert data_a["context"]["excerpt"].startswith("A 的私有讲义")
            assert data_b["context"]["excerpt"].startswith("B 的私有讲义")
            for uid, source_id in ((STUDENT_A, "912"), (STUDENT_B, "911")):
                with pytest.raises(HTTPException) as caught:
                    await visual_sources.resolve(db, uid, {"kind": "material", "id": source_id})
                assert caught.value.status_code == 404

        env.user["id"] = STUDENT_A
        assert (await env.client.get(f"/a/{aid_b}/versions/1")).status_code == 404
        detail_a = (await env.client.get(f"/a/{aid_a}/versions/1")).json()
        assert detail_a["state"]["snapshot"] == {"items": ["A"], "size": 1}
        assert (await env.client.get("/a")).json()["items"][0]["app_id"] == aid_a


def test_shared_textbook_read_only_and_private_resource_boundaries(monkeypatch):
    asyncio.run(_shared_private_boundaries(monkeypatch))


async def _shared_private_boundaries(monkeypatch):
    pack_calls = []
    async with environment(monkeypatch, route="a") as env:
        async def record_pack(self, db, uid, **kwargs):
            pack_calls.append({"uid": uid, **kwargs})
            return None

        monkeypatch.setattr(KnowledgePackService, "build_for_turn", record_pack)
        async with env.session() as db:
            await seed_question(db, 501, owner_id=None, is_public=True,
                                description="共享教材题：双端队列")
            await seed_question(db, 502, owner_id=STUDENT_A, is_public=False,
                                description="A 的私有双端队列题")
            await seed_question(db, 503, owner_id=STUDENT_B, is_public=False,
                                description="B 的私有双端队列题")
            await seed_wrong(db, 601, STUDENT_A, 501)
            await seed_wrong(db, 602, STUDENT_B, 501)
            await seed_wrong(db, 603, STUDENT_A, 502)
            await seed_wrong(db, 604, STUDENT_B, 503)
            await seed_wrong(db, 605, STUDENT_A, 503)
            await seed_document(db, 701, STUDENT_A, "A 私有资料：队首在左。")
            await seed_document(db, 702, STUDENT_B, "B 私有资料：队尾在右。")
            await db.commit()

            shared_question = await db.get(Question, 501)
            private_a = await db.get(Question, 502)
            private_b = await db.get(Question, 503)
            public_before = (
                shared_question.question_description,
                shared_question.question_answer,
                shared_question.owner_id,
                shared_question.is_public,
            )
            private_before = (
                private_a.question_description,
                private_a.owner_id,
                private_b.question_description,
                private_b.owner_id,
            )
            doc_before = (
                (await db.get(SourceDocument, 701)).content,
                (await db.get(SourceDocument, 702)).content,
            )

            data_a = await visual_sources.resolve(db, STUDENT_A, {"kind": "wrong", "id": "601"})
            data_b = await visual_sources.resolve(db, STUDENT_B, {"kind": "wrong", "id": "602"})
            assert data_a["context"]["question"] == "共享教材题：双端队列"
            assert data_b["context"]["question"] == "共享教材题：双端队列"
            assert data_a["context"]["answer"] == data_b["context"]["answer"] == "A"
            assert data_a["context"]["topic"] == data_b["context"]["topic"] == TOPIC
            assert data_a["revision"] == data_b["revision"]

            for uid, record_id in ((STUDENT_A, "603"), (STUDENT_B, "604")):
                own = await visual_sources.resolve(db, uid, {"kind": "wrong", "id": record_id})
                assert own["context"]["question"].endswith("私有双端队列题")
            for uid, record_id in (
                (STUDENT_A, "602"),
                (STUDENT_A, "604"),
                (STUDENT_A, "605"),
                (STUDENT_B, "601"),
                (STUDENT_B, "603"),
            ):
                with pytest.raises(HTTPException) as caught:
                    await visual_sources.resolve(db, uid, {"kind": "wrong", "id": record_id})
                assert caught.value.status_code == 404

            payload_a = {
                "source": {"kind": "wrong", "id": "601"},
                "context": copy.deepcopy(data_a["context"]),
                "instruction": INSTRUCTION,
            }
            payload_b = {
                "source": {"kind": "wrong", "id": "602"},
                "context": copy.deepcopy(data_b["context"]),
                "instruction": INSTRUCTION,
            }
            await visual_sources.enrich(db, STUDENT_A, payload_a)
            await visual_sources.enrich(db, STUDENT_B, payload_b)
            assert len(pack_calls) == 2
            assert [call["uid"] for call in pack_calls] == [STUDENT_A, STUDENT_B]
            assert all(call["include_personal"] is False for call in pack_calls)
            assert all(call["course_id"] == COURSE_ID for call in pack_calls)
            assert "knowledge_pack" not in payload_a["context"]

            doc_a = await visual_sources.resolve(db, STUDENT_A, {"kind": "material", "id": "701"})
            doc_b = await visual_sources.resolve(db, STUDENT_B, {"kind": "material", "id": "702"})
            assert doc_a["context"]["filename"] == doc_b["context"]["filename"] == "双端队列讲义.md"
            assert doc_a["context"]["excerpt"] == "A 私有资料：队首在左。"
            assert doc_b["context"]["excerpt"] == "B 私有资料：队尾在右。"
            for uid, doc_id in ((STUDENT_A, "702"), (STUDENT_B, "701")):
                with pytest.raises(HTTPException) as caught:
                    await visual_sources.resolve(db, uid, {"kind": "material", "id": doc_id})
                assert caught.value.status_code == 404

            material_payload = {
                "source": {"kind": "material", "id": "701"},
                "context": copy.deepcopy(doc_a["context"]),
                "selection": "队首在左",
                "instruction": INSTRUCTION,
            }
            await visual_sources.enrich(db, STUDENT_A, material_payload)
            assert material_payload["context"]["excerpt"] == "A 私有资料：队首在左。"
            assert material_payload["context"]["selection_start"] == "A 私有资料：队首在左。".index("队首在左")
            assert material_payload["context"]["excerpt_start"] == 0
            assert material_payload["context"]["excerpt_truncated"] is False

            assert (
                shared_question.question_description,
                shared_question.question_answer,
                shared_question.owner_id,
                shared_question.is_public,
            ) == public_before
            assert (
                private_a.question_description,
                private_a.owner_id,
                private_b.question_description,
                private_b.owner_id,
            ) == private_before
            assert (
                (await db.get(SourceDocument, 701)).content,
                (await db.get(SourceDocument, 702)).content,
            ) == doc_before


def test_history_old_spec_compatibility_and_new_schema_restore(monkeypatch):
    asyncio.run(_old_new_spec_history(monkeypatch))


async def _old_new_spec_history(monkeypatch):
    async with environment(monkeypatch, route="a") as env:
        async with env.session() as db:
            await seed_document(db, 801, STUDENT_A, "双端队列讲义：队首在左。")
            await db.commit()
            old_artifact = {
                "runtime_version": "2",
                "state_schema": SCHEMA_OLD,
                "html": "<div>旧版双端队列实验</div>",
            }
            new_artifact = {
                "runtime_version": "2",
                "state_schema": SCHEMA_NEW,
                "html": "<div>新版双端队列实验</div>",
                "snapshot_fields": fields_compact(),
            }
            old_state = {
                "schema": SCHEMA_OLD,
                "revision": 1,
                "last_seq": 1,
                "snapshot": {"items": ["旧"], "size": 1},
            }
            new_state = {
                "schema": SCHEMA_NEW,
                "revision": 2,
                "last_seq": 2,
                "snapshot": {"items": ["新"], "size": 1, "last_result": None},
            }
            app = App(id="app-history", stu_id=STUDENT_A,
                      source={"kind": "material", "id": "801"}, head=2, updated=1)
            db.add(app)
            db.add(
                Version(
                    app_id=app.id,
                    version=1,
                    stu_id=STUDENT_A,
                    parent=None,
                    title="旧版实验",
                    instruction="旧版说明",
                    artifact=old_artifact,
                    digest=store.digest(old_artifact),
                    verification={},
                    state=old_state,
                )
            )
            db.add(
                Version(
                    app_id=app.id,
                    version=2,
                    stu_id=STUDENT_A,
                    parent=1,
                    title="新版实验",
                    instruction="新版说明",
                    artifact=new_artifact,
                    digest=store.digest(new_artifact),
                    verification=new_verification(SCHEMA_NEW),
                    state=new_state,
                )
            )
            await db.commit()

        old_detail = (await env.client.get("/a/app-history/versions/1")).json()
        assert old_detail["state"] == old_state
        assert old_detail["verification"] == {}
        assert old_detail["artifact"] == old_artifact
        old_archive = archive_from_detail(old_detail)
        assert old_archive["incomplete"] is True
        assert old_archive["goal"] == ""
        assert old_archive["convention"] == ""
        assert old_archive["state_schema"] == ""
        assert old_archive["oracle"] == {}

        new_detail = (await env.client.get("/a/app-history/versions/2")).json()
        assert new_detail["state"] == new_state
        new_archive = archive_from_detail(new_detail)
        assert new_archive["incomplete"] is False
        assert new_archive["convention"] == intent()["convention"]
        assert new_archive["state_schema"] == SCHEMA_NEW
        assert new_archive["required"] == ["两端入队与出队"]
        history = (await env.client.get("/a/app-history/versions")).json()["items"]
        assert [item["version"] for item in history] == [2, 1]

        saved_old = await env.client.put(
            "/a/app-history/versions/1/state",
            json={"schema": SCHEMA_OLD, "revision": 1, "last_seq": 2,
                  "snapshot": {"items": ["旧", "存"], "size": 2}},
        )
        assert saved_old.status_code == 200 and saved_old.json()["revision"] == 2
        wrong_schema = await env.client.put(
            "/a/app-history/versions/1/state",
            json={"schema": SCHEMA_NEW, "revision": 2, "last_seq": 3,
                  "snapshot": {"items": ["错"], "size": 1}},
        )
        assert wrong_schema.status_code == 409
        stale_revision = await env.client.put(
            "/a/app-history/versions/1/state",
            json={"schema": SCHEMA_OLD, "revision": 1, "last_seq": 3,
                  "snapshot": {"items": ["旧"], "size": 1}},
        )
        assert stale_revision.status_code == 409
        stale_seq = await env.client.put(
            "/a/app-history/versions/1/state",
            json={"schema": SCHEMA_OLD, "revision": 2, "last_seq": 2,
                  "snapshot": {"items": ["旧"], "size": 1}},
        )
        assert stale_seq.status_code == 409

        restored_old = await env.client.post(
            "/a/app-history/restore",
            json={"request_id": "restore-old", "target_version": 1, "expected_head": 2},
        )
        assert restored_old.status_code == 200, restored_old.text
        body_old = restored_old.json()
        assert body_old["version"] == 3
        assert body_old["parent"] == 1
        assert body_old["artifact"] == old_artifact
        assert body_old["verification"] == {}
        assert body_old["state"] == {
            "schema": SCHEMA_OLD,
            "revision": 2,
            "last_seq": 2,
            "snapshot": {"items": ["旧", "存"], "size": 2},
        }
        archive_restored_old = archive_from_detail(body_old)
        assert archive_restored_old["incomplete"] is True
        assert archive_restored_old["convention"] == ""

        restored_new = await env.client.post(
            "/a/app-history/restore",
            json={"request_id": "restore-new", "target_version": 2, "expected_head": 3},
        )
        assert restored_new.status_code == 200, restored_new.text
        body_new = restored_new.json()
        assert body_new["version"] == 4
        assert body_new["parent"] == 2
        assert body_new["artifact"] == new_artifact
        assert body_new["verification"] == new_verification(SCHEMA_NEW)
        assert body_new["state"] == new_state
        archive_restored_new = archive_from_detail(body_new)
        assert archive_restored_new["incomplete"] is False
        assert archive_restored_new["convention"] == intent()["convention"]
        assert archive_restored_new["state_schema"] == SCHEMA_NEW
        assert (await env.client.get("/a/app-history/versions/2")).json()["state"] == new_state
        versions = (await env.client.get("/a/app-history/versions")).json()["items"]
        assert [item["version"] for item in versions] == [4, 3, 2, 1]


def test_compact_spec_fields_convention_and_old_state_boundaries(monkeypatch):
    asyncio.run(_compact_spec_boundaries(monkeypatch))


async def _compact_spec_boundaries(monkeypatch):
    spec = compact_teaching_spec()
    contracts.validate_teaching_spec(spec)
    assert set(spec) == {
        "schema", "spec_version", "topic", "source", "semantics",
        "initial_state", "actions", "observables",
    }
    assert spec["semantics"]["front"] == "left"
    assert spec["semantics"]["rear"] == "right"
    serialized = json.loads(json.dumps(spec, ensure_ascii=False, sort_keys=True))
    assert serialized == spec
    digest = contracts.teaching_spec_digest(spec)
    assert contracts.teaching_spec_digest(serialized) == digest

    actions = [
        {"action": "push_front", "args": {"value": "A"}},
        {"action": "push_rear", "args": {"value": "B"}},
        {"action": "reset", "args": {}},
    ]
    trace = visual_teaching_spec.evaluate_teaching_spec(spec, actions)
    assert trace["spec_digest"] == digest
    assert trace["steps"][0]["state"]["items"] == ["A"]
    assert trace["steps"][1]["state"]["items"] == ["A", "B"]
    assert trace["steps"][2]["state"]["items"] == []
    assert trace["steps"][2]["state"]["last_result"] is None
    checks = visual_teaching_spec.independent_property_checks(spec, trace)
    assert checks and all(item["holds"] is True for item in checks)
    assert any(item["code"] == "linear_reset_restores_initial" for item in checks)

    old_convention = "左端为队首、右端为队尾，两端均可入出"
    new_convention = "右端为队首、左端为队尾，两端均可入出"
    previous_archive = archive_from_detail(
        {
            "version": 1,
            "verification": {
                "intent": {
                    "goal": "双端队列演示",
                    "required": ["两端入队与出队"],
                    "excluded": ["固定分区"],
                    "convention": old_convention,
                    "data_policy": "exact",
                    "givens": [],
                    "assumptions": [],
                    "supersedes": [],
                },
                "slot": {
                    "id": "s1",
                    "required_actions": ["复位"],
                    "state_schema": SCHEMA_COMPACT,
                },
                "oracle": {
                    "scope": "limited",
                    "sha256": "a" * 64,
                    "case_count": 1,
                    "reference_count": 0,
                    "basis": "observations_only",
                },
            },
        }
    )
    assert previous_archive["convention"] == old_convention
    drifted_intent = {
        "goal": "双端队列演示",
        "required": ["新增能力"],
        "excluded": [],
        "convention": new_convention,
        "data_policy": "exact",
    }
    drifted_slot = {"id": "s1", "required_actions": []}
    with pytest.raises(ValueError, match="未明确替代原算法约定"):
        merge_requirements(projection(previous_archive), drifted_intent, drifted_slot)
    merged = merge_requirements(
        projection(previous_archive),
        dict(drifted_intent, supersedes=[old_convention]),
        drifted_slot,
    )
    assert merged["intent"]["convention"] == new_convention
    assert merged["intent"]["required"] == ["两端入队与出队", "新增能力"]
    assert merged["intent"]["excluded"] == ["固定分区"]
    assert merged["slot"]["required_actions"] == ["复位"]

    async with environment(monkeypatch, route="a") as env:
        async with env.session() as db:
            await seed_document(db, 901, STUDENT_A, "双端队列讲义：队首在左。")
            await db.commit()
            source = {
                "kind": "material",
                "id": "901",
                "revision": (
                    await visual_sources.resolve(db, STUDENT_A,
                                                 {"kind": "material", "id": "901"})
                )["revision"],
            }
            old_artifact = {
                "runtime_version": "2",
                "state_schema": SCHEMA_COMPACT,
                "html": "<div>精简规格旧版</div>",
                "snapshot_fields": fields_compact(),
            }
            old_state = {
                "schema": SCHEMA_COMPACT,
                "revision": 1,
                "last_seq": 1,
                "snapshot": {"items": ["旧"], "size": 1, "last_result": None},
            }
            app = App(id="app-compact-edit", stu_id=STUDENT_A, source=dict(source),
                      head=1, updated=1)
            db.add(app)
            db.add(
                Version(
                    app_id=app.id,
                    version=1,
                    stu_id=STUDENT_A,
                    parent=None,
                    title="精简规格旧版",
                    instruction="旧版说明",
                    artifact=old_artifact,
                    digest=store.digest(old_artifact),
                    verification={},
                    state=old_state,
                )
            )
            payload = {
                "request_id": "compact-edit",
                "source": dict(source),
                "instruction": "在旧版上扩展",
                "selection": None,
                "mode": "edit",
                "app_id": app.id,
                "base_version": 1,
                "state_revision": 1,
                "force_new": False,
            }
            job = Job(
                stu_id=STUDENT_A,
                request_id="compact-edit",
                payload=payload,
                status="planning",
                generation=1,
                lease=store.time() + 60,
                created=store.time(),
                deadline=store.time() + 600,
                events=[{"seq": 1, "stage": "planning", "code": None, "elapsed_ms": 0}],
                slots=[],
            )
            db.add(job)
            await db.flush()
            new_artifact = {
                "runtime_version": "2",
                "state_schema": SCHEMA_COMPACT,
                "html": "<div>精简规格新版</div>",
                "snapshot_fields": fields_compact(),
            }
            output = {
                "slot_id": "s1",
                "title": "精简规格新版",
                "verification": new_verification(SCHEMA_COMPACT),
                "status": "ready",
                "artifact": new_artifact,
            }
            await store.publish(db, job, [output])
            await db.commit()
            versions = (
                await db.scalars(
                    select(Version).filter_by(app_id=app.id).order_by(Version.version)
                )
            ).all()
            assert [item.version for item in versions] == [1, 2]
            assert versions[0].state == old_state
            assert versions[0].artifact == old_artifact
            assert versions[1].parent == 1
            assert versions[1].state is None
            assert versions[1].artifact == new_artifact
            assert versions[1].verification["intent"]["convention"] == old_convention
            refreshed = await db.get(App, app.id)
            assert refreshed.head == 2

        detail_v2 = (await env.client.get("/a/app-compact-edit/versions/2")).json()
        assert detail_v2["state"] is None
        assert detail_v2["artifact"]["snapshot_fields"] == fields_compact()
        assert detail_v2["verification"]["intent"]["convention"] == old_convention
        restored_v2 = await env.client.post(
            "/a/app-compact-edit/restore",
            json={"request_id": "restore-compact-v2", "target_version": 2, "expected_head": 2},
        )
        assert restored_v2.status_code == 200, restored_v2.text
        assert restored_v2.json()["version"] == 3
        assert restored_v2.json()["state"] is None
        assert restored_v2.json()["artifact"]["snapshot_fields"] == fields_compact()
        assert restored_v2.json()["verification"]["intent"]["convention"] == old_convention
        restored_v1 = await env.client.post(
            "/a/app-compact-edit/restore",
            json={"request_id": "restore-compact-v1", "target_version": 1, "expected_head": 3},
        )
        assert restored_v1.status_code == 200, restored_v1.text
        assert restored_v1.json()["version"] == 4
        assert restored_v1.json()["state"] == old_state
        assert restored_v1.json()["artifact"]["snapshot_fields"] == fields_compact()


def test_generation_failure_and_cancellation_never_publish_complete_page(monkeypatch):
    asyncio.run(_failure_and_cancel(monkeypatch))


async def _failure_and_cancel(monkeypatch):
    with monkeypatch.context() as mp:
        async def broken(payload, progress=None):
            raise RuntimeError("合成生成失败")

        async with environment(mp, route="a", generate=broken) as env:
            async with env.session() as db:
                await seed_document(db, 1001, STUDENT_A, "双端队列讲义。")
                await db.commit()
            job_id = await submit_job(
                env.client, request_id="gen-failure", source_kind="material", source_id="1001"
            )
            assert await store.run_one()
            summary = (await env.client.get(f"/a/jobs/{job_id}")).json()
            assert summary["status"] == "failed"
            assert summary["code"] == "generation_failed"
            assert summary["slots"] == []
            assert (await env.client.get("/a")).json()["items"] == []
            async with env.session() as db:
                assert await db.scalar(select(func.count()).select_from(App)) == 0
                assert await db.scalar(select(func.count()).select_from(Version)) == 0
            assert (await env.client.put(
                "/a/not-created/versions/1/state",
                json={"schema": SCHEMA_COMPACT, "revision": 0, "last_seq": 1, "snapshot": {}},
            )).status_code == 404
            assert (await env.client.post(
                "/a/not-created/restore",
                json={"request_id": "r", "target_version": 1, "expected_head": 1},
            )).status_code == 404

    with monkeypatch.context() as mp:
        spec = compact_teaching_spec()
        action = {"action": "push_front", "args": {"value": "A"}}
        semantic_cases = {"deque-terminal": [copy.deepcopy(action)]}
        contract = compact_contract(spec, action)
        calls, captured = [], []
        real_generate = pipeline.generate
        generate = forwarding_generate(
            real_generate, spec, action, semantic_cases, contract, captured
        )
        sentinel = "SENTINEL_RAW_HTML_NEVER_PUBLISH"
        async with environment(
            mp,
            route="c",
            generate=generate,
            browser=browser_wrong(),
            model=model_handler(
                calls,
                cases=cases_compact,
                fields=fields_compact,
                wrong_tests=True,
                html=f"<div>{sentinel} #go</div>",
            ),
        ) as env:
            async with env.session() as db:
                await seed_document(db, 1002, STUDENT_A, "双端队列讲义。")
                await db.commit()
            job_id = await submit_job(
                env.client, request_id="evidence-incomplete",
                source_kind="material", source_id="1002",
            )
            assert await store.run_one()
            summary = (await env.client.get(f"/a/jobs/{job_id}")).json()
            assert summary["status"] == "failed"
            assert summary["code"] == "evidence_incomplete"
            assert summary["slots"] == []
            assert (await env.client.get("/a")).json()["items"] == []
            job_text = (await env.client.get(f"/a/jobs/{job_id}")).text
            events_text = (await env.client.get(f"/a/jobs/{job_id}/events")).text
            assert sentinel not in job_text
            assert sentinel not in events_text
            async with env.session() as db:
                assert await db.scalar(select(func.count()).select_from(App)) == 0
                assert await db.scalar(select(func.count()).select_from(Version)) == 0

    with monkeypatch.context() as mp:
        entered, release = asyncio.Event(), asyncio.Event()

        async def blocked(payload, progress=None):
            entered.set()
            await release.wait()
            return [
                {
                    "slot_id": "s1",
                    "title": "取消后的实验",
                    "verification": {},
                    "status": "ready",
                    "artifact": {
                        "runtime_version": "2",
                        "state_schema": SCHEMA_COMPACT,
                        "html": "<div>取消后的实验</div>",
                    },
                }
            ]

        async with environment(mp, route="a", generate=blocked) as env:
            async with env.session() as db:
                await seed_document(db, 1003, STUDENT_A, "双端队列讲义。")
                await db.commit()
            job_id = await submit_job(
                env.client, request_id="cancel-inflight",
                source_kind="material", source_id="1003",
            )
            worker = asyncio.create_task(store.run_one())
            try:
                await asyncio.wait_for(entered.wait(), 5)
                cancelled = await env.client.post(f"/a/jobs/{job_id}/cancel")
                assert cancelled.status_code == 200
                assert cancelled.json()["status"] == "cancelled"
            finally:
                release.set()
                await worker
            summary = (await env.client.get(f"/a/jobs/{job_id}")).json()
            assert summary["status"] == "cancelled"
            assert summary["slots"] == []
            assert (await env.client.get("/a")).json()["items"] == []
            async with env.session() as db:
                assert await db.scalar(select(func.count()).select_from(App)) == 0
                assert await db.scalar(select(func.count()).select_from(Version)) == 0

            second_id = await submit_job(
                env.client, request_id="cancel-before-run",
                source_kind="material", source_id="1003",
            )
            before_run = await env.client.post(f"/a/jobs/{second_id}/cancel")
            assert before_run.json()["status"] == "cancelled"
            assert await store.run_one() is False
            assert (await env.client.get(f"/a/jobs/{second_id}")).json()["slots"] == []
            async with env.session() as db:
                assert await db.scalar(select(func.count()).select_from(App)) == 0
                assert await db.scalar(select(func.count()).select_from(Version)) == 0


@pytest.mark.parametrize("variant", ["standard", "extra_control", "nonempty", "disabled", "route_a"])
def test_open_workspace_shared_stack_uses_reference_without_injected_spec(monkeypatch, variant):
    asyncio.run(_open_shared_stack(monkeypatch, variant))


async def _open_shared_stack(monkeypatch, variant):
    instruction = "用容量 4 的数组演示左右两个栈相向增长、满栈拒绝和复位"
    mapping = dict(capacity=4, input="#v", push_left="#pl", push_right="#pr",
                   pop_left="#ol", pop_right="#orr", reset="#reset", cells="cells",
                   left="top1", right="top2", accepted="ok", removed="removed")
    controls = [dict(id=key, tag="INPUT" if key == "v" else "BUTTON", disabled=False)
                for key in ("v", "pl", "pr", "ol", "orr", "reset")]
    empty = dict(cells=[None] * 4, top1=-1, top2=4, ok=True, removed=None)
    fields = {k: {"kind": kind, "meaning": k} for k, kind in
              zip(empty, ("array", "number", "number", "boolean", "number"))}
    fields["cells"]["item_kind"] = "mixed"
    fields["removed"]["nullable"] = True
    if variant == "extra_control":
        controls.append(dict(id="extra", tag="BUTTON", disabled=False))
    elif variant == "nonempty":
        empty.update(cells=[7, None, None, None], top1=0)
    elif variant == "disabled":
        controls[1]["disabled"] = True
    stages = []
    observed = []

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        stages.append(phase)
        assert "experiment_contract" not in payload["context"]
        assert "experiment_control_protocol" not in payload["context"]
        usage = {"prompt_tokens": 10, "completion_tokens": 5}
        if phase == "plan":
            assert payload["instruction"] == instruction
            planned = dict(slot("shared.stack.v1"), form="共享栈", required_actions=["左右压栈、弹出、复位"],
                           acceptance=[{"id": "a", "check": instruction}])
            return dict(intent=dict(intent(), goal=instruction, required=["共享栈"], convention="左右相向"),
                        plan={"slots": [planned]}, usage=usage)
        if phase == "compose":
            return dict(product(payload, "<div>共享栈</div>", fields), title="共享栈", shared_stack=mapping)
        if phase == "tests":
            return dict(cases=[dict(name="复位", steps=[dict(action="click", selector="#reset")],
                                    expected={"top1": -1, "top2": 4})], usage=usage)
        assert phase == "review"
        return dict(verdict="pass", checks=[dict(id="a", status="pass", reason="符合预期")], usage=usage)

    async def inspect(html, cases):
        if cases is None:
            return {"controls": controls, "initial": empty}
        observed.extend(cases)
        return await browser_ok()(html, cases)

    route = "a" if variant == "route_a" else "c"
    async with environment(monkeypatch, route=route, model=post, browser=inspect) as env:
        async with env.session() as db:
            await seed_workspace(db, STUDENT_A, "open-stack", instruction)
            await db.commit()
        job = await submit_job(env.client, request_id="open-stack-job", source_kind="workspace",
                               source_id="open-stack", instruction=instruction)
        assert await store.run_one()
        result = (await env.client.get(f"/a/jobs/{job}")).json()
        assert result["status"] == "ready", (result["status"], stages)
        if variant == "standard":
            assert stages == ["plan", "compose", "review"] and len(observed) == 3
        else:
            assert stages == ["plan", "compose", "tests", "review"] and len(observed) == 4
        assert observed[0]["restoreAfter"] == 8
        assert observed[0]["steps"][7]["expected"]["cells"] == [1, 3, 4, 2]
        assert observed[0]["steps"][9]["expected"]["ok"] is False
        aid = result["slots"][0]["app_id"]
        detail = (await env.client.get(f"/a/{aid}/versions/1")).json()
        verification = detail["verification"]
        assert verification["oracle"]["reference_count"] == 3
        assert "w14_experiment" not in verification


@pytest.mark.parametrize("route", ["a", "b", "c"])
def test_open_workspace_unmapped_topic_keeps_model_tests(monkeypatch, route):
    async def run():
        calls = []
        generate = pipeline.generate

        async def forward(payload, *args, **kwargs):
            if route != "c":
                payload["context"]["experiment_control_protocol"] = "playTrace"
            return await generate(payload, *args, **kwargs)

        async with environment(monkeypatch, route=route, generate=forward,
                               model=model_handler(calls), browser=browser_ok()) as env:
            async with env.session() as db:
                await seed_workspace(db, STUDENT_A, "open-other", INSTRUCTION)
                await db.commit()
            job = await submit_job(env.client, request_id="open-other-job", source_kind="workspace",
                                   source_id="open-other")
            assert await store.run_one()
            result = (await env.client.get(f"/a/jobs/{job}")).json()
            assert result["status"] == "ready"
            assert [c["phase"] for c in calls] == ["plan", "compose", "tests", "review"]

            for call in calls:
                protocol = call["payload"]["context"].get("experiment_control_protocol")
                assert protocol == ("playTrace" if route == "c" and call["phase"] == "compose" else None)

    asyncio.run(run())
