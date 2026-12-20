"""来源生命周期：真实路由 + 内存 SQLite + 合成双账号。

覆盖来源撤销前后的详情、任务、收藏、恢复、复问与独立作答锁定，
以及换源、资料删除和他人同名数据。不连接业务库或任何外部服务。
"""
import asyncio
from datetime import datetime

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import visual_apps as api
from app.models.exercise_record import ExerciseRecord
from app.models.learning_run import (
    LearningActivity, LearningAttempt, LearningDiagnosis, LearningRun,
)
from app.models.question import Question
from app.models.source_document import SourceDocument
from app.models.user import Student
from app.models.visual_apps import App, Job, Preference, Version
from app.services.visual_store import digest

ARTIFACT = {"runtime_version": "2", "state_schema": "life.v1", "html": "<div>实验</div>"}
STATE = {"schema": "life.v1", "revision": 1, "last_seq": 1, "snapshot": {"count": 1}}
MODELS = (Student, Question, ExerciseRecord, LearningRun, LearningDiagnosis,
          LearningActivity, LearningAttempt, SourceDocument, App, Job, Preference, Version)


def test_material_revocation_and_same_name_across_accounts(monkeypatch):
    asyncio.run(_material_lifecycle(monkeypatch))


def test_wrong_record_switch_and_other_account(monkeypatch):
    asyncio.run(_wrong_lifecycle(monkeypatch))


def test_empty_and_revoked_diagnosis(monkeypatch):
    asyncio.run(_diagnosis_lifecycle(monkeypatch))


def test_independent_answer_lock_blocks_every_route(monkeypatch):
    asyncio.run(_independent_lock(monkeypatch))


async def _prepare(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in MODELS:
            await conn.run_sync(model.__table__.create)
    session = async_sessionmaker(engine, expire_on_commit=False)
    async with session() as db:
        await seed(db)
    current = {"id": 1}

    async def database():
        async with session() as db:
            yield db

    monkeypatch.setattr(api.settings, "TEACHING_RUNTIME_GENERATED_VISUALS", "on")
    monkeypatch.setattr(api.settings, "AGENTARTS_WORKSPACE_RUNTIME", False)
    app = FastAPI()
    app.include_router(api.router, prefix="/a")
    app.dependency_overrides[api.get_current_user] = lambda: current
    app.dependency_overrides[api.get_db] = database
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    return engine, session, current, client


async def seed(db):
    run = LearningRun(id="run1", stu_id=1, course_id=7, goal="栈", scope="章", minutes=15,
                      kg_id=1, node_name="栈", node_uid="stack", status="completed")
    other_run = LearningRun(id="run2", stu_id=2, course_id=7, goal="栈", scope="章", minutes=15,
                            kg_id=1, node_name="栈", node_uid="stack", status="completed")
    diagnosis = LearningDiagnosis(
        id="diag1", stu_id=1, run_id="run1", attempt_id="attempt1", status="completed",
        evidence_digest="hash", started_at=datetime(2026, 12, 18),
        result={"summary": "入栈边界错误", "observations": [{"answer": "B"}]})
    empty_diagnosis = LearningDiagnosis(
        id="diag-empty", stu_id=1, run_id="run1", attempt_id="attempt0", status="completed",
        evidence_digest="empty", started_at=datetime(2026, 12, 17),
        result={"summary": "  ", "observations": [], "hypotheses": {}, "teaching": {}})
    other_diagnosis = LearningDiagnosis(
        id="diag2", stu_id=2, run_id="run2", attempt_id="attempt2", status="completed",
        evidence_digest="hash", started_at=datetime(2026, 12, 18),
        result={"summary": "他人诊断"})
    public = Question(question_id=1, course_id=7, is_public=True, question_type="选择",
                      question_description="栈的次序", question_answer="A",
                      question_options=["后进先出", "先进先出"], question_difficulty=1,
                      question_explanation="栈后进先出", kg_node_name="栈", kg_node_uid="stack")
    owned = Question(question_id=2, course_id=7, owner_id=1, is_public=False, question_type="选择",
                     question_description="本人私有题", question_answer="A", question_difficulty=1,
                     kg_node_name="栈", kg_node_uid="stack")
    foreign = Question(question_id=3, course_id=7, owner_id=2, is_public=False, question_type="选择",
                       question_description="栈的次序", question_answer="A", question_difficulty=1,
                       kg_node_name="栈", kg_node_uid="stack")
    records = [
        ExerciseRecord(do_id=101, question_id=1, stu_id=1, course_id=7, kg_id=1,
                       kg_node_name="栈", do_stu_answer="B", do_isTrue=False),
        ExerciseRecord(do_id=102, question_id=1, stu_id=1, course_id=7, kg_id=1,
                       kg_node_name="栈", do_stu_answer="A", do_isTrue=True),
        ExerciseRecord(do_id=105, question_id=2, stu_id=1, course_id=7, kg_id=1,
                       kg_node_name="栈", do_stu_answer="B", do_isTrue=False),
        ExerciseRecord(do_id=201, question_id=3, stu_id=2, course_id=7, kg_id=1,
                       kg_node_name="栈", do_stu_answer="B", do_isTrue=False),
    ]
    documents = [
        SourceDocument(id=1, owner_id=1, kg_graph_id=1, filename="栈讲义.md",
                       content="栈的应用：先进后出。"),
        SourceDocument(id=2, owner_id=2, kg_graph_id=1, filename="栈讲义.md",
                       content="他人资料：先进先出。"),
        SourceDocument(id=3, owner_id=1, kg_graph_id=1, filename="队列.md",
                       content="队列先进先出。"),
    ]
    db.add_all([run, other_run, diagnosis, empty_diagnosis, other_diagnosis, public, owned, foreign,
                *records, *documents])
    await db.commit()


def add_app(db, app_id, uid, source, *, head=1, favorite=None, state=None):
    app = App(id=app_id, stu_id=uid, source=source, head=head, favorite=favorite, updated=1)
    version = Version(app_id=app_id, version=1, stu_id=uid, parent=None, title="实验",
                      instruction="生成实验", artifact=ARTIFACT, digest=digest(ARTIFACT),
                      verification={}, state=state)
    db.add_all([app, version])
    return app


async def planning_answer(monkeypatch, counter):
    async def fake(self, path, payload, **kwargs):
        counter.append(path)
        return {"answer": f"当前计数为 {payload['context']['snapshot'].get('count')}。"}
    monkeypatch.setattr("app.services.planning_client.PlanningClient._post", fake)


async def _material_lifecycle(monkeypatch):
    engine, session, current, client = await _prepare(monkeypatch)
    calls = []
    await planning_answer(monkeypatch, calls)
    async with session() as db:
        add_app(db, "app-material", 1, {"kind": "material", "id": "1"}, favorite=1, state=dict(STATE))
        add_app(db, "app-other-material", 2, {"kind": "material", "id": "2"}, state=dict(STATE))
        await db.commit()
    try:
        async with client:
            detail = await client.get("/a/app-material/versions/1")
            assert detail.status_code == 200, detail.text
            assert detail.json()["source"]["kind"] == "material"
            assert detail.json()["source"]["id"] == "1"
            assert (await client.get("/a?kind=material&source_id=1")).json()["items"][0]["app_id"] == "app-material"

            job = await client.post("/a/jobs", json={
                "request_id": "material-job", "mode": "explicit", "instruction": "资料实验",
                "source": {"kind": "material", "id": "1"}})
            assert job.status_code == 202, job.text
            job_id = job.json()["job_id"]
            assert (await client.get(f"/a/jobs/{job_id}")).status_code == 200
            # 换源：原文被替换后，早先任务绑定的修订失效；换回同一原文才恢复。
            async with session() as db:
                document = await db.get(SourceDocument, 1)
                document.content = "栈的新应用：内容已替换。"
                await db.commit()
            assert (await client.get(f"/a/jobs/{job_id}")).status_code == 404
            async with session() as db:
                document = await db.get(SourceDocument, 1)
                document.content = "栈的应用：先进后出。"
                await db.commit()
            assert (await client.get(f"/a/jobs/{job_id}")).status_code == 200
            assert (await client.put("/a/app-material/favorite",
                                     json={"version": 1, "favorite": True})).status_code == 200
            restored = await client.post("/a/app-material/restore", json={
                "request_id": "material-restore", "target_version": 1, "expected_head": 1})
            assert restored.status_code == 200, restored.text
            assert restored.json()["version"] == 2
            explained = await client.post("/a/app-material/versions/2/explain",
                                          json={"question": "现在呢", "revision": 1})
            assert explained.status_code == 200, explained.text
            assert explained.json()["answer"] == "当前计数为 1。"
            assert len(calls) == 1

            # 资料删除即来源撤销；所有派生读取必须同时失效。
            async with session() as db:
                await db.delete(await db.get(SourceDocument, 1))
                await db.commit()

            for path in ("/a/app-material/versions/2", "/a/app-material/versions",
                         f"/a/jobs/{job_id}"):
                assert (await client.get(path)).status_code in (404,), path
            assert (await client.put("/a/app-material/favorite",
                                     json={"version": 1, "favorite": False})).status_code == 404
            assert (await client.post("/a/app-material/restore", json={
                "request_id": "revoked-restore", "target_version": 1,
                "expected_head": 2})).status_code == 404
            assert (await client.post("/a/app-material/versions/2/explain",
                                      json={"question": "还能解释吗", "revision": 1})).status_code == 404
            assert (await client.post("/a/jobs", json={
                "request_id": "revoked-job", "mode": "explicit", "instruction": "再来",
                "source": {"kind": "material", "id": "1"}})).status_code == 404
            assert len(calls) == 1
            listed = (await client.get("/a?kind=material&source_id=1")).json()
            assert listed["items"] == []

            # 他人同名资料仍归本人；同一份 filename 不能串号。
            current["id"] = 2
            assert (await client.get("/a/app-material/versions/1")).status_code == 404
            assert (await client.get("/a/app-other-material/versions/1")).status_code == 200
            assert (await client.post("/a/jobs", json={
                "request_id": "cross-account", "mode": "explicit", "instruction": "跨号",
                "source": {"kind": "material", "id": "1"}})).status_code == 404
            other_job = await client.post("/a/jobs", json={
                "request_id": "own-material", "mode": "explicit", "instruction": "本人资料",
                "source": {"kind": "material", "id": "2"}})
            assert other_job.status_code == 202
            assert (await client.get("/a?kind=material&source_id=1")).json()["items"] == []
            assert (await client.get("/a?kind=material&source_id=2")).json()["items"][0]["app_id"] == "app-other-material"
    finally:
        await client.aclose()
        await engine.dispose()


async def _wrong_lifecycle(monkeypatch):
    engine, session, current, client = await _prepare(monkeypatch)
    async with session() as db:
        add_app(db, "app-wrong", 1, {"kind": "wrong", "id": "101"}, state=dict(STATE))
        add_app(db, "app-replaced", 1, {"kind": "wrong", "id": "105"}, state=dict(STATE))
        add_app(db, "app-other-wrong", 2, {"kind": "wrong", "id": "201"}, state=dict(STATE))
        await db.commit()
    try:
        async with client:
            assert (await client.get("/a/app-wrong/versions/1")).status_code == 200
            job = await client.post("/a/jobs", json={
                "request_id": "wrong-job", "mode": "explicit", "instruction": "错题实验",
                "source": {"kind": "wrong", "id": "101"}})
            assert job.status_code == 202
            assert (await client.get(f"/a/jobs/{job.json()['job_id']}")).status_code == 200

            # 同一作答后来被判为正确：旧来源立即失效，另一个错题仍可换源。
            async with session() as db:
                record = await db.get(ExerciseRecord, 101)
                record.do_isTrue = True
                await db.commit()
            for path in ("/a/app-wrong/versions/1", f"/a/jobs/{job.json()['job_id']}"):
                assert (await client.get(path)).status_code == 404
            assert (await client.put("/a/app-wrong/favorite",
                                     json={"version": 1, "favorite": True})).status_code == 404
            assert (await client.post("/a/app-wrong/restore", json={
                "request_id": "wrong-restore", "target_version": 1,
                "expected_head": 1})).status_code == 404
            assert (await client.post("/a/app-wrong/versions/1/explain",
                                      json={"question": "还有效吗", "revision": 1})).status_code == 404
            assert (await client.post("/a/jobs", json={
                "request_id": "wrong-again", "mode": "explicit", "instruction": "再来",
                "source": {"kind": "wrong", "id": "101"}})).status_code == 404
            assert (await client.get("/a?kind=wrong&source_id=101")).json()["items"] == []
            assert (await client.get("/a?kind=wrong&source_id=105")).json()["items"][0]["app_id"] == "app-replaced"

            current["id"] = 2
            assert (await client.get("/a/app-wrong/versions/1")).status_code == 404
            assert (await client.get("/a/app-replaced/versions/1")).status_code == 404
            assert (await client.get("/a/app-other-wrong/versions/1")).status_code == 200
            assert (await client.post("/a/jobs", json={
                "request_id": "other-wrong", "mode": "explicit", "instruction": "他人错题",
                "source": {"kind": "wrong", "id": "201"}})).status_code == 202
    finally:
        await client.aclose()
        await engine.dispose()


async def _diagnosis_lifecycle(monkeypatch):
    engine, session, current, client = await _prepare(monkeypatch)
    async with session() as db:
        add_app(db, "app-diagnosis", 1, {"kind": "diagnosis", "id": "diag1"}, state=dict(STATE))
        add_app(db, "app-empty", 1, {"kind": "diagnosis", "id": "diag-empty"}, state=dict(STATE))
        await db.commit()
    try:
        async with client:
            assert (await client.get("/a/app-diagnosis/versions/1")).status_code == 200
            # 空诊断没有证据，不能生成或读取派生内容。
            for path in ("/a/app-empty/versions/1", "/a/app-empty/versions"):
                assert (await client.get(path)).status_code == 404
            assert (await client.post("/a/jobs", json={
                "request_id": "empty-diagnosis", "mode": "explicit", "instruction": "空诊断",
                "source": {"kind": "diagnosis", "id": "diag-empty"}})).status_code == 404

            job = await client.post("/a/jobs", json={
                "request_id": "diagnosis-job", "mode": "explicit", "instruction": "诊断实验",
                "source": {"kind": "diagnosis", "id": "diag1"}})
            assert job.status_code == 202
            job_id = job.json()["job_id"]
            assert (await client.get(f"/a/jobs/{job_id}")).status_code == 200

            async with session() as db:
                diagnosis = await db.get(LearningDiagnosis, "diag1")
                diagnosis.result = {"summary": "  ", "observations": []}
                await db.commit()
            for path in ("/a/app-diagnosis/versions/1", f"/a/jobs/{job_id}"):
                assert (await client.get(path)).status_code == 404, path
            assert (await client.put("/a/app-diagnosis/favorite",
                                     json={"version": 1, "favorite": True})).status_code == 404
            assert (await client.post("/a/app-diagnosis/restore", json={
                "request_id": "diag-restore", "target_version": 1,
                "expected_head": 1})).status_code == 404
            assert (await client.post("/a/app-diagnosis/versions/1/explain",
                                      json={"question": "还有吗", "revision": 1})).status_code == 404

            # 证据恢复后同一来源重新可用，证明撤销而不是永久删除。
            async with session() as db:
                diagnosis = await db.get(LearningDiagnosis, "diag1")
                diagnosis.result = {"summary": "入栈边界错误", "observations": [{"answer": "B"}]}
                await db.commit()
            assert (await client.get("/a/app-diagnosis/versions/1")).status_code == 200

            async with session() as db:
                diagnosis = await db.get(LearningDiagnosis, "diag1")
                diagnosis.status = "pending"
                await db.commit()
            assert (await client.get("/a/app-diagnosis/versions/1")).status_code == 404

            current["id"] = 2
            assert (await client.get("/a/app-diagnosis/versions/1")).status_code == 404
            assert (await client.post("/a/jobs", json={
                "request_id": "diag-cross", "mode": "explicit", "instruction": "跨号",
                "source": {"kind": "diagnosis", "id": "diag1"}})).status_code == 404
    finally:
        await client.aclose()
        await engine.dispose()


async def _independent_lock(monkeypatch):
    engine, session, current, client = await _prepare(monkeypatch)
    calls = []
    await planning_answer(monkeypatch, calls)
    async with session() as db:
        add_app(db, "app-lock", 1, {"kind": "material", "id": "1"}, state=dict(STATE))
        await db.commit()
    try:
        async with client:
            job = await client.post("/a/jobs", json={
                "request_id": "lock-job", "mode": "explicit", "instruction": "锁定前",
                "source": {"kind": "material", "id": "1"}})
            assert job.status_code == 202
            job_id = job.json()["job_id"]

            # 当前活动是未受助的独立验证：所有来源派生入口都必须拒绝。
            async with session() as db:
                db.add_all([
                    LearningRun(id="run-lock", stu_id=1, course_id=7, goal="栈", scope="章",
                                minutes=15, kg_id=1, node_name="栈", node_uid="stack",
                                status="active"),
                    LearningActivity(id="check1", stu_id=1, run_id="run-lock", position=1,
                                     resource_id="r", resource_version="1",
                                     mode="independent_check", status="pending"),
                ])
                await db.commit()

            checks = [
                client.get("/a/app-lock/versions/1"),
                client.get(f"/a/jobs/{job_id}"),
                client.put("/a/app-lock/favorite", json={"version": 1, "favorite": True}),
                client.post("/a/app-lock/restore", json={
                    "request_id": "lock-restore", "target_version": 1, "expected_head": 1}),
                client.post("/a/app-lock/versions/1/explain",
                            json={"question": "锁定期间", "revision": 1}),
                client.post("/a/jobs", json={
                    "request_id": "lock-submit", "mode": "explicit", "instruction": "锁定期间",
                    "source": {"kind": "material", "id": "1"}}),
            ]
            for check in checks:
                assert (await check).status_code == 409
            assert calls == []

            # 独立作答完成后恢复，旧任务与来源重新可用。
            async with session() as db:
                activity = await db.get(LearningActivity, "check1")
                activity.status = "completed"
                await db.commit()
            assert (await client.get("/a/app-lock/versions/1")).status_code == 200
            assert (await client.get(f"/a/jobs/{job_id}")).status_code == 200
            explained = await client.post("/a/app-lock/versions/1/explain",
                                          json={"question": "现在呢", "revision": 1})
            assert explained.status_code == 200
            assert len(calls) == 1
    finally:
        await client.aclose()
        await engine.dispose()
