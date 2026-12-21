"""使用合成资料和内存业务库，实际调用独立 Agent 与浏览器验证器。"""
import asyncio
import json
import os
import time
from pathlib import Path

from dotenv import dotenv_values
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def queue_case():
    # 题外输入防止从合成笔记直接猜到答案。
    return dict(name="独立队列操作", steps=[
        dict(action="fill", selector="#value", value="17"),
        dict(action="click", selector="#enqueue", expected={"queue": [17]}),
        dict(action="fill", selector="#value", value="28"),
        dict(action="click", selector="#enqueue", expected={"queue": [17, 28]}),
        dict(action="click", selector="#dequeue", expected={"queue": [28]}),
    ], expected={"queue": [28]})


def observed_snapshot(rows):
    if [row.get("width") for row in rows] != [960, 360, 390, 768] or not all(
        row.get("ok") is True and row.get("matched") is True for row in rows
    ):
        raise ValueError("四宽队列操作未全部通过")
    trace = rows[0].get("trace") or []
    if not trace or trace[-1].get("index") != len(queue_case()["steps"]):
        raise ValueError("缺少末步操作证据")
    snapshot = json.loads(trace[-1].get("snapshot") or "null")
    if not isinstance(snapshot, dict) or snapshot.get("queue") != [28]:
        raise ValueError("末步队列与独立预期不一致")
    return snapshot


async def main():
    cfg = dotenv_values(Path(os.environ["VISUAL_TEST_ENV"]), interpolate=False)
    port = int(os.environ.get("VISUAL_TEST_PORT", "18083"))
    os.environ.update(DEBUG="true", SERVICE_TOKEN="local-test", AI_SERVICE_URL="http://127.0.0.1:8001",
                      AI_SERVICE_TOKEN=cfg["PLANNING_SERVICE_TOKEN"], PLANNING_AGENT_URL=f"http://127.0.0.1:{port}",
                      TEACHING_RUNTIME_GENERATED_VISUALS="on")
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        await exercise(engine)
    finally:
        await engine.dispose()


async def exercise(engine):
    from app.api import visual_apps as api
    from app.models.learning_run import LearningRun
    from app.models.source_document import SourceDocument
    from app.models.visual_apps import App, Job, Preference, Version
    from app.services import visual_store as store
    from app.services.visual_pipeline import inspect_browser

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
                    instruction="把笔记例题做成可自由输入整数的队列实验，初始为空，可复位。输入框 id=value，入队按钮 id=enqueue，出队按钮 id=dequeue。快照 queue 为从队首到队尾的数字数组。")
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
        print("模型调用次数", detail["verification"]["usage"]["calls"], "验证用例数", len(detail["verification"]["tested"]))
        assert (await client.put(aid+"/favorite", json=dict(version=1, favorite=True))).is_success
        rows = await inspect_browser(detail["artifact"]["html"], [queue_case()])
        snapshot = observed_snapshot(rows)
        state = dict(schema=detail["artifact"]["state_schema"], revision=0, last_seq=1,
                     snapshot=snapshot)
        saved = await client.put(version+"/state", json=state)
        saved.raise_for_status()
        assert (await client.get(version)).json()["state"]["snapshot"] == snapshot
        question = dict(question="按目前的队列状态，下一次出队的值是什么？只回答十进制整数。", revision=saved.json()["revision"])
        answer = await client.post(version+"/explain", json=question)
        answer.raise_for_status()
        assert answer.json()["revision"] == question["revision"]
        reply = answer.json()["answer"].strip()
        if reply != str(snapshot["queue"][0]):
            raise ValueError("复问数值错误" if reply.isdecimal() else "复问未按指定格式返回单个整数")
        print("四宽独立操作通过，复问答案与队首精确一致")
        restored = await client.post(aid+"/restore", json=dict(
            request_id="restore-probe", target_version=1, expected_head=1))
        assert restored.json()["version"] == 2 and restored.json()["state"]["snapshot"] == state["snapshot"]
        user["id"] = 32
        assert (await client.post(version+"/explain", json=question)).status_code == 404
        assert (await client.get(version)).status_code == 404
        assert (await client.get(path)).status_code == 404
        assert (await client.post("jobs", json=body)).status_code == 404
        print("收藏、快照恢复和跨账号拒绝均通过")


if __name__ == "__main__":
    asyncio.run(main())
