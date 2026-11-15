"""确定性辅导控制：帮助先提交、一次模型委托、迟到复核与持久只读恢复。"""
from copy import deepcopy
from datetime import timedelta
import re
from fastapi import HTTPException
from sqlalchemy import select
from app.models.learning_run import LearningTutoring, LearningActivity, LearningAttempt, LearningExposure, LearnerCourseState
from app.schemas.learning_tutoring import TutoringContent, check_hint, check_tutoring_text
from app.services.learning_catalog import digest
from app.services.learning_options import normalize_options
from app.services.learning_tutoring_guidance import guidance_choices
from app.services.learning_run_service import LearningRunService, now, uid, EFFECTS
from app.services.planning_client import PlanningClient
from app.services.learning_knowledge import LearningKnowledgeService, curated_bfs_topic, verified_supplementary_choices


def public_tutoring(row):
    return dict(id=row.id,activity_id=row.activity_id,attempt_id=row.attempt_id,target_kind=row.target_kind,
        reply_to_id=(row.model_input or {}).get('reply_to_id'),model_reserved=row.model_reserved,
        request_kind=row.request_kind,student_question=row.student_question,status=row.status,result=row.result,
        error_code=row.error_code,created_at=row.started_at.isoformat(),finished_at=row.finished_at.isoformat() if row.finished_at else None)


def tutoring_options(value) -> list[str]:
    """题库选项可能是 {A: ...} 或 ['A. ...']；Agent 契约只收字符串列表。"""
    return normalize_options(value)


class LearningTutoringService:
    def __init__(self, client=None, knowledge=None):
        self.control = LearningRunService()
        self.client = client or PlanningClient()
        self.knowledge = knowledge or LearningKnowledgeService()

    async def _target(self, db, student, target, kind):
        if kind == 'attempt':
            attempt,run,activity = await self.control._attempt(db,student,target)
        else:
            activity = (await db.execute(select(LearningActivity).where(LearningActivity.id==target,
                LearningActivity.stu_id==student).execution_options(populate_existing=True))).scalars().first()
            if not activity:
                raise HTTPException(404,'活动不存在')
            run = await self.control._run(db,student,activity.run_id)
            attempt = None
            if activity.mode != 'learn':
                raise HTTPException(409,'题目求助必须绑定当次作答尝试')
        return run,activity,attempt

    def _policy(self, run, activity, attempt, request_kind):
        submitted = attempt is not None and attempt.status in ('graded','synced')
        if submitted:
            if request_kind != 'explanation' or run.status not in ('active','completed','blocked'):
                raise HTTPException(409,'此时只能请求本人已提交作答的讲解；暂停任务请先恢复')
            return 'submitted_attempt','reference_allowed'
        if run.status != 'active' or activity.status != 'in_progress':
            raise HTTPException(409,'请先进入当前活动；暂停任务请先恢复')
        if attempt is not None and (attempt.status != 'open' or request_kind != 'hint'):
            raise HTTPException(409,'未提交题只能请求提示，不能提前揭晓答案')
        if attempt is None and request_kind != 'explanation':
            raise HTTPException(409,'资料活动仅支持解释')
        return 'current_activity', 'hints_only' if attempt is not None else 'material_only'

    async def _snapshot(self, db, run, activity, attempt, request_kind, question,
                        knowledge_scope='current_material', knowledge_snapshot=None, reply_to_id=None):
        target_kind,permission = self._policy(run,activity,attempt,request_kind)
        if target_kind == 'current_activity':
            current = await self.control._current(db,run)
            if current is None or current.id != activity.id:
                raise HTTPException(409,'不能越过当前活动请求辅导')
        catalog = await self.control._catalog(db,run)
        resource = await self.control._resource(db,run,activity)
        exposure = await db.get(LearningExposure,(run.stu_id,resource.id),populate_existing=True)
        if not exposure:
            raise HTTPException(409,'内容尚未进入，不能请求辅导')
        content = resource.content
        source = dict(resource_id=resource.id,resource_version=resource.version,title=resource.title,
            body=content['body'] if attempt is None else content['question_description'],
            options=[] if attempt is None else tutoring_options(content.get('question_options')))
        receipt = None
        if attempt is not None:
            if (attempt.resource_id,attempt.resource_version) != (resource.id,resource.version):
                raise HTTPException(409,'当次作答资源版本不符')
            if target_kind == 'submitted_attempt':
                if attempt.status != 'synced' or not attempt.submitted_at or any(attempt.effects.get(k)!='success' for k in ('grading',*EFFECTS)):
                    raise HTTPException(409,'请先恢复当次学习结果同步')
                reference = content['question_answer']
                if type(attempt.correct) is not bool or attempt.answer not in ('A','B','C','D') or attempt.correct != (attempt.answer==reference):
                    raise HTTPException(409,'判分回执不一致，先核对记录')
                receipt = dict(answer=attempt.answer,correct=attempt.correct,assisted=attempt.assisted,
                    reference_answer=reference,reference_explanation=content['question_explanation'])
        materials = []
        seen_resources = {resource.id}
        for previous in await self.control._activities(db,run):
            if previous.position >= activity.position or previous.mode != 'learn' or previous.status != 'completed':
                continue
            item = await self.control._resource(db,run,previous)
            if item.kind != 'material':
                raise HTTPException(409,'学习资料类型不一致')
            if item.id in seen_resources:
                continue
            seen_resources.add(item.id)
            materials.append(dict(resource_id=item.id,resource_version=item.version,title=item.title,body=item.content['body'],options=[]))
            if len(materials) == 2:
                break
        state = await db.get(LearnerCourseState,(run.stu_id,run.course_id),populate_existing=True)
        basis = dict(student_id=str(run.stu_id),course_id=str(run.course_id),learning_run_id=run.id,
            task_version=run.version,goal_version=run.goal_version,snapshot_version=state.snapshot_version if state else 0,
            evidence_version=state.evidence_version if state else 0,catalog_version=catalog.revision)
        values = dict(schema_version='learning-tutoring-model.v0.1',activity_id=activity.id,
            target_id=attempt.id if attempt else activity.id,target_kind=target_kind,answer_permission=permission,
            scope=run.scope,student_question=question,request_kind=request_kind,source=source,materials=materials,receipt=receipt)
        try:
            values['guidance_choices'] = guidance_choices(run.scope, permission, source, materials, receipt)
        except ValueError:
            raise HTTPException(409,'本题尚不能可靠复算讲解，请先核对审核资源和参考答案') from None
        if knowledge_scope == 'related_sources' and permission != 'hints_only':
            if knowledge_snapshot is None:
                knowledge_snapshot = await self.knowledge.collect(db, run, question)
            else:
                try:
                    await self.knowledge.validate(db, run, knowledge_snapshot)
                except ValueError:
                    raise HTTPException(409, '补充资料内容或权限已变化') from None
            values['supplementary_sources'] = deepcopy(knowledge_snapshot['sources'])
            values['knowledge_status'] = 'retrieved' if knowledge_snapshot['sources'] else 'unavailable'
            supplemental_choices = verified_supplementary_choices(run.scope, knowledge_snapshot['sources'])
            curated_topic = curated_bfs_topic(run, question)
            if curated_topic:
                curated = next((item for item in knowledge_snapshot['sources']
                               if item['resource_id'] == f'public:bfs-{curated_topic}'), None)
                if curated:
                    supplemental_choices = [dict(choice_id=curated_topic, title=curated['title'], text=curated['body'],
                                                 citation_resource_ids=[curated['resource_id']])]
            if supplemental_choices:
                values['supplementary_choices'] = supplemental_choices
                if permission == 'material_only':
                    values['guidance_choices'] = [dict(choice_id='material',title='结合补充教材理解',
                        text='下面结合补充教材说明相关规则、前置概念和适用条件，可与本活动的学习资料对照。',
                        citation_resource_ids=[source['resource_id']])]
                elif receipt is not None and not values['guidance_choices']:
                    text = f"本次选择 {receipt['answer']}，参考答案为 {receipt['reference_answer']}。"
                    explanation = receipt['reference_explanation']
                    if explanation and len(text) + 1 + len(explanation) <= 3000:
                        text += '\n' + explanation
                    values['guidance_choices'] = [dict(
                        choice_id='receipt', title='核对本题的作答和参考解法', text=text,
                        citation_resource_ids=[source['resource_id']],
                    )]
        if reply_to_id:
            from app.services.learning_tutoring_conversation import conversation
            values['conversation'] = await conversation(db, run, activity, attempt, values, reply_to_id, self.knowledge)
        signed = dict(basis=basis,content=values,assisted=attempt.assisted if attempt else None,helped=exposure.helped)
        if reply_to_id:
            signed['reply_to_id'] = reply_to_id
        signature = digest(signed)
        return values,basis,signature

    async def request(self, db, student, target, kind, body):
        await self.control._lock_student(db,student)
        run,activity,attempt = await self._target(db,student,target,kind)
        command_kind = 'tutor:' + kind + ':' + target
        prior,fingerprint = await self.control._command(db,student,run.id,command_kind,body)
        if prior:
            return dict(run=await self.control.read(db,student,run.id))
        self.control._version(run,body.expected_version)
        target_kind,permission = self._policy(run,activity,attempt,body.request_kind)
        if body.reply_to_id:
            from app.services.learning_tutoring_conversation import parent_for
            await parent_for(db, run, activity, attempt, permission, body.reply_to_id)
        # 非法目标/模式在预留之前拒绝；资料/同步故障保存deferred，但不请求模型。
        current = await self.control._current(db,run)
        if target_kind == 'current_activity' and (current is None or current.id != activity.id):
            raise HTTPException(409,'只能请求当前活动的辅导')
        rows = list((await db.execute(select(LearningTutoring).where(LearningTutoring.stu_id==student,
            LearningTutoring.run_id==run.id).order_by(LearningTutoring.started_at).execution_options(populate_existing=True))).scalars().all())
        # 同目标/疑问优先复核已冻结检索；命令重放在此前返回，不重复读公网。
        knowledge_snapshot = None
        if body.knowledge_scope == 'related_sources' and permission != 'hints_only':
            saved = next((r for r in reversed(rows) if r.activity_id==activity.id and r.student_question==body.student_question
                          and r.model_input and r.model_input.get('knowledge_snapshot') is not None), None)
            if saved:
                try:
                    await self.knowledge.validate(db, run, saved.model_input['knowledge_snapshot'])
                    frozen = saved.model_input['knowledge_snapshot']
                    curated_topic = curated_bfs_topic(run, body.student_question)
                    if not curated_topic or any(s['resource_id'] == f'public:bfs-{curated_topic}' for s in frozen['sources']):
                        knowledge_snapshot = deepcopy(frozen)
                except ValueError:
                    pass
            if knowledge_snapshot is None:
                knowledge_snapshot = await self.knowledge.collect(db, run, body.student_question)
        problem = None
        try:
            values,basis,signature = await self._snapshot(db,run,activity,attempt,body.request_kind,body.student_question,
                                                        body.knowledge_scope, knowledge_snapshot, body.reply_to_id)
        except (HTTPException,KeyError,TypeError,ValueError):
            problem = '资源或学习记录尚未就绪，请先恢复记录或核对资料；本次未调用辅导模型。'
            signature = digest(dict(target=target,version=run.version,question=body.student_question,reply_to_id=body.reply_to_id,problem=problem))
        for row in rows:
            if row.status=='pending' and row.started_at < now()-timedelta(seconds=90):
                row.status,row.error_code,row.finished_at = 'failed','RESERVATION_EXPIRED',now()
        existing = next((r for r in reversed(rows) if r.activity_id==activity.id and r.evidence_digest==signature
            and r.request_kind==body.request_kind and r.student_question==body.student_question and r.status in ('completed','pending','deferred')),None)
        if existing:
            self.control._save_command(db,student,run,command_kind,body,fingerprint,tutoring_id=existing.id)
            await db.commit()
            return dict(run=await self.control.read(db,student,run.id))
        from app.services.learning_agent_budget import policy
        limits = policy(run)
        if not problem and (sum(r.model_reserved for r in rows)>=limits['tutoring'] or sum(r.model_reserved and r.activity_id==activity.id for r in rows)>=limits['tutoring_activity']):
            await db.commit()
            raise HTTPException(409,f"辅导额度已用完：每活动最多{limits['tutoring_activity']}次、每任务{limits['tutoring']}次，失败也占额；仍可继续原活动。")
        row_id = uid()
        if not problem:
            from app.services.learning_agent_budget import reserve
            await reserve(db, run, 'tutoring', 'tutoring:' + row_id)
        if not problem and attempt is not None and target_kind=='current_activity' and not attempt.assisted:
            exposure = await db.get(LearningExposure,(student,attempt.resource_id),populate_existing=True)
            attempt.assisted,exposure.helped = True,True
            state = await self.control._state(db,student,run.course_id)
            state.evidence_version += 1
            state.snapshot_version += 1
            run.version += 1
            await db.flush()
            values,basis,signature = await self._snapshot(db,run,activity,attempt,body.request_kind,body.student_question,
                body.knowledge_scope, knowledge_snapshot, body.reply_to_id)
        row = LearningTutoring(id=row_id,stu_id=student,run_id=run.id,activity_id=activity.id,
            attempt_id=attempt.id if attempt else None,target_kind=target_kind,request_kind=body.request_kind,
            student_question=body.student_question,answer_permission=permission,evidence_digest=signature,
            status='deferred' if problem else 'pending',model_reserved=not bool(problem),started_at=now())
        row.model_input = dict(reply_to_id=body.reply_to_id, knowledge_scope=body.knowledge_scope)
        db.add(row)
        self.control._save_command(db,student,run,command_kind,body,fingerprint,tutoring_id=row.id)
        if problem:
            row.result = dict(text=problem)
            row.finished_at = now()
            await db.commit()
            return dict(run=await self.control.read(db,student,run.id))
        basis['command_request_id'] = body.request_id
        values.update(based_on=basis,evidence_digest=signature)
        keys = ('activity_id','target_id','target_kind','answer_permission','evidence_digest')
        payload = dict(model_input=values,context=dict(**basis,**{k:values[k] for k in keys},trace_id=uid(),budget=dict(model_requests=1,tool_calls=0)))
        row.model_input = dict(deepcopy(payload),reply_to_id=body.reply_to_id,knowledge_scope=body.knowledge_scope)
        if knowledge_snapshot is not None:
            row.model_input['knowledge_snapshot'] = deepcopy(knowledge_snapshot)
        row_id,run_id = row.id,run.id
        await db.commit()
        # 此处进程退出只留下pending，GET或同命令重放绝不自动重发模型请求。
        try:
            response = await self.client.tutor(payload)
        except HTTPException:
            response = None
        await self.control._lock_student(db,student)
        run,activity,attempt = await self._target(db,student,target,kind)
        row = await db.get(LearningTutoring,row_id,populate_existing=True)
        if row.status != 'pending':
            return dict(run=await self.control.read(db,student,run_id))
        try:
            _,_,current_signature = await self._snapshot(db,run,activity,attempt,body.request_kind,body.student_question,
                                                        body.knowledge_scope, knowledge_snapshot, body.reply_to_id)
        except (HTTPException,KeyError,TypeError,ValueError):
            current_signature = None
        if current_signature != signature:
            row.status,row.error_code = 'stale','CONTEXT_CHANGED'
        else:
            try:
                row.result,row.call_record = self._validate(response,payload)
                if knowledge_snapshot is not None:
                    row.result['retrieval'] = {k: knowledge_snapshot[k] for k in ('public_status', 'retrieved_at')}
                    row.result['retrieval']['status'] = values.get('knowledge_status', 'not_requested')
                curated_topic = curated_bfs_topic(run, body.student_question) if knowledge_snapshot else None
                if curated_topic and f'public:bfs-{curated_topic}' in row.result['supplementary_citation_ids']:
                    row.result['bfs_example'] = curated_topic
                row.status = 'completed'
            except (ValueError,TypeError,KeyError):
                row.status,row.error_code = 'failed','TUTORING_UNAVAILABLE'
                error = response.get('error') if isinstance(response,dict) else None
                if isinstance(error,dict) and re.fullmatch(r'[A-Z0-9_]{1,80}',str(error.get('code',''))):
                    row.error_code = error['code']
        # 即使结果过期/失败，实际调用统计仍应保留；原模型文本不会落错误日志。
        record = response.get('call_record') if isinstance(response,dict) else None
        used = record.get('usage') if isinstance(record,dict) else None
        valid_usage = (isinstance(used,dict) and set(used)=={'model_requests','tool_calls'} and
            type(used['model_requests']) is int and used['model_requests'] in (0,1) and type(used['tool_calls']) is int and used['tool_calls']==0)
        if isinstance(record,dict) and record.get('role')=='tutoring' and record.get('based_on')==basis and record.get('trace_id')==payload['context']['trace_id'] and valid_usage:
            row.call_record = dict(row.call_record or {},**{k:record[k] for k in ('role','based_on','trace_id','usage')})
            for key in ('prompt_tokens','completion_tokens'):
                value = record.get(key)
                row.call_record[key] = value if type(value) is int and value>=0 else None
            if (isinstance(response.get('error'), dict) and response.get('success') is False and
                response['error'].get('code') == 'MODEL_TUTORING_INVALID' and used['model_requests']==1 and record.get('validation_failure') is not None):
                from app.schemas.learning_tutoring import TutoringValidationFailure
                try:
                    row.call_record = dict(row.call_record, validation_failure=TutoringValidationFailure.model_validate(
                        record['validation_failure']).model_dump())
                except ValueError:
                    pass  # 非法审计不影响原失败和调用成本保存，也不透传未知字段。
        row.finished_at = now()
        from app.services.learning_agent_budget import finish
        await finish(db, run, "tutoring:" + row.id, row.status, row.call_record)
        await db.commit()
        return dict(run=await self.control.read(db,student,run_id))

    def _validate(self, response, payload):
        if not response or response.get('success') is not True or response.get('error') is not None:
            raise ValueError('辅导未成功')
        proposal,record = response['proposal'],response['call_record']
        source,context = payload['model_input'],payload['context']
        keys = ('schema_version','based_on','activity_id','target_id','target_kind','answer_permission','evidence_digest','request_kind')
        if any(proposal[k]!=source[k] for k in keys):
            raise ValueError('辅导目标或权限不一致')
        required_content = {'text','reference_answer_included','citation_resource_ids'}
        if (not (set(keys)|required_content|{'engine','trace_id','decision_id','model','usage'}) <= set(proposal) or
            not set(proposal) <= set(keys)|set(TutoringContent.model_fields)|{'engine','trace_id','decision_id','model','usage'}):
            raise ValueError('辅导包含越界字段')
        usage = dict(model_requests=1,tool_calls=0)
        if proposal['engine']!='llm' or proposal['trace_id']!=context['trace_id'] or proposal['usage']!=usage or record['usage']!=usage or record['role']!='tutoring' or record['based_on']!=source['based_on'] or any(record[k]!=proposal[k] for k in ('trace_id','decision_id','model')):
            raise ValueError('调用记录不匹配')
        content = TutoringContent.model_validate({k:proposal[k] for k in TutoringContent.model_fields if k in proposal}).model_dump()
        choices = source.get('guidance_choices', [])
        if choices and not any({k:content[k] for k in required_content} == dict(text=c['text'], citation_resource_ids=c['citation_resource_ids'],
                reference_answer_included=source['answer_permission']=='reference_allowed') for c in choices):
            raise ValueError('辅导改写了已核对的提示或操作状态')
        if not content['text'].strip() or content['reference_answer_included'] and source['answer_permission']!='reference_allowed':
            raise ValueError('辅导升级答案权限')
        check_tutoring_text(content['text'])
        if source['request_kind']=='hint':
            check_hint(content['text'],source['source']['options'])
        allowed = {r['resource_id']:r for r in [source['source'],*source['materials']]}
        citations = content['citation_resource_ids']
        if len(set(citations))!=len(citations) or not set(citations)<=allowed.keys():
            raise ValueError('引用不在授权范围')
        extra = {r['resource_id']: r for r in source.get('supplementary_sources', [])}
        extra_citations = content['supplementary_citation_ids']
        if (len(set(extra_citations)) != len(extra_citations) or not set(extra_citations) <= extra.keys() or
            bool(content['supplementary_text'].strip()) != bool(extra_citations) or bool(extra) != bool(extra_citations)):
            raise ValueError('补充解释必须引用本次授权来源')
        if source['answer_permission']=='hints_only' and (extra or extra_citations):
            raise ValueError('未提交题不能开放补充知识')
        check_tutoring_text(content['supplementary_text'])
        if source.get('supplementary_choices') and not any(
            content['supplementary_text']==c['text'] and extra_citations==c['citation_resource_ids']
            for c in source['supplementary_choices']):
            raise ValueError('补充讲解改写了已核对的关键结论')
        if re.search(r'https?://|www\.|\]\(', content['supplementary_text'], re.I):
            raise ValueError('不能自行编造补充出处链接')
        if not isinstance(proposal['model'],str) or not re.fullmatch(r'[\w.:-]{1,160}',proposal['model']):
            raise ValueError('模型标识不合法')
        safe_record = {k:record[k] for k in ('role','model','decision_id','based_on','trace_id','usage')}
        return dict(**content,engine='llm',model=proposal['model'],citations=[dict(resource_id=k,title=allowed[k]['title'],resource_version=allowed[k]['resource_version']) for k in citations],
                    supplementary_verified=bool(source.get('supplementary_choices')),
                    supplementary_citations=[{key:extra[k][key] for key in ('resource_id','title','resource_version','source_kind','url')} for k in extra_citations]),safe_record
