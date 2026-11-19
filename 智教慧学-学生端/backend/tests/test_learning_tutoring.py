"""辅导使用真实内存SQL与原判分；模型为明确替身，覆盖断点与权限。"""
from copy import deepcopy
from datetime import timedelta
import json
import unittest
from unittest.mock import AsyncMock
from fastapi import HTTPException
from sqlalchemy import select,func
import test_learning_runs as baseline
from app.models import ExerciseRecord
from app.models.learning_run import LearningTutoring,LearningAttempt,LearningExposure,LearningResource,LearningRun,LearningActivity
from app.schemas.learning_tutoring import RequestTutoring
from app.schemas.learning_run import SubmitAttempt,ControlRun
from app.services.learning_tutoring_service import LearningTutoringService, tutoring_options
from app.services.learning_run_service import now


class TutorStub:
    def __init__(self):
        self.payloads=[]

    async def tutor(self,payload):
        self.payloads.append(deepcopy(payload))
        source,context=payload['model_input'],payload['context']
        proposal={k:source[k] for k in ('schema_version','based_on','activity_id','target_id','target_kind','answer_permission','evidence_digest','request_kind')}
        proposal.update(engine='llm',trace_id=context['trace_id'],decision_id='fixture:tutor',model='explicit-test-stub',
            usage=dict(model_requests=1,tool_calls=0),text='先关注每一步开始前的位置：你准备如何记录它的变化？',
            reference_answer_included=source['answer_permission']=='reference_allowed',citation_resource_ids=[source['source']['resource_id']])
        if source.get('guidance_choices'):
            choice = source['guidance_choices'][0]
            proposal.update(text=choice['text'], citation_resource_ids=choice['citation_resource_ids'])
        return dict(success=True,error=None,proposal=proposal,call_record=dict(role='tutoring',model=proposal['model'],
            trace_id=context['trace_id'],decision_id=proposal['decision_id'],based_on=source['based_on'],usage=proposal['usage']))


class TutoringTests(unittest.IsolatedAsyncioTestCase):
    setUp=baseline.LearningRunTests.setUp
    asyncSetUp=baseline.LearningRunTests.asyncSetUp
    key=baseline.LearningRunTests.key
    body=baseline.LearningRunTests.body
    create=baseline.LearningRunTests.create
    current=baseline.LearningRunTests.current
    finish_current=baseline.LearningRunTests.finish_current
    active=baseline.LearningRunTests.active

    def request(self,run,kind='hint',question='这一步该关注什么？'):
        return RequestTutoring(**self.body(run).model_dump(),request_kind=kind,student_question=question)

    async def open_question(self,independent=False):
        run=await self.finish_current(await self.active())
        if independent:run=await self.finish_current(run)
        entered=await self.current(run)
        run=entered['run']
        activity=next(a for a in run['activities'] if a['id']==run['current_activity_id'])
        self.tutor_model=TutorStub();self.tutor=LearningTutoringService(self.tutor_model)
        return run,activity['attempt']['id']

    async def ask(self,run,attempt,body=None):
        return (await self.tutor.request(self.db,101,attempt,'attempt',body or self.request(run)))['run']

    async def test_material_explanation_persistent_without_ledger_or_auto_completion(self):
        run=(await self.current(await self.active()))['run'];model=TutorStub();service=LearningTutoringService(model)
        body=self.request(run,'explanation')
        result=await service.request(self.db,101,run['current_activity_id'],'activity',body)
        self.assertEqual(result['run']['tutorings'][0]['status'],'completed')
        self.assertEqual(result['run']['activities'][0]['status'],'in_progress')
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)),0)
        self.assertEqual(model.payloads[0]['model_input']['answer_permission'],'material_only')
        self.assertIsNone(model.payloads[0]['model_input']['receipt'])
        await service.request(self.db,101,run['current_activity_id'],'activity',self.request(run,'explanation'))
        self.assertEqual(len(model.payloads),1)

    async def test_help_committed_before_model_and_no_answer_in_projection(self):
        run,attempt=await self.open_question();original=self.tutor_model.tutor
        async def observed(payload):
            self.assertTrue(self.session.get(LearningAttempt,attempt).assisted)
            self.assertTrue(self.session.get(LearningExposure,(101,self.session.get(LearningAttempt,attempt).resource_id)).helped)
            self.assertEqual(self.session.scalar(select(func.count()).select_from(LearningTutoring)),1)
            self.assertIsNone(payload['model_input']['receipt'])
            self.assertNotIn('question_answer',json.dumps(payload))
            self.assertNotIn('reference_answer',json.dumps(payload))
            return await original(payload)
        self.tutor_model.tutor=observed
        result=await self.ask(run,attempt)
        self.assertEqual(result['tutorings'][0]['status'],'completed')
        self.assertEqual(result['version'],run['version']+1)
        self.assertNotIn('model_input',result['tutorings'][0])

    async def test_same_command_and_new_command_reuse_success(self):
        run,attempt=await self.open_question();body=self.request(run)
        result=await self.ask(run,attempt,body)
        await self.ask(run,attempt,body)
        result=await self.ask(result,attempt)
        self.assertEqual(len(self.tutor_model.payloads),1)
        self.assertIsNone(result['tutoring_budget']['remaining'])
        with self.assertRaises(HTTPException):
            await self.ask(result,attempt,body.model_copy(update={'student_question':'另一个疑问'}))

    async def test_assisted_independent_answer_uses_original_replacement(self):
        run,attempt=await self.open_question(True);run=await self.ask(run,attempt)
        resource=self.session.get(LearningResource,self.session.get(LearningAttempt,attempt).resource_id)
        result=await self.service.submit(self.db,101,attempt,SubmitAttempt(**self.body(run).model_dump(),answer=resource.content['question_answer']))
        self.assertTrue(result['receipt']['assisted']);self.assertTrue(result['receipt']['correct'])
        self.assertEqual(result['run']['independent_passed'],0)
        self.assertEqual(next(a for a in result['run']['activities'] if a['attempt'] and a['attempt']['id']==attempt)['status'],'replaced')
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)),2)

    async def test_submitted_explanation_uses_immutable_receipt_without_changing_assisted(self):
        run=await self.finish_current(await self.finish_current(await self.active()))
        attempt=next(a['attempt']['id'] for a in run['activities'] if a['attempt'])
        model=TutorStub();service=LearningTutoringService(model)
        before=self.session.get(LearningAttempt,attempt).assisted
        record=self.session.get(ExerciseRecord,self.session.get(LearningAttempt,attempt).exercise_record_id)
        record.do_stu_answer='X';self.session.commit()
        result=await service.request(self.db,101,attempt,'attempt',self.request(run,'explanation'))
        self.assertEqual(result['run']['tutorings'][0]['status'],'completed')
        self.assertEqual(model.payloads[0]['model_input']['receipt']['answer'],self.session.get(LearningAttempt,attempt).answer)
        self.assertEqual(result['run']['version'],run['version'])
        self.assertEqual(self.session.get(LearningAttempt,attempt).assisted,before)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)),1)

    async def test_unsubmitted_explanation_and_cross_account_denied_before_call(self):
        run,attempt=await self.open_question()
        for student,body in [(101,self.request(run,'explanation')),(102,self.request(run))]:
            with self.assertRaises(HTTPException):await self.tutor.request(self.db,student,attempt,'attempt',body)
        self.assertEqual(self.tutor_model.payloads,[])
        self.assertFalse(self.session.get(LearningAttempt,attempt).assisted)

    async def test_future_and_unentered_activity_denied(self):
        run=await self.active();service=LearningTutoringService(TutorStub())
        with self.assertRaises(HTTPException):await service.request(self.db,101,run['current_activity_id'],'activity',self.request(run,'explanation'))
        self.assertEqual(service.client.payloads,[])

    async def test_failure_keeps_help_and_new_requests_remain_available(self):
        run,attempt=await self.open_question();self.tutor_model.tutor=AsyncMock(side_effect=HTTPException(503,'故障注入'))
        first=self.request(run);run=await self.ask(run,attempt,first)
        await self.ask(run,attempt,first)
        run=await self.ask(run,attempt,self.request(run,question='再问一步'))
        self.assertEqual([r['status'] for r in run['tutorings']],['failed','failed'])
        self.assertTrue(self.session.get(LearningAttempt,attempt).assisted)
        run=await self.ask(run,attempt)
        self.assertEqual(self.tutor_model.tutor.call_count,3)
        self.assertTrue(run['tutoring_budget']['unlimited'])

    async def test_pending_crash_is_read_only_until_explicit_expiry(self):
        run,attempt=await self.open_question();body=self.request(run)
        self.tutor_model.tutor=AsyncMock(side_effect=RuntimeError('模拟进程退出'))
        with self.assertRaises(RuntimeError):await self.ask(run,attempt,body)
        run=await self.service.read(self.db,101,run['id'])
        self.assertEqual(run['tutorings'][0]['status'],'pending')
        self.tutor_model.tutor=TutorStub().tutor
        run=await self.ask(run,attempt)
        self.assertEqual(len(run['tutorings']),1)
        row=self.session.scalar(select(LearningTutoring));row.started_at=now()-timedelta(seconds=91);self.session.commit()
        run=await self.ask(run,attempt)
        self.assertEqual([r['status'] for r in run['tutorings']],['failed','completed'])

    async def test_business_sync_problem_deferred_without_call(self):
        run=await self.finish_current(await self.finish_current(await self.active()))
        attempt=next(a['attempt']['id'] for a in run['activities'] if a['attempt'])
        self.session.get(LearningAttempt,attempt).status='graded';self.session.commit()
        service=LearningTutoringService(TutorStub())
        result=await service.request(self.db,101,attempt,'attempt',self.request(run,'explanation'))
        self.assertEqual(result['run']['tutorings'][0]['status'],'deferred')
        self.assertEqual(service.client.payloads,[])

    async def test_late_submission_discards_model_result_but_preserves_help(self):
        run,attempt=await self.open_question();original=self.tutor_model.tutor
        async def submit_during(payload):
            latest=await self.service.read(self.db,101,run['id'])
            resource=self.session.get(LearningResource,self.session.get(LearningAttempt,attempt).resource_id)
            await self.service.submit(self.db,101,attempt,SubmitAttempt(**self.body(latest).model_dump(),answer=resource.content['question_answer']))
            return await original(payload)
        self.tutor_model.tutor=submit_during
        result=await self.ask(run,attempt)
        self.assertEqual(result['tutorings'][0]['status'],'stale')
        self.assertIsNone(result['tutorings'][0]['result'])
        self.assertTrue(self.session.get(LearningAttempt,attempt).assisted)

    async def test_resource_change_discards_late_result(self):
        run,attempt=await self.open_question();original=self.tutor_model.tutor
        async def changed(payload):
            response=await original(payload)
            self.session.get(LearningResource,payload['model_input']['source']['resource_id']).reviewed=False
            self.session.commit();return response
        self.tutor_model.tutor=changed
        result=await self.ask(run,attempt)
        self.assertEqual(result['tutorings'][0]['status'],'stale')

    async def test_leaked_answer_is_rejected_by_backend_even_if_agent_claims_valid(self):
        run,attempt=await self.open_question();original=self.tutor_model.tutor
        async def leaked(payload):
            response=await original(payload);response['proposal']['text']='正确答案是 A';return response
        self.tutor_model.tutor=leaked
        result=await self.ask(run,attempt)
        self.assertEqual(result['tutorings'][0]['status'],'failed')
        self.assertIsNone(result['tutorings'][0]['result'])

    async def test_approved_hint_cannot_be_rewritten_even_without_leak_keywords(self):
        run,attempt=await self.open_question();original=self.tutor_model.tutor
        async def changed(payload):
            response=await original(payload)
            self.assertEqual(len(payload['model_input']['guidance_choices']),3)
            response['proposal']['text']='这是模型自行改写的一段提示。'
            return response
        self.tutor_model.tutor=changed
        run=await self.ask(run,attempt)
        self.assertEqual(run['tutorings'][-1]['status'],'failed')
        self.assertIsNone(run['tutorings'][-1]['result'])
        self.assertTrue(self.session.get(LearningAttempt,attempt).assisted)

    async def test_stack_state_rewrite_rejected_independently_by_backend(self):
        from app.services.learning_tutoring_guidance import guidance_choices
        from test_learning_tutoring_guidance import BODY,OPTIONS
        run,attempt=await self.open_question();await self.ask(run,attempt)
        payload=deepcopy(self.tutor_model.payloads[0]);source=payload['model_input']
        source.update(scope='stack.lifo',answer_permission='reference_allowed',target_kind='submitted_attempt',request_kind='explanation',
            receipt=dict(answer='A',reference_answer='B',correct=False))
        source['source'].update(body=BODY,options=OPTIONS)
        source['guidance_choices']=guidance_choices('stack.lifo','reference_allowed',source['source'],[],source['receipt'])
        response=await TutorStub().tutor(payload)
        self.tutor._validate(response,payload)
        response['proposal']['text']='依序进栈到3后，栈中自底向顶有1、2；此时要按目标序列先弹出3，则可以做到。'
        with self.assertRaises(ValueError):self.tutor._validate(response,payload)

    async def test_unverified_stack_grammar_deferred_without_model_reservation(self):
        from test_learning_framework import FrameworkTests
        run=await FrameworkTests.stack(self)
        run=await self.service.control(self.db,101,run['id'],ControlRun(**self.body(run).model_dump(),
            action='confirm',decision_id=run['proposal']['decision_id']))
        run=await self.finish_current(await self.finish_current(run))
        attempt=next(a['attempt']['id'] for a in run['activities'] if a['attempt'])
        service=LearningTutoringService(TutorStub())
        result=await service.request(self.db,101,attempt,'attempt',self.request(run,'explanation'))
        self.assertEqual(result['run']['tutorings'][0]['status'],'deferred')
        self.assertFalse(self.session.scalar(select(LearningTutoring)).model_reserved)
        self.assertEqual(service.client.payloads,[])

    async def test_unverified_inorder_grammar_deferred_before_model_call(self):
        from app.services.learning_catalog import resource_version
        for resource in self.session.scalars(select(LearningResource).where(LearningResource.kind=='question')):
            resource.content=dict(resource.content,question_description='格式未知的中序题干')
            resource.version=resource_version(resource)
        self.session.commit()
        run=await self.finish_current(await self.finish_current(await self.active()))
        attempt=next(a['attempt']['id'] for a in run['activities'] if a['attempt'])
        service=LearningTutoringService(TutorStub())
        result=await service.request(self.db,101,attempt,'attempt',self.request(run,'explanation'))
        self.assertEqual(result['run']['tutorings'][0]['status'],'deferred')
        self.assertEqual(service.client.payloads,[])

    async def test_tree_return_state_rewrite_rejected_by_backend(self):
        run,attempt=await self.open_question()
        run=await self.finish_current(run)
        original=self.tutor_model.tutor
        async def changed(payload):
            response=await original(payload)
            self.assertEqual(len(payload['model_input']['guidance_choices']),3)
            response['proposal']['text']='各次回溯都只回到已访问的父节点。'
            return response
        self.tutor_model.tutor=changed
        result=await self.tutor.request(self.db,101,attempt,'attempt',self.request(run,'explanation'))
        self.assertEqual(result['run']['tutorings'][0]['status'],'failed')
        self.assertIsNone(result['run']['tutorings'][0]['result'])

    async def test_forged_citation_or_permission_is_rejected(self):
        run,attempt=await self.open_question();original=self.tutor_model.tutor
        async def forged(payload):
            response=await original(payload);response['proposal']['citation_resource_ids']=['other:resource'];return response
        self.tutor_model.tutor=forged
        run=await self.ask(run,attempt)
        self.assertEqual(run['tutorings'][0]['status'],'failed')
        async def elevated(payload):
            response=await original(payload);response['proposal']['answer_permission']='reference_allowed';return response
        self.tutor_model.tutor=elevated
        run=await self.ask(run,attempt)
        self.assertEqual(run['tutorings'][1]['status'],'failed')

    async def test_pause_blocks_new_help_and_invalidates_inflight_response(self):
        run,attempt=await self.open_question();original=self.tutor_model.tutor
        async def paused(payload):
            latest=await self.service.read(self.db,101,run['id'])
            await self.service.control(self.db,101,run['id'],ControlRun(**self.body(latest).model_dump(),action='pause'))
            return await original(payload)
        self.tutor_model.tutor=paused;run=await self.ask(run,attempt)
        self.assertEqual(run['tutorings'][0]['status'],'stale')
        with self.assertRaises(HTTPException):await self.ask(run,attempt)

    async def test_run_budget_across_targets_preserves_execution(self):
        run=await self.active();service=LearningTutoringService(TutorStub())
        service.client.tutor=AsyncMock(side_effect=HTTPException(503,'故障注入'))
        for _ in range(4):
            run=(await self.current(run))['run'];activity=next(a for a in run['activities'] if a['id']==run['current_activity_id'])
            attempt=activity['attempt'];kind='attempt' if attempt else 'activity';target=attempt['id'] if attempt else activity['id']
            for _ in range(2):run=(await service.request(self.db,101,target,kind,self.request(run,'hint' if attempt else 'explanation')))['run']
            run=await self.finish_current(run,wrong=True)
        run=(await self.current(run))['run'];attempt=next(a['attempt']['id'] for a in run['activities'] if a['id']==run['current_activity_id'])
        result=await service.request(self.db,101,attempt,'attempt',self.request(run))
        self.assertEqual(service.client.tutor.call_count,9)
        self.assertIsNone(result['run']['tutoring_budget']['remaining'])

    async def test_completed_task_explanation_preserves_independent_evidence(self):
        run=await self.active()
        while run['status']=='active':run=await self.finish_current(run)
        self.assertEqual(run['independent_passed'],2)
        attempt=run['activities'][-1]['attempt']['id']
        service=LearningTutoringService(TutorStub())
        result=await service.request(self.db,101,attempt,'attempt',self.request(run,'explanation'))
        self.assertEqual(result['run']['tutorings'][0]['status'],'completed')
        self.assertEqual(result['run']['independent_passed'],2)
        self.assertEqual(result['run']['version'],run['version'])
        self.assertFalse(self.session.get(LearningAttempt,attempt).assisted)

    async def test_hint_guard_catches_unprefixed_sequence_and_lowercase_option(self):
        run,attempt=await self.open_question();original=self.tutor_model.tutor
        for text in ('应选 a','A B C'):
            async def leaked(payload):
                response=await original(payload);response['proposal']['text']=text;return response
            self.tutor_model.tutor=leaked
            run=await self.ask(run,attempt)
            self.assertEqual(run['tutorings'][-1]['status'],'failed')

    async def test_explanation_rejects_invented_understanding_and_student_reason(self):
        run,attempt=await self.open_question()
        resource=self.session.get(LearningResource,self.session.get(LearningAttempt,attempt).resource_id)
        run=(await self.service.submit(self.db,101,attempt,SubmitAttempt(**self.body(run).model_dump(),answer=resource.content['question_answer'])))['run']
        original=self.tutor_model.tutor
        for text in ('这题能选对，说明你抓住了递归顺序。','你选 B 的关键原因是正确理解了规则。'):
            async def invented(payload):
                response=await original(payload);response['proposal']['text']=text;return response
            self.tutor_model.tutor=invented
            run=(await self.tutor.request(self.db,101,attempt,'attempt',self.request(run,'explanation')))['run']
            self.assertEqual(run['tutorings'][-1]['status'],'failed')
            self.assertIsNone(run['tutorings'][-1]['result'])
            self.assertFalse(self.session.get(LearningAttempt,attempt).assisted)

    def test_client_cannot_supply_identity_permission_or_blank_question(self):
        from pydantic import ValidationError
        for extra in ({'student_id':'102'},{'answer_permission':'reference_allowed'},{'student_question':'   '}):
            with self.assertRaises(ValidationError):
                RequestTutoring.model_validate(dict(request_id='fixture:req',expected_version=1,request_kind='hint',student_question='疑问') | extra)

    def test_observed_backtracking_contradictions_rejected(self):
        from app.schemas.learning_tutoring import check_tutoring_text
        for text in ('完成左子树后返回父节点：左子树未处理过，父节点尚未访问。','各次回溯返回只回到已访问父节点，不重复访问。','F的左孩子E为空子树，先访问E。'):
            with self.assertRaises(ValueError):check_tutoring_text(text)
        check_tutoring_text('左子树完成后返回尚未访问的父节点并访问；右子树完成后返回时不再重复访问父节点。')
        check_tutoring_text('F的左孩子E的左右子树为空，应访问E。')

    def test_linked_stack_capacity_requires_storage_condition(self):
        from app.schemas.learning_tutoring import check_tutoring_text
        for text in ('链栈在表头操作，不存在栈满上溢。', '链栈没有栈满问题。', '链栈动态分配内存，永不会上溢。'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                check_tutoring_text(text)
        for text in ('在内存充足的前提下，链栈不存在固定容量的栈满问题。',
                     '链栈没有栈满上溢，但仍可能因内存不足而分配节点失败。',
                     '链栈通常没有固定容量上溢，但仍可能因节点分配失败而无法入栈。',
                     '链栈不受固定数组容量限制，但仍可能因内存不足而分配节点失败。',
                     '顺序栈已满时不能继续入栈，出栈前先判空。'):
            check_tutoring_text(text)

    def test_whole_stack_reverse_requires_all_pushes_before_pops(self):
        from app.schemas.learning_tutoring import check_tutoring_text
        for text in ('因此出栈次序与进栈次序相反：最晚进栈的元素最先出栈。', '出栈顺序是进栈顺序的逆序。'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                check_tutoring_text(text)
        for text in ('全部元素先入栈后再连续出栈时，出栈顺序才是进栈顺序的逆序。',
                     '后进先出描述每次弹出当前栈顶；交替入栈和出栈时，整体输出并不一定是整体输入的逆序。',
                     '进出栈交替时，不能无条件说出栈顺序与进栈顺序相反。'):
            check_tutoring_text(text)

class TutoringOptionsTests(unittest.TestCase):
    def test_dict_and_list_options_are_normalized_for_agent_contract(self):
        self.assertEqual(tutoring_options({'A': 'n(n-1)/2', 'B': 'n(n-1)'}),
                         ['A. n(n-1)/2', 'B. n(n-1)'])
        self.assertEqual(tutoring_options(['A. n(n-1)/2', 'B. n(n-1)']),
                         ['A. n(n-1)/2', 'B. n(n-1)'])
        self.assertEqual(tutoring_options(None), [])
