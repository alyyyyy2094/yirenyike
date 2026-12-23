"""固定模型替身三路（A/B/C）零付费预演。

只使用固定模型替身、合成浏览器行、内存 SQLite 和合成账号；真实执行
visual_pipeline、W14 适配器、API/存储、保存/恢复与跨账号隔离，不访问网络或真实模型。
"""
import asyncio
import copy
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import visual_apps as api
from app.core.config import settings
from app.models.visual_apps import App, Job, Preference, Version
from app.services import visual_experiment_routes as routes
from app.services import visual_pipeline as pipeline
from app.services import visual_sources
from app.services import visual_store as store
from app.services import visual_teaching_spec
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_offline_loop as offline_loop

ENTRIES = ("workspace", "wrong", "diagnosis", "material")
WIDTHS = (960, 360, 390, 768)
INTENT = {
    "goal": "队列演示", "required": ["基本操作"], "excluded": [],
    "data_policy": "exact", "givens": [], "convention": "先进先出",
    "assumptions": [], "supersedes": [],
}
SLOT = {
    "id": "s1", "section_id": "main", "delivery": "canvas", "form": "队列实验",
    "required_actions": ["点击"], "acceptance": [{"id": "a", "check": "队列检查"}],
    "evidence_refs": [], "state_schema": "custom", "risk": "low",
}
FIELDS = {
    "items": {"kind": "array", "item_kind": "string", "meaning": "队列元素"},
    "size": {"kind": "number", "meaning": "队列长度"},
}
CASES = [{
    "name": "deque-terminal",
    "steps": [{"action": "click", "selector": "#go"}],
    "expected": {"items": ["A"], "size": 1},
}]


def _product(payload, html):
    return {
        "slot_id": "s1", "title": "队列实验", "plan_hash": payload["plan_hash"],
        "state_schema": "custom", "runtime_version": "2", "html": html,
        "snapshot_fields": copy.deepcopy(FIELDS),
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }


def _diagnostic():
    return {
        "schema": contracts.BROWSER_DIAGNOSTIC_SCHEMA,
        "code": "control_disabled",
        "stage": "action", "step_index": 1, "control_index": 0, "action": "click",
        "first_divergence": True, "snapshot_consistent": True, "retryable": True,
    }


def _feedback(payload):
    observation = payload["observation"]
    value = {
        "schema": contracts.AGENT_FEEDBACK_SCHEMA,
        "step_index": observation.get("step_index"),
        "code": observation.get("code", "unknown_error"),
        "stage": observation.get("stage", "review"),
        "first_divergence": observation.get("first_divergence", True),
        "snapshot_consistent": observation.get("snapshot_consistent"),
        "previous_fingerprint_changed": None,
        "fingerprint_changed": observation.get("fingerprint_changed"),
        "repeated_diagnostic_count": 0,
        "attempt_count": len(payload["attempts"]),
        "remaining": {
            "calls": payload["budget"]["calls_left"],
            "tokens": payload["budget"]["tokens_left"],
            "repairs": payload["budget"]["repairs_left"],
        },
        "stop": False,
        "reason_code": "continue",
    }
    contracts.validate_agent_feedback(value)
    return value


@asynccontextmanager
async def _environment(monkeypatch, generate, browser):
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (App, Job, Preference, Version):
            await conn.run_sync(model.__table__.create)
    session = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(store, "async_session", session)
    monkeypatch.setattr(api.settings, "TEACHING_RUNTIME_GENERATED_VISUALS", "on")

    async def resolve(db, uid, source):
        return {"revision": "v1", "context": {"topic": "队列"}, "pending": False}

    async def enrich(db, uid, payload):
        return None

    monkeypatch.setattr(visual_sources, "resolve", resolve)
    monkeypatch.setattr(visual_sources, "enrich", enrich)
    monkeypatch.setattr(pipeline, "generate", generate)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)

    user = {"id": 1}

    async def database():
        async with session() as db:
            yield db

    app = FastAPI()
    app.include_router(api.router, prefix="/a")
    app.dependency_overrides[api.get_current_user] = lambda: user
    app.dependency_overrides[api.get_db] = database
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, user
    finally:
        await engine.dispose()


def test_fixed_model_three_routes_four_entries_save_restore_and_isolation(monkeypatch):
    spec = copy.deepcopy(visual_teaching_spec.example_teaching_specs()["linear_deque"])
    actions = [{"action": "push_front", "args": {"value": "A"}}]
    semantic_cases = {"deque-terminal": copy.deepcopy(actions)}
    real_generate = pipeline.generate
    calls = []
    logs = []

    async def generate(payload, progress=None):
        if routes.current_route() == "c":
            payload = {
                **payload,
                "experiment_spec": copy.deepcopy(spec),
                "experiment_actions": copy.deepcopy(actions),
                "experiment_semantic_cases": copy.deepcopy(semantic_cases),
            }
        return await real_generate(payload, progress)

    async def model(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        route = routes.current_route()
        calls.append((route, phase))
        if phase == "plan":
            return {"intent": copy.deepcopy(INTENT), "plan": {"slots": [copy.deepcopy(SLOT)]},
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        if phase == "compose":
            return _product(payload, "<div>第一版队列</div>")
        if phase == "tests":
            return {"cases": copy.deepcopy(CASES),
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        if phase == "repair":
            return _product(payload, "<div>修复后的队列</div>")
        if phase == "review":
            return {"verdict": "pass", "checks": [{"id": "a", "status": "pass", "reason": "一致"}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        if phase == "loop-feedback":
            return _feedback(payload)
        pytest.fail(f"未知模型阶段 {phase}")

    async def browser(html, cases):
        route = routes.current_route()
        if cases is None:
            return {"controls": [{"id": "go"}], "initial": {"items": [], "size": 0}}
        rows = []
        success = "修复后" in html
        for width in WIDTHS:
            for case in cases:
                row = {
                    "name": case["name"], "width": width,
                    "ok": success, "matched": success,
                    "after": ("b" if success else "a") * 64, "layout": {},
                    "mismatches": [] if success else [{
                        "index": 1, "key": "items",
                        "expected": '["A"]', "actual": '["B"]',
                    }],
                }
                if not success and route == "b":
                    row["diagnostic"] = _diagnostic()
                rows.append(row)
        return rows

    monkeypatch.setattr(pipeline.PlanningClient, "_post", model)
    route_logs = []

    async def run():
        async with _environment(monkeypatch, generate, browser) as (client, user):
            for route in ("a", "b", "c"):
                with monkeypatch.context() as mp:
                    mp.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", route)
                    for entry in ENTRIES:
                        request_id = f"rehearsal-{route}-{entry}"
                        response = await client.post("/a/jobs", json={
                            "request_id": request_id, "mode": "explicit", "instruction": "队列实验",
                            "source": {"kind": entry, "id": request_id},
                        })
                        assert response.status_code == 202, response.text
                        assert await store.run_one()
                        summary = (await client.get("/a/jobs/" + response.json()["job_id"])).json()
                        assert summary["status"] == "ready", summary
                        aid = summary["slots"][0]["app_id"]
                        version = (await client.get(f"/a/{aid}/versions/1")).json()
                        verification = version["verification"]
                        usage = verification["usage"]
                        if route == "c":
                            audit = verification["w14_experiment"]
                            assert audit["spec_digest"] == contracts.teaching_spec_digest(spec)
                            assert audit["all_hold"] is True
                            assert len(audit["arbitrations"]) == 1
                            assert audit["arbitrations"][0]["fault"] == "page_error"
                            assert audit["arbitrations"][0]["action"] == "repair_page"
                        else:
                            assert "w14_experiment" not in verification
                        snapshot = {"items": ["A"], "size": 1}
                        saved = await client.put(
                            f"/a/{aid}/versions/1/state",
                            json={"schema": "custom", "revision": 0, "last_seq": 1,
                                  "snapshot": snapshot},
                        )
                        assert saved.status_code == 200, saved.text
                        assert saved.json()["revision"] == 1
                        stored = (await client.get(f"/a/{aid}/versions/1")).json()
                        assert stored["state"]["snapshot"] == snapshot
                        if entry == "workspace":
                            restored = await client.post(
                                f"/a/{aid}/restore",
                                json={"request_id": f"restore-{route}-{entry}",
                                      "target_version": 1, "expected_head": 1},
                            )
                            assert restored.status_code == 200, restored.text
                            assert restored.json()["version"] == 2
                            assert restored.json()["state"]["snapshot"] == snapshot
                            user["id"] = 2
                            assert (await client.get(f"/a/{aid}/versions/2")).status_code == 404
                            user["id"] = 1
                        log = {
                            "schema": "visual_w14_rehearsal.v1",
                            "topic": f"{route}:{entry}",
                            "fault": "page_error" if route in ("b", "c") else "none",
                            "action": "repair_page" if route in ("b", "c") else "legacy_repair",
                            "status": "ready",
                            "calls": usage.get("calls", 0),
                            "tokens": usage.get("tokens", 0),
                            "unknown_tokens": usage.get("unknown_calls", 0),
                        }
                        contracts.validate_log_record(log)
                        logs.append(log)
                        route_logs.append((route, entry, aid))

    asyncio.run(run())
    assert len(route_logs) == 12
    assert {route for route, _, _ in route_logs} == {"a", "b", "c"}
    assert {entry for _, entry, _ in route_logs} == set(ENTRIES)
    assert any(p == "loop-feedback" for r, p in calls if r == "b")
    assert not any(p == "loop-feedback" for r, p in calls if r == "a")
    assert len(logs) == 12 and all(log["unknown_tokens"] == 0 for log in logs)
    assert offline_loop.run_loop()["summary"]["all_ok"] is True
