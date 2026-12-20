"""错题、诊断、资料三入口来源校验：仅用内存 SQLite 与合成双账号。"""
import asyncio
from datetime import datetime

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.exercise_record import ExerciseRecord
from app.models.learning_run import (
    LearningActivity, LearningAttempt, LearningDiagnosis, LearningRun,
)
from app.models.question import Question
from app.models.source_document import SourceDocument
from app.models.teaching_runtime import LearningTurn
from app.services.visual_sources import enrich, resolve
from app.services.visual_store import source_data

LONG_TEXT = "前" * 6100 + "唯一目标片段" + "后文"
MODELS = (Question, ExerciseRecord, LearningRun, LearningDiagnosis, LearningActivity,
          LearningAttempt, LearningTurn, SourceDocument)


def _run(scenario):
    asyncio.run(_with_db(scenario))


async def _with_db(scenario):
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            for model in MODELS:
                await conn.run_sync(model.__table__.create)
        session = async_sessionmaker(engine, expire_on_commit=False)
        async with session() as db:
            await seed(db)
            await scenario(db)
    finally:
        await engine.dispose()


async def seed(db):
    run = LearningRun(id="run1", stu_id=1, course_id=7, goal="栈", scope="章", minutes=15,
                      kg_id=1, node_name="栈", node_uid="stack", status="completed")
    other_run = LearningRun(id="run2", stu_id=2, course_id=7, goal="栈", scope="章", minutes=15,
                            kg_id=1, node_name="栈", node_uid="stack", status="completed")
    diagnosis = LearningDiagnosis(
        id="diag1", stu_id=1, run_id="run1", attempt_id="attempt1", status="completed",
        evidence_digest="hash", started_at=datetime(2026, 12, 18),
        result={"summary": "入栈边界错误", "observations": [{"answer": "B"}], "private": "不应投影"})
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
                       question_description="他人私有题", question_answer="A", question_difficulty=1,
                       kg_node_name="栈", kg_node_uid="stack")
    records = [
        ExerciseRecord(do_id=1, question_id=1, stu_id=1, course_id=7, kg_id=1, kg_node_name="栈",
                       do_stu_answer="B", do_isTrue=False),
        ExerciseRecord(do_id=2, question_id=1, stu_id=1, course_id=7, kg_id=1, kg_node_name="栈",
                       do_stu_answer="A", do_isTrue=True),
        ExerciseRecord(do_id=3, question_id=1, stu_id=1, course_id=7, kg_id=1, kg_node_name="栈",
                       do_stu_answer="", do_isTrue=False),
        ExerciseRecord(do_id=4, question_id=1, stu_id=1, course_id=7, kg_id=1, kg_node_name="栈",
                       do_stu_answer="__skipped__", do_isTrue=None, do_score=None),
        ExerciseRecord(do_id=5, question_id=1, stu_id=1, course_id=7, kg_id=1, kg_node_name="栈",
                       do_stu_answer="C", do_isTrue=None, do_score=0.0),
        ExerciseRecord(do_id=6, question_id=1, stu_id=2, course_id=7, kg_id=1, kg_node_name="栈",
                       do_stu_answer="B", do_isTrue=False),
        ExerciseRecord(do_id=7, question_id=2, stu_id=1, course_id=7, kg_id=1, kg_node_name="栈",
                       do_stu_answer="B", do_isTrue=False),
        ExerciseRecord(do_id=8, question_id=3, stu_id=1, course_id=7, kg_id=1, kg_node_name="栈",
                       do_stu_answer="B", do_isTrue=False),
        ExerciseRecord(do_id=9, question_id=1, stu_id=1, course_id=7, kg_id=1, kg_node_name="栈",
                       do_stu_answer="   ", do_isTrue=False),
    ]
    documents = [
        SourceDocument(id=1, owner_id=1, kg_graph_id=1, filename="栈讲义.md", content="栈的应用：先进后出。"),
        SourceDocument(id=2, owner_id=2, kg_graph_id=1, filename="他人.md", content="他人资料"),
        SourceDocument(id=3, owner_id=1, kg_graph_id=1, filename="重复.md",
                       content="栈A" + "空" * 50 + "栈B"),
        SourceDocument(id=4, owner_id=1, kg_graph_id=1, filename="长文.md", content=LONG_TEXT),
        SourceDocument(id=5, owner_id=1, kg_graph_id=1, filename="空.md", content=None),
    ]
    db.add_all([run, other_run, diagnosis, other_diagnosis, public, owned, foreign,
                *records, *documents])
    await db.commit()


def test_wrong_binds_real_record_and_rejects_unusable():
    async def scenario(db):
        data = await resolve(db, 1, {"kind": "wrong", "id": "1"})
        context = data["context"]
        assert context["question"] == "栈的次序"
        assert context["submitted"] == "B"
        assert context["answer"] == "A"
        assert context["explanation"] == "栈后进先出"
        assert context["topic"] == "栈"
        assert "推测" in context["requirement"]
        assert data["pending"] is False

        for record_id in ("2", "3", "4", "6", "8", "9", "999"):
            with pytest.raises(HTTPException) as exc:
                await resolve(db, 1, {"kind": "wrong", "id": record_id})
            assert exc.value.status_code == 404

        assert (await resolve(db, 1, {"kind": "wrong", "id": "5"}))["context"]["submitted"] == "C"
        assert (await resolve(db, 1, {"kind": "wrong", "id": "7"}))["context"]["question"] == "本人私有题"
        with pytest.raises(HTTPException) as other:
            await resolve(db, 2, {"kind": "wrong", "id": "1"})
        assert other.value.status_code == 404

    _run(scenario)


def test_diagnosis_requires_completed_own_evidence():
    async def scenario(db):
        data = await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
        assert data["context"]["diagnosis"] == {
            "summary": "入栈边界错误", "observations": [{"answer": "B"}],
        }
        assert data["context"]["topic"] == "栈"
        for student, source_id in ((2, "diag1"), (1, "diag2")):
            with pytest.raises(HTTPException) as exc:
                await resolve(db, student, {"kind": "diagnosis", "id": source_id})
            assert exc.value.status_code == 404

        diagnosis = await db.get(LearningDiagnosis, "diag1")
        run = await db.get(LearningRun, "run1")
        original = diagnosis.result
        diagnosis.status = "pending"
        await db.commit()
        with pytest.raises(HTTPException):
            await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
        diagnosis.status = "completed"
        run.stu_id = 2
        await db.commit()
        with pytest.raises(HTTPException):
            await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
        run.stu_id = 1

        empties = [
            {"summary": "  ", "observations": [], "hypotheses": {}, "teaching": {}},
            {"summary": "", "observations": [{}], "teaching": {"background": []}},
            {"summary": "", "observations": [{"answer": "   "}]},
            {"summary": "", "teaching": {"skills": []}},
            "不是对象",
        ]
        for value in empties:
            diagnosis.result = value
            await db.commit()
            with pytest.raises(HTTPException) as exc:
                await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
            assert exc.value.status_code == 404

        for value in (
            {"summary": "", "observations": [{"score": 0}]},
            {"summary": "", "observations": [0]},
            {"summary": "", "observations": [{"correct": False}]},
        ):
            diagnosis.result = value
            await db.commit()
            assert (await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"}))["context"]["diagnosis"] == value

        diagnosis.result = original
        await db.commit()

    _run(scenario)


def test_material_owner_parsing_and_excerpt():
    async def scenario(db):
        data = await resolve(db, 1, {"kind": "material", "id": "1"})
        assert data["context"]["filename"] == "栈讲义.md"
        assert data["context"]["excerpt"] == "栈的应用：先进后出。"
        assert data["context"]["excerpt_truncated"] is False
        assert data["context"]["content_digest"]

        for student, source_id in ((2, "1"), (1, "2"), (1, "5")):
            with pytest.raises(HTTPException) as exc:
                await resolve(db, student, {"kind": "material", "id": source_id})
            assert exc.value.status_code == 404

        document = await db.get(SourceDocument, 1)
        document.content = "   "
        await db.commit()
        with pytest.raises(HTTPException):
            await resolve(db, 1, {"kind": "material", "id": "1"})
        document.content = "栈的应用：先进后出。"
        await db.commit()

    _run(scenario)


def test_material_duplicate_selection_and_beyond_window():
    async def scenario(db):
        duplicate = (await resolve(db, 1, {"kind": "material", "id": "3"}))["context"]
        payload = dict(source={"kind": "material", "id": "3"}, context=duplicate, selection="栈")
        await enrich(db, 1, payload)
        assert duplicate["excerpt"] == "栈"
        assert duplicate["excerpt_truncated"] is True
        assert "多次" in duplicate["requirement"]
        assert "selection_start" not in duplicate

        data = await resolve(db, 1, {"kind": "material", "id": "4"})
        assert "唯一目标片段" not in data["context"]["excerpt"]
        payload = dict(source={"kind": "material", "id": "4"}, context=data["context"],
                       selection="唯一目标片段")
        await enrich(db, 1, payload)
        context = payload["context"]
        assert context["excerpt_start"] > 0
        assert context["excerpt"][context["selection_start"]:].startswith("唯一目标片段")
        assert context["excerpt_truncated"] is True

        payload["selection"] = "不存在的片段"
        with pytest.raises(HTTPException) as missing:
            await enrich(db, 1, payload)
        assert missing.value.status_code == 409
        payload["selection"] = "   "
        with pytest.raises(HTTPException):
            await enrich(db, 1, payload)

    _run(scenario)


def test_material_change_between_resolve_and_enrich():
    async def scenario(db):
        data = await resolve(db, 1, {"kind": "material", "id": "1"})
        bound = {"kind": "material", "id": "1", "revision": data["revision"]}
        document = await db.get(SourceDocument, 1)
        document.content = "栈的新应用：仍然包含选区"
        await db.commit()

        with pytest.raises(HTTPException) as changed:
            await source_data(db, 1, bound)
        assert changed.value.status_code == 404

        payload = dict(source={"kind": "material", "id": "1"}, context=data["context"], selection="栈")
        with pytest.raises(HTTPException) as replaced:
            await enrich(db, 1, payload)
        assert replaced.value.status_code == 409
        assert "原文已变化" in replaced.value.detail

        payload.pop("selection")
        with pytest.raises(HTTPException) as no_selection:
            await enrich(db, 1, payload)
        assert no_selection.value.status_code == 409

        document.content = "再次修改"
        await db.commit()
        await db.delete(document)
        await db.commit()
        with pytest.raises(HTTPException) as removed:
            await enrich(db, 1, payload)
        assert removed.value.status_code == 404

    _run(scenario)


def test_material_switch_does_not_reuse_other_selection():
    async def scenario(db):
        data = await resolve(db, 1, {"kind": "material", "id": "1"})
        payload = dict(source={"kind": "material", "id": "1"}, context=data["context"],
                       selection="他人资料")
        with pytest.raises(HTTPException) as stale:
            await enrich(db, 1, payload)
        assert stale.value.status_code == 409
        assert stale.value.detail == "选区与当前资料不一致"

        payload["selection"] = "先进后出"
        await enrich(db, 1, payload)
        assert "先进后出" in payload["context"]["excerpt"]
        assert payload["context"]["selection_start"] == 5

        other = await resolve(db, 1, {"kind": "material", "id": "3"})
        payload = dict(source={"kind": "material", "id": "3"}, context=other["context"],
                       selection="栈B")
        await enrich(db, 1, payload)
        assert payload["context"]["excerpt"].endswith("栈B")
        assert "多次" not in payload["context"].get("requirement", "")

    _run(scenario)


def test_revision_binding_and_record_switch():
    async def scenario(db):
        first = await resolve(db, 1, {"kind": "wrong", "id": "1"})
        second = await resolve(db, 1, {"kind": "wrong", "id": "5"})
        assert first["revision"] != second["revision"]
        assert first["context"]["submitted"] != second["context"]["submitted"]

        with pytest.raises(HTTPException) as mismatched:
            await source_data(db, 1, {"kind": "wrong", "id": "1", "revision": second["revision"]})
        assert mismatched.value.status_code == 404
        assert (await source_data(db, 1, {"kind": "wrong", "id": "1", "revision": first["revision"]}))

        for kind, source_id, student in (
            ("wrong", "1", 2), ("diagnosis", "diag1", 2), ("material", "1", 2),
        ):
            with pytest.raises(HTTPException) as denied:
                await resolve(db, student, {"kind": kind, "id": source_id})
            assert denied.value.status_code == 404

    _run(scenario)


def test_independent_answer_guard_blocks_all_entries():
    async def scenario(db):
        run = LearningRun(id="run3", stu_id=1, course_id=7, goal="栈", scope="章", minutes=15,
                          kg_id=1, node_name="栈", node_uid="stack", status="active")
        activity = LearningActivity(id="check1", stu_id=1, run_id="run3", position=1,
                                    resource_id="r", resource_version="1",
                                    mode="independent_check", status="pending")
        db.add_all([run, activity])
        await db.commit()

        for kind, source_id in (("wrong", "1"), ("diagnosis", "diag1"), ("material", "1")):
            with pytest.raises(HTTPException) as blocked:
                await resolve(db, 1, {"kind": kind, "id": source_id})
            assert blocked.value.status_code == 409

        activity.status = "completed"
        await db.commit()
        for kind, source_id in (("wrong", "1"), ("diagnosis", "diag1"), ("material", "1")):
            assert (await resolve(db, 1, {"kind": kind, "id": source_id}))["revision"]

    _run(scenario)
