"""已提交证据诊断：先持久预留，事务外调用，回锁复核；无学习账本写入。"""
from datetime import timedelta
from copy import deepcopy
import re

from fastapi import HTTPException
from sqlalchemy import select

from app.models.learning_run import LearningDiagnosis, LearningAttempt, LearningActivity, LearnerCourseState
from app.schemas.learning_diagnosis import DiagnosisContent
from app.schemas.learning_run import RunCommand
from app.services.learning_catalog import digest
from app.services.learning_options import normalize_options
from app.services.learning_run_service import LearningRunService, now, uid, EFFECTS
from app.services.planning_client import PlanningClient
from app.services.learning_diagnosis_guidance import diagnosis_choices
from app.services.learning_blockage import remediation_context
from app.services.learning_stack_diagnosis import stack_context, personal_background, public_checks, assess_checks
from app.services.learning_traversal_diagnosis import traversal_family, traversal_context, assess_traversal_checks


def public_diagnosis(row):
    return dict(id=row.id, attempt_id=row.attempt_id, status=row.status, result=row.result,
                error_code=row.error_code, created_at=row.started_at.isoformat(),
                finished_at=row.finished_at.isoformat() if row.finished_at else None)


class LearningDiagnosisService:
    def __init__(self, client=None):
        self.control = LearningRunService()
        self.client = client or PlanningClient()

    async def _focus(self, db, student, attempt_id):
        attempt = (await db.execute(select(LearningAttempt).where(LearningAttempt.id == attempt_id,
            LearningAttempt.stu_id == student).execution_options(populate_existing=True))).scalars().first()
        if not attempt:
            raise HTTPException(404, '作答不存在')
        run = await self.control._run(db, student, attempt.run_id)
        if attempt.status not in ('graded', 'synced') or not attempt.submitted_at:
            raise HTTPException(409, '请先提交答案并取得判分回执')
        return run, attempt

    async def _snapshot(self, db, run, focus):
        activities = await self.control._activities(db, run)
        activity = next((a for a in activities if a.id == focus.activity_id), None)
        if not activity:
            raise HTTPException(409, '作答活动已不可用')
        # 窗口只包含请求焦点及其之前的已提交尝试；不读取未来活动的资源正文。
        rows = list((await db.execute(select(LearningAttempt).join(LearningActivity,
            LearningAttempt.activity_id == LearningActivity.id).where(LearningAttempt.stu_id == run.stu_id,
            LearningAttempt.run_id == run.id, LearningAttempt.status.in_(('graded', 'synced')),
            LearningActivity.position <= activity.position).order_by(LearningActivity.position.desc()).limit(6)
            .execution_options(populate_existing=True))).scalars().all())[::-1]
        raw = [dict(id=a.id, resource_id=a.resource_id, version=a.resource_version, answer=a.answer,
                    correct=a.correct, score=a.score, assisted=a.assisted, status=a.status, effects=a.effects) for a in rows]
        stamps = dict(goal=run.goal, goal_version=run.goal_version, scope=run.scope, uid=run.node_uid, receipts=raw)
        evidence, choices, resources, support, problem, catalog = [], [], [], None, None, None
        teaching, checks = None, []
        try:
            catalog = await self.control._catalog(db, run)
            stamps['catalog_version'] = catalog.revision
            focus_resource = await self.control._resource(db, run, activity)
            family = traversal_family(focus_resource.content) if run.scope.startswith("node:") and focus.correct is False else None
            # 树图小测只跟当前错答对齐，避免宽泛任务中其他遍历方法混入。
            for attempt in [focus] if family else rows:
                if attempt.status != 'synced' or any(attempt.effects.get(k) != 'success' for k in ('grading', 'mastery', 'review', 'plan', 'profile', 'task_progress')):
                    raise HTTPException(409, '判分或学习记录同步未完成')
                source = next(a for a in activities if a.id == attempt.activity_id)
                resource = focus_resource if attempt.id == focus.id else await self.control._resource(db, run, source)
                resources.append(resource)
                content = resource.content
                if (attempt.resource_id, attempt.resource_version) != (resource.id, resource.version):
                    raise HTTPException(409, '作答资源版本不一致')
                answer = content['question_answer']
                tree_order = family == 'tree' and (content.get('external_exercise') or {}).get('form') == 'tree_order'
                if tree_order:
                    selected = (attempt.answer or '').split(',')
                    labels = answer.split(',')
                    valid = len(selected) == len(labels) and set(selected) == set(labels)
                else:
                    valid = attempt.answer in ('A', 'B', 'C', 'D')
                if type(attempt.correct) is not bool or not valid or attempt.correct != (attempt.answer == answer):
                    raise HTTPException(409, '判分回执不一致')
                options = content.get('question_options')
                if family and not tree_order:
                    options = {key: options[key] for key in 'ABCD'}
                evidence.append(dict(evidence_id=attempt.id, resource_id=resource.id, resource_version=resource.version,
                    capability_id=run.node_uid, body=content['question_description'], options=normalize_options(options),
                    answer=attempt.answer, reference_answer=answer, reference_explanation=content['question_explanation'],
                    correct=attempt.correct, score=float(attempt.score) if attempt.score is not None else None, assisted=attempt.assisted))
            if run.scope == 'binary_tree.inorder':
                support = remediation_context(rows[-2:], resources[-2:], EFFECTS)
            choices = diagnosis_choices(run.scope, evidence, focus.id, support)
            if run.scope == 'stack.lifo':
                teaching, checks = stack_context(evidence)
                await self.control._state(db,run.stu_id,run.course_id)
                teaching['background'] = await personal_background(db,run)
            if family:
                teaching, checks = traversal_context(focus_resource.content, evidence)
            if teaching:
                previous = (await db.execute(select(LearningDiagnosis).where(LearningDiagnosis.stu_id==run.stu_id,
                    LearningDiagnosis.run_id==run.id,LearningDiagnosis.attempt_id==focus.id,
                    LearningDiagnosis.status=='completed').order_by(LearningDiagnosis.started_at.desc()).limit(10))).scalars().all()
                assessed = next((r for r in previous if (r.result or {}).get('assessment') and
                    (r.model_input or {}).get('skill_checks')==checks),None)
                if assessed:
                    assessment = assessed.result['assessment']
                    teaching['assessment'] = {key: deepcopy(assessment[key]) for key in ('summary', 'suggestion', 'skills')}
        except (HTTPException, IndexError, KeyError, StopIteration, TypeError, ValueError):
            problem = '资源、判分或学习记录尚未就绪，请先恢复记录或核对资源；本次不做学习困难判断。'
        stamps.update(evidence=evidence, problem=problem)
        if run.scope == 'binary_tree.inorder':
            stamps['diagnosis_choices'] = choices
            stamps['remediation_context'] = support
        if teaching or run.scope == 'stack.lifo':
            stamps['teaching_context'] = teaching
        return evidence, digest(stamps), catalog, problem, choices, support, teaching, checks

    async def read(self, db, student, attempt_id):
        await self._focus(db, student, attempt_id)
        rows = list((await db.execute(select(LearningDiagnosis).where(LearningDiagnosis.stu_id == student,
            LearningDiagnosis.attempt_id == attempt_id).order_by(LearningDiagnosis.started_at.desc())
            .execution_options(populate_existing=True))).scalars().all())
        return [public_diagnosis(row) for row in rows]

    async def request(self, db, student, attempt_id, body, *, source="manual"):
        await self.control._lock_student(db, student)
        run, focus = await self._focus(db, student, attempt_id)
        kind = 'diagnose:' + attempt_id
        prior, fingerprint = await self.control._command(db, student, run.id, kind, body)
        if prior:
            return dict(run=await self.control.read(db, student, run.id))
        self.control._version(run, body.expected_version)
        evidence, signature, catalog, problem, choices, support, teaching, checks = await self._snapshot(db, run, focus)
        rows = list((await db.execute(select(LearningDiagnosis).where(LearningDiagnosis.stu_id == student,
            LearningDiagnosis.run_id == run.id).execution_options(populate_existing=True))).scalars().all())
        for row in rows:
            if row.status == 'pending' and row.started_at < now() - timedelta(seconds=90):
                row.status, row.error_code, row.finished_at = 'failed', 'RESERVATION_EXPIRED', now()
        existing = next((r for r in reversed(sorted(rows, key=lambda r:r.started_at)) if r.attempt_id == focus.id
            and r.evidence_digest == signature and r.status in ('completed', 'pending', 'deferred')), None)
        if existing:
            self.control._save_command(db, student, run, kind, body, fingerprint, diagnosis_id=existing.id)
            await db.commit()
            return dict(run=await self.control.read(db, student, run.id))
        if (not problem and teaching and teaching['schema_version'] != 'stack-teaching.v1'
                and not teaching['assessment']):
            if run.status not in ('active', 'blocked', 'completed'):
                raise HTTPException(409, '请先恢复任务再开始小测')
            row = LearningDiagnosis(id=uid(), stu_id=student, run_id=run.id, attempt_id=focus.id,
                evidence_digest=signature, status='completed', model_reserved=False, started_at=now(), finished_at=now(),
                model_input=dict(skill_checks=checks), result=dict(status='awaiting_checks',
                    summary=teaching['observation'], teaching=teaching, skill_checks=public_checks(checks)))
            db.add(row)
            self.control._save_command(db, student, run, kind, body, fingerprint, diagnosis_id=row.id)
            await db.commit()
            return dict(run=await self.control.read(db, student, run.id))
        from app.services.learning_agent_budget import policy
        limits = policy(run)
        if not problem and (sum(r.model_reserved and r.attempt_id == focus.id for r in rows) >= limits['diagnosis_attempt'] or sum(r.model_reserved for r in rows) >= limits['diagnosis']):
            # 已过期的预留需持久显示失败，即使此次没有剩余额度。
            await db.commit()
            raise HTTPException(409, f"诊断请求预算已用完：每次作答最多{limits['diagnosis_attempt']}次、每任务{limits['diagnosis']}次；失败也计入")
        row_id = uid()
        if not problem:
            from app.services.learning_agent_budget import reserve
            await reserve(db, run, "diagnosis", "diagnosis:" + row_id, source)
        row = LearningDiagnosis(id=row_id, stu_id=student, run_id=run.id, attempt_id=focus.id,
            status='deferred' if problem else 'pending', evidence_digest=signature, model_reserved=not bool(problem), started_at=now())
        db.add(row)
        self.control._save_command(db, student, run, kind, body, fingerprint, diagnosis_id=row.id)
        if problem:
            row.result = dict(status='deferred_business_issue', summary=problem)
            row.finished_at = now()
            await db.commit()
            return dict(run=await self.control.read(db, student, run.id))
        state = await db.get(LearnerCourseState, (student, run.course_id), populate_existing=True)
        basis = dict(student_id=str(student), course_id=str(run.course_id), learning_run_id=run.id,
            command_request_id=body.request_id, task_version=run.version, goal_version=run.goal_version,
            snapshot_version=state.snapshot_version if state else 0, evidence_version=state.evidence_version if state else 0,
            catalog_version=catalog.revision)
        context = dict(**basis, trace_id=uid(), focus_evidence_id=focus.id, evidence_digest=signature,
            capability_id=run.node_uid, budget=dict(model_requests=1, tool_calls=0))
        payload = dict(model_input=dict(schema_version='learning-diagnosis-model.v0.1', based_on=basis,
            evidence_digest=signature, goal=run.goal, scope=run.scope, focus_evidence_id=focus.id,
            capability_id=run.node_uid, evidence=evidence), context=context)
        if choices:
            payload['model_input']['diagnosis_choices'] = choices
        if support:
            payload['model_input']['remediation_context'] = support
        if teaching:
            payload['model_input']['teaching_context'] = teaching
        row.model_input = deepcopy(payload)
        if checks:
            row.model_input = dict(**row.model_input,skill_checks=deepcopy(checks))
        diagnosis_id, run_id, task_version = row.id, run.id, run.version
        await db.commit()
        # 预留已经提交，进程退出/请求超时不会默默重放模型调用。
        try:
            response = await self.client.diagnose(payload)
        except HTTPException:
            response = None
        await self.control._lock_student(db, student)
        run, focus = await self._focus(db, student, attempt_id)
        row = await db.get(LearningDiagnosis, diagnosis_id, populate_existing=True)
        if row.status != 'pending':
            return dict(run=await self.control.read(db, student, run_id))
        _, current_signature, _, current_problem, _, _, _, _ = await self._snapshot(db, run, focus)
        if current_signature != signature or current_problem or run.version != task_version:
            row.status, row.error_code = 'stale', 'EVIDENCE_CHANGED'
        else:
            try:
                content, record = self._validate(response, payload)
                if checks:
                    content.update(teaching=deepcopy(teaching),skill_checks=public_checks(checks),
                        analysis_after_checks=bool(teaching.get('assessment')))
                    if teaching.get('assessment'):
                        content['assessment']=deepcopy(teaching['assessment'])
                row.status, row.result, row.call_record = 'completed', content, record
            except (ValueError, TypeError, KeyError):
                row.status, row.error_code = 'failed', 'DIAGNOSIS_UNAVAILABLE'
                error = response.get('error') if isinstance(response, dict) else None
                if isinstance(error, dict) and isinstance(error.get('code'), str) and re.fullmatch(r'[A-Z0-9_]{1,80}', error['code']):
                    row.error_code = error['code']
                record = response.get('call_record') if isinstance(response, dict) else None
                # 仅保留已匹配本次委托的错误统计，绝不保存原始异常/模型文本。
                if (isinstance(record, dict) and record.get('role') == 'diagnosis' and record.get('based_on') == basis
                    and record.get('trace_id') == context['trace_id'] and record.get('usage') in
                    (dict(model_requests=0, tool_calls=0), dict(model_requests=1, tool_calls=0))):
                    row.call_record = {k:record[k] for k in ('role', 'based_on', 'trace_id', 'usage')}
                    for key in ('prompt_tokens', 'completion_tokens'):
                        value = record.get(key)
                        row.call_record[key] = value if type(value) is int and value >= 0 else None
        row.finished_at = now()
        from app.services.learning_agent_budget import finish
        await finish(db, run, "diagnosis:" + row.id, row.status, row.call_record)
        await db.commit()
        return dict(run=await self.control.read(db, student, run_id))

    def _validate(self, response, payload):
        if not response or response.get('success') is not True or response.get('error') is not None:
            raise ValueError('诊断未成功')
        proposal, record = response['proposal'], response['call_record']
        context = payload['context']
        source = payload['model_input']
        for key in ('based_on', 'evidence_digest', 'focus_evidence_id', 'capability_id'):
            if proposal[key] != source[key]:
                raise ValueError('诊断委托或证据不匹配')
        expected_usage = dict(model_requests=1, tool_calls=0)
        if (proposal['schema_version'] != source['schema_version'] or proposal['engine'] != 'llm'
            or proposal['trace_id'] != context['trace_id'] or proposal['usage'] != expected_usage
            or record['based_on'] != source['based_on'] or record['trace_id'] != context['trace_id']
            or record['decision_id'] != proposal['decision_id'] or record['model'] != proposal['model']
            or record['role'] != 'diagnosis' or record['usage'] != expected_usage):
            raise ValueError('诊断调用记录不一致')
        content = DiagnosisContent.model_validate({k:proposal[k] for k in DiagnosisContent.model_fields if k in proposal}).model_dump()
        choices = source.get('diagnosis_choices', [])
        if choices and not any(content == DiagnosisContent.model_validate({k:v for k,v in choice.items() if k!='choice_id'}).model_dump() for choice in choices):
            raise ValueError('中序诊断改写了审核事实或核验方向')
        failed = {e['evidence_id'] for e in source['evidence'] if not e['correct']}
        for hypothesis in [*content['hypotheses'],*content['skill_gaps']]:
            ids = hypothesis['supporting_evidence_ids']
            if len(set(ids)) != len(ids) or not set(ids) <= failed:
                raise ValueError('诊断引用了无效或非错答证据')
        teaching = source.get('teaching_context')
        if teaching:
            from app.services.learning_stack_diagnosis import teaching_summary
            if content['summary'] != teaching_summary(teaching):
                raise ValueError('教学事实摘要与已核对观察不一致')
        skills = {s['skill_id'] for s in teaching['skills']} if teaching else set()
        gaps = [s['skill_id'] for s in content['skill_gaps']]
        if len(set(gaps)) != len(gaps) or not set(gaps) <= skills or (content['status']=='insufficient_evidence' and gaps):
            raise ValueError('能力假设不属于本次核验范围')
        if teaching and ((content['status']=='hypotheses' and not gaps) or
            (source['evidence'][-1]['correct'] and content['status']!='insufficient_evidence')):
            raise ValueError('教学诊断缺少具体核验能力或错误归因')
        if teaching and teaching.get('assessment'):
            passed = {r['skill_id'] for r in teaching['assessment']['skills'] if r['correct']}
            if set(gaps) & passed or (passed == skills and content['status'] != 'insufficient_evidence'):
                raise ValueError('已通过的本次核验不能继续列为能力缺口')
        return dict(**content, engine='llm', model=proposal['model'], observations=[dict(evidence_id=e['evidence_id'],
            correct=e['correct'], assisted=e['assisted'], answer=e['answer'], reference_answer=e['reference_answer']) for e in source['evidence']]), record

    async def check(self, db, student, diagnosis_id, body):
        await self.control._lock_student(db,student)
        row=(await db.execute(select(LearningDiagnosis).where(LearningDiagnosis.id==diagnosis_id,
            LearningDiagnosis.stu_id==student).execution_options(populate_existing=True))).scalars().first()
        if not row:
            raise HTTPException(404,'诊断不存在')
        run,focus=await self._focus(db,student,row.attempt_id)
        kind='skill-check:'+row.id
        prior,fingerprint=await self.control._command(db,student,run.id,kind,body)
        teaching = (row.result or {}).get('teaching') or {}
        inline = teaching.get('schema_version') in ('bfs-traversal-teaching.v1', 'tree-traversal-teaching.v1')
        if prior:
            if inline and (version := prior.result.get('auto_diagnosis_version')) is not None:
                await db.commit()
                return await self._diagnose_after_checks(db, student, run.id, focus.id, row.id, version)
            return dict(run=await self.control.read(db,student,run.id))
        self.control._version(run,body.expected_version)
        if run.status not in ('active','blocked','completed') or row.status!='completed':
            raise HTTPException(409,'请恢复任务并等待诊断完成后再核验')
        checks=(row.model_input or {}).get('skill_checks')
        if ((run.scope!='stack.lifo' and not inline) or not checks or (row.result or {}).get('assessment')):
            raise HTTPException(409,'本次诊断无可提交核验，或已保存回答')
        _,_,_,problem,_,_,_,current_checks=await self._snapshot(db,run,focus)
        if problem or current_checks!=checks or set(body.answers)!={c['id'] for c in checks}:
            raise HTTPException(409,'核验内容或资源已变化，请重新读取诊断')
        result=deepcopy(row.result)
        result['assessment'] = (assess_traversal_checks if inline else assess_checks)(checks, body.answers)
        row.result=result
        run.version+=1
        state=await self.control._state(db,student,run.course_id)
        state.evidence_version+=1
        state.snapshot_version+=1
        extra = dict(auto_diagnosis_version=run.version) if inline else {}
        self.control._save_command(db,student,run,kind,body,fingerprint,diagnosis_id=row.id,**extra)
        await db.commit()
        if inline:
            return await self._diagnose_after_checks(db, student, run.id, focus.id, row.id, run.version)
        return dict(run=await self.control.read(db,student,run.id),notice='核验已保存，不计分；可根据核验结果更新分析。')

    async def _diagnose_after_checks(self, db, student, run_id, attempt_id, diagnosis_id, version):
        # 保存小测与模型调用分开，沿用原诊断预算和不可重放的服务端预留。
        try:
            return await self.request(db, student, attempt_id, RunCommand(
                request_id="traversal-check:" + diagnosis_id, expected_version=version), source="skill_check")
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            await db.rollback()
            return dict(run=await self.control.read(db, student, run_id),
                        notice="小测已保存，可以查看逐题反馈。Agent 暂未生成分析。")
