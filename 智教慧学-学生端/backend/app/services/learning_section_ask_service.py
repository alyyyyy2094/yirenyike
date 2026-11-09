"""章节级自由问答：小节硬过滤、独立预算、幂等请求与 Agent 调用审计。

模型只看到当前小节、当前学生可见的教材/规则来源与本人最近错题；不是任务内提示，
不改变判分、掌握度、复习项或独立验证。一次请求固定 1 模型/0 工具/无重试。
"""
from __future__ import annotations

import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.config import settings
from app.models.learning_run import LearningSectionAsk
from app.schemas.learning_section import (
    AskSectionRequest,
    DiagnoseSectionRequest,
    SectionAskCitation,
    SectionAskResult,
)
from app.services.learning_catalog import digest
from app.services.learning_run_service import LearningRunService, now, uid
from app.services.learning_section_service import LearningSectionService
from app.services.planning_client import PlanningClient


def _public(row: LearningSectionAsk, remaining: int) -> SectionAskResult:
    result = row.result or {}
    section_name = result.get('section_name') or (
        (row.model_input or {}).get('model_input', {}).get('section_name', '')
    )
    citations = [SectionAskCitation(**item) for item in result.get('citations', [])]
    return SectionAskResult(
        id=row.id, status=row.status,
        message='已基于本节可见资料回答。' if row.status == 'completed' else (
            '本节问答暂不可用，本次已占用独立额度。' if row.status == 'failed' else '本节问答正在处理。'
        ),
        question=row.question, section_uid=row.section_uid,
        section_name=section_name,
        answer=result.get('answer', ''), uncertainty=result.get('uncertainty', ''),
        followup=result.get('followup', ''), citations=citations,
        model=result.get('model'), remaining=remaining, error_code=row.error_code,
    )


def _check_answer(text: str) -> None:
    if not text.strip():
        raise ValueError('回答不能为空')
    if re.search(r'https?://|www\.|\]\(', text, re.I):
        raise ValueError('回答不能自行生成外部链接')
    if re.search(r'(?:你|学生)(?:已经|已|现在)?(?:掌握|学会|理解|懂得)了?|确定.{0,8}(?:掌握|学会|理解)', text):
        raise ValueError('回答不能断言学生已掌握')


class LearningSectionAskService:
    async def prepare(self, db, student: int, body: AskSectionRequest) -> tuple:
        """只读准备：小节诊断、可见来源、最近错题与证据摘要；不建行、不调模型。"""
        course = await LearningRunService()._course(db, student, body.course_id)
        diagnosis = await LearningSectionService().diagnose(
            db, student, DiagnoseSectionRequest(course_id=body.course_id, section_uid=body.section_uid, limit=3)
        )
        if diagnosis.status != 'resolved' or diagnosis.tutoring is None:
            raise HTTPException(409, diagnosis.message or '本节暂不能自由问答')
        sources = [
            dict(source_id=source.id, title=source.title,
                 kind='textbook' if source.kind == 'textbook_chunk' else 'rule',
                 excerpt=source.excerpt)
            for source in diagnosis.tutoring.sources
        ][:4]
        if not sources:
            raise HTTPException(409, '本节没有当前账号可见的教材或审核资源，暂不能自由问答')
        errors = [
            dict(question=item.question_description, student_answer=item.student_answer,
                 correct_answer=item.correct_answer, explanation=item.explanation)
            for item in diagnosis.recent_errors[:3]
        ]
        evidence_digest = digest(dict(
            section_uid=diagnosis.section_uid, question=body.question, sources=sources,
            errors=[item.attempt_id for item in diagnosis.recent_errors[:3]],
        ))
        return course, diagnosis, sources, errors, evidence_digest

    async def ask(self, db, student: int, body: AskSectionRequest) -> SectionAskResult:
        await LearningRunService()._lock_student(db, student)
        course, diagnosis, sources, errors, evidence_digest = await self.prepare(db, student, body)
        existing = (await db.execute(select(LearningSectionAsk).where(
            LearningSectionAsk.stu_id == student,
            LearningSectionAsk.request_id == body.request_id,
        ))).scalars().first()
        if existing is not None:
            if existing.evidence_digest != evidence_digest:
                raise HTTPException(409, '请求标识已用于其他小节问题，请勿改写重试内容')
            return _public(existing, await self._remaining(db, student, body.section_uid))
        daily, per_section = await self._usage(db, student, body.section_uid)
        if daily >= settings.SECTION_ASK_DAILY_LIMIT:
            raise HTTPException(409, f'本节自由问答今日额度已用完（每天 {settings.SECTION_ASK_DAILY_LIMIT} 次）；失败也计入')
        if per_section >= settings.SECTION_ASK_SECTION_LIMIT:
            raise HTTPException(409, f'本小节自由问答额度已用完（每节每天 {settings.SECTION_ASK_SECTION_LIMIT} 次）；失败也计入')
        basis = dict(
            student_id=str(student), course_id=str(course.course_id), command_request_id=body.request_id,
            learning_run_id=None, task_version=1, goal_version=1,
            snapshot_version=0, evidence_version=0, catalog_version=0,
        )
        model_input = dict(
            schema_version='learning-section-qa.v0.1', based_on=basis,
            section_uid=diagnosis.section_uid, section_name=diagnosis.section_name,
            capability_id=diagnosis.capability_id or 'section.unknown',
            action=diagnosis.tutoring.method, method=diagnosis.tutoring.method,
            question=body.question, sources=sources, recent_errors=errors,
        )
        payload = dict(model_input=model_input, context=dict(
            **basis, trace_id=uid(), section_uid=diagnosis.section_uid,
            evidence_digest=evidence_digest, budget=dict(model_requests=1, tool_calls=0),
        ))
        row = LearningSectionAsk(
            id=uid(), stu_id=student, course_id=course.course_id,
            section_uid=diagnosis.section_uid, request_id=body.request_id,
            question=body.question, status='pending', model_reserved=True,
            evidence_digest=evidence_digest, model_input=payload,
        )
        db.add(row)
        await db.commit()
        response = None
        try:
            response = await PlanningClient().ask_section(payload)
        except HTTPException:
            response = None
        await LearningRunService()._lock_student(db, student)
        row = await db.get(LearningSectionAsk, row.id, populate_existing=True)
        if row.status != 'pending':
            return _public(row, await self._remaining(db, student, body.section_uid))
        try:
            result, record = self._validate(response, payload)
            row.result = {**result, 'section_name': diagnosis.section_name}
            row.call_record = record
            row.status = 'completed'
        except (ValueError, TypeError, KeyError):
            row.status = 'failed'
            error = response.get('error') if isinstance(response, dict) else None
            row.error_code = (error.get('code') if isinstance(error, dict) and
                              isinstance(error.get('code'), str) and re.fullmatch(r'[A-Z0-9_]{1,80}', error['code'])
                              else 'SECTION_QA_UNAVAILABLE')
        row.finished_at = now()
        await db.commit()
        return _public(row, await self._remaining(db, student, body.section_uid))

    async def _usage(self, db, student: int, section_uid: str) -> tuple[int, int]:
        since = now() - timedelta(hours=24)
        daily = await db.scalar(select(func.count()).select_from(LearningSectionAsk).where(
            LearningSectionAsk.stu_id == student,
            LearningSectionAsk.model_reserved.is_(True),
            LearningSectionAsk.created_at >= since,
        ))
        per_section = await db.scalar(select(func.count()).select_from(LearningSectionAsk).where(
            LearningSectionAsk.stu_id == student,
            LearningSectionAsk.section_uid == section_uid,
            LearningSectionAsk.model_reserved.is_(True),
            LearningSectionAsk.created_at >= since,
        ))
        return int(daily or 0), int(per_section or 0)

    async def _remaining(self, db, student: int, section_uid: str) -> int:
        daily, _ = await self._usage(db, student, section_uid)
        return max(0, settings.SECTION_ASK_DAILY_LIMIT - daily)

    def _validate(self, response, payload):
        if not response or response.get('success') is not True or response.get('error') is not None:
            raise ValueError('小节问答未成功')
        proposal, record = response['proposal'], response['call_record']
        source, context = payload['model_input'], payload['context']
        if (proposal['section_uid'] != source['section_uid'] or
            proposal['evidence_digest'] != context['evidence_digest'] or
            proposal['based_on'] != source['based_on'] or
            proposal['trace_id'] != context['trace_id'] or
            proposal['usage'] != dict(model_requests=1, tool_calls=0) or
            record.get('role') != 'section_qa' or record.get('usage') != dict(model_requests=1, tool_calls=0) or
            record.get('based_on') != source['based_on'] or record.get('trace_id') != context['trace_id'] or
            record.get('decision_id') != proposal['decision_id'] or record.get('model') != proposal['model']):
            raise ValueError('小节问答调用记录不一致')
        _check_answer(proposal['answer'])
        allowed = {item['source_id']: item for item in source['sources']}
        citations = proposal['citation_source_ids']
        if len(set(citations)) != len(citations) or not set(citations) <= set(allowed):
            raise ValueError('引用不在本节来源范围')
        return dict(
            answer=proposal['answer'], uncertainty=proposal.get('uncertainty', ''),
            followup=proposal.get('followup', ''), model=proposal['model'],
            citations=[{**allowed[item], 'kind': allowed[item]['kind']} for item in citations],
        ), {key: record[key] for key in ('role', 'model', 'decision_id', 'based_on', 'trace_id', 'usage')}
