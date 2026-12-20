"""历史回归接入发布流程的事务与隔离回归。

只使用内存 SQLite、合成账号、来源替身和受控浏览器 runner；真实隔离浏览器与
PostgreSQL 跨进程锁由主控复验。生成模型边界用固定输出替代，归档、授权、发布拦截
与四宽归并全部走真实代码。
"""
import asyncio
import copy
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import visual_apps as api
from app.models.visual_apps import App, Job, Preference, Version
from app.services import visual_pipeline as pipeline
from app.services import visual_regression_gate as gate
from app.services import visual_sources
from app.services import visual_store as store
from app.services.visual_oracle import freeze_cases

ARTIFACT = {"runtime_version": "2", "state_schema": "custom", "html": "<div>实验</div>"}


def make_case(index, name=None):
    return {
        "name": name or f"例{index}",
        "steps": [{"action": "click", "selector": f"#c{index}"}],
        "expected": {"value": index},
    }


def make_verification(cases, *, schema="custom", goal="目标", required=None, convention="约定"):
    return {
        "scope": "limited",
        "validator": "browser-v2",
        "digest": "d" * 64,
        "checks": [{"id": "a", "status": "pass", "reason": ""}],
        "screenshots": [],
        "intent": {
            "goal": goal,
            "required": ["基本操作"] if required is None else list(required),
            "excluded": [],
            "convention": convention,
            "data_policy": "exact",
            "givens": [],
            "assumptions": [],
            "supersedes": [],
        },
        "slot": {
            "id": "s1",
            "section_id": "main",
            "delivery": "canvas",
            "form": "实验",
            "required_actions": ["点击"],
            "acceptance": [{"id": "a", "check": "检查"}],
            "evidence_refs": [],
            "state_schema": schema,
            "risk": "high",
        },
        "oracle": {
            "scope": "limited",
            "sha256": "a" * 64,
            "case_count": len(cases),
            "reference_count": 0,
            "basis": "observations_only",
        },
    }


def make_generate(cases, *, artifact=None, schema="custom", pack=True, required=None):
    cases = copy.deepcopy(cases)

    async def generate(payload, progress):
        await progress("composing")
        art = dict(ARTIFACT if artifact is None else artifact)
        art["state_schema"] = schema
        output = {
            "slot_id": "s1",
            "title": "实验",
            "artifact": art,
            "verification": make_verification(cases, schema=schema, required=required),
        }
        if pack:
            output["_regression"] = gate.build_slot_pack(freeze_cases([], copy.deepcopy(cases)))
        return [output]

    return generate


def browser_ok(calls=None):
    async def browser(html, cases):
        if calls is not None:
            calls.append([case["name"] for case in cases])
        return [dict(width=width, ok=True, matched=True)
                for width in gate.WIDTHS for _ in cases]

    return browser


@asynccontextmanager
async def environment(monkeypatch, generate, browser=None):
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (App, Job, Preference, Version):
            await conn.run_sync(model.__table__.create)
    session = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(store, "async_session", session)
    monkeypatch.setattr(api.settings, "TEACHING_RUNTIME_GENERATED_VISUALS", "on")

    async def resolve(db, uid, source):
        return {"revision": "v1", "context": {"topic": "栈"}, "pending": False}

    monkeypatch.setattr(visual_sources, "resolve", resolve)
    monkeypatch.setattr(pipeline, "generate", generate)
    if browser is not None:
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
            yield client, session, user
    finally:
        await engine.dispose()


def job_body(**over):
    body = dict(request_id="r1", mode="explicit", instruction="实验",
                source=dict(kind="wrong", id="42"))
    body.update(over)
    return body


async def submit(client, **over):
    return await client.post("/a/jobs", json=job_body(**over))


async def run_job(client, job_id):
    assert await store.run_one()
    return (await client.get("/a/jobs/" + job_id)).json()


async def create_app(client, monkeypatch, cases, request_id="new", **kwargs):
    monkeypatch.setattr(pipeline, "generate", make_generate(cases, **kwargs))
    resp = await submit(client, request_id=request_id)
    assert resp.status_code == 202, resp.text
    summary = await run_job(client, resp.json()["job_id"])
    assert summary["status"] == "ready", summary
    return summary["slots"][0]["app_id"], resp.json()["job_id"]


async def edit_app(client, monkeypatch, aid, base, cases, request_id, **kwargs):
    monkeypatch.setattr(pipeline, "generate", make_generate(cases, **kwargs))
    resp = await submit(client, request_id=request_id, mode="edit", app_id=aid,
                        base_version=base, state_revision=0)
    assert resp.status_code == 202, resp.text
    return resp.json()["job_id"], await run_job(client, resp.json()["job_id"])


async def verification_of(session, aid, number):
    async with session() as db:
        row = await db.scalar(select(Version).filter_by(app_id=aid, version=number))
        assert row is not None
        return row.verification


async def head_of(client, aid):
    return (await client.get(f"/a/{aid}/versions/1")).json()["head_version"]


def test_private_pack_is_built_saved_merged_and_never_published(monkeypatch):
    asyncio.run(_private_pack_flow(monkeypatch))


async def _private_pack_flow(monkeypatch):
    calls = []
    async with environment(monkeypatch, make_generate([make_case(0), make_case(1)]),
                           browser_ok(calls)) as (client, session, user):
        aid, job_id = await create_app(client, monkeypatch,
                                       [make_case(0, "例甲"), make_case(1, "例乙")])
        assert calls == []
        detail = (await client.get(f"/a/{aid}/versions/1")).json()
        assert gate.PRIVATE_KEY not in detail["verification"]
        raw = await verification_of(session, aid, 1)
        pack = raw[gate.PRIVATE_KEY]
        assert [case["name"] for case in pack["cases"]] == ["例甲", "例乙"]
        assert all(entry["core"] and entry["features"] == [] for entry in pack["history"])

        listing = (await client.get("/a")).text
        events = (await client.get("/a/jobs/" + job_id + "/events")).text
        for forbidden in (gate.PRIVATE_KEY, "例甲", "例乙", pack["digest"]):
            assert forbidden not in listing
            assert forbidden not in events

        job, summary = await edit_app(client, monkeypatch, aid, 1,
                                      [make_case(2, "例丙")], "edit-1")
        assert summary["status"] == "ready"
        assert calls[-1] == ["例甲", "例乙"]
        merged = (await verification_of(session, aid, 2))[gate.PRIVATE_KEY]
        assert [case["name"] for case in merged["cases"]] == ["例甲", "例乙", "例丙"]

        job2, summary2 = await edit_app(client, monkeypatch, aid, 2,
                                        [make_case(2, "例丙")], "edit-2")
        assert summary2["status"] == "ready"
        merged2 = (await verification_of(session, aid, 3))[gate.PRIVATE_KEY]
        assert [case["name"] for case in merged2["cases"]] == ["例甲", "例乙", "例丙"]
        assert (await verification_of(session, aid, 1))[gate.PRIVATE_KEY]["cases"][0]["name"] == "例甲"

        restored = await client.post(f"/a/{aid}/restore", json=dict(
            request_id="restore-1", target_version=1, expected_head=3))
        assert restored.status_code == 200, restored.text
        assert gate.PRIVATE_KEY not in restored.json()["verification"]
        restored_pack = (await verification_of(session, aid, 4))[gate.PRIVATE_KEY]
        assert [case["name"] for case in restored_pack["cases"]] == ["例甲", "例乙"]


def test_history_without_pack_stays_compatible_and_is_marked_uncovered(monkeypatch):
    asyncio.run(_uncovered_history(monkeypatch))


async def _uncovered_history(monkeypatch):
    calls = []
    async with environment(monkeypatch, make_generate([make_case(0)], pack=False),
                           browser_ok(calls)) as (client, session, user):
        aid, _ = await create_app(client, monkeypatch, [make_case(0)], pack=False)
        assert gate.PRIVATE_KEY not in await verification_of(session, aid, 1)

        job_id, summary = await edit_app(client, monkeypatch, aid, 1,
                                         [make_case(1, "新例")], "edit-uncovered")
        assert summary["status"] == "ready"
        assert calls == []
        events = (await client.get("/a/jobs/" + job_id + "/events")).text
        assert "regression_uncovered" in events
        assert gate.PRIVATE_KEY in await verification_of(session, aid, 2)
        assert gate.PRIVATE_KEY not in await verification_of(session, aid, 1)


def test_corrupt_private_pack_blocks_and_preserves_evidence(monkeypatch):
    asyncio.run(_corrupt_pack(monkeypatch))


async def _corrupt_pack(monkeypatch):
    calls = []
    async with environment(monkeypatch, make_generate([make_case(0)]),
                           browser_ok(calls)) as (client, session, user):
        aid, _ = await create_app(client, monkeypatch, [make_case(0)])
        async with session() as db:
            row = await db.scalar(select(Version).filter_by(app_id=aid, version=1))
            row.verification = dict(row.verification, **{gate.PRIVATE_KEY: {"schema": "broken"}})
            await db.commit()

        job_id, summary = await edit_app(client, monkeypatch, aid, 1,
                                         [make_case(1)], "edit-corrupt")
        assert summary["status"] == "failed"
        assert summary["code"] == "regression_invalid"
        assert calls == []
        assert await head_of(client, aid) == 1
        assert (await verification_of(session, aid, 1))[gate.PRIVATE_KEY] == {"schema": "broken"}


@pytest.mark.parametrize("mode,code", [("matched", "regression_failed"),
                                       ("missing", "regression_unavailable")])
def test_regression_failure_or_missing_width_never_advances_head(monkeypatch, mode, code):
    asyncio.run(_regression_block(mode, code, monkeypatch))


async def _regression_block(mode, code, monkeypatch):
    async def failing(html, cases):
        rows = [dict(width=width, ok=True, matched=True)
                for width in gate.WIDTHS for _ in cases]
        if mode == "matched" and len(cases) > 1:
            rows[2 * len(cases) + 1]["matched"] = False
        elif mode == "matched":
            rows[0]["matched"] = False
        if mode == "missing":
            rows = rows[:-1]
        return rows

    async with environment(monkeypatch, make_generate([make_case(0), make_case(1)]),
                           failing) as (client, session, user):
        aid, _ = await create_app(client, monkeypatch, [make_case(0), make_case(1)])
        before = (await verification_of(session, aid, 1))[gate.PRIVATE_KEY]
        job_id, summary = await edit_app(client, monkeypatch, aid, 1,
                                         [make_case(2)], "edit-blocked")
        assert summary["status"] == "failed"
        assert summary["code"] == code
        assert await head_of(client, aid) == 1
        assert (await verification_of(session, aid, 1))[gate.PRIVATE_KEY] == before


def test_control_protocol_change_requires_confirmation(monkeypatch):
    asyncio.run(_protocol_change(monkeypatch))


async def _protocol_change(monkeypatch):
    calls = []
    small = dict(ARTIFACT, shared_stack=dict(capacity=3, cells="cells", left="l", right="r",
                                             accepted="ok", removed="item", input="#input",
                                             push_left="#pl", push_right="#pr",
                                             pop_left="#ol", pop_right="#or", reset="#reset"))
    large = dict(ARTIFACT, shared_stack=dict(small["shared_stack"], capacity=5))
    async with environment(monkeypatch, make_generate([make_case(0)], artifact=small,
                             schema="shared.stack.v1"), browser_ok(calls)) as (client, session, user):
        aid, _ = await create_app(client, monkeypatch, [make_case(0)], artifact=small,
                                  schema="shared.stack.v1")
        job_id, summary = await edit_app(client, monkeypatch, aid, 1, [make_case(1)],
                                         "edit-protocol", artifact=large,
                                         schema="shared.stack.v1")
        assert summary["status"] == "failed"
        assert summary["code"] == "regression_protocol"
        assert calls == []
        assert await head_of(client, aid) == 1

        _, static = await edit_app(client, monkeypatch, aid, 1, [make_case(1)],
                                   "edit-static", artifact=small,
                                   schema="shared.stack.v1", pack=False)
        assert static["status"] == "failed"
        assert static["code"] == "regression_protocol"
        assert calls == []
        assert await head_of(client, aid) == 1


def test_unapproved_requirement_removal_blocks_publish(monkeypatch):
    asyncio.run(_removal(monkeypatch))


async def _removal(monkeypatch):
    calls = []
    async with environment(monkeypatch, make_generate([make_case(0)]),
                           browser_ok(calls)) as (client, session, user):
        aid, _ = await create_app(client, monkeypatch, [make_case(0)])
        job_id, summary = await edit_app(client, monkeypatch, aid, 1, [make_case(1)],
                                         "edit-removal", required=[])
        assert summary["status"] == "failed"
        assert summary["code"] == "regression_removal"
        assert calls == []
        assert await head_of(client, aid) == 1


def test_late_state_change_during_browser_blocks_publish(monkeypatch):
    asyncio.run(_late_state(monkeypatch))


async def _late_state(monkeypatch):
    async with environment(monkeypatch, make_generate([make_case(0)])) as (client, session, user):
        aid, _ = await create_app(client, monkeypatch, [make_case(0)])

        async def late(html, cases):
            async with session() as db:
                row = await db.scalar(select(Version).filter_by(app_id=aid, version=1))
                row.state = {"schema": "custom", "revision": 1, "last_seq": 1, "snapshot": {}}
                await db.commit()
            return [dict(width=width, ok=True, matched=True)
                    for width in gate.WIDTHS for _ in cases]

        monkeypatch.setattr(pipeline, "inspect_browser", late)
        job_id, summary = await edit_app(client, monkeypatch, aid, 1, [make_case(1)],
                                         "edit-late")
        assert summary["status"] == "failed"
        assert summary["code"] == "conflict"
        assert await head_of(client, aid) == 1
        async with session() as db:
            assert await db.scalar(select(Version).filter_by(app_id=aid, version=2)) is None


def test_cross_account_cannot_read_or_edit_private_app(monkeypatch):
    asyncio.run(_cross_account(monkeypatch))


async def _cross_account(monkeypatch):
    async with environment(monkeypatch, make_generate([make_case(0)]),
                           browser_ok()) as (client, session, user):
        aid, _ = await create_app(client, monkeypatch, [make_case(0)])
        user["id"] = 2
        assert (await client.get(f"/a/{aid}/versions/1")).status_code == 404
        assert (await client.get("/a")).json()["items"] == []
        blocked = await submit(client, request_id="foreign-edit", mode="edit", app_id=aid,
                               base_version=1, state_revision=0)
        assert blocked.status_code == 404
        user["id"] = 1
        assert (await client.get(f"/a/{aid}/versions/1")).status_code == 200


def test_force_new_branch_is_isolated_and_inherits_history(monkeypatch):
    asyncio.run(_force_new(monkeypatch))


async def _force_new(monkeypatch):
    calls = []
    async with environment(monkeypatch, make_generate([make_case(0), make_case(1)]),
                           browser_ok(calls)) as (client, session, user):
        aid, _ = await create_app(client, monkeypatch, [make_case(0), make_case(1)])
        _, summary = await edit_app(client, monkeypatch, aid, 1, [make_case(2)], "edit-main")
        assert summary["status"] == "ready"

        monkeypatch.setattr(pipeline, "generate", make_generate([make_case(3, "分支例")]))
        fork = await submit(client, request_id="fork", mode="edit", app_id=aid,
                            base_version=2, state_revision=0, force_new=True)
        assert fork.status_code == 202, fork.text
        result = await run_job(client, fork.json()["job_id"])
        assert result["status"] == "ready"
        fork_id = result["slots"][0]["app_id"]
        assert fork_id != aid
        assert await head_of(client, aid) == 2
        assert result["slots"][0]["version"] == 1
        fork_pack = (await verification_of(session, fork_id, 1))[gate.PRIVATE_KEY]
        assert [case["name"] for case in fork_pack["cases"]] == ["例0", "例1", "例2", "分支例"]
        assert [case["name"] for case in
                (await verification_of(session, aid, 2))[gate.PRIVATE_KEY]["cases"]] == ["例0", "例1", "例2"]


def test_regression_blocked_from_generation_fails_job_with_stable_code(monkeypatch):
    asyncio.run(_generation_blocked(monkeypatch))


async def _generation_blocked(monkeypatch):
    async def generate(payload, progress):
        raise gate.RegressionBlocked("regression_invalid", ["build_pack"])

    async with environment(monkeypatch, generate) as (client, session, user):
        resp = await submit(client, request_id="build-fail")
        assert resp.status_code == 202
        summary = await run_job(client, resp.json()["job_id"])
        assert summary["status"] == "failed"
        assert summary["code"] == "regression_invalid"
        assert (await client.get("/a")).json()["items"] == []
