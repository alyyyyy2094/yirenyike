"""发布前版本冲突与事务回滚回归。

只使用 sqlite+aiosqlite 临时内存库、合成学生、来源替身和独立会话，不连接业务库、
不执行迁移、不发送网络请求、不调用模型。直接调用 publish 时事务由调用方负责回滚；
run_one 的异常路径由会话关闭自动回滚。SQLite 只能验证单进程事务边界，不能证明
PostgreSQL 跨进程锁与并发抢占安全。
"""
import asyncio
from contextlib import asynccontextmanager

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.visual_apps import App, Job, Preference, Version
from app.services import visual_sources
from app.services import visual_store as store

ARTIFACT = {"runtime_version": "2", "state_schema": "a", "html": "<div>基版</div>"}
SOURCE = {"kind": "wrong", "id": "42", "revision": "v1"}
STATE = {"schema": "a", "revision": 0, "last_seq": 1, "snapshot": {"n": 1}}


class Sources:
    """按 uid 返回固定修订的来源替身；撤销或替换只改变返回值。"""

    def __init__(self):
        self.revision = "v1"
        self.revoked = False

    async def resolve(self, db, uid, source):
        if self.revoked:
            raise HTTPException(404, "来源不可用")
        return {"revision": self.revision, "context": {"topic": "栈"}, "pending": False}


@asynccontextmanager
async def database():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (App, Job, Version, Preference):
            await conn.run_sync(model.__table__.create)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


def payload(**extra):
    value = dict(request_id="r-1", mode="edit", instruction="在旧版上修改", source=dict(SOURCE))
    value.update(extra)
    return value


def output(slot_id="s1", runtime="2", status="ready"):
    artifact = dict(ARTIFACT, runtime_version=runtime, html=f"<div>{slot_id}</div>")
    return dict(slot_id=slot_id, title=f"实验{slot_id}", verification={},
                status=status, artifact=artifact)


async def make_app(session, uid, head=1, state=None, favorite=None, version_uid=None):
    async with session() as db:
        app = App(stu_id=uid, source=dict(SOURCE), head=head, favorite=favorite)
        db.add(app)
        await db.flush()
        for number in range(1, head + 1):
            artifact = dict(ARTIFACT, html=f"<div>版本{number}</div>")
            db.add(Version(stu_id=uid if version_uid is None else version_uid,
                           app_id=app.id, version=number, parent=number - 1 or None,
                           instruction="初始", title=f"版本{number}", artifact=artifact,
                           digest=store.digest(artifact), verification={},
                           state=state if number == head else None))
        await db.commit()
        return app.id


async def queue(session, uid, body, check=True, status="planning", lease=None, events=("planning",)):
    async with session() as db:
        if check:
            await store.prepare(db, uid, body)
        now = store.time()
        job = Job(stu_id=uid, request_id=body["request_id"], payload=body, status=status,
                  created=now, lease=now + 60 if lease is None else lease,
                  deadline=now + 600, events=[])
        for stage in events:
            store.event(job, stage)
        db.add(job)
        await db.commit()
        return job.id


async def state_of(session, app_id, job_id):
    async with session() as db:
        app = await db.get(App, app_id) if app_id else None
        versions = (await db.scalars(select(Version).filter_by(app_id=app_id)
                                     .order_by(Version.version))).all() if app_id else []
        job = await db.get(Job, job_id) if job_id else None
        return dict(head=app.head if app else None,
                    favorite=app.favorite if app else None,
                    updated=app.updated if app else None,
                    versions=[(v.version, v.parent, v.state, v.artifact) for v in versions],
                    status=job.status if job else None,
                    slots=list(job.slots) if job else None,
                    events=[dict(entry) for entry in job.events] if job else None)


async def count(session, model):
    async with session() as db:
        return await db.scalar(select(func.count()).select_from(model))


def assert_app_untouched(before, after):
    assert after["head"] == before["head"]
    assert after["favorite"] == before["favorite"]
    assert after["updated"] == before["updated"]
    assert after["versions"] == before["versions"]


def assert_untouched(before, after):
    assert_app_untouched(before, after)
    assert after["status"] == before["status"]
    assert after["slots"] == before["slots"]
    assert after["events"] == before["events"]


def test_publish_rejects_head_advanced_by_another_edit(monkeypatch):
    asyncio.run(_head_advanced(monkeypatch))


async def _head_advanced(monkeypatch):
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    async with database() as session:
        app_id = await make_app(session, 1, head=1, state=dict(STATE), favorite=1)
        mine = await queue(session, 1, payload(request_id="r-a", app_id=app_id,
                                               base_version=1, state_revision=0))
        other = await queue(session, 1, payload(request_id="r-b", app_id=app_id,
                                                base_version=1, state_revision=0))
        before = await state_of(session, app_id, mine)
        # 另一编辑在同一基版上先经真实 publish 提交，形成版本 2 并推进 head。
        async with session() as db:
            job = await db.get(Job, other)
            await store.publish(db, job, [output("other")])
            await db.commit()
        async with session() as db:
            job = await db.get(Job, mine)
            with pytest.raises(HTTPException) as error:
                await store.publish(db, job, [output("mine")])
            assert error.value.status_code == 409
            assert error.value.detail == "来源或版本冲突"
            await db.rollback()
        after = await state_of(session, app_id, mine)
        assert after["head"] == 2
        assert len(after["versions"]) == 2
        assert after["versions"][0] == before["versions"][0]
        assert after["versions"][0][2] == STATE
        assert after["favorite"] == 1
        assert after["slots"] == []
        assert after["status"] == "planning"
        assert [entry["stage"] for entry in after["events"]] == ["planning"]
        async with session() as db:
            winner = await db.get(Job, other)
            assert winner.status == "ready"
            assert winner.slots == [{"slot_id": "other", "status": "ready",
                                     "app_id": app_id, "version": 2}]


def test_publish_rejects_same_version_state_revision_advance(monkeypatch):
    asyncio.run(_state_revision_advance(monkeypatch))


async def _state_revision_advance(monkeypatch):
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    async with database() as session:
        app_id = await make_app(session, 1, head=1, state=dict(STATE), favorite=1)
        job_id = await queue(session, 1, payload(app_id=app_id, base_version=1, state_revision=0))
        before = await state_of(session, app_id, job_id)
        assert before["versions"][0][2] == STATE
        async with session() as db:
            version = await db.scalar(select(Version).filter_by(app_id=app_id, version=1))
            version.state = dict(STATE, revision=1, last_seq=2, snapshot={"n": 2})
            await db.commit()
        async with session() as db:
            job = await db.get(Job, job_id)
            with pytest.raises(HTTPException) as error:
                await store.publish(db, job, [output()])
            assert error.value.status_code == 409
            assert error.value.detail == "状态冲突"
            await db.rollback()
        after = await state_of(session, app_id, job_id)
        assert after["head"] == 1
        assert len(after["versions"]) == 1
        assert after["versions"][0][2]["revision"] == 1
        assert after["versions"][0][2]["snapshot"] == {"n": 2}
        assert after["favorite"] == 1
        assert after["slots"] == []
        assert after["status"] == "planning"
        assert [entry["stage"] for entry in after["events"]] == ["planning"]


@pytest.mark.parametrize("change", ["revoked", "replaced"])
def test_publish_rejects_revoked_or_replaced_source(monkeypatch, change):
    asyncio.run(_source_changed(monkeypatch, change))


async def _source_changed(monkeypatch, change):
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    async with database() as session:
        app_id = await make_app(session, 1, head=1, state=dict(STATE), favorite=1)
        job_id = await queue(session, 1, payload(app_id=app_id, base_version=1, state_revision=0))
        before = await state_of(session, app_id, job_id)
        if change == "revoked":
            sources.revoked = True
        else:
            sources.revision = "v2"
        async with session() as db:
            job = await db.get(Job, job_id)
            with pytest.raises(HTTPException) as error:
                await store.publish(db, job, [output()])
            assert error.value.status_code == 404
            assert error.value.detail == "来源不可用"
            await db.rollback()
        after = await state_of(session, app_id, job_id)
        assert_untouched(before, after)
        assert after["versions"][0][2] == STATE
        # 撤销或替换后，旧版缓存也不能经真实归属检查重新暴露。
        async with session() as db:
            with pytest.raises(HTTPException) as error:
                await store.owned(db, 1, app_id)
            assert error.value.status_code == 404


def test_publish_rejects_foreign_app(monkeypatch):
    asyncio.run(_foreign_app(monkeypatch))


async def _foreign_app(monkeypatch):
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    async with database() as session:
        foreign = await make_app(session, 2, head=1, state=dict(STATE), favorite=1)
        job_id = await queue(session, 1, payload(app_id=foreign, base_version=1, state_revision=0),
                             check=False)
        async with session() as db:
            job = await db.get(Job, job_id)
            with pytest.raises(HTTPException) as error:
                await store.publish(db, job, [output()])
            assert error.value.status_code == 404
            assert error.value.detail == "应用不可用"
            await db.rollback()
        after = await state_of(session, foreign, job_id)
        assert after["head"] == 1
        assert len(after["versions"]) == 1
        assert after["favorite"] == 1
        assert after["slots"] == []
        assert after["status"] == "planning"
        assert [entry["stage"] for entry in after["events"]] == ["planning"]
        assert await count(session, App) == 1
        assert await count(session, Version) == 1


def test_publish_rejects_foreign_version(monkeypatch):
    asyncio.run(_foreign_version(monkeypatch))


async def _foreign_version(monkeypatch):
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    async with database() as session:
        app_id = await make_app(session, 1, head=1, favorite=1, version_uid=2)
        job_id = await queue(session, 1, payload(app_id=app_id, base_version=1, state_revision=0),
                             check=False)
        async with session() as db:
            job = await db.get(Job, job_id)
            with pytest.raises(HTTPException) as error:
                await store.publish(db, job, [output()])
            assert error.value.status_code == 404
            assert error.value.detail == "版本不可用"
            await db.rollback()
        after = await state_of(session, app_id, job_id)
        assert after["head"] == 1
        assert len(after["versions"]) == 1
        assert after["favorite"] == 1
        assert after["slots"] == []
        assert after["status"] == "planning"
        assert [entry["stage"] for entry in after["events"]] == ["planning"]
        async with session() as db:
            foreign = await db.scalar(select(Version).filter_by(app_id=app_id, version=1))
            assert foreign.stu_id == 2
            assert foreign.digest == store.digest(foreign.artifact)


def test_force_new_forks_history_without_moving_original_head(monkeypatch):
    asyncio.run(_force_new(monkeypatch))


async def _force_new(monkeypatch):
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    async with database() as session:
        app_id = await make_app(session, 1, head=2, state=dict(STATE), favorite=1)
        before = await state_of(session, app_id, None)
        job_id = await queue(session, 1, payload(app_id=app_id, base_version=1,
                                                 state_revision=0, force_new=True))
        async with session() as db:
            job = await db.get(Job, job_id)
            await store.publish(db, job, [output()])
            await db.commit()
        after = await state_of(session, app_id, job_id)
        assert_app_untouched(before, after)
        async with session() as db:
            job = await db.get(Job, job_id)
            assert job.status == "ready"
            assert len(job.slots) == 1
            slot = job.slots[0]
            assert slot["app_id"] != app_id
            assert slot["version"] == 1
            fork = await db.get(App, slot["app_id"])
            assert fork.head == 1
            assert fork.source == SOURCE
            version = await db.scalar(select(Version).filter_by(
                app_id=slot["app_id"], version=1))
            assert version.parent is None
            assert version.verification["forked_from"] == {"app_id": app_id, "version": 1}
            original = await db.get(App, app_id)
            assert original.head == 2
            assert original.favorite == 1
            assert len((await db.scalars(select(Version).filter_by(app_id=app_id))).all()) == 2


def test_incompatible_later_slot_rolls_back_first_slot(monkeypatch):
    asyncio.run(_incompatible_slot(monkeypatch))


async def _incompatible_slot(monkeypatch):
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    async with database() as session:
        job_id = await queue(session, 1, payload(mode="explicit", app_id=None,
                                                 base_version=None, state_revision=None))
        before = await state_of(session, None, job_id)
        async with session() as db:
            job = await db.get(Job, job_id)
            with pytest.raises(ValueError) as error:
                await store.publish(db, job, [output("s1"), output("s2", runtime="1")])
            assert str(error.value) == "运行库不兼容"
            # 首槽已经写入当前事务，后槽失败后由调用方整体回滚。
            assert [slot["slot_id"] for slot in job.slots] == ["s1"]
            await db.rollback()
        after = await state_of(session, None, job_id)
        assert after["slots"] == []
        assert after["status"] == "planning"
        assert after["events"] == before["events"]
        assert await count(session, App) == 0
        assert await count(session, Version) == 0


def test_lease_expiring_after_write_rolls_back(monkeypatch):
    asyncio.run(_lease_expiry(monkeypatch))


async def _lease_expiry(monkeypatch):
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    async with database() as session:
        job_id = await queue(session, 1, payload(mode="explicit", app_id=None,
                                                 base_version=None, state_revision=None))
        async with session() as db:
            job = await db.get(Job, job_id)
            job.created = 0
            job.lease = 20
            job.deadline = 100
            await db.commit()
        before = await state_of(session, None, job_id)
        # 写入完成后的最终检查越过租约；调用方必须回滚已写入的版本和槽。
        clock = iter([10, 25])
        monkeypatch.setattr(store, "time", lambda: next(clock, 25))
        async with session() as db:
            job = await db.get(Job, job_id)
            with pytest.raises(TimeoutError):
                await store.publish(db, job, [output()])
            # 版本与槽已在写入后、最终租约检查前落进当前事务。
            assert [slot["slot_id"] for slot in job.slots] == ["s1"]
            await db.rollback()
        after = await state_of(session, None, job_id)
        assert after["slots"] == []
        assert after["status"] == "planning"
        assert after["events"] == before["events"]
        assert await count(session, App) == 0
        assert await count(session, Version) == 0
        async with session() as db:
            job = await db.get(Job, job_id)
            assert job.lease == 20
            assert job.deadline == 100


def test_run_one_auto_rolls_back_incompatible_slot(monkeypatch):
    asyncio.run(_worker_rollback(monkeypatch))


async def _worker_rollback(monkeypatch):
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    async with database() as session:
        monkeypatch.setattr(store, "async_session", session)
        job_id = await queue(session, 1, payload(mode="explicit", app_id=None, base_version=None,
                                                 state_revision=None),
                             status="accepted", lease=0, events=("accepted",))

        async def generate(data, progress):
            return [output("s1"), output("s2", runtime="1")]

        monkeypatch.setattr("app.services.visual_pipeline.generate", generate)
        assert await store.run_one()
        after = await state_of(session, None, job_id)
        assert after["status"] == "failed"
        assert after["slots"] == []
        assert [entry["stage"] for entry in after["events"]] == ["accepted", "planning", "failed"]
        assert after["events"][-1]["code"] == "generation_failed"
        assert await count(session, App) == 0
        assert await count(session, Version) == 0


def test_publish_edit_success_commits(monkeypatch):
    asyncio.run(_success(monkeypatch))


async def _success(monkeypatch):
    sources = Sources()
    monkeypatch.setattr(visual_sources, "resolve", sources.resolve)
    async with database() as session:
        app_id = await make_app(session, 1, head=1, state=dict(STATE), favorite=1)
        job_id = await queue(session, 1, payload(app_id=app_id, base_version=1, state_revision=0))
        async with session() as db:
            job = await db.get(Job, job_id)
            await store.publish(db, job, [output()])
            await db.commit()
        after = await state_of(session, app_id, job_id)
        assert after["head"] == 2
        assert [version for version, *_ in after["versions"]] == [1, 2]
        assert after["versions"][0][2] == STATE
        assert after["versions"][1][1] == 1
        assert after["favorite"] == 1
        assert after["status"] == "ready"
        assert after["slots"] == [{"slot_id": "s1", "status": "ready",
                                   "app_id": app_id, "version": 2}]
        assert [entry["stage"] for entry in after["events"]] == ["planning", "ready"]
        async with session() as db:
            app = await db.get(App, app_id)
            version = await store.version_of(db, app, 2)
            assert version.parent == 1
            assert version.digest == store.digest(version.artifact)
