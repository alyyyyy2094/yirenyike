"""私有生成任务和不可变版本回归。"""

import asyncio
from fastapi import FastAPI, HTTPException
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import visual_apps as api
from app.services import visual_store as store, visual_sources
from app.models.user import Student
from app.models.learning_receipt import LearningReceipt
from app.services.consolidation_service import ReviewService
from app.models.visual_apps import App, Job, Preference, Version


def test_lifecycle(monkeypatch):
    asyncio.run(_private_lifecycle_impl(monkeypatch))


async def _private_lifecycle_impl(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (Student, LearningReceipt, App, Job, Preference, Version):
            await conn.run_sync(model.__table__.create)
    session = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(store, "async_session", session)
    monkeypatch.setattr(api.settings, "TEACHING_RUNTIME_GENERATED_VISUALS", "on")
    async with session() as db:
        db.add(Student(stu_id=1, stu_name="测试"))
        await db.commit()
    user = {"id": 1}
    revoked = set()

    async def resolve(db, uid, source):
        if uid in revoked:
            raise HTTPException(404)
        return dict(revision="v1", context={"topic":"栈"})

    calls = []

    async def cards(self, uid, db, topics):
        calls.append((uid, topics))
        return dict(created=topics, skipped=[], omitted=0)

    monkeypatch.setattr(ReviewService, "generate_cards", cards)

    async def generate(data, progress):
        await progress('composing')
        for delta in (1, -1):
            await data["record_usage"](dict(calls=1, tokens=7, repairs=0), delta)
        assert data["stu_id"] == 1
        return [dict(slot_id="s1", title="实验", verification={},
                     artifact=dict(runtime_version="2", state_schema="a", html="<div></div>"))]

    async def database():
        async with session() as db:
            yield db

    monkeypatch.setattr(visual_sources, "resolve", resolve)
    monkeypatch.setattr("app.services.visual_pipeline.generate", generate)
    app = FastAPI()
    app.include_router(api.router, prefix="/a")
    app.dependency_overrides[api.get_current_user] = lambda: user
    app.dependency_overrides[api.get_db] = database
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        body = dict(request_id="x", mode="explicit", instruction="实验",
                    source=dict(kind="wrong", id="42"))
        first = await client.post("/a/jobs", json=body)
        assert first.status_code == 202, first.text
        assert (await client.post("/a/jobs", json=body)).json() == first.json()
        assert (await client.post("/a/jobs", json=dict(body, instruction="变"))).status_code == 409
        path = "/a/jobs/"+first.json()["job_id"]
        assert await store.run_one()
        result = (await client.get(path)).json()
        assert result["status"] == "ready"
        aid = "/a/"+result["slots"][0]["app_id"]
        hit = await client.post("/a/jobs", json=dict(body, request_id="hit"))
        assert hit.json()["code"] == "cache_hit"
        assert hit.json()["slots"] == result["slots"]
        # 模拟不同验证策略的请求，不能复用另一策略的通过记录。
        assert api.CACHE_POLICY == "visual-app.v2/checks.3"
        with monkeypatch.context() as scoped:
            scoped.setattr(api, "CACHE_POLICY", "visual-app.v2/checks.2")
            miss = (await client.post("/a/jobs", json=dict(body, request_id="other-policy"))).json()
            assert miss["status"] == "accepted" and not miss["slots"]
            assert (await client.post("/a/jobs/"+miss["job_id"]+"/cancel")).json()["status"] == "cancelled"
        assert (await client.post(aid+"/actions", json=dict(action="review", version=1,
                request_id="review-123", confirmed=False))).status_code == 409
        for _ in range(2):
            receipt = await client.post(aid+"/actions", json=dict(
                action="review", version=1, request_id="review-123", confirmed=True))
            assert receipt.json()["receipt"]["kind"] == "visual_review"
        assert calls == [(1, ["栈"])]
        version = aid+"/versions/1"
        async def unexpected_call(*args, **kwargs):
            raise AssertionError("无快照时不应调用模型")

        monkeypatch.setattr("app.services.planning_client.PlanningClient._post", unexpected_call)
        empty = await client.post(version+"/explain", json=dict(question="现在呢？", revision=0))
        assert empty.json()["revision"] == 0 and "请先操作实验" in empty.json()["answer"]
        state = {"schema":"a", "revision":0, "last_seq":1, "snapshot":{"n":1}}
        assert (await client.put(version+"/state", json=state)).json()["revision"] == 1
        assert (await client.put(version+"/state", json=state)).status_code == 409

        async def explain(self, path, payload, **kwargs):
            assert path == "/visual-apps/explain"
            assert payload["context"]["snapshot"] == {"n": 1}
            assert "html" not in payload["context"]
            return {"answer": "现在有一个元素。"}

        monkeypatch.setattr("app.services.planning_client.PlanningClient._post", explain)
        question = dict(question="现在有多少元素？", revision=0)
        assert (await client.post(version+"/explain", json=question)).status_code == 409
        question["revision"] = 1
        assert (await client.post(version+"/explain", json=question)).json()["answer"] == "现在有一个元素。"
        async def revoke_during_call(*args, **kwargs):
            revoked.add(1)
            return {"answer": "已失权的回答"}

        monkeypatch.setattr("app.services.planning_client.PlanningClient._post", revoke_during_call)
        denied = await client.post(version+"/explain", json=question)
        assert denied.status_code == 404 and "已失权的回答" not in denied.text
        revoked.remove(1)
        restore = dict(request_id="r", target_version=1, expected_head=1)
        for _ in range(2):
            assert (await client.post(aid+"/restore", json=restore)).json()["version"] == 2
        branch = dict(body, app_id=result["slots"][0]["app_id"], base_version=1,
                      mode="edit", request_id="branch", state_revision=1)
        assert (await client.post("/a/jobs", json=branch)).status_code == 409
        for invalid in (dict(branch, force_new=True, state_revision=None),
                        dict(branch, force_new=True, state_revision=0), dict(branch, app_id=None)):
            assert (await client.post("/a/jobs", json=invalid)).status_code == 409
        fork = await client.post("/a/jobs", json=dict(branch, force_new=True))
        assert await store.run_one()
        product = (await client.get("/a/jobs/"+fork.json()["job_id"])).json()
        assert product["slots"][0]["app_id"] != branch["app_id"]
        assert (await client.get(version)).json()["head_version"] == 2
        assert (await client.put(aid+"/favorite", json=dict(version=1, favorite=True))).is_success
        assert (await client.get("/a?favorite=true")).json()["items"][0]["version"] == 1
        other = await client.post("/a/jobs", json=dict(body, request_id="y"))
        assert (await client.post("/a/jobs/"+other.json()["job_id"]+"/cancel")).json()["status"] == "cancelled"
        assert not await store.run_one()

        # 让工作线程生成完毕、尚未回写，模拟另一台设备取消或修改状态。
        for race in ("cancel", "state", "reclaim"):
            ready, release = asyncio.Event(), asyncio.Event()

            async def blocked(data, progress):
                output = await generate(data, progress)
                ready.set()
                await release.wait()
                return output

            monkeypatch.setattr("app.services.visual_pipeline.generate", blocked)
            request = dict(branch, request_id=race, base_version=2,
                           state_revision=2 if race == "reclaim" else 1)
            job_id = (await client.post("/a/jobs", json=request)).json()["job_id"]
            job_uri = "/a/jobs/" + job_id
            worker = asyncio.create_task(store.run_one())
            try:
                await asyncio.wait_for(ready.wait(), 5)
                assert not await store.run_one()
                if race == "cancel":
                    user["id"] = 2
                    for suffix in ("", "/events"):
                        assert (await client.get(job_uri + suffix)).status_code == 404
                    assert (await client.post(job_uri + "/cancel")).status_code == 404
                    assert (await client.put(version+"/state", json=state)).status_code == 404
                    assert (await client.get(aid+"/versions")).status_code == 404
                    assert (await client.post(aid+"/restore", json=restore)).status_code == 404
                    assert (await client.put(aid+"/favorite", json=dict(version=1, favorite=False))).status_code == 404
                    user["id"] = 1
                    assert (await client.post(job_uri + "/cancel")).is_success
                elif race == "state":
                    newer = dict(state, revision=1, last_seq=2, snapshot={"n": 2})
                    uri = aid + "/versions/2/state"
                    assert (await client.put(uri, json=newer)).json()["revision"] == 2
                    assert (await client.put(uri, json=newer)).status_code == 409
                else:
                    async with session() as db:
                        expired = await db.get(Job, job_id)
                        expired.lease = 0
                        await db.commit()
                    monkeypatch.setattr("app.services.visual_pipeline.generate", generate)
                    assert await store.run_one()
            finally:
                release.set()
                await worker
            final = (await client.get(job_uri)).json()
            if race == "reclaim":
                assert final["status"] == "ready"
                assert [slot["version"] for slot in final["slots"]] == [3]
            else:
                assert final["slots"] == []
                if race == "cancel":
                    assert final["status"] == "cancelled"
                else:
                    assert final["code"] == "conflict"
                assert (await client.get(version)).json()["head_version"] == 2

        async def changed(db, uid, source):
            return {"context": {"evidence": {"algorithm": "stack"}}, "revision": "v1"}

        async def delayed(data, progress):
            monkeypatch.setattr(visual_sources, "resolve", changed)
            return await generate(data, progress)

        monkeypatch.setattr("app.services.visual_pipeline.generate", delayed)
        pending = await client.post("/a/jobs", json=dict(body, request_id="parallel",
                                    source={"kind": "workspace", "id": "t"}))
        assert await store.run_one()
        outcome = (await client.get("/a/jobs/" + pending.json()["job_id"])).json()
        assert outcome["code"] == "evidence_changed" and not outcome["slots"]
        monkeypatch.setattr(visual_sources, "resolve", resolve)

        async def no_visual(data, progress):
            data["clarification"] = data["instruction"]
            return []

        monkeypatch.setattr("app.services.visual_pipeline.generate", no_visual)
        for message, expected in (("请补充图的边", "needs_input"), ("", "skipped")):
            created = await client.post("/a/jobs", json=dict(
                body, request_id=expected, instruction=message, force_new=True))
            assert await store.run_one()
            uri = "/a/jobs/" + created.json()["job_id"]
            summary = (await client.get(uri)).json()
            assert summary["status"] == expected
            assert summary["clarification"] == (message or None)
            assert "clarification" not in (await client.get(uri+"/events")).text

        await _shared_edits(client, body, monkeypatch)

        for uid in (2, 1):
            user["id"] = uid
            revoked.add(1)
            assert (await client.get(path)).status_code == 404
            assert (await client.get(version)).status_code == 404
            assert (await client.get("/a")).json()["items"] == []
    await engine.dispose()


def test_lease_boundaries(monkeypatch):
    monkeypatch.setattr(store, "time", lambda: 10)
    row = Job(status="planning", deadline=20, lease=10)
    assert not store.lease_valid(row)
    row.lease = 11
    assert store.lease_valid(row)
    row.deadline = 10
    assert not store.lease_valid(row)
    row.deadline = 20
    row.status = "cancelled"
    assert not store.lease_valid(row)


def test_parallel_examples_require_positive_independence():
    payload = {"context": {}}
    proof = dict(data_policy="illustrative", intent={"givens": []}, slot={"evidence_refs": []})
    examples = [{"verification": proof}]
    assert store.independent_examples(payload, examples)
    for field in ({"selection": "原题"}, {"previous": {"state": 1}}, {"context": {"evidence": {"x": 1}}}):
        assert not store.independent_examples({**payload, **field}, examples)
    for change in ({"data_policy": "exact"}, {"intent": {"givens": ["容量12"]}},
                   {"slot": {"evidence_refs": ["evidence"]}}, {"slot": {}}):
        assert not store.independent_examples(payload, examples + [{"verification": {**proof, **change}}])


async def _shared_edits(client, body, monkeypatch):
    async def generate(data, progress):
        size = int(data["instruction"])
        spec = dict(capacity=size, cells="cells" if size == 3 else "slots",
                    left="l", right="r", accepted="ok", removed="item")
        artifact = dict(runtime_version="2", state_schema="shared.stack.v1",
                        html="<div></div>", shared_stack=spec)
        if size == 6:
            spec["right"] = spec["left"]
        return [dict(slot_id="s", title="共享栈", verification={}, artifact=artifact)]

    monkeypatch.setattr("app.services.visual_pipeline.generate", generate)

    async def submit(size, **kw):
        created = await client.post("/a/jobs", json=dict(
            body, request_id=f"resize-{size}", instruction=str(size), **kw))
        assert created.status_code == 202
        assert await store.run_one()
        return (await client.get("/a/jobs/" + created.json()["job_id"])).json()

    aid = (await submit(3))["slots"][0]["app_id"]
    url = f"/a/{aid}/versions/"
    state = dict(schema="shared.stack.v1", revision=0, last_seq=9,
                 snapshot=dict(cells=[7, None, 8], l=0, r=2, ok=True, item=None))
    saved = (await client.put(url+"1/state", json=state)).json()
    edit = dict(mode="edit", app_id=aid, base_version=1, state_revision=1)
    for size, reason in ((1, "state_capacity"), (6, "state_incompatible")):
        blocked = await submit(size, **edit)
        assert blocked["status"] == "needs_input" and blocked["code"] == reason
        assert blocked["clarification"] and not blocked["slots"]
        assert (await client.get(url+"1")).json()["head_version"] == 1
    assert (await submit(5, **edit))["status"] == "ready"
    new = (await client.get(url+"2")).json()["state"]
    assert new == dict(schema="shared.stack.v1", revision=1, last_seq=0,
                       snapshot=dict(slots=[7, None, None, None, 8], l=0, r=4, ok=True, item=None))
    assert (await client.put(url+"2/state", json=dict(new, last_seq=1))).json()["revision"] == 2
    branch = (await submit(2, **edit, force_new=True))["slots"][0]["app_id"]
    assert branch != aid
    assert (await client.get(f"/a/{branch}/versions/1")).json()["state"]["snapshot"]["slots"] == [7, 8]
    assert (await client.get(url+"1")).json()["state"] == saved
