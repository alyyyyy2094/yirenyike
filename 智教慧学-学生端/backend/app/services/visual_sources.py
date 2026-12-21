"""四个入口共用的只读投影。每次访问从本人记录重建，客户端不提供事实。"""
import hashlib
import json

from fastapi import HTTPException
from sqlalchemy import select

from app.models.exercise_record import ExerciseRecord as Record
from app.models.question import Question
from app.models.learning_run import LearningDiagnosis as Diagnosis, LearningRun as Run
from app.models.source_document import SourceDocument as Document
from app.services.generated_visual_service import _owned_turn
from app.services.generated_visuals import public_authoritative_data
from app.services.learning_result_rules import SKIPPED_ANSWER_SENTINEL, record_result
from app.services.learning_tool_registry import guard_independent
from app.services.visual_fit import scoped_evidence
from app.services.visual_diagnosis_context import (
    DIAGNOSIS_CONTEXT_KEYS, bound_projection, build_diagnosis_context, has_usable_evidence,
)


def _has_evidence(value) -> bool:
    """判断诊断证据是否非空：数字 0 是有效证据，空容器和纯空白不是。"""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, bool):
        return True
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, dict):
        return any(_has_evidence(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_has_evidence(item) for item in value)
    return bool(value)


async def resolve(db, stu_id: int, source: dict) -> dict:
    missing = HTTPException(404, "来源不可用")
    kind, key = source["kind"], str(source["id"])
    await guard_independent(db, stu_id)
    revision_data = None
    if kind in {"material", "wrong"}:
        if not key.isascii() or not key.isdecimal() or len(key) > 18:
            raise missing
        key = int(key)
    if kind == "workspace":
        turn = await _owned_turn(db, stu_id, key)
        if turn.cancel_requested or turn.status in {"failed", "cancelled", "waiting"}:
            raise missing
        message = (turn.input or {}).get("message") or ""
        facts = scoped_evidence(message, public_authoritative_data(turn.result or {}))
        context = dict(original=message, evidence=facts, course_id=(turn.input or {}).get("course_id"))
    elif kind == "wrong":
        pair = (await db.execute(select(Record, Question).join(
            Question, Record.question_id == Question.question_id).where(
            Record.do_id == key, Record.stu_id == stu_id,
            (Question.is_public.is_(True) | (Question.owner_id == stu_id))))).first()
        if not pair:
            raise missing
        record, q = pair
        submitted = record.do_stu_answer or ""
        stripped = submitted.strip()
        if record_result(record) != "wrong" or not stripped or stripped == SKIPPED_ANSWER_SENTINEL:
            raise missing
        context = dict(course_id=q.course_id, node_uid=q.kg_node_uid, question=q.question_description, options=q.question_options,
                       submitted=submitted, answer=q.question_answer,
                       explanation=q.question_explanation, topic=q.kg_node_name,
                       requirement="保留题设，演示正确过程并对比本人答案，推测步骤标明推测。")
    elif kind == "diagnosis":
        pair = (await db.execute(select(Diagnosis, Run).join(
            Run, Run.id == Diagnosis.run_id).where(
            Diagnosis.id == key, Diagnosis.stu_id == stu_id, Run.stu_id == stu_id,
            Diagnosis.status == "completed"))).first()
        if not pair:
            raise missing
        diagnosis, run = pair
        raw = diagnosis.result if isinstance(diagnosis.result, dict) else {}
        # 旧版兼容投影仍固定为四个字段，修订摘要继续只绑定这四项，已有版本可继续访问。
        projection = {k: v for k, v in raw.items()
                      if k in {"summary", "observations", "hypotheses", "teaching"}}
        if not _has_evidence(projection):
            raise missing
        # 生成上下文可读取同一条本人诊断的补救建议和核验需求；不改变上面的修订口令。
        generation = {k: v for k, v in raw.items()
                      if k in DIAGNOSIS_CONTEXT_KEYS}
        if not _has_evidence(generation):
            generation = projection
        organized = build_diagnosis_context(
            generation, topic=run.node_name, node_uid=run.node_uid, goal=run.goal)
        if not has_usable_evidence(organized) and not organized["limits"].get("critical_loss"):
            raise missing
        requirement = "优先证据最强的薄弱点，设计补救实验和可跳过的探索挑战。"
        revision_data = dict(course_id=run.course_id, node_uid=run.node_uid, topic=run.node_name,
                             diagnosis=projection, requirement=requirement)
        legacy, legacy_truncated = bound_projection(projection)
        if legacy_truncated:
            organized["limits"]["legacy_projection_truncated"] = True
            organized["limits"]["truncated"] = True
        context = dict(revision_data, diagnosis=legacy, diagnosis_context=organized)
    elif kind == "material":
        doc = await db.scalar(select(Document).where(Document.id == key, Document.owner_id == stu_id))
        if not doc or not (doc.content or "").strip():
            raise missing
        context = dict(filename=doc.filename, excerpt=doc.content[:6000], excerpt_truncated=len(doc.content) > 6000,
                       content_digest=hashlib.sha256(doc.content.encode()).hexdigest())
    else:
        raise missing
    # 并行生成时文字演算可能稍后落库。绑定输入修订，不因同一回合补齐回答失效。
    # 诊断分支已按旧版四字段投影固定修订口令，这里不能覆盖。
    if revision_data is None:
        revision_data = context
    if kind == "workspace":
        revision_data = {"input_hash": turn.payload_hash, "message": message}
    digest = hashlib.sha256(json.dumps(revision_data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {"revision": digest, "context": context,
            "pending": kind == "workspace" and turn.status != "finished"}


async def enrich(db, uid, payload):
    """只在生成时按现有权限重取来源并构建知识小包，不在每次轮询时查询图谱。"""
    from app.services.kg_knowledge_pack import KnowledgePackService
    context = payload["context"]
    if payload["source"]["kind"] == "diagnosis":
        if context.get("diagnosis_context", {}).get("limits", {}).get("critical_loss"):
            raise HTTPException(422, "诊断关键条件或反例无法完整传递，请缩小范围后再生成")
    if payload["source"]["kind"] == "material":
        try:
            doc_id = int(payload["source"]["id"])
        except (TypeError, ValueError):
            raise HTTPException(404, "来源不可用")
        doc = await db.scalar(select(Document).where(Document.id == doc_id, Document.owner_id == uid))
        if not doc or not (doc.content or "").strip():
            raise HTTPException(404, "来源不可用")
        current = hashlib.sha256(doc.content.encode()).hexdigest()
        # resolve 与 enrich 之间原文可能被替换；后续步骤只能使用同一次读取的内容。
        if context.get("content_digest") and context["content_digest"] != current:
            raise HTTPException(409, "资料原文已变化，请重新载入后再生成")
        selection = payload.get("selection")
        if selection:
            if not selection.strip() or selection not in doc.content:
                raise HTTPException(409, "选区与当前资料不一致")
            offset = doc.content.index(selection)
            if doc.content.find(selection, offset + 1) >= 0:
                # 客户端只传文本，无法证明学生指的是哪一章，禁止拼接首个命中的相邻段落。
                context.update(excerpt=selection, excerpt_truncated=True,
                               requirement="选区出现多次，仅依据选区。不可臆测所属章节或题设，条件不足时请澄清。")
                return
            else:
                start = max(0, min(offset - 900, len(doc.content) - 6000))
                context.update(excerpt=doc.content[start:start+6000], excerpt_start=start,
                               selection_start=offset - start)
    course = context.get("course_id")
    if isinstance(course, int):
        pack = await KnowledgePackService().build_for_turn(
            db, uid, course_id=course, node_uid=context.get("node_uid"),
            message=context.get("original") or context.get("question") or payload["instruction"],
            capability="demo", include_personal=False)
        if pack:
            context["knowledge_pack"] = pack
