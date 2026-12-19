"""使用合成资料和内存业务库，实际调用独立 Agent 与浏览器验证器。"""
import asyncio
import os
import time
from pathlib import Path

from dotenv import dotenv_values
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


async def main():
    cfg = dotenv_values(Path(os.environ["VISUAL_TEST_ENV"]), interpolate=False)
    os.environ.update(DEBUG="true", SERVICE_TOKEN="local-test", AI_SERVICE_URL="http://127.0.0.1:8001",
                      AI_SERVICE_TOKEN=cfg["PLANNING_SERVICE_TOKEN"], PLANNING_AGENT_URL="http://127.0.0.1:18083",
                      TEACHING_RUNTIME_GENERATED_VISUALS="on")
    from app.api import visual_apps as api
    from app.models.learning_run import LearningRun
    from app.models.source_document import SourceDocument
    from app.models.visual_apps import App, Job, Preference, Version
    from app.services import visual_store as store

    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (LearningRun, SourceDocument, Job, App, Preference, Version):
            await conn.run_sync(model.__table__.create)
    store.async_session = async_sessionmaker(engine, expire_on_commit=False)
    async with store.async_session() as db:
        db.add(SourceDocument(id=1, owner_id=31, kg_graph_id=1, filename="队列笔记",
                              content="队列先进先出。依次入队 7、8，再出队一次，剩余 8。"))
        await db.commit()

    async def database():
        async with store.async_session() as session:
            yield session

    user = {"id": 31}
    app = FastAPI()
    app.include_router(api.router, prefix="/api/visual-apps")
    app.dependency_overrides[api.get_db] = database
    app.dependency_overrides[api.get_current_user] = lambda: user
    start = time.monotonic()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/visual-apps/") as client:
        body = dict(request_id="material-demo", source=dict(kind="material", id="1"), mode="explicit",
                    instruction="把笔记里的例题做成一个能逐步操作、复位的实验。")
        submit = await client.post("jobs", json=body)
        submit.raise_for_status()
        path = "jobs/" + submit.json()["job_id"]
        assert await store.run_one()
        result = (await client.get(path)).json()
        print(result["status"], round(time.monotonic()-start, 2), result["code"])
        assert result["status"] == "ready"
        slot = result["slots"][0]
        aid = slot["app_id"]
        version = aid + "/versions/1"
        detail = (await client.get(version)).json()
        print(detail["title"], detail["verification"]["usage"], detail["verification"]["tested"])
        assert (await client.put(aid+"/favorite", json=dict(version=1, favorite=True))).is_success
        state = dict(schema=detail["artifact"]["state_schema"], revision=0, last_seq=1,
                     snapshot={"queue": [8], "lastRemoved": 7})
        assert (await client.put(version+"/state", json=state)).is_success
        question = dict(question="按目前的队列状态，下一次出队的值是什么？", revision=1)
        answer = await client.post(version+"/explain", json=question)
        answer.raise_for_status()
        assert "8" in answer.json()["answer"]
        print("快照问题返回值包含 8")
        restored = await client.post(aid+"/restore", json=dict(
            request_id="restore-probe", target_version=1, expected_head=1))
        assert restored.json()["version"] == 2 and restored.json()["state"]["snapshot"] == state["snapshot"]
        user["id"] = 32
        assert (await client.post(version+"/explain", json=question)).status_code == 404
        assert (await client.get(version)).status_code == 404
        assert (await client.get(path)).status_code == 404
        assert (await client.post("jobs", json=body)).status_code == 404
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
