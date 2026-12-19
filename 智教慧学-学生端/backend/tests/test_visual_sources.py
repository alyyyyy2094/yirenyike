"""真实 ORM 四入口授权及来源撤销回归，测试数据仅存在内存库。"""
import asyncio
from datetime import datetime

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.exercise_record import ExerciseRecord
from app.models.learning_run import LearningActivity, LearningAttempt, LearningDiagnosis, LearningRun
from app.models.question import Question
from app.models.source_document import SourceDocument
from app.models.teaching_runtime import LearningTurn
from app.services.visual_sources import resolve, enrich
from app.services.visual_store import source_data


@pytest.mark.parametrize("kind,key,field,expected", [
    ("workspace", "turn", "original", "请演示双栈"),
    ("wrong", "1", "submitted", "B"),
    ("diagnosis", "diag", "diagnosis", {"summary": "入栈边界错误"}),
    ("material", "1", "excerpt", "栈的应用"),
])
def test_four_sources(kind, key, field, expected):
    asyncio.run(check_source(dict(kind=kind, id=key), field, expected))


async def check_source(source, field, expected):
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            for model in (Question, ExerciseRecord, LearningRun, LearningDiagnosis, LearningActivity,
                          LearningAttempt, LearningTurn, SourceDocument):
                await conn.run_sync(model.__table__.create)
        session = async_sessionmaker(engine, expire_on_commit=False)
        async with session() as db:
            run = LearningRun(id="run", stu_id=1, course_id=1, goal="栈", scope="章",
                              minutes=15, kg_id=1, node_name="栈", node_uid="stack", status="active")
            diagnosis = LearningDiagnosis(id="diag", stu_id=1, run_id="run", status="completed",
                                          attempt_id="attempt", evidence_digest="hash",
                                          result={"summary":"入栈边界错误", "private":"不应投影"},
                                          started_at=datetime(2026, 12, 18))
            turn = LearningTurn(id="turn", stu_id=1, conversation_id="workspace", request_id="req",
                                payload_hash="hash", status="finished",
                                input={"course_id":1, "message":"请演示双栈"})
            doc = SourceDocument(id=1, owner_id=1, kg_graph_id=1, filename="讲义", content="栈的应用")
            question = Question(question_id=1, course_id=1, is_public=True, question_type="选择",
                                question_description="栈的次序", question_answer="A",
                                question_options=["后进先出", "先进先出"], question_difficulty=1)
            wrong = ExerciseRecord(do_id=1, question_id=1, stu_id=1, do_isTrue=False, do_stu_answer="B")
            db.add_all([run, diagnosis, turn, doc, question, wrong])
            await db.commit()

            data = await resolve(db, 1, source)
            assert data["context"][field] == expected
            if source["kind"] == "material":
                payload = dict(source=source, context=data["context"], selection="栈")
                await enrich(db, 1, payload)
                assert payload["context"]["selection_start"] == 0
                doc.content = "第一章栈" + "空" * 6100 + "第二章栈"
                await db.commit()
                data = await resolve(db, 1, source)
                payload["context"] = data["context"]
                await enrich(db, 1, payload)
                assert data["context"]["excerpt"] == "栈"
                assert "多次" in data["context"]["requirement"]
                payload["selection"] = "第二章"
                payload["context"] = (await resolve(db, 1, source))["context"]
                await enrich(db, 1, payload)
                ctx = payload["context"]
                assert ctx["excerpt"][ctx["selection_start"]:] == "第二章栈"
                assert ctx["excerpt_truncated"]
            bound = dict(source, revision=data["revision"])
            with pytest.raises(HTTPException) as other:
                await resolve(db, 2, source)
            assert other.value.status_code == 404

            if source["kind"] == "wrong":
                wrong.do_isTrue = None
                wrong.do_score = 5
                await db.commit()
                assert (await resolve(db, 1, source))["context"]["submitted"] == "B"
                wrong.do_score = 6
                await db.commit()
                with pytest.raises(HTTPException):
                    await resolve(db, 1, source)
                wrong.do_isTrue = False
            if source["kind"] == "diagnosis":
                diagnosis.result = {"summary": "  ", "observations": []}
                await db.commit()
                with pytest.raises(HTTPException):
                    await resolve(db, 1, source)
                diagnosis.result = {"summary": "入栈边界错误"}

            activity = LearningActivity(id="a", stu_id=1, run_id="run", position=1,
                                        resource_id="r", resource_version="1", mode="independent_check")
            db.add(activity)
            await db.commit()
            with pytest.raises(HTTPException) as guarded:
                await resolve(db, 1, source)
            assert guarded.value.status_code == 409

            activity.status = "completed"
            doc.content = "修改后的讲义"
            wrong.do_isTrue = True
            diagnosis.status = "pending"
            turn.deleted_at = datetime(2026, 12, 18)
            await db.commit()
            with pytest.raises(HTTPException) as revoked:
                await source_data(db, 1, bound)
            assert revoked.value.status_code == 404
    finally:
        await engine.dispose()
