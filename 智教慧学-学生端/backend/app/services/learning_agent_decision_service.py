"""有限受阻外环：确定性触发、持久待办、一次诊断及可确认的短程补丁。"""
from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy import select
from app.models.learning_run import (LearningAgentDecision, LearningActivity, LearningAttempt,
    LearningDiagnosis, LearningCommand, LearnerCourseState)
from app.schemas.learning_run import RunCommand
from app.services.learning_run_service import LearningRunService, now, uid, EFFECTS
from app.services.learning_catalog import digest
from app.services.learning_planning_audit import safe_prompt_sha256
from app.services.learning_topics import policy_for
from app.services.learning_blockage import synced_wrong_pair, remediation_context
from app.services import learning_agent_budget as budget


async def public_decisions(db, run):
    rows = (await db.execute(select(LearningAgentDecision).where(LearningAgentDecision.run_id == run.id,
        LearningAgentDecision.stu_id == run.stu_id).order_by(LearningAgentDecision.started_at)
        .execution_options(populate_existing=True))).scalars().all()
    return [dict(id=r.id, status=r.status, evidence_ids=r.evidence_ids, diagnosis_id=r.diagnosis_id,
        proposal=r.proposal, return_activity_id=r.return_activity_id, error_code=r.error_code) for r in rows]


async def enqueue(db, run):
    if run.status != 'active':
        return
    rows = list((await db.execute(select(LearningAttempt).where(LearningAttempt.run_id == run.id,
        LearningAttempt.stu_id == run.stu_id, LearningAttempt.submitted_at.is_not(None))
        .order_by(LearningAttempt.submitted_at.desc(), LearningAttempt.id.desc()).limit(2)
        .execution_options(populate_existing=True))).scalars().all())[::-1]
    if not synced_wrong_pair(rows, EFFECTS):
        return
    control = LearningRunService()
    activities = {a.id: a for a in await control._activities(db, run)}
    resources = [await control._resource(db, run, activities[a.activity_id]) for a in rows]
    if not remediation_context(rows, resources, EFFECTS):
        return
    existing = (await db.execute(select(LearningAgentDecision).where(LearningAgentDecision.run_id == run.id,
        LearningAgentDecision.stu_id == run.stu_id))).scalars().all()
    signature = digest(dict(rule='two_failures_after_help.v1', goal=run.goal_version, uid=run.node_uid,
        evidence=[dict(id=a.id, version=a.resource_version, answer=a.answer, assisted=a.assisted) for a in rows]))
    if len(existing) >= 2 or any(d.trigger_key == signature for d in existing):
        return
    db.add(LearningAgentDecision(id=uid(), stu_id=run.stu_id, run_id=run.id, trigger_key=signature,
        evidence_ids=[a.id for a in rows], task_version=run.version, status='queued', started_at=now()))


class LearningAgentDecisionService:
    def __init__(self, client=None):
        self.control = LearningRunService()
        self.client = client or self.control.planner

    async def _row(self, db, student, decision_id):
        row = (await db.execute(select(LearningAgentDecision).where(LearningAgentDecision.id == decision_id,
            LearningAgentDecision.stu_id == student).execution_options(populate_existing=True))).scalars().first()
        if not row:
            raise HTTPException(404, '调整建议不存在')
        return row

    async def _input(self, db, run, row):
        await self.control._catalog(db, run)
        activities = await self.control._activities(db, run)
        if any(a.status == 'in_progress' for a in activities):
            raise HTTPException(409, '当前活动已经开始，保留原进度')
        attempts = (await db.execute(select(LearningAttempt).where(LearningAttempt.run_id == run.id,
            LearningAttempt.stu_id == run.stu_id))).scalars().all()
        if any(a.status in ('open', 'graded') for a in attempts):
            raise HTTPException(409, '请先完成当前作答与同步')
        anchor = next((a for a in activities if a.status == 'pending'), None)
        if anchor is None or any(a.status != 'pending' for a in activities if a.position >= anchor.position):
            raise HTTPException(409, '没有安全的未开始活动后缀')
        diagnosis = await db.get(LearningDiagnosis, row.diagnosis_id, populate_existing=True)
        if not diagnosis or diagnosis.stu_id != run.stu_id or diagnosis.run_id != run.id or diagnosis.status != 'completed':
            raise HTTPException(409, '诊断尚未就绪')
        resources = await self.control._run_resources(db, run)
        used = {a.resource_id for a in activities}
        candidates = [dict(candidate_id=r.id, resource_version=r.version, title=r.title,
            modes=[m for m in r.modes if m in ('learn', 'practice')], minutes=r.estimated_minutes)
            for r in resources if (r.kind == 'material' or r.id not in used) and any(m in r.modes for m in ('learn', 'practice'))]
        costs = {r.id: r.estimated_minutes for r in resources}
        remaining = max(0, run.minutes - sum(costs[a.resource_id] for a in activities))
        if (run.planning_input or {}).get("confirmed_goal"):
            # 复用既有 Agent 契约，让允许的任意两项候选都能通过其预计时间校验。
            remaining = sum(sorted((row['minutes'] for row in candidates), reverse=True)[:2])
        state = await db.get(LearnerCourseState, (run.stu_id, run.course_id), populate_existing=True)
        basis = dict(task_version=run.version, goal_version=run.goal_version,
            evidence_version=state.evidence_version if state else 0, snapshot_version=state.snapshot_version if state else 0,
            policy=policy_for(run), activities=[dict(id=a.id, position=a.position, status=a.status,
                resource=a.resource_id, version=a.resource_version) for a in activities],
            diagnosis=diagnosis.result, candidates=candidates, remaining=remaining)
        return dict(schema_version='learning-local-replan.v0.1', decision_id=row.id, scope=run.scope,
            goal=run.goal, evidence_ids=row.evidence_ids, diagnosis=diagnosis.result['summary'],
            diagnosis_next_action=diagnosis.result['next_action'],
            completion_policy=policy_for(run), return_activity_id=anchor.id, candidates=candidates,
            remaining_minutes=remaining, basis_digest=digest(basis))

    async def process(self, db, student, decision_id):
        await self.control._lock_student(db, student)
        row = await self._row(db, student, decision_id)
        run = await self.control._run(db, student, row.run_id)
        if row.status not in ('queued', 'waiting_diagnosis'):
            if row.status in ('diagnosing', 'awaiting_patch') and row.started_at < now()-timedelta(seconds=90):
                row.status, row.error_code = 'failed', 'DISPATCH_UNKNOWN'
                await budget.finish(db, run, 'local:' + row.id, 'unknown')
                command = await db.get(LearningCommand, (student, 'auto:' + row.id))
                if command:
                    diagnosis_id = command.result.get('diagnosis_id')
                    diagnosis = await db.get(LearningDiagnosis, diagnosis_id, populate_existing=True) if diagnosis_id else None
                    if diagnosis and diagnosis.status == 'pending':
                        diagnosis.status, diagnosis.error_code, diagnosis.finished_at = 'failed', 'DISPATCH_UNKNOWN', now()
                        await budget.finish(db, run, 'diagnosis:' + diagnosis.id, 'unknown')
                await db.commit()
            return
        if run.status == 'paused':
            await db.rollback()
            return
        if run.status != 'active' or run.version != row.task_version:
            row.status, row.error_code = 'stale', 'TASK_CHANGED'
            await db.commit()
            return
        if row.status == 'queued':
            row.status, row.started_at = 'diagnosing', now()
            await db.commit()
            from app.services.learning_diagnosis_service import LearningDiagnosisService
            await LearningDiagnosisService(self.client).request(db, student, row.evidence_ids[-1],
                RunCommand(request_id='auto:' + row.id, expected_version=run.version), source='automatic')
            await self.control._lock_student(db, student)
            row = await self._row(db, student, decision_id)
            command = await db.get(LearningCommand, (student, 'auto:' + row.id))
            row.diagnosis_id = command.result['diagnosis_id']
        diagnosis = await db.get(LearningDiagnosis, row.diagnosis_id, populate_existing=True)
        if diagnosis.status == 'pending':
            if diagnosis.started_at < now()-timedelta(seconds=90):
                row.status, row.error_code = 'failed', 'DIAGNOSIS_TIMEOUT'
            else:
                row.status = 'waiting_diagnosis'
            await db.commit()
            return
        run = await self.control._run(db, student, row.run_id)
        if run.status != 'active' or run.version != row.task_version:
            row.status, row.error_code = 'stale', 'TASK_CHANGED'
        elif diagnosis.status != 'completed':
            row.status, row.error_code = 'deferred', 'DIAGNOSIS_UNAVAILABLE'
        elif diagnosis.result.get('status') != 'hypotheses' or diagnosis.result.get('next_action') not in ('review_rule', 'practice_with_help'):
            row.status = 'completed'
        else:
            source = await self._input(db, run, row)
            if source['remaining_minutes'] <= 0 or not source['candidates']:
                row.status, row.error_code = 'deferred', 'NO_REMEDIATION_BUDGET'
            else:
                row.status, row.basis_digest = 'awaiting_patch', source['basis_digest']
                row.return_activity_id = source['return_activity_id']
                await budget.reserve(db, run, 'planning', 'local:' + row.id, 'automatic')
                run.planning_requests += 1
                payload = dict(model_input=source, context=dict(student_id=str(student), learning_run_id=run.id,
                    basis_digest=source['basis_digest'], decision_id=row.id, budget=dict(model_requests=1, tool_calls=0)))
                await db.commit()
                try:
                    response = await self.client.replan_local(payload)
                except HTTPException:
                    response = None
                await self.control._lock_student(db, student)
                row = await self._row(db, student, decision_id)
                run = await self.control._run(db, student, row.run_id)
                try:
                    current = await self._input(db, run, row) if run.status == 'active' else None
                except HTTPException:
                    current = None
                if row.status != 'awaiting_patch' or not current or current['basis_digest'] != source['basis_digest']:
                    row.status, row.error_code = 'stale', 'CONTEXT_CHANGED'
                else:
                    try:
                        proposal = self._validate(response, payload)
                        row.proposal = proposal
                        row.status = 'awaiting_confirmation' if proposal['status'] == 'proposed' else 'completed'
                    except (HTTPException, KeyError, ValueError, TypeError):
                        row.status, row.error_code = 'failed', 'LOCAL_PROPOSAL_UNAVAILABLE'
                record = None
                if isinstance(response, dict) and row.status in ('awaiting_confirmation', 'completed'):
                    record = {k:response['call_record'][k] for k in ('model', 'usage', 'context', 'prompt_tokens', 'completion_tokens')
                              if k in response['call_record']}
                    if prompt_sha256 := safe_prompt_sha256(response['call_record']):
                        record['prompt_sha256'] = prompt_sha256
                await budget.finish(db, run, 'local:' + row.id, row.status, record)
        row.finished_at = now()
        await db.commit()

    def _validate(self, response, payload):
        from app.schemas.learning_adjustment import LocalDraft
        source, context = payload['model_input'], payload['context']
        if not response or response.get('success') is not True or response.get('error') is not None:
            raise HTTPException(503, '局部安排生成失败')
        proposal, record = response['proposal'], response['call_record']
        if (proposal.get('context') != context or record.get('context') != context or
            proposal.get('basis_digest') != source['basis_digest'] or record.get('usage') != dict(model_requests=1, tool_calls=0)):
            raise HTTPException(409, '局部建议委托不匹配')
        if set(proposal) != {'context', 'basis_digest', 'proposal_id', 'draft'} or not isinstance(record.get('model'), str):
            raise HTTPException(409, '局部建议包含越界字段')
        draft = LocalDraft.model_validate(proposal['draft']).model_dump()
        if source.get('diagnosis_next_action') == 'practice_with_help' and draft['status'] == 'proposed' and not any(s['mode'] == 'practice' for s in draft['activities']):
            raise HTTPException(409, '逐步练习建议缺少补习练习')
        allowed = {c['candidate_id']: c for c in source['candidates']}
        used, minutes = set(), 0
        for step in draft['activities']:
            resource = allowed.get(step['candidate_id'])
            if not resource or step['candidate_id'] in used or step['resource_version'] != resource['resource_version'] or step['mode'] not in resource['modes']:
                raise HTTPException(409, '补救候选越界')
            used.add(step['candidate_id'])
            minutes += resource['minutes']
        if minutes > source['remaining_minutes']:
            raise HTTPException(409, '补救超出约定预计时间')
        if not isinstance(proposal.get('proposal_id'), str) or not 1 <= len(proposal['proposal_id']) <= 100:
            raise HTTPException(409, '补丁身份不合法')
        return {**draft, 'proposal_id': proposal['proposal_id'], 'basis_digest': source['basis_digest'],
            'activities': [dict(**s, title=allowed[s['candidate_id']]['title']) for s in draft['activities']]}

    async def adjust(self, db, student, run_id, decision_id, body, action):
        await self.control._lock_student(db, student)
        run = await self.control._run(db, student, run_id)
        row = await self._row(db, student, decision_id)
        if row.run_id != run.id:
            raise HTTPException(404, '调整建议不存在')
        kind = action + ':' + row.id
        prior, signature = await self.control._command(db, student, run.id, kind, body)
        if prior:
            return await self.control.read(db, student, run.id)
        self.control._version(run, body.expected_version)
        if run.status != 'active' or row.status != 'awaiting_confirmation' or row.proposal['proposal_id'] != body.proposal_id:
            raise HTTPException(409, '没有可确认的本次建议')
        if action == 'confirm':
            try:
                source = await self._input(db, run, row)
            except HTTPException:
                row.status, row.error_code = 'stale', 'CONTEXT_CHANGED'
                await db.commit()
                raise HTTPException(409, '当前活动或资源已变化，请继续原安排') from None
            if source['basis_digest'] != row.basis_digest:
                row.status, row.error_code = 'stale', 'CONTEXT_CHANGED'
                await db.commit()
                raise HTTPException(409, '建议依据已变化，请继续原活动')
            steps = row.proposal['activities']
            activities = await self.control._activities(db, run)
            anchor = next(a for a in activities if a.id == row.return_activity_id)
            # 从后向前单行flush，避免position唯一约束的中间冲突；历史前缀不移动。
            for activity in reversed(activities):
                if activity.position >= anchor.position:
                    activity.position += len(steps)
                    await db.flush()
            start = anchor.position-len(steps)
            for index, step in enumerate(steps):
                db.add(LearningActivity(id=uid(), stu_id=student, run_id=run.id, position=start+index,
                    resource_id=step['candidate_id'], resource_version=step['resource_version'], mode=step['mode'], status='pending'))
            row.status = 'applied'
        else:
            row.status = 'dismissed'
        run.version += 1
        self.control._save_command(db, student, run, kind, body, signature)
        await db.commit()
        return await self.control.read(db, student, run.id)
