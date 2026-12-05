"""章节级自由问答与完整辅导：小节硬过滤、幂等请求与 Agent 调用审计。

模型只看到当前小节、当前学生可见的教材/规则来源、本人最近错题、前置能力与
已保存前文；不是任务内提示，不改变判分、掌握度、复习项或独立验证。单轮问答与
多轮辅导不限制累计次数，一次模型委托固定 1 模型/0 工具/无重试。
"""
from __future__ import annotations

import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select

from app.core.config import settings
from app.core.unit_of_work import commit_or_flush
from app.models.learning_run import LearningRun, LearningSectionAsk
from app.schemas.learning_section import (
    AskSectionRequest,
    DiagnoseSectionRequest,
    SectionAskCitation,
    SectionAskResult,
    SectionTutoringErrorRef,
    SectionTutoringHistory,
    SectionTutoringResult,
    SectionTutoringTurn,
    TutorSectionRequest,
)
from app.services.learning_catalog import digest
from app.services.learning_run_service import LearningRunService, now, uid
from app.services.learning_section_service import LearningSectionService
from app.services.planning_client import PlanningClient


def _public(row: LearningSectionAsk, remaining: int | None) -> SectionAskResult:
    result = row.result or {}
    section_name = result.get('section_name') or (
        (row.model_input or {}).get('model_input', {}).get('section_name', '')
    )
    citations = [SectionAskCitation(**item) for item in result.get('citations', [])]
    return SectionAskResult(
        id=row.id, status=row.status,
        message='已基于本节可见资料回答。' if row.status == 'completed' else (
            '本节问答暂不可用，可稍后重新请求。' if row.status == 'failed' else '本节问答正在处理。'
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


def _check_tutor_text(text: str) -> None:
    _check_answer(text)
    if re.search(r'(?:你|学生)(?:就是|肯定是|一定是|显然)(?:因为|由于|不会|没有)', text):
        raise ValueError('错题分析不能写成确定结论')


class LearningSectionAskService:
    async def _recent_checkpoint_feedback(self, db, student: int, course_id: int, section_uid: str):
        """读取本节最近一次可定位的检查点反馈，作为阅读追问的起点。"""
        runs = (await db.execute(select(LearningRun).where(
            LearningRun.stu_id == student,
            LearningRun.course_id == course_id,
            or_(LearningRun.node_uid == section_uid, LearningRun.scope == f"node:{section_uid}"),
        ).order_by(LearningRun.updated_at.desc()).limit(8))).scalars().all()
        for run in runs:
            feedback = (run.planning_input or {}).get("checkpoint_feedback") or {}
            if feedback.get("label") and feedback.get("hint"):
                return {
                    "label": str(feedback["label"])[:200],
                    "hint": str(feedback["hint"])[:500],
                    "submitted_at": str(feedback.get("submitted_at") or "")[:40],
                }
        return None

    async def _prepare(self, db, student: int, course_id: int, section_uid: str, limit: int = 3) -> tuple:
        """只读准备：小节诊断、可见来源、最近错题与稳定上下文摘要。"""
        course = await LearningRunService()._course(db, student, course_id)
        diagnosis = await LearningSectionService().diagnose(
            db, student, DiagnoseSectionRequest(course_id=course_id, section_uid=section_uid, limit=limit)
        )
        if diagnosis.status != 'resolved' or diagnosis.tutoring is None:
            raise HTTPException(409, diagnosis.message or '本节暂不能自由问答')
        sources = [
            dict(source_id=source.id, title=source.title,
                 kind=('textbook' if source.kind == 'textbook_chunk'
                       else 'personal' if source.kind == 'personal_material' else 'rule'),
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
        error_ids = [item.attempt_id for item in diagnosis.recent_errors[:3]]
        # 只把来源和最近错题身份作为线程稳定性依据；前置能力/掌握度变化不强制中断已开始对话。
        context_digest = digest(dict(section_uid=diagnosis.section_uid, sources=sources, errors=error_ids))
        return course, diagnosis, sources, errors, error_ids, context_digest

    async def prepare(self, db, student: int, body: AskSectionRequest) -> tuple:
        """单轮问答准备；保留原有 evidence_digest 口径以兼容历史重放。"""
        course, diagnosis, sources, errors, error_ids, _ = await self._prepare(
            db, student, body.course_id, body.section_uid, limit=3
        )
        evidence_digest = digest(dict(
            section_uid=diagnosis.section_uid, question=body.question, sources=sources,
            errors=error_ids,
        ))
        return course, diagnosis, sources, errors, evidence_digest

    async def ask(self, db, student: int, body: AskSectionRequest) -> SectionAskResult:
        await LearningRunService()._lock_student(db, student)
        course, diagnosis, sources, errors, evidence_digest = await self.prepare(db, student, body)
        checkpoint_feedback = await self._recent_checkpoint_feedback(
            db, student, course.course_id, diagnosis.section_uid)
        existing = (await db.execute(select(LearningSectionAsk).where(
            LearningSectionAsk.stu_id == student,
            LearningSectionAsk.request_id == body.request_id,
        ))).scalars().first()
        if existing is not None:
            if existing.evidence_digest != evidence_digest:
                raise HTTPException(409, '请求标识已用于其他小节问题，请勿改写重试内容')
            return _public(existing, await self._remaining(db, student, body.section_uid))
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
            **({"checkpoint_feedback": checkpoint_feedback} if checkpoint_feedback else {}),
        )
        payload = dict(model_input=model_input, context=dict(
            **basis, trace_id=uid(), section_uid=diagnosis.section_uid,
            evidence_digest=evidence_digest, budget=dict(model_requests=1, tool_calls=0),
        ))
        row = LearningSectionAsk(
            id=uid(), stu_id=student, course_id=course.course_id,
            section_uid=diagnosis.section_uid, request_id=body.request_id,
            question=body.question, status='pending', mode='ask', intent='question',
            model_reserved=True, evidence_digest=evidence_digest, model_input=payload,
        )
        db.add(row)
        await commit_or_flush(db)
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
        except (ValueError, TypeError, KeyError, AttributeError):
            row.status = 'failed'
            error = response.get('error') if isinstance(response, dict) else None
            row.error_code = (error.get('code') if isinstance(error, dict) and
                              isinstance(error.get('code'), str) and re.fullmatch(r'[A-Z0-9_]{1,80}', error['code'])
                              else 'SECTION_QA_UNAVAILABLE')
        row.finished_at = now()
        await commit_or_flush(db)
        return _public(row, await self._remaining(db, student, body.section_uid))

    async def tutor(self, db, student: int, body: TutorSectionRequest) -> SectionTutoringResult:
        await LearningRunService()._lock_student(db, student)
        course, diagnosis, sources, errors, error_ids, context_digest = await self._prepare(
            db, student, body.course_id, body.section_uid, limit=3
        )
        checkpoint_feedback = await self._recent_checkpoint_feedback(
            db, student, course.course_id, diagnosis.section_uid)
        conversation = []
        if body.reply_to_id:
            parent = await self._parent(db, student, body, context_digest)
            conversation = await self._conversation(db, student, body, parent, context_digest)
        evidence_digest = digest(dict(
            context=context_digest, question=body.question, intent=body.intent,
            reply_to_id=body.reply_to_id,
        ))
        existing = (await db.execute(select(LearningSectionAsk).where(
            LearningSectionAsk.stu_id == student,
            LearningSectionAsk.request_id == body.request_id,
        ))).scalars().first()
        if existing is not None:
            if existing.evidence_digest != evidence_digest:
                raise HTTPException(409, '请求标识已用于其他小节辅导内容，请勿改写重试')
            return self._public_tutor(existing, await self._remaining(db, student, body.section_uid))
        basis = dict(
            student_id=str(student), course_id=str(course.course_id), command_request_id=body.request_id,
            learning_run_id=None, task_version=1, goal_version=1,
            snapshot_version=0, evidence_version=0, catalog_version=0,
        )
        prerequisites = [
            dict(node_name=item.node_name, status=item.status, relation=item.relation)
            for item in diagnosis.prerequisites[:6]
        ]
        model_input = dict(
            schema_version='learning-section-tutoring.v0.1', based_on=basis,
            section_uid=diagnosis.section_uid, section_name=diagnosis.section_name,
            capability_id=diagnosis.capability_id or 'section.unknown',
            action=diagnosis.tutoring.method, method=diagnosis.tutoring.method,
            intent=body.intent, question=body.question, sources=sources,
            recent_errors=errors, prerequisites=prerequisites,
            evidence_summary=diagnosis.tutoring.summary[:600],
            next_action=diagnosis.tutoring.next_action, conversation=conversation,
            **({"checkpoint_feedback": checkpoint_feedback} if checkpoint_feedback else {}),
        )
        payload = dict(model_input=model_input, context=dict(
            **basis, trace_id=uid(), section_uid=diagnosis.section_uid,
            evidence_digest=evidence_digest, budget=dict(model_requests=1, tool_calls=0),
        ))
        row = LearningSectionAsk(
            id=uid(), stu_id=student, course_id=course.course_id,
            section_uid=diagnosis.section_uid, request_id=body.request_id,
            question=body.question, status='pending', mode='tutor', intent=body.intent,
            reply_to_id=body.reply_to_id, model_reserved=True,
            evidence_digest=evidence_digest,
            model_input=dict(payload, context_digest=context_digest),
        )
        db.add(row)
        await commit_or_flush(db)
        response = None
        try:
            response = await PlanningClient().tutor_section(payload)
        except HTTPException:
            response = None
        await LearningRunService()._lock_student(db, student)
        row = await db.get(LearningSectionAsk, row.id, populate_existing=True)
        if row.status != 'pending':
            return self._public_tutor(row, await self._remaining(db, student, body.section_uid))
        try:
            _, _, _, _, _, current_context = await self._prepare(
                db, student, body.course_id, body.section_uid, limit=3
            )
        except HTTPException:
            current_context = None
        if current_context != context_digest:
            row.status, row.error_code = 'failed', 'SECTION_TUTORING_CONTEXT_CHANGED'
        else:
            try:
                result, record = self._validate_tutor(response, payload, error_ids)
                row.result = {**result, 'section_name': diagnosis.section_name}
                row.call_record = record
                row.status = 'completed'
            except (ValueError, TypeError, KeyError, AttributeError):
                row.status = 'failed'
                error = response.get('error') if isinstance(response, dict) else None
                row.error_code = (error.get('code') if isinstance(error, dict) and
                                  isinstance(error.get('code'), str) and re.fullmatch(r'[A-Z0-9_]{1,80}', error['code'])
                                  else 'SECTION_TUTORING_UNAVAILABLE')
        row.finished_at = now()
        await commit_or_flush(db)
        return self._public_tutor(row, await self._remaining(db, student, body.section_uid))

    async def history(self, db, student: int, course_id: int, section_uid: str) -> SectionTutoringHistory:
        _, diagnosis, _, _, _, _ = await self._prepare(db, student, course_id, section_uid, limit=1)
        rows = (await db.execute(select(LearningSectionAsk).where(
            LearningSectionAsk.stu_id == student,
            LearningSectionAsk.course_id == course_id,
            LearningSectionAsk.section_uid == diagnosis.section_uid,
            LearningSectionAsk.mode == 'tutor',
            LearningSectionAsk.status == 'completed',
        ).order_by(
            LearningSectionAsk.created_at.desc(), LearningSectionAsk.id.desc()
        ).limit(10).execution_options(populate_existing=True))).scalars().all()
        turns = []
        if rows:
            chain, visited, row = [], set(), rows[0]
            while row is not None and len(chain) < 10:
                if row.id in visited:
                    break
                visited.add(row.id)
                if (row.stu_id != student or row.course_id != course_id or
                        row.section_uid != diagnosis.section_uid or row.status != 'completed' or not row.result):
                    break
                chain.append(row)
                row = (await db.get(LearningSectionAsk, row.reply_to_id, populate_existing=True)
                       if row.reply_to_id else None)
            turns = [self._turn(item) for item in reversed(chain)]
        return SectionTutoringHistory(
            section_uid=diagnosis.section_uid, section_name=diagnosis.section_name,
            turns=turns, remaining=await self._remaining(db, student, diagnosis.section_uid),
        )

    async def _parent(self, db, student: int, body: TutorSectionRequest, context_digest: str):
        row = await db.get(LearningSectionAsk, body.reply_to_id, populate_existing=True)
        if (row is None or row.stu_id != student or row.course_id != body.course_id or
                row.section_uid != body.section_uid or row.mode != 'tutor' or
                row.status != 'completed' or not row.result):
            raise HTTPException(409, '只能继续本人同一小节已完成的辅导')
        if (row.model_input or {}).get('context_digest') != context_digest:
            raise HTTPException(409, '前文来源或最近错题已变化，请重新开始辅导')
        return row

    async def _conversation(self, db, student: int, body: TutorSectionRequest, parent, context_digest: str) -> list[dict]:
        turns, visited, size, row = [], set(), 0, parent
        while row is not None and len(turns) < 3:
            if row.id in visited:
                raise HTTPException(409, '辅导前文记录异常，请重新开始')
            visited.add(row.id)
            if (row.stu_id != student or row.course_id != body.course_id or
                    row.section_uid != body.section_uid or row.mode != 'tutor' or
                    row.status != 'completed' or not row.result or
                    (row.model_input or {}).get('context_digest') != context_digest):
                raise HTTPException(409, '辅导前文已变化，请重新开始')
            result = row.result
            answer = result.get('answer') or ''
            if not isinstance(answer, str) or not answer.strip():
                raise HTTPException(409, '辅导前文缺失，请重新开始')
            focus = str(result.get('focus') or '')
            check_question = str(result.get('check_question') or '')
            length = len(row.question) + len(answer) + len(focus) + len(check_question)
            if size + length > 12000:
                break
            turns.append(dict(student_question=row.question, answer=answer,
                              focus=focus, check_question=check_question))
            size += length
            row = (await db.get(LearningSectionAsk, row.reply_to_id, populate_existing=True)
                   if row.reply_to_id else None)
        return list(reversed(turns))

    def _turn(self, row: LearningSectionAsk) -> SectionTutoringTurn:
        result = row.result or {}
        return SectionTutoringTurn(
            id=row.id, question=row.question, intent=row.intent or 'question',
            answer=str(result.get('answer') or ''), focus=str(result.get('focus') or ''),
            check_question=str(result.get('check_question') or ''),
            error_analysis=str(result.get('error_analysis') or ''),
            error_refs=[SectionTutoringErrorRef(**item) for item in result.get('error_refs', [])],
            uncertainty=str(result.get('uncertainty') or ''),
            followup=str(result.get('followup') or ''),
            citations=[SectionAskCitation(**item) for item in result.get('citations', [])],
            created_at=row.created_at.isoformat() if row.created_at else None,
        )

    def _public_tutor(self, row: LearningSectionAsk, remaining: int | None) -> SectionTutoringResult:
        if row.status == 'completed':
            turn = self._turn(row)
        else:
            turn = SectionTutoringTurn(id=row.id, question=row.question,
                                       intent=row.intent or 'question', answer='')
        result = row.result or {}
        message = ('已基于本节可见资料完成本轮辅导。' if row.status == 'completed' else
                   ('本节辅导暂不可用，可稍后重新请求。' if row.status == 'failed' else '本节辅导正在处理。'))
        return SectionTutoringResult(
            **turn.model_dump(), status=row.status, message=message,
            section_uid=row.section_uid,
            section_name=result.get('section_name') or (
                (row.model_input or {}).get('model_input', {}).get('section_name', '')),
            model=result.get('model'), remaining=remaining,
            reply_to_id=row.reply_to_id, error_code=row.error_code,
        )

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

    async def _remaining(self, db, student: int, section_uid: str) -> None:
        return None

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

    def _validate_tutor(self, response, payload, error_ids: list[str]):
        if not response or response.get('success') is not True or response.get('error') is not None:
            raise ValueError('小节辅导未成功')
        proposal, record = response['proposal'], response['call_record']
        source, context = payload['model_input'], payload['context']
        if (proposal['section_uid'] != source['section_uid'] or
            proposal['evidence_digest'] != context['evidence_digest'] or
            proposal['based_on'] != source['based_on'] or
            proposal['trace_id'] != context['trace_id'] or
            proposal['usage'] != dict(model_requests=1, tool_calls=0) or
            record.get('role') != 'section_tutoring' or
            record.get('usage') != dict(model_requests=1, tool_calls=0) or
            record.get('based_on') != source['based_on'] or record.get('trace_id') != context['trace_id'] or
            record.get('decision_id') != proposal['decision_id'] or record.get('model') != proposal['model']):
            raise ValueError('小节辅导调用记录不一致')
        _check_tutor_text(proposal['answer'])
        for text in (proposal.get('focus', ''), proposal.get('check_question', ''),
                     proposal.get('error_analysis', ''), proposal.get('uncertainty', ''),
                     proposal.get('followup', '')):
            if str(text).strip():
                _check_tutor_text(text)
        allowed = {item['source_id']: item for item in source['sources']}
        citations = proposal['citation_source_ids']
        if len(set(citations)) != len(citations) or not set(citations) <= set(allowed):
            raise ValueError('引用不在本节来源范围')
        refs = proposal.get('error_refs', [])
        if (len(set(refs)) != len(refs) or
                any(type(ref) is not int or ref < 1 or ref > len(error_ids) for ref in refs) or
                bool(str(proposal.get('error_analysis', '')).strip()) != bool(refs)):
            raise ValueError('错题引用不在本次本人错题范围')
        mapped_refs = []
        for ref in refs:
            item = source['recent_errors'][ref - 1]
            mapped_refs.append(dict(
                index=ref, attempt_id=error_ids[ref - 1], question=item['question'],
                student_answer=item['student_answer'], correct_answer=item['correct_answer'],
            ))
        return dict(
            answer=proposal['answer'], focus=proposal.get('focus', ''),
            check_question=proposal.get('check_question', ''),
            error_analysis=proposal.get('error_analysis', ''), error_refs=mapped_refs,
            uncertainty=proposal.get('uncertainty', ''), followup=proposal.get('followup', ''),
            model=proposal['model'],
            citations=[{**allowed[item], 'kind': allowed[item]['kind']} for item in citations],
        ), {key: record[key] for key in ('role', 'model', 'decision_id', 'based_on', 'trace_id', 'usage')}
