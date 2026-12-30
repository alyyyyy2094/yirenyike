"""任务中断续租与取消发布一致性回归。

只使用内存 SQLite、合成学生、可控时钟、来源替身和异步屏障，不连接业务库、
不调用模型、不启动浏览器子进程。外层通过真实 store 与路由验证领取、续租、
旧代迟到、取消、截止、来源撤销、状态修订、重复领取和跨账号隔离。

SQLite 不能证明 PostgreSQL `FOR UPDATE SKIP LOCKED` 的跨进程行锁与并发抢占；
这里只验证单进程事务内的代次、租约和终态一致性。真实 PostgreSQL 双进程抢占
由主控按验收规范复验。
"""
import asyncio
import copy
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import visual_apps as api
from app.models.visual_apps import App, Job, Preference, Version
from app.services import visual_pipeline as pipeline
from app.services import visual_regression_gate as gate
from app.services import visual_sources
from app.services import visual_store as store
from app.services.visual_oracle import freeze_cases

ARTIFACT = {"runtime_version": "2", "state_schema": "a", "html": "<div>基版</div>"}
STATE = {"schema": "a", "revision": 0, "last_seq": 1, "snapshot": {"n": 1}}
SOURCE = {"kind": "wrong", "id": "42", "revision": "v1"}
CASES = [{"name": "例0", "steps": [{"action": "click", "selector": "#c0"}],
          "expected": {"value": 0}}]


class Clock:
    """受控时钟：只由测试显式推进，不依赖 sleep 猜时序。"""

    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class Sources:
    """按账号返回固定修订；撤销或替换只改变返回值，不触发网络。"""

    def __init__(self):
        self.revision = "v1"
        self.revoked = False

    async def resolve(self, db, uid, source):
        if self.revoked:
            raise HTTPException(404, "来源不可用")
        return {"revision": self.revision, "context": {"topic": "栈"}, "pending": False}


def output(slot_id="s1", html="<div>新版</div>"):
    artifact = dict(ARTIFACT, html=html)
    return dict(slot_id=slot_id, title="实验", verification={},
                status="ready", artifact=artifact)


def public_verification(cases=None):
    selected = copy.deepcopy(CASES if cases is None else cases)
    return {
        "scope": "limited",
        "validator": "browser-v2",
        "digest": "d" * 64,
        "checks": [{"id": "a", "status": "pass", "reason": ""}],
        "screenshots": [],
        "intent": {
            "goal": "目标",
            "required": ["基本操作"],
            "excluded": [],
            "convention": "约定",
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
            "state_schema": "a",
            "risk": "high",
        },
        "oracle": {
            "scope": "limited",
            "sha256": "a" * 64,
            "case_count": len(selected),
            "reference_count": 0,
            "basis": "observations_only",
        },
    }


def edit_output(html, cases=None):
    selected = copy.deepcopy(CASES if cases is None else cases)
    artifact = dict(ARTIFACT, html=html)
    return dict(
        slot_id="s1",
        title="实验",
        artifact=artifact,
        verification=public_verification(selected),
        status="ready",
        _regression=gate.build_slot_pack(freeze_cases([], selected)),
    )


def body(request_id="r-1", **extra):
    value = dict(request_id=request_id, mode="explicit", instruction="实验",
                 source={"kind": "wrong", "id": "42"})
    value.update(extra)
    return value


def edit_body(aid, request_id, **extra):
    value = dict(request_id=request_id, mode="edit", instruction="在旧版上修改",
                 source={"kind": "wrong", "id": "42"}, app_id=aid,
                 base_version=1, state_revision=0)
    value.update(extra)
    return value


async def seeded_app(session, uid=1, *, with_pack=True):
    async with session() as db:
        app = App(stu_id=uid, source=dict(SOURCE), head=1)
        db.add(app)
        await db.flush()
        verification = public_verification()
        if with_pack:
            verification[gate.PRIVATE_KEY] = gate.build_slot_pack(
                freeze_cases([], copy.deepcopy(CASES)))
        artifact = dict(ARTIFACT)
        db.add(Version(
            stu_id=uid,
            app_id=app.id,
            version=1,
            parent=None,
            instruction="初始",
            title="基版",
            artifact=artifact,
            digest=store.digest(artifact),
            verification=verification,
            state=copy.deepcopy(STATE),
        ))
        await db.commit()
        return app.id


async def read_state(session, job_id, app_id=None):
    async with session() as db:
        job = await db.get(Job, job_id)
        app = await db.get(App, app_id) if app_id else None
        query = select(Version).order_by(Version.app_id, Version.version)
        if app_id:
            query = query.filter_by(app_id=app_id)
        versions = (await db.scalars(query)).all()
        return dict(
            status=job.status,
            generation=job.generation,
            lease=job.lease,
            deadline=job.deadline,
            slots=copy.deepcopy(job.slots),
            events=[copy.deepcopy(entry) for entry in job.events],
            head=app.head if app else None,
            app_stu=app.stu_id if app else None,
            app_count=await db.scalar(select(func.count()).select_from(App)),
            version_count=len(versions),
            versions=[dict(number=v.version, app_id=v.app_id, title=v.title,
                           html=v.artifact.get("html"), digest=v.digest,
                           state=copy.deepcopy(v.state), stu_id=v.stu_id)
                      for v in versions],
        )


def usage_entries(events):
    return [entry for entry in events if "usage" in entry]


def stages(state):
    return [entry["stage"] for entry in state["events"]]


@asynccontextmanager
async def environment(monkeypatch, generate, browser=None):
    clock = Clock()
    monkeypatch.setattr(store, "time", clock)
    monkeypatch.setattr(api, "time", clock)
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (App, Job, Preference, Version):
            await conn.run_sync(model.__table__.create)
    session = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(store, "async_session", session)
    monkeypatch.setattr(api.settings, "TEACHING_RUNTIME_GENERATED_VISUALS", "on")
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    monkeypatch.setattr(pipeline, "generate", generate)

    async def forbidden(*args, **kwargs):
        raise AssertionError("本回归不应执行浏览器或隔离子进程")

    monkeypatch.setattr(pipeline, "inspect_browser", browser or forbidden)
    monkeypatch.setattr(pipeline, "isolated_report", forbidden)
    user = {"id": 1}

    async def database():
        async with session() as db:
            yield db

    app = FastAPI()
    app.include_router(api.router, prefix="/a")
    app.dependency_overrides[api.get_current_user] = lambda: user
    app.dependency_overrides[api.get_db] = database
    env = SimpleNamespace(clock=clock, session=session, sources=sources, user=user)
    try:
        async with AsyncClient(transport=ASGITransport(app=app),
                               base_url="http://test") as client:
            env.client = client
            yield env
    finally:
        await engine.dispose()


def immediate(outputs=None):
    created = [output()] if outputs is None else outputs

    async def generate(payload, progress):
        return copy.deepcopy(created)

    return generate


async def submit(client, value):
    response = await client.post("/a/jobs", json=value)
    assert response.status_code == 202, response.text
    return response.json()["job_id"]


@pytest.mark.parametrize("expired", ["lease", "deadline"])
def test_claim_at_expiry_boundary(monkeypatch, expired):
    """租约或截止时间恰好等于当前时钟时已失效，必须能被领取处理。"""
    asyncio.run(_claim_boundary(monkeypatch, expired))


async def _claim_boundary(monkeypatch, expired):
    calls = []

    async def generate(payload, progress):
        calls.append(payload["stu_id"])
        return [output(html="<div>边界</div>")]

    async with environment(monkeypatch, generate) as env:
        env.clock.now = 1000.0
        payload = body("boundary")
        payload["source"] = dict(SOURCE)
        async with env.session() as db:
            await store.prepare(db, 1, payload)
            job = Job(
                stu_id=1,
                request_id="boundary",
                payload=payload,
                status="planning",
                generation=1,
                created=900.0,
                lease=1000.0 if expired == "lease" else 1100.0,
                deadline=1000.0 if expired == "deadline" else 1100.0,
                events=[],
                slots=[],
            )
            db.add(job)
            await db.commit()
            job_id = job.id
        assert await store.run_one() is True
        state = await read_state(env.session, job_id)
        if expired == "lease":
            assert state["status"] == "ready"
            assert state["generation"] == 2
            assert state["slots"] == [{"slot_id": "s1", "status": "ready",
                                       "app_id": state["slots"][0]["app_id"], "version": 1}]
            assert calls == [1]
        else:
            assert state["status"] == "failed"
            assert state["events"][-1]["code"] == "timeout"
            assert state["generation"] == 1
            assert state["slots"] == []
            assert calls == []


def test_interrupted_claimer_reclaimed_late_result_and_usage_rejected(monkeypatch):
    """正常生成阶段：旧代结果与迟到记账在重领后都被拒绝，计量接续不重置。"""
    asyncio.run(_interrupted_generation(monkeypatch))


async def _interrupted_generation(monkeypatch):
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = []
    late = {}

    async def generate(payload, progress):
        index = len(calls) + 1
        calls.append({"usage": copy.deepcopy(payload.get("usage"))})
        if index == 1:
            await payload["record_usage"]({"calls": 1, "tokens": 10, "repairs": 0}, 1)
            await payload["record_usage"]({"calls": 1, "tokens": 10, "repairs": 0}, -1)
            entered.set()
            await release.wait()
            late["rejected"] = False
            try:
                await payload["record_usage"]({"calls": 3, "tokens": 99, "repairs": 0}, 1)
            except TimeoutError:
                late["rejected"] = True
            return [output(html="<div>旧代</div>")]
        await payload["record_usage"]({"calls": 2, "tokens": 22, "repairs": 0}, 1)
        await payload["record_usage"]({"calls": 2, "tokens": 22, "repairs": 0}, -1)
        return [output(html="<div>新代</div>")]

    async with environment(monkeypatch, generate) as env:
        job_id = await submit(env.client, body("reclaim-normal"))
        worker = asyncio.create_task(store.run_one())
        await asyncio.wait_for(entered.wait(), 5)
        state = await read_state(env.session, job_id)
        assert state["status"] == "planning" and state["generation"] == 1
        assert await store.run_one() is False
        env.clock.advance(31)
        assert await store.run_one() is True
        state = await read_state(env.session, job_id)
        assert state["status"] == "ready" and state["generation"] == 2
        release.set()
        await asyncio.wait_for(worker, 5)
        assert late["rejected"] is True
        state = await read_state(env.session, job_id)
        assert state["status"] == "ready"
        assert state["slots"] == [{"slot_id": "s1", "status": "ready",
                                   "app_id": state["slots"][0]["app_id"], "version": 1}]
        assert state["app_count"] == 1 and state["version_count"] == 1
        assert state["versions"][0]["html"] == "<div>新代</div>"
        assert calls[1]["usage"] == {"calls": 1, "tokens": 10, "repairs": 0}
        entries = usage_entries(state["events"])
        assert len(entries) == 4
        assert entries[-1]["usage"] == {"calls": 2, "tokens": 22, "repairs": 0}
        assert entries[-1]["pending"] == 0
        assert state["events"][-1]["stage"] == "ready"
        assert "failed" not in stages(state)


def test_pending_usage_fails_on_reclaim_without_rebilling(monkeypatch):
    """中断时仍有在途调用：重领标记 unsettled_usage，保留账本且不再次生成。"""
    asyncio.run(_pending_usage(monkeypatch))


async def _pending_usage(monkeypatch):
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = []
    late = {}

    async def generate(payload, progress):
        calls.append(payload["stu_id"])
        await payload["record_usage"]({"calls": 1, "tokens": 5, "repairs": 0}, 1)
        entered.set()
        await release.wait()
        late["rejected"] = False
        try:
            await payload["record_usage"]({"calls": 1, "tokens": 5, "repairs": 0}, -1)
        except TimeoutError:
            late["rejected"] = True
        return [output(html="<div>迟到</div>")]

    async with environment(monkeypatch, generate) as env:
        job_id = await submit(env.client, body("pending-usage"))
        worker = asyncio.create_task(store.run_one())
        await asyncio.wait_for(entered.wait(), 5)
        env.clock.advance(31)
        assert await store.run_one() is True
        state = await read_state(env.session, job_id)
        assert state["status"] == "failed"
        assert state["events"][-1]["code"] == "unsettled_usage"
        assert len(calls) == 1
        entries = usage_entries(state["events"])
        assert entries[-1]["usage"] == {"calls": 1, "tokens": 5, "repairs": 0}
        assert entries[-1]["pending"] == 1
        release.set()
        await asyncio.wait_for(worker, 5)
        assert late["rejected"] is True
        after = await read_state(env.session, job_id)
        assert after["status"] == "failed"
        assert after["events"][-1]["code"] == "unsettled_usage"
        assert after["slots"] == []
        assert after["app_count"] == 0 and after["version_count"] == 0
        assert len(calls) == 1


def test_process_interruption_after_claim_is_reclaimed(monkeypatch):
    """任务领取后进程中断：旧代没有收尾，租约过期后由新代完成。"""
    asyncio.run(_process_interruption(monkeypatch))


async def _process_interruption(monkeypatch):
    started = asyncio.Event()
    calls = []

    async def generate(payload, progress):
        calls.append(payload["stu_id"])
        if len(calls) == 1:
            started.set()
            await asyncio.Event().wait()
        return [output(html="<div>重领后</div>")]

    async with environment(monkeypatch, generate) as env:
        job_id = await submit(env.client, body("crash-claim"))
        worker = asyncio.create_task(store.run_one())
        await asyncio.wait_for(started.wait(), 5)
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker
        state = await read_state(env.session, job_id)
        assert state["status"] == "planning" and state["generation"] == 1
        assert state["slots"] == [] and state["app_count"] == 0
        assert await store.run_one() is False
        env.clock.advance(31)
        assert await store.run_one() is True
        state = await read_state(env.session, job_id)
        assert state["status"] == "ready" and state["generation"] == 2
        assert state["version_count"] == 1 and state["app_count"] == 1
        assert state["versions"][0]["html"] == "<div>重领后</div>"
        assert len(calls) == 2


def test_cancelled_edit_during_generation_never_enters_regression(monkeypatch):
    """取消发生在生成阶段：晚到的结果不得进入历史复验或写入新版本。"""
    asyncio.run(_cancel_generation_edit(monkeypatch))


async def _cancel_generation_edit(monkeypatch):
    entered = asyncio.Event()
    release = asyncio.Event()
    browser_calls = []

    async def generate(payload, progress):
        entered.set()
        await release.wait()
        return [edit_output("<div>取消后旧结果</div>")]

    async def browser(html, cases):
        browser_calls.append(html)
        return [dict(width=width, ok=True, matched=True)
                for width in gate.WIDTHS for _ in cases]

    async with environment(monkeypatch, generate, browser) as env:
        app_id = await seeded_app(env.session)
        job_id = await submit(env.client, edit_body(app_id, "cancel-edit"))
        worker = asyncio.create_task(store.run_one())
        await asyncio.wait_for(entered.wait(), 5)
        cancelled = await env.client.post(f"/a/jobs/{job_id}/cancel")
        assert cancelled.json()["status"] == "cancelled"
        release.set()
        await asyncio.wait_for(worker, 5)
        state = await read_state(env.session, job_id, app_id)
        assert browser_calls == []
        assert state["status"] == "cancelled"
        assert state["slots"] == []
        assert state["head"] == 1 and state["version_count"] == 1
        assert state["versions"][0]["html"] == "<div>基版</div>"
        assert stages(state)[-1] == "cancelled"
        assert "ready" not in stages(state) and "failed" not in stages(state)


def test_stale_generation_cannot_enter_regression_after_reclaim(monkeypatch):
    """旧代在重领后才完成生成，不得再启动历史复验，也不能发布。"""
    asyncio.run(_stale_generation_gate(monkeypatch))


async def _stale_generation_gate(monkeypatch):
    a_started, a_release = asyncio.Event(), asyncio.Event()
    b_started, b_release = asyncio.Event(), asyncio.Event()
    calls = []
    browser_calls = []

    async def generate(payload, progress):
        index = len(calls) + 1
        calls.append(index)
        if index == 1:
            a_started.set()
            await a_release.wait()
            return [edit_output("<div>旧代</div>")]
        b_started.set()
        await b_release.wait()
        return [edit_output("<div>新代</div>")]

    async def browser(html, cases):
        browser_calls.append(html)
        return [dict(width=width, ok=True, matched=True)
                for width in gate.WIDTHS for _ in cases]

    async with environment(monkeypatch, generate, browser) as env:
        app_id = await seeded_app(env.session)
        job_id = await submit(env.client, edit_body(app_id, "stale-gate"))
        worker_a = asyncio.create_task(store.run_one())
        await asyncio.wait_for(a_started.wait(), 5)
        env.clock.advance(31)
        worker_b = asyncio.create_task(store.run_one())
        await asyncio.wait_for(b_started.wait(), 5)
        a_release.set()
        await asyncio.wait_for(worker_a, 5)
        state = await read_state(env.session, job_id, app_id)
        assert browser_calls == []
        assert state["head"] == 1 and state["version_count"] == 1
        b_release.set()
        await asyncio.wait_for(worker_b, 5)
        state = await read_state(env.session, job_id, app_id)
        assert len(browser_calls) == 1
        assert state["status"] == "ready" and state["generation"] == 2
        assert state["head"] == 2 and state["version_count"] == 2
        assert state["versions"][1]["html"] == "<div>新代</div>"
        assert state["slots"] == [{"slot_id": "s1", "status": "ready",
                                   "app_id": app_id, "version": 2}]
        assert stages(state)[-1] == "ready"


def test_late_regression_result_after_reclaim_never_duplicates_version(monkeypatch):
    """历史复验阶段旧代迟到：新代发布后旧代复验通过也只能被拒绝。"""
    asyncio.run(_late_gate_result(monkeypatch))


async def _late_gate_result(monkeypatch):
    gate_entered = asyncio.Event()
    gate_release = asyncio.Event()
    calls = []
    browser_calls = []

    async def generate(payload, progress):
        index = len(calls) + 1
        calls.append({"usage": copy.deepcopy(payload.get("usage"))})
        if index == 1:
            usage = {"calls": 1, "tokens": 8, "repairs": 0}
            await payload["record_usage"](usage, 1)
            await payload["record_usage"](usage, -1)
            return [edit_output("<div>旧代</div>")]
        usage = {"calls": 2, "tokens": 16, "repairs": 0}
        await payload["record_usage"](usage, 1)
        await payload["record_usage"](usage, -1)
        return [edit_output("<div>新代</div>")]

    async def browser(html, cases):
        browser_calls.append(html)
        if len(browser_calls) == 1:
            gate_entered.set()
            await gate_release.wait()
        return [dict(width=width, ok=True, matched=True)
                for width in gate.WIDTHS for _ in cases]

    async with environment(monkeypatch, generate, browser) as env:
        app_id = await seeded_app(env.session)
        job_id = await submit(env.client, edit_body(app_id, "late-gate"))
        worker_a = asyncio.create_task(store.run_one())
        await asyncio.wait_for(gate_entered.wait(), 5)
        env.clock.advance(31)
        assert await store.run_one() is True
        gate_release.set()
        await asyncio.wait_for(worker_a, 5)
        state = await read_state(env.session, job_id, app_id)
        assert len(browser_calls) == 2
        assert state["status"] == "ready" and state["generation"] == 2
        assert state["head"] == 2 and state["version_count"] == 2
        assert state["versions"][0]["html"] == "<div>基版</div>"
        assert state["versions"][1]["html"] == "<div>新代</div>"
        assert state["slots"] == [{"slot_id": "s1", "status": "ready",
                                   "app_id": app_id, "version": 2}]
        assert calls[1]["usage"] == {"calls": 1, "tokens": 8, "repairs": 0}
        entries = usage_entries(state["events"])
        assert len(entries) == 4
        assert entries[-1]["usage"] == {"calls": 2, "tokens": 16, "repairs": 0}
        assert entries[-1]["pending"] == 0
        assert stages(state)[-1] == "ready"
        assert "failed" not in stages(state)


def test_process_interruption_during_regression_reclaimed_once(monkeypatch):
    """历史复验阶段进程中断：新代完成复验并只发布一个版本。"""
    asyncio.run(_crash_during_gate(monkeypatch))


async def _crash_during_gate(monkeypatch):
    gate_entered = asyncio.Event()
    gate_release = asyncio.Event()
    calls = []
    browser_calls = []

    async def generate(payload, progress):
        index = len(calls) + 1
        calls.append({"usage": copy.deepcopy(payload.get("usage"))})
        if index == 1:
            usage = {"calls": 1, "tokens": 6, "repairs": 0}
            await payload["record_usage"](usage, 1)
            await payload["record_usage"](usage, -1)
            return [edit_output("<div>中断旧代</div>")]
        usage = {"calls": 2, "tokens": 12, "repairs": 0}
        await payload["record_usage"](usage, 1)
        await payload["record_usage"](usage, -1)
        return [edit_output("<div>复验新代</div>")]

    async def browser(html, cases):
        browser_calls.append(html)
        if len(browser_calls) == 1:
            gate_entered.set()
            await gate_release.wait()
        return [dict(width=width, ok=True, matched=True)
                for width in gate.WIDTHS for _ in cases]

    async with environment(monkeypatch, generate, browser) as env:
        app_id = await seeded_app(env.session)
        job_id = await submit(env.client, edit_body(app_id, "crash-gate"))
        worker = asyncio.create_task(store.run_one())
        await asyncio.wait_for(gate_entered.wait(), 5)
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker
        state = await read_state(env.session, job_id, app_id)
        assert state["status"] == "planning" and state["generation"] == 1
        assert state["head"] == 1 and state["version_count"] == 1
        env.clock.advance(31)
        assert await store.run_one() is True
        state = await read_state(env.session, job_id, app_id)
        assert state["status"] == "ready" and state["generation"] == 2
        assert state["head"] == 2 and state["version_count"] == 2
        assert state["versions"][1]["html"] == "<div>复验新代</div>"
        assert state["slots"] == [{"slot_id": "s1", "status": "ready",
                                   "app_id": app_id, "version": 2}]
        assert calls[1]["usage"] == {"calls": 1, "tokens": 6, "repairs": 0}
        entries = usage_entries(state["events"])
        assert entries[-1]["usage"] == {"calls": 2, "tokens": 12, "repairs": 0}
        assert entries[-1]["pending"] == 0
        assert "failed" not in stages(state)


def test_cancel_during_regression_blocks_late_publish_and_keeps_lock_free(monkeypatch):
    """历史复验期间用户取消可立即提交，且迟到复验结果不得写入版本。"""
    asyncio.run(_cancel_during_gate(monkeypatch))


async def _cancel_during_gate(monkeypatch):
    gate_entered = asyncio.Event()
    gate_release = asyncio.Event()
    browser_calls = []

    async def generate(payload, progress):
        return [edit_output("<div>取消</div>")]

    async def browser(html, cases):
        browser_calls.append(html)
        gate_entered.set()
        await gate_release.wait()
        return [dict(width=width, ok=True, matched=True)
                for width in gate.WIDTHS for _ in cases]

    async with environment(monkeypatch, generate, browser) as env:
        app_id = await seeded_app(env.session)
        job_id = await submit(env.client, edit_body(app_id, "cancel-gate"))
        worker = asyncio.create_task(store.run_one())
        await asyncio.wait_for(gate_entered.wait(), 5)
        response = await asyncio.wait_for(
            env.client.post(f"/a/jobs/{job_id}/cancel"), timeout=5)
        assert response.json()["status"] == "cancelled"
        gate_release.set()
        await asyncio.wait_for(worker, 5)
        state = await read_state(env.session, job_id, app_id)
        assert len(browser_calls) == 1
        assert state["status"] == "cancelled"
        assert state["slots"] == []
        assert state["head"] == 1 and state["version_count"] == 1
        assert state["versions"][0]["html"] == "<div>基版</div>"
        assert stages(state)[-1] == "cancelled"
        assert "ready" not in stages(state) and "failed" not in stages(state)


def test_deadline_expiry_blocks_publish_and_fails_once(monkeypatch):
    """截止时间耗尽：在途结果不得发布，重领后记录失败且不再生成。"""
    asyncio.run(_deadline_expiry(monkeypatch))


async def _deadline_expiry(monkeypatch):
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def generate(payload, progress):
        calls.append(payload["stu_id"])
        if len(calls) == 1:
            entered.set()
            await release.wait()
            return [output(html="<div>超时结果</div>")]
        return [output(html="<div>不应生成</div>")]

    async with environment(monkeypatch, generate) as env:
        job_id = await submit(env.client, body("deadline"))
        worker = asyncio.create_task(store.run_one())
        await asyncio.wait_for(entered.wait(), 5)
        env.clock.advance(601)
        assert await store.run_one() is True
        state = await read_state(env.session, job_id)
        assert state["status"] == "failed"
        assert state["events"][-1]["code"] == "timeout"
        assert state["generation"] == 1
        assert len(calls) == 1
        release.set()
        await asyncio.wait_for(worker, 5)
        after = await read_state(env.session, job_id)
        assert after["status"] == "failed"
        assert after["events"][-1]["code"] == "timeout"
        assert after["slots"] == []
        assert after["app_count"] == 0 and after["version_count"] == 0
        assert len(calls) == 1


def test_second_reclaim_exhausts_generation_without_publish(monkeypatch):
    """连续两次领取后租约再过期：第三次只记失败，旧代迟到也不发布。"""
    asyncio.run(_generation_cap(monkeypatch))


async def _generation_cap(monkeypatch):
    first, second = asyncio.Event(), asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def generate(payload, progress):
        calls.append(payload["stu_id"])
        if len(calls) == 1:
            first.set()
        elif len(calls) == 2:
            second.set()
        else:
            raise AssertionError("超过代次上限不应再生成")
        await release.wait()
        return [output(html=f"<div>第{len(calls)}代</div>")]

    async with environment(monkeypatch, generate) as env:
        job_id = await submit(env.client, body("cap"))
        worker_a = asyncio.create_task(store.run_one())
        await asyncio.wait_for(first.wait(), 5)
        worker_a.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker_a
        env.clock.advance(31)
        worker_b = asyncio.create_task(store.run_one())
        await asyncio.wait_for(second.wait(), 5)
        env.clock.advance(31)
        assert await store.run_one() is True
        state = await read_state(env.session, job_id)
        assert state["status"] == "failed"
        assert state["events"][-1]["code"] == "timeout"
        assert state["generation"] == 2
        assert len(calls) == 2
        release.set()
        await asyncio.wait_for(worker_b, 5)
        after = await read_state(env.session, job_id)
        assert after["status"] == "failed"
        assert after["events"][-1]["code"] == "timeout"
        assert after["slots"] == []
        assert after["app_count"] == 0 and after["version_count"] == 0


@pytest.mark.parametrize("change", ["revoked", "replaced"])
def test_source_revoked_or_replaced_blocks_late_publish(monkeypatch, change):
    """生成期间来源撤销或修订变化：保持旧版不变并且不发布。"""
    asyncio.run(_source_changed(monkeypatch, change))


async def _source_changed(monkeypatch, change):
    entered = asyncio.Event()
    release = asyncio.Event()

    async def generate(payload, progress):
        entered.set()
        await release.wait()
        return [output(html="<div>来源变化后</div>")]

    async with environment(monkeypatch, generate) as env:
        app_id = await seeded_app(env.session, with_pack=False)
        job_id = await submit(env.client, edit_body(app_id, f"source-{change}"))
        worker = asyncio.create_task(store.run_one())
        await asyncio.wait_for(entered.wait(), 5)
        if change == "revoked":
            env.sources.revoked = True
        else:
            env.sources.revision = "v2"
        release.set()
        await asyncio.wait_for(worker, 5)
        state = await read_state(env.session, job_id, app_id)
        assert state["status"] == "failed"
        assert state["events"][-1]["code"] == "generation_failed"
        assert state["slots"] == []
        assert state["head"] == 1 and state["version_count"] == 1
        assert state["versions"][0]["html"] == "<div>基版</div>"
        assert state["versions"][0]["state"] == STATE


def test_state_revision_change_blocks_late_publish(monkeypatch):
    """生成期间状态修订推进：发布前重查失败，保留新状态和旧版本。"""
    asyncio.run(_state_revision_change(monkeypatch))


async def _state_revision_change(monkeypatch):
    entered = asyncio.Event()
    release = asyncio.Event()

    async def generate(payload, progress):
        entered.set()
        await release.wait()
        return [output(html="<div>状态冲突结果</div>")]

    async with environment(monkeypatch, generate) as env:
        app_id = await seeded_app(env.session, with_pack=False)
        job_id = await submit(env.client, edit_body(app_id, "state-change"))
        worker = asyncio.create_task(store.run_one())
        await asyncio.wait_for(entered.wait(), 5)
        newer = dict(STATE, revision=0, last_seq=2, snapshot={"n": 2})
        saved = await env.client.put(f"/a/{app_id}/versions/1/state", json=newer)
        assert saved.status_code == 200, saved.text
        assert saved.json()["revision"] == 1
        release.set()
        await asyncio.wait_for(worker, 5)
        state = await read_state(env.session, job_id, app_id)
        assert state["status"] == "failed"
        assert state["events"][-1]["code"] == "conflict"
        assert state["slots"] == []
        assert state["head"] == 1 and state["version_count"] == 1
        assert state["versions"][0]["state"]["revision"] == 1
        assert state["versions"][0]["state"]["snapshot"] == {"n": 2}


def test_cross_account_requests_cannot_read_or_cancel_job(monkeypatch):
    """跨账号读取、取消和访问应用均拒绝，本人任务与发布归属保持不变。"""
    asyncio.run(_cross_account(monkeypatch))


async def _cross_account(monkeypatch):
    entered = asyncio.Event()
    release = asyncio.Event()

    async def generate(payload, progress):
        entered.set()
        await release.wait()
        return [output(html="<div>本人实验</div>")]

    async with environment(monkeypatch, generate) as env:
        job_id = await submit(env.client, body("cross"))
        worker = asyncio.create_task(store.run_one())
        await asyncio.wait_for(entered.wait(), 5)
        env.user["id"] = 2
        assert (await env.client.get(f"/a/jobs/{job_id}")).status_code == 404
        assert (await env.client.get(f"/a/jobs/{job_id}/events")).status_code == 404
        assert (await env.client.post(f"/a/jobs/{job_id}/cancel")).status_code == 404
        state = await read_state(env.session, job_id)
        assert state["status"] == "planning" and state["slots"] == []
        env.user["id"] = 1
        release.set()
        await asyncio.wait_for(worker, 5)
        state = await read_state(env.session, job_id)
        assert state["status"] == "ready"
        app_id = state["slots"][0]["app_id"]
        state = await read_state(env.session, job_id, app_id)
        assert state["app_stu"] == 1 and state["versions"][0]["stu_id"] == 1
        env.user["id"] = 2
        assert (await env.client.get(f"/a/{app_id}/versions/1")).status_code == 404
        assert (await env.client.get(f"/a/{app_id}/versions")).status_code == 404
        assert (await env.client.get("/a")).json()["items"] == []
        assert (await env.client.put(
            f"/a/{app_id}/versions/1/state",
            json=dict(STATE, revision=0, last_seq=2, snapshot={"n": 2}))).status_code == 404
        assert (await env.client.post(
            f"/a/{app_id}/restore",
            json=dict(request_id="foreign-restore", target_version=1,
                      expected_head=1))).status_code == 404
        env.user["id"] = 1
        assert (await env.client.get(f"/a/{app_id}/versions/1")).status_code == 200


@pytest.mark.parametrize("change", ["none", "after_compose", "interactive", "bad_html", "preferences", "unknown", "corrupt", "route"])
def test_resume_plan_after_worker_loss(monkeypatch, change):
    asyncio.run(_resume_plan(monkeypatch, change))


async def _resume_plan(mp, change):
    from test_visual_pipeline_budget import (
        install_static_browser, plan_result, product_result, review_result, slot_def,
    )

    phases = []
    entered = asyncio.Event()
    generate = pipeline.generate

    after_compose = change in ("after_compose", "interactive", "bad_html")
    interactive = change == "interactive"

    async def interrupt(payload, progress):
        async def stage(name):
            await progress(name)
            stop_at = "validating" if after_compose else "composing"
            if name == stop_at and not entered.is_set():
                entered.set()
                await asyncio.Event().wait()
        return await generate(payload, stage)

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        cost = dict(prompt_tokens=6, completion_tokens=2)
        if phase == "plan":
            slot = slot_def("s1", risk="low", delivery="canvas" if interactive else "static")
            return plan_result([slot], cost, {"required": ["私有规划哨兵"]})
        if phase == "compose":
            assert payload["intent"]["required"] == ["私有规划哨兵"]
            return product_result(payload, cost, html="<button id='go1'>操作</button>")
        if phase == "tests":
            return dict(cases=[dict(name="操作", steps=[dict(action="click", selector="#go1")],
                                    expected={"n": 1})], usage=cost)
        assert phase == "review"
        return review_result("pass", "c", cost)

    async def enrich(db, uid, payload):
        if entered.is_set() and change == "preferences":
            payload["preferences"] = {"motion": "reduce"}

    async with environment(mp, interrupt) as env:
        mp.setattr(visual_sources, "enrich", enrich)
        mp.setattr(pipeline, "time", env.clock)
        mp.setattr(pipeline.PlanningClient, "_post", post)
        mp.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", "c")
        browser_calls = install_static_browser(mp)
        if interactive:
            from test_visual_browser_feedback import WIDTHS, browser_row

            async def browser(html, suite):
                browser_calls.append((html, suite))
                if suite is None:
                    return {"controls": [{"id": "go1"}], "initial": {"n": 0}}
                return [browser_row(case, width, ok=True, matched=True, layout={}, after="b" * 64)
                        for width in WIDTHS for case in suite]

            mp.setattr(pipeline, "inspect_browser", browser)
        jid = await submit(env.client, body("resume-plan", source={"kind": "workspace", "id": "turn"}))
        worker = asyncio.create_task(store.run_one())
        try:
            await asyncio.wait_for(entered.wait(), 3)
            stream = await env.client.get(f"/a/jobs/{jid}/events")
            assert stream.status_code == 200 and "resume_plan" not in stream.text
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
        async with env.session() as db:
            job = await db.get(Job, jid)
            events = copy.deepcopy(job.events)
            saved = next(e["resume_plan"] for e in events if "resume_plan" in e)
            if after_compose:
                assert not browser_calls and "candidate" in saved
            if change == "bad_html":
                saved["candidate"]["source"]["html"] = "<div>替换</div>"
            if change == "corrupt":
                saved["plan"]["intent"]["required"] = []
            if change == "unknown":
                for e in events:
                    if "usage" in e:
                        e["usage"]["unknown_calls"] = 1
            job.events = events
            await db.commit()
        if change == "route":
            mp.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", "a")
        env.clock.advance(31)
        assert await store.run_one()
        state = await read_state(env.session, jid)
        assert all("resume_plan" not in e for e in state["events"])
        if change in ("none", "after_compose", "interactive"):
            assert phases == ["plan", "compose"] + (["tests"] if interactive else []) + ["review"]
            assert browser_calls and all("go1" in html for html, _ in browser_calls)
            if interactive:
                assert browser_calls[0][1] is None and browser_calls[1][1]
            assert state["status"] == "ready" and state["version_count"] == 1
            assert usage_entries(state["events"])[-1]["usage"]["tokens"] == 8 * len(phases)
        else:
            assert state["status"] == "failed" and state["version_count"] == 0
            assert phases == (["plan", "compose"] if after_compose else ["plan"])
            assert not browser_calls


@pytest.mark.parametrize("fault,category,stage", [
    ("connect", "MODEL_TIMEOUT", "connect"),
    ("read", "MODEL_TIMEOUT", "read"),
    ("spoof", "MODEL_TIMEOUT", None),
    ("duplicate", "UNCLASSIFIED", None),
    ("private", "UNCLASSIFIED", None),
    ("limit", "MODEL_HTTP_429", None),
    ("truncated", "MODEL_INCOMPLETE", None),
    ("agent_timeout", "AGENT_TIMEOUT", None),
    ("wall", "AGENT_DEADLINE", None),
    ("inner", "DELEGATION_TIMEOUT", None),
    ("agent_limit", "AGENT_HTTP_429", None),
])
def test_private_failure_receipt(monkeypatch, fault, category, stage):
    asyncio.run(_failure_receipt(monkeypatch, fault, category, stage))


async def _failure_receipt(mp, fault, category, stage):
    import httpx
    from app.services import planning_client

    calls = []

    if fault == "wall":
        mp.setattr(pipeline, "_AGENT_WALL_SECONDS", 0.05)

    async def respond(request):
        calls.append(request.url.path)
        if fault == "wall":
            await asyncio.sleep(1)
        if fault == "inner":
            raise TimeoutError("PRIVATE")
        if fault == "agent_timeout":
            raise httpx.ReadTimeout("PRIVATE", request=request)
        code = {"limit": "MODEL_HTTP_429", "truncated": "MODEL_INCOMPLETE",
                "private": "MODEL_HTTP_401PRIVATE"}.get(fault, "MODEL_TIMEOUT")
        headers = [("X-Visual-Failure", code), ("X-Visual-Timeout-Stage", stage or "PRIVATE"),
                   ("X-Visual-Prompt-Tokens", "13"), ("X-Visual-Completion-Tokens", "5")]
        if fault == "duplicate":
            headers.append(("X-Visual-Failure", "MODEL_TIMEOUT"))
        return httpx.Response(429 if fault == "agent_limit" else 503, headers=headers, text="PRIVATE")

    async with environment(mp, pipeline.generate) as env, httpx.AsyncClient(
        transport=httpx.MockTransport(respond)
    ) as client:
        mp.setattr(pipeline, "time", env.clock)
        mp.setattr(planning_client, "_shared_client", client)
        mp.setattr(planning_client.settings, "PLANNING_AGENT_URL", "http://offline-agent")
        jid = await submit(env.client, body("failure-receipt"))
        assert await store.run_one()
        state = await read_state(env.session, jid)
        assert state["status"] == "failed" and calls == ["/visual-apps/plan"]
        receipts = [e for e in state["events"] if "failure_detail" in e]
        assert len(receipts) == 1
        receipt = receipts[0]
        expected = dict(category=category, phase="plan")
        if stage:
            expected["timeout_stage"] = stage
        assert receipt["failure_detail"] == expected and receipt["pending"] == 0
        assert receipt["usage"]["tokens"] == (18 if fault == "truncated" else 0)
        assert receipt["usage"].get("unknown_calls", 0) == int(fault != "truncated")
        assert "PRIVATE" not in str(state["events"])
        for suffix in ("", "/events"):
            response = await env.client.get(f"/a/jobs/{jid}{suffix}")
            assert response.status_code == 200
            assert all(key not in response.text for key in ("failure_detail", category, "PRIVATE"))


def test_review_budget_block_is_private_and_does_not_bill(monkeypatch):
    asyncio.run(_review_budget_block(monkeypatch))


async def _review_budget_block(mp):
    from test_visual_pipeline_budget import install_static_browser, plan_result, product_result, slot_def

    phases = []

    generate = pipeline.generate

    async def strict(payload, progress):
        return await generate(payload, progress, strict_experiment=True)

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        if phase == "plan":
            return plan_result([slot_def("s1", risk="low")], dict(prompt_tokens=6, completion_tokens=2))
        assert phase == "compose"
        return product_result(payload, dict(prompt_tokens=61000, completion_tokens=19000))

    async with environment(mp, strict) as env:
        mp.setattr(pipeline, "time", env.clock)
        mp.setattr(pipeline.PlanningClient, "_post", post)
        mp.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", "a")
        install_static_browser(mp)
        jid = await submit(env.client, body("review-budget"))
        assert await store.run_one()
        state = await read_state(env.session, jid)
        assert state["status"] == "failed" and state["version_count"] == 0
        assert phases == ["plan", "compose"]
        limits = [e["budget_limit"] for e in state["events"] if "budget_limit" in e]
        assert len(limits) == 1
        limit = limits[0]
        assert (limit["phase"], limit["reason"]) == ("review", "tokens_insufficient")
        assert limit["tokens_left"] == 19992 < limit["estimate_tokens"]
        last = usage_entries(state["events"])[-1]
        assert last["pending"] == 0 and last["usage"]["tokens"] == limit["tokens_used"] == 80008
        assert last["usage"]["calls"] == limit["calls_used"] == 2
        for suffix in ("", "/events"):
            response = await env.client.get(f"/a/jobs/{jid}{suffix}")
            assert response.status_code == 200
            assert "budget_limit" not in response.text and "tokens_insufficient" not in response.text
