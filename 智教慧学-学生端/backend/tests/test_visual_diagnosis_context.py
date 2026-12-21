"""W11-C 诊断证据组织：真实 ORM 合成库、旧修订绑定与流水线请求捕获。"""
import asyncio
import hashlib
import json
from copy import deepcopy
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
from app.services import visual_pipeline as pipeline
from app.services.visual_diagnosis_context import (
    MAX_CONTEXT_BYTES, MAX_PROJECTION_BYTES, SCHEMA, bound_projection,
    build_diagnosis_context, context_size, has_usable_evidence,
)
from app.services.visual_sources import enrich, resolve
from app.services.visual_store import source_data

MODELS = (Question, ExerciseRecord, LearningRun, LearningDiagnosis, LearningActivity,
          LearningAttempt, LearningTurn, SourceDocument)
SECRETS = ("sk-live-secret", "traceback-body", "student@example.com", "evt-raw-2")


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
            await scenario(db)
    finally:
        await engine.dispose()


def _rich_result():
    return {
        "status": "hypotheses",
        "summary": "入栈与出栈边界混淆（摘要）",
        "observations": [
            {"evidence_id": "evt-raw-1", "correct": True, "assisted": False,
             "answer": "A", "reference_answer": "A", "body": "先入后出判断正确"},
            {"evidence_id": "evt-raw-2", "correct": False, "assisted": False,
             "answer": "D", "reference_answer": "B", "body": "第二次出栈位置错误", "score": 0.0},
            {"evidence_id": "evt-raw-3", "correct": False, "assisted": False,
             "answer": "D", "reference_answer": "B", "body": "第二次出栈位置错误", "score": 0.0},
            {"evidence_id": "evt-raw-4", "correct": True, "skill_id": "stack_top",
             "body": "同名能力一次通过"},
            {"evidence_id": "evt-raw-5", "correct": False, "skill_id": "stack_top",
             "body": "同名能力一次未通过"},
            {"evidence_id": "evt-raw-6", "correct": False, "skill_id": "state_tracking",
             "body": "状态追踪未通过"},
        ],
        "hypotheses": [
            {"statement": "可能把栈顶方向记反", "supporting_evidence_ids": ["evt-raw-2"],
             "uncertainty": "未核验", "confidence": "low", "private": "不应输出"},
        ],
        "skill_gaps": [
            {"statement": "待核验：状态更新遗漏", "skill_id": "state_tracking",
             "supporting_evidence_ids": ["evt-raw-6"], "uncertainty": "未核验",
             "confidence": "moderate"},
        ],
        "verification_needs": ["用两个元素核验栈顶", "核验一次比较操作后的状态"],
        "next_action": "independent_verification",
        "suggestion": "先画栈底和栈顶，再逐步记录操作前后状态。",
        "teaching": {
            "schema_version": "stack-teaching.v1",
            "observation": "本次选择D（4），参考B（2）。这只是输出差异，不能证明原因。",
            "skills": [{"skill_id": "stack_top", "title": "栈顶与后进先出",
                        "prerequisite": "先能按约定方向读取线性序列。"}],
            "background": ["本人同节点累计统计：作答2次、正确1次；这是聚合背景，不能反推本题原因。"],
            "assessment": {"summary": "本次核验已保存",
                           "skills": [{"skill_id": "stack_top", "correct": False,
                                       "feedback": "正确结果：B"}]},
            "model": "deepseek-chat",
            "model_input": {"token": "sk-live-secret"},
            "logs": ["traceback-body"],
        },
        "skill_checks": [{"id": "check1", "skill_id": "stack_top", "question": "当前栈[1,2]，出栈得到？",
                          "options": [{"value": "A", "text": "1"}, {"value": "B", "text": "2"}],
                          "expected": "B", "explanation": "正确结果B"}],
        "counterexample": "若先弹出栈底，则剩余顺序与目标序列冲突。",
        "conditions": ["按栈顶方向读取序列", "每次操作从上一终态开始"],
        "private": "不应输出",
        "token": "sk-live-secret",
        "model_input": {"traceback": "traceback-body"},
        "student_id": "student@example.com",
        "engine": "llm",
    }


def _legacy_projection(raw):
    return {k: v for k, v in raw.items()
            if k in {"summary", "observations", "hypotheses", "teaching"}}


def _legacy_revision(run, raw):
    data = dict(course_id=run.course_id, node_uid=run.node_uid, topic=run.node_name,
                diagnosis=_legacy_projection(raw),
                requirement="优先证据最强的薄弱点，设计补救实验和可跳过的探索挑战。")
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def _all_strings(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _all_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _all_strings(item)
    elif isinstance(value, str):
        yield value


async def seed(db, raw=None):
    run = LearningRun(id="run1", stu_id=1, course_id=7, goal="掌握栈的出入顺序", scope="章",
                      minutes=15, kg_id=1, node_name="栈", node_uid="stack", status="completed")
    other_run = LearningRun(id="run2", stu_id=2, course_id=7, goal="掌握栈的出入顺序", scope="章",
                            minutes=15, kg_id=1, node_name="栈", node_uid="stack",
                            status="completed")
    diagnosis = LearningDiagnosis(
        id="diag1", stu_id=1, run_id="run1", attempt_id="attempt1", status="completed",
        evidence_digest="hash", started_at=datetime(2026, 12, 21),
        result=raw if raw is not None else _rich_result())
    other = LearningDiagnosis(
        id="diag2", stu_id=2, run_id="run2", attempt_id="attempt2", status="completed",
        evidence_digest="hash", started_at=datetime(2026, 12, 21),
        result={"summary": "他人诊断"})
    turn = LearningTurn(id="turn1", stu_id=1, conversation_id="workspace", request_id="req",
                        payload_hash="hash", status="finished",
                        input={"course_id": 7, "message": "请演示双栈"})
    document = SourceDocument(id=1, owner_id=1, kg_graph_id=1, filename="栈讲义.md",
                              content="栈的应用：后进先出。")
    question = Question(question_id=1, course_id=7, is_public=True, question_type="选择",
                        question_description="栈的次序", question_answer="A",
                        question_options=["后进先出", "先进先出"], question_difficulty=1,
                        question_explanation="栈后进先出", kg_node_name="栈",
                        kg_node_uid="stack")
    wrong = ExerciseRecord(do_id=1, question_id=1, stu_id=1, course_id=7, kg_id=1,
                           kg_node_name="栈", do_stu_answer="B", do_isTrue=False)
    db.add_all([run, other_run, diagnosis, other, turn, document, question, wrong])
    await db.commit()
    return run, diagnosis


def test_prioritizes_observations_and_separates_speculation():
    raw = _rich_result()
    original = deepcopy(raw)
    context = build_diagnosis_context(raw, topic="栈", node_uid="stack", goal="掌握出入顺序")

    assert raw == original
    assert context["schema"] == SCHEMA
    assert context["subject"]["topic"] == "栈"
    assert context["focus"]["basis"] == "explicit_observation"
    assert context["focus"]["statement"] == "第二次出栈位置错误"
    assert context["focus"]["treat_as_fact"] is True
    assert context["observed"][0]["outcome"] == "failed"
    assert context["observed"][0]["facts"]["answer"] == "D"
    assert context["observed"][0]["facts"]["reference_answer"] == "B"
    assert context["observed"][0]["facts"]["score"] == 0.0
    assert "evidence_id" not in context["observed"][0]["facts"]

    duplicated = [item for item in context["observed"] if item["duplicate_count"] == 2]
    assert len(duplicated) == 1
    assert duplicated[0]["also_at"] == ["observations[2]"]

    conflicting = [item for item in context["observed"] if item["conflict_with"]]
    assert conflicting
    assert any(item["facts"].get("skill_id") == "stack_top" for item in conflicting)

    assert context["hypotheses"]
    assert all(item["basis"] == "speculative" and item["treat_as_fact"] is False
               for item in context["hypotheses"])
    assert all(ref.startswith("ev-") for item in context["hypotheses"]
               for ref in item["supporting_refs"])
    assert context["conditions"]
    assert any("栈顶方向" in item["text"] for item in context["conditions"])
    assert any("上一终态" in item["text"] for item in context["conditions"])
    assert context["counterexamples"][0]["text"].startswith("若先弹出栈底")
    assert context["remediation"]["action"] == "independent_verification"
    assert "栈底和栈顶" in context["remediation"]["suggestion"]
    assert len(context["remediation"]["verification_needs"]) == 2
    assert context["challenge"]["available"] is False
    assert context["challenge"]["optional"] is True and context["challenge"]["skip_allowed"] is True
    assert context["teaching"]["observation"].startswith("本次选择D")
    assert context["teaching"]["skills"][0]["prerequisite"] == "先能按约定方向读取线性序列。"
    assert context["teaching"]["assessment"]["skills"] == [{"skill_id": "stack_top", "correct": False}]
    assert context["background"][0]["basis"] == "soft_evidence"
    assert context["background"][0]["verified"] is False
    assert context["verification"]["checks"][0]["expected_omitted"] is True
    assert has_usable_evidence(context)
    sent_text = "\n".join(_all_strings(context))
    for secret in SECRETS:
        assert secret not in sent_text
    assert "expected" not in context["verification"]["checks"][0]
    assert "explanation" not in context["verification"]["checks"][0]
    assert "feedback" not in context["teaching"]["assessment"]


def test_only_speculation_and_zero_score_are_not_treated_as_fact():
    speculative = build_diagnosis_context({
        "summary": "可能把栈顶方向记反",
        "hypotheses": [{"statement": "可能把栈顶方向记反", "confidence": "low",
                        "uncertainty": "未核验"}],
        "suggestion": "先画栈底和栈顶。",
    })
    assert speculative["observed"] == []
    assert speculative["focus"]["basis"] == "speculative_hypothesis"
    assert speculative["focus"]["treat_as_fact"] is False
    assert speculative["hypotheses"][0]["basis"] == "speculative"
    assert speculative["challenge"]["skip_allowed"] is True

    zero = build_diagnosis_context({"observations": [{"body": "本次作答零分", "score": 0}]})
    assert zero["observed"][0]["facts"]["score"] == 0
    assert zero["observed"][0]["outcome"] == "zero_score"
    assert zero["focus"]["basis"] == "explicit_observation"
    assert "零分" in zero["focus"]["statement"]
    assert "不得替学生作答" in zero["guidance"]


def test_bounded_deterministic_and_projection_keeps_zero():
    long_body = "操作前后状态记录" * 200
    raw = {
        "summary": "摘要" * 500,
        "observations": [{"body": long_body, "correct": index % 2 == 0, "score": 0.0}
                          for index in range(40)],
        "hypotheses": [{"statement": "推测" * 100, "confidence": "low"} for _ in range(10)],
        "conditions": ["条件" * 100 for _ in range(10)],
        "counterexamples": ["反例" * 100 for _ in range(10)],
        "suggestion": "建议" * 500,
        "teaching": {"observation": "教学观察" * 200,
                     "background": ["背景" * 200 for _ in range(10)]},
    }
    original = deepcopy(raw)
    first = build_diagnosis_context(raw)
    second = build_diagnosis_context(raw)
    assert raw == original
    assert first == second
    assert context_size(first) <= MAX_CONTEXT_BYTES
    assert first["limits"]["truncated"] is True
    assert first["focus"] is not None
    assert first["conditions"] and first["counterexamples"]
    assert any(item["duplicate_count"] > 1 for item in first["observed"])

    bounded, truncated = bound_projection({"observations": [{"score": 0, "correct": False}]})
    assert bounded == {"observations": [{"score": 0, "correct": False}]}
    assert truncated is False
    assert bound_projection({"summary": "x" * 10000})[1] is True
    assert len(json.dumps(bound_projection({"summary": "长" * 10000})[0],
                          ensure_ascii=False).encode()) <= MAX_PROJECTION_BYTES


def test_empty_and_unusable_evidence_are_rejected():
    empty = build_diagnosis_context({})
    assert has_usable_evidence(empty) is False
    blocked = build_diagnosis_context({"observations": [{"token": "sk-live-secret",
                                                         "private": "x"}]})
    assert has_usable_evidence(blocked) is False

    async def scenario(db):
        diagnosis = await db.get(LearningDiagnosis, "diag1")
        for value in (
            {"summary": "  ", "observations": [], "hypotheses": {}, "teaching": {}},
            {"private": {"x": "不应输出"}},
            {"observations": [{"token": "sk-live-secret"}]},
        ):
            diagnosis.result = value
            await db.commit()
            with pytest.raises(HTTPException) as exc:
                await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
            assert exc.value.status_code == 404

    async def run_with_seed(db):
        await seed(db)
        await scenario(db)

    _run(run_with_seed)


def test_revision_binding_old_versions_and_revocation():
    async def scenario(db):
        run, _ = await seed(db)
        raw = _rich_result()
        data = await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
        assert data["revision"] == _legacy_revision(run, raw)
        projection = data["context"]["diagnosis"]
        assert projection["summary"] == raw["summary"]
        assert len(projection["observations"]) == len(raw["observations"])
        assert all("evidence_id" not in item for item in projection["observations"])
        assert "model" not in projection["teaching"]
        assert "model_input" not in projection["teaching"]
        assert "feedback" not in projection["teaching"]["assessment"]["skills"][0]
        assert data["context"]["diagnosis_context"]["schema"] == SCHEMA
        bound = {"kind": "diagnosis", "id": "diag1", "revision": data["revision"]}
        assert (await source_data(db, 1, bound))["context"]["diagnosis_context"]["schema"] == SCHEMA

        diagnosis = await db.get(LearningDiagnosis, "diag1")
        changed = deepcopy(raw)
        changed["observations"][1]["body"] = "改写后的观察"
        diagnosis.result = changed
        await db.commit()
        newer = await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
        assert newer["revision"] != data["revision"]
        with pytest.raises(HTTPException) as stale:
            await source_data(db, 1, bound)
        assert stale.value.status_code == 404

        diagnosis.result = raw
        await db.commit()
        diagnosis.status = "pending"
        await db.commit()
        with pytest.raises(HTTPException):
            await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
        diagnosis.status = "completed"
        await db.commit()

        with pytest.raises(HTTPException) as other:
            await resolve(db, 2, {"kind": "diagnosis", "id": "diag1"})
        assert other.value.status_code == 404

        run.stu_id = 2
        await db.commit()
        with pytest.raises(HTTPException):
            await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
        run.stu_id = 1
        await db.commit()

        active = LearningRun(id="run3", stu_id=1, course_id=7, goal="独立核验", scope="章",
                             minutes=15, kg_id=1, node_name="栈", node_uid="stack",
                             status="active")
        check = LearningActivity(id="check1", stu_id=1, run_id="run3", position=1,
                                 resource_id="r", resource_version="1",
                                 mode="independent_check", status="pending")
        db.add_all([active, check])
        await db.commit()
        with pytest.raises(HTTPException) as guarded:
            await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
        assert guarded.value.status_code == 409
        check.status = "completed"
        await db.commit()
        assert (await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"}))["revision"]

    _run(scenario)


def test_enrich_keeps_organized_diagnosis(monkeypatch):
    async def no_pack(*args, **kwargs):
        return None

    from app.services import kg_knowledge_pack
    monkeypatch.setattr(kg_knowledge_pack.KnowledgePackService, "build_for_turn", no_pack)

    async def scenario(db):
        await seed(db)
        data = await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
        payload = {"source": {"kind": "diagnosis", "id": "diag1"},
                   "context": deepcopy(data["context"]),
                   "instruction": "针对诊断重点设计补救实验"}
        await enrich(db, 1, payload)
        assert payload["context"]["diagnosis_context"] == data["context"]["diagnosis_context"]
        assert payload["context"]["diagnosis"] == data["context"]["diagnosis"]

    _run(scenario)


def test_pipeline_receives_bounded_sanitized_diagnosis(monkeypatch):
    captured = []

    async def call(self, path, payload, **kwargs):
        captured.append((path.split("/")[-1], deepcopy(payload)))
        if path.endswith("/plan"):
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": []}}
        raise AssertionError(path)

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)

    async def scenario(db):
        await seed(db)
        data = await resolve(db, 1, {"kind": "diagnosis", "id": "diag1"})
        result = await pipeline.generate(dict(
            stu_id=1, source={"kind": "diagnosis", "id": "diag1"}, mode="explicit",
            instruction="针对诊断重点设计补救实验", context=deepcopy(data["context"])))
        assert result == []
        assert [phase for phase, _ in captured] == ["plan"]
        received = captured[0][1]["context"]
        assert received["diagnosis_context"]["schema"] == SCHEMA
        assert received["diagnosis_context"]["focus"]["basis"] == "explicit_observation"
        assert len(json.dumps(received["diagnosis_context"], ensure_ascii=False).encode()) <= MAX_CONTEXT_BYTES
        assert len(json.dumps(received["diagnosis"], ensure_ascii=False).encode()) <= MAX_PROJECTION_BYTES
        text = json.dumps(received, ensure_ascii=False)
        for secret in SECRETS:
            assert secret not in text
        assert received["diagnosis_context"]["hypotheses"]
        assert received["diagnosis_context"]["challenge"]["skip_allowed"] is True

    _run(scenario)


def test_other_three_entries_unchanged():
    async def scenario(db):
        await seed(db)
        workspace = await resolve(db, 1, {"kind": "workspace", "id": "turn1"})
        assert "diagnosis_context" not in workspace["context"]
        legacy = {"input_hash": "hash", "message": "请演示双栈"}
        assert workspace["revision"] == hashlib.sha256(
            json.dumps(legacy, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

        wrong = await resolve(db, 1, {"kind": "wrong", "id": "1"})
        assert "diagnosis_context" not in wrong["context"]
        assert wrong["context"]["submitted"] == "B"
        assert wrong["revision"] == hashlib.sha256(
            json.dumps(wrong["context"], sort_keys=True, ensure_ascii=False).encode()).hexdigest()

        material = await resolve(db, 1, {"kind": "material", "id": "1"})
        assert "diagnosis_context" not in material["context"]
        assert material["context"]["excerpt"] == "栈的应用：后进先出。"
        assert material["revision"] == hashlib.sha256(
            json.dumps(material["context"], sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    _run(scenario)


def test_nested_sensitive_aliases_and_oversized_fields():
    raw = {"observations": [{"text": "已观察", "accessToken": "FAKE", "studentEmail": "FAKE",
                             "APIKey": "FAKE", "studentAPIKey": "FAKE", "correct-answer": "FAKE",
                             "correct_answer": "FAKE", "x" * 20000: "FAKE"}]}
    legacy, _ = bound_projection(raw)
    organized = build_diagnosis_context(raw)
    assert "FAKE" not in json.dumps([legacy, organized])
    assert context_size(organized) <= MAX_CONTEXT_BYTES
    nested = {"observations": [{str(i): {str(j): "值" * 100 for j in range(16)} for i in range(16)}]}
    assert context_size(bound_projection(nested)[0]) <= MAX_PROJECTION_BYTES


@pytest.mark.parametrize("extra", [
    {"conditions": [str(i) for i in range(9)]},
    {"counterexamples": [str(i) for i in range(7)]},
    {"conditions": ["长" * 201]},
    {"teaching": {"skills": [{"prerequisite": str(i)} for i in range(7)]}},
])
def test_critical_loss_keeps_revision_but_blocks_generation(extra):
    async def scenario(db):
        run, _ = await seed(db)
        raw = {"summary": "观察到重复访问", **extra}
        diagnosis = await db.get(LearningDiagnosis, "diag1")
        diagnosis.result = raw
        await db.commit()
        source = {"kind": "diagnosis", "id": "diag1"}
        data = await resolve(db, 1, source)
        assert data["revision"] == _legacy_revision(run, raw)
        assert data["context"]["diagnosis_context"]["limits"]["critical_loss"]
        with pytest.raises(HTTPException) as exc:
            await enrich(db, 1, {"source": source, "context": data["context"]})
        assert exc.value.status_code == 422

    _run(scenario)
