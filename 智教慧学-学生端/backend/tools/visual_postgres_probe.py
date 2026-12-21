"""在一次性 PostgreSQL 16 容器中验证生成队列，禁止指定外部数据库。"""
import asyncio
import multiprocessing
import os
import runpy
import secrets
import subprocess
import time
from pathlib import Path
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

if __name__ in ("__main__", "__mp_main__"):
    os.environ.update(DEBUG="true", TEACHING_RUNTIME_GENERATED_VISUALS="on", AI_SERVICE_URL="http://127.0.0.1:1",
                      AI_SERVICE_TOKEN=secrets.token_hex(32), SERVICE_TOKEN=secrets.token_hex(32),
                      JWT_SECRET_KEY=secrets.token_hex(32))

from app.api import visual_apps as api
from app.models.visual_apps import App, Job, Version
from app.services import visual_pipeline, visual_sources, visual_store


def migrate(conn, action):
    path = Path(__file__).resolve().parents[1] / "alembic/versions/065_visual_apps.py"
    with Operations.context(MigrationContext.configure(conn)):
        runpy.run_path(str(path))[action]()


async def worker(url, pipe):
    engine = create_async_engine(url)
    visual_store.async_session = async_sessionmaker(engine, expire_on_commit=False)

    async def resolve(*args):
        return {"context": {}, "revision": "1"}

    async def enrich(*args):
        pass

    async def generate(payload, progress):
        pipe.send(payload["instruction"])
        # 阻塞此进程的事件循环，模拟失去续租能力的旧代。
        if not pipe.poll(90) or pipe.recv() != "继续":
            raise TimeoutError
        return [dict(slot_id="s1", title=payload["instruction"], verification={},
                     artifact={"runtime_version": "2", "state_schema": "a", "html": "<div>栈</div>"})]

    visual_sources.resolve = resolve
    visual_sources.enrich = enrich
    visual_pipeline.generate = generate
    try:
        while pipe.recv() == "领取":
            pipe.send(await visual_store.run_one())
    finally:
        await engine.dispose()


def start(url, pipe):
    asyncio.run(worker(url, pipe))


def expect(pipe, expected):
    if not pipe.poll(25):
        raise TimeoutError(f"等待 {expected} 超时")
    actual = pipe.recv()
    if actual != expected:
        raise AssertionError((actual, expected))


async def accounts(engine, session):
    """真实注册登录及资料授权。仅补建上游最小表，不模拟完整历史迁移。"""
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.schema import CreateTable
    from app.api import auth
    from app.models.learning_run import LearningRun
    from app.models.source_document import SourceDocument
    from app.models.user import Student

    async with engine.begin() as conn:
        for model in (Student, LearningRun, SourceDocument):
            await conn.execute(CreateTable(model.__table__, include_foreign_key_constraints=[]))

    async def database():
        async with session() as db:
            yield db

    app = FastAPI()
    app.include_router(auth.router, prefix="/auth")
    app.include_router(api.router, prefix="/visual-apps")
    app.dependency_overrides[api.get_db] = database
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        async def login(email, password):
            result = await client.post("/auth/login", json=dict(email=email, password=password))
            result.raise_for_status()
            return {"Authorization": "Bearer " + result.json()["access_token"]}

        credentials = []
        for i in range(2):
            email = f"probe{i}@example.org"
            password = secrets.token_urlsafe(18)
            registered = await client.post("/auth/register/student", json=dict(
                stu_name=f"验收学生{i}", stu_email=email, stu_pwd=password))
            registered.raise_for_status()
            uid = registered.json()["stu_id"]
            headers = await login(email, password)
            me = await client.get("/auth/me", headers=headers)
            me.raise_for_status()
            assert me.json()["id"] == uid
            credentials.append((uid, email, password, headers))

        uid, email, password, owner = credentials[0]
        other = credentials[1][3]
        async with session.begin() as db:
            db.add(SourceDocument(id=1, owner_id=uid, kg_graph_id=1, filename="合成资料",
                                  content="队列按先进先出的次序出队。"))
        data = dict(request_id="material-auth-test", mode="explicit", instruction="演示队列",
                    source=dict(kind="material", id="1"))
        path = "/visual-apps/jobs"
        assert (await client.post(path, json=data)).status_code in (401, 403)
        assert (await client.post(path, json=data, headers=other)).status_code == 404
        submissions = await asyncio.gather(*(
            client.post(path, json=data, headers=owner) for _ in range(2)))
        for response in submissions:
            response.raise_for_status()
        ids = {response.json()["job_id"] for response in submissions}
        assert len(ids) == 1
        job_path = path + "/" + ids.pop()
        assert (await client.get(job_path, headers=other)).status_code == 404
        again = await login(email, password)
        (await client.get(job_path, headers=again)).raise_for_status()
        (await client.post(job_path + "/cancel", headers=again)).raise_for_status()
        async with session.begin() as db:
            await db.delete(await db.get(SourceDocument, 1))
        assert (await client.get(job_path, headers=again)).status_code == 404
        print("双账号注册登录、资料隔离、并发去重、重新登录、取消及删除撤权通过", flush=True)


async def exercise(url):
    engine = create_async_engine(url)
    session = async_sessionmaker(engine, expire_on_commit=False)
    children = []

    def spawn():
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe()
        proc = ctx.Process(target=start, args=(url, child))
        proc.start()
        child.close()
        children.append((proc, parent))
        return parent

    async def add(name):
        async with session.begin() as db:
            row = Job(stu_id=31, request_id=name, deadline=time.time()+180,
                      payload={"source": {"kind": "wrong", "id": "1"}, "instruction": name})
            db.add(row)
        return row.id

    def claim(pipe, name):
        pipe.send("领取")
        expect(pipe, name)

    def release(pipe):
        pipe.send("继续")
        expect(pipe, True)

    async def verify(jid, status, generation):
        async with session() as db:
            job = await db.get(Job, jid)
            assert (job.status, job.generation) == (status, generation), job.events
            assert len(job.slots) == int(status == "ready")

    try:
        async with engine.begin() as conn:
            await conn.run_sync(migrate, "upgrade")
        await accounts(engine, session)
        a, b = spawn(), spawn()
        first = await add("首行")
        second = await add("次行")
        async with session.begin() as db:
            await db.get(Job, first, with_for_update=True)
            claim(a, "次行")
            claim(b, False)
        claim(b, "首行")
        release(b)
        release(a)
        await verify(first, "ready", 1)
        await verify(second, "ready", 1)
        print("跳过锁定首行、双进程互斥通过", flush=True)

        for name in ("迟到", "崩溃"):
            jid = await add(name)
            claim(a, name)
            claim(b, False)
            if name == "崩溃":
                proc = children[0][0]
                proc.terminate()
                proc.join(5)
                assert not proc.is_alive()
                # 真实等待租约到期，确认崩溃后不靠手工改库恢复。
                async with session() as db:
                    lease = (await db.get(Job, jid)).lease
                await asyncio.sleep(max(0, lease - time.time()) + 0.1)
            else:
                async with session.begin() as db:
                    (await db.get(Job, jid, with_for_update=True)).lease = time.time()-1
            claim(b, name)
            release(b)
            if name == "迟到":
                release(a)
            await verify(jid, "ready", 2)
            print(name, "接管通过", flush=True)

        jid = await add("取消")
        claim(b, "取消")
        with patch.object(visual_sources, "resolve", return_value={"context": {}, "revision": "1"}):
            async with session() as db:
                await api.cancel(jid, db, {"id": 31})
        release(b)
        await verify(jid, "cancelled", 1)
        claim(b, False)
        async with session() as db:
            apps = (await db.scalars(select(App))).all()
            versions = (await db.scalars(select(Version))).all()
            assert len(apps) == len(versions) == 4
            assert {v.title for v in versions} == {"首行", "次行", "崩溃", "迟到"}
            assert {v.app_id for v in versions} == {app.id for app in apps}
        async with engine.begin() as conn:
            await conn.run_sync(migrate, "downgrade")
        print("取消未发布，四应用各一版，065 升降级通过")
    finally:
        for proc, pipe in children:
            if proc.is_alive():
                try:
                    pipe.send("退出")
                except (BrokenPipeError, OSError):
                    pass
                proc.join(4)
                if proc.is_alive():
                    proc.terminate()
                    proc.join()
            pipe.close()
        await engine.dispose()


def main(scenario=exercise):
    if not __debug__:
        raise RuntimeError("验收需要启用断言")
    password = secrets.token_hex(24)
    cid = subprocess.check_output([
        "docker", "run", "--pull=never", "--rm", "-d", "--tmpfs", "/var/lib/postgresql/data",
        "-p", "127.0.0.1::5432", "-e", "POSTGRES_PASSWORD", "postgres:16.2",
    ], env=dict(os.environ, POSTGRES_PASSWORD=password), text=True).strip()
    try:
        port = subprocess.check_output(["docker", "port", cid, "5432/tcp"], text=True).strip()
        if not port.startswith("127.0.0.1:") or not port.split(":")[1].isdigit():
            raise RuntimeError("端口绑定异常")
        for _ in range(45):
            if subprocess.run(["docker", "exec", cid, "pg_isready", "-h", "127.0.0.1",
                               "-U", "postgres"], stdout=subprocess.DEVNULL).returncode == 0:
                break
            time.sleep(1)
        else:
            raise TimeoutError("临时数据库未就绪")
        asyncio.run(scenario(f"postgresql+asyncpg://postgres:{password}@{port}/postgres"))
    finally:
        subprocess.run(["docker", "stop", "-t", "3", cid], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
