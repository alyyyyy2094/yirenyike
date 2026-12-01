"""真实诊断契约/权限/证据和请求预算；外部模型用显式替身。"""
import json
import unittest
from unittest.mock import AsyncMock
from pydantic import SecretStr, ValidationError
import httpx

from learning_agent.llm_diagnosis import DiagnosisModelInput, DiagnosisContext, LlmDiagnosisAgent
from learning_agent.llm_planning import Completion
from learning_agent.settings import ModelSettings
from learning_agent.service import create_app
from copy import deepcopy


class DiagnosisTests(unittest.IsolatedAsyncioTestCase):
    async def test_observed_unsupported_claims_rejected_without_retry(self):
        for claim in ('独立作答出现后序式倒序', '题干答案标记不一致', '本次错误提示学生尚未稳定掌握'):
            self.draft['summary'] = claim
            self.transport.complete.return_value = Completion(json.dumps(self.draft, ensure_ascii=False), 100, 70)
            result = await self.agent.diagnose(DiagnosisModelInput.model_validate(self.raw), self.context)
            self.assertFalse(result.success)
            self.assertEqual(result.call_record.usage.model_requests, 1)
        self.assertEqual(self.transport.complete.call_count, 3)

    def setUp(self):
        self.basis = dict(student_id='101', course_id='10', command_request_id='fixture:request', learning_run_id='fixture:run',
            task_version=4, goal_version=1, snapshot_version=1, evidence_version=1, catalog_version=1)
        self.raw = dict(based_on=self.basis, evidence_digest='fixture:digest', goal='学习栈的入栈出栈顺序', scope='stack.lifo',
            focus_evidence_id='fixture:attempt', capability_id='fixture:stack', evidence=[dict(evidence_id='fixture:attempt',
                resource_id='fixture:resource', resource_version='fixture:v1', capability_id='fixture:stack', body='合成栈题',
                options=['A.1','B.2','C.3','D.4'], answer='A', reference_answer='B', reference_explanation='合成参考',
                correct=False, score=0.0, assisted=True)])
        self.context = DiagnosisContext(**self.basis, trace_id='fixture:trace', focus_evidence_id='fixture:attempt',
            evidence_digest='fixture:digest', capability_id='fixture:stack', budget=dict(model_requests=1, tool_calls=0))
        self.draft = dict(status='hypotheses', summary='一次受助错答，不能断言原因', hypotheses=[dict(statement='可能未逐步跟踪栈顶',
            supporting_evidence_ids=['证据1'], uncertainty='也可能是选项误读，需要分步说明', confidence='low')],
            verification_needs=['请口述每次出栈前的栈顶'], next_action='review_rule', suggestion='先回顾后进先出规则')
        self.transport = AsyncMock()
        self.transport.complete.return_value = Completion(json.dumps(self.draft,ensure_ascii=False), 100, 70)
        self.settings = ModelSettings(api_key=SecretStr('fixture-test-key'))
        self.agent = LlmDiagnosisAgent(self.settings, self.transport)

    async def invoke(self):
        return await self.agent.diagnose(DiagnosisModelInput.model_validate(self.raw), self.context)

    def teaching(self,assessed=False):
        self.draft.pop('summary', None)
        self.raw['teaching_context']=dict(schema_version='stack-teaching.v1',observation='本次选择与参考首个出栈元素不同，不能确认原因。',
            skills=[dict(skill_id=k,title=title,prerequisite=pre) for k,title,pre in (
                ('stack_top','栈顶识别','先区分序列两端'),('state_tracking','状态追踪','先识别栈顶，再更新操作后的栈'))],
            background=['没有其他本人记录，前置能力未知。'],assessment=None)
        if assessed:
            self.raw['teaching_context']['assessment']=dict(summary='栈顶通过，状态题未通过',suggestion='先核验操作后的状态',
                skills=[dict(skill_id=k,correct=correct,answer='A',feedback='合成核验结果') for k,correct in
                    (('stack_top',True),('state_tracking',False))])
        self.draft['skill_gaps']=[dict(**self.draft['hypotheses'][0],skill_id='state_tracking' if assessed else 'stack_top')]
        self.transport.complete.return_value=Completion(json.dumps(self.draft,ensure_ascii=False),100,70)

    async def test_teaching_prerequisites_and_updated_assessment_are_forwarded_with_aliases(self):
        for assessed in (False,True):
            self.teaching(assessed)
            result=await self.invoke()
            self.assertTrue(result.success,result)
            self.assertEqual(result.proposal.skill_gaps[0].supporting_evidence_ids,['fixture:attempt'])
            payload=json.loads(self.transport.complete.call_args.args[0][1]['content'])
            self.assertEqual(payload['teaching_context'],self.raw['teaching_context'])
            self.assertEqual(payload['eligible_skill_gap_ids'],['state_tracking'] if assessed else ['stack_top','state_tracking'])
            self.assertEqual(payload['output_schema']['$defs']['SkillGap']['properties']['skill_id']['enum'],payload['eligible_skill_gap_ids'])
            self.assertIn('skill_gaps',payload['output_schema']['required'])
            self.assertEqual(payload['output_schema']['$defs']['SkillGap']['properties']['supporting_evidence_ids']['items']['enum'],['证据1'])
            self.assertNotIn('fixture:attempt',str(payload))
            self.assertNotIn('summary',payload['output_schema']['properties'])
            self.assertNotIn('assisted',payload['evidence'][0])
            self.assertIn('不能确定本题错因',result.proposal.summary)

    async def test_teaching_summary_injection_and_assistance_cause_rejected(self):
        self.teaching(True)
        valid=deepcopy(self.draft)
        for change in ('summary','hypothesis'):
            draft=deepcopy(valid)
            if change=='summary':draft['summary']='未显示得到帮助，因此更可能是状态问题而非审题。'
            else:draft['hypotheses'][0]['statement']='未受助，因此更可能不是审题问题。'
            self.transport.complete.return_value=Completion(json.dumps(draft,ensure_ascii=False),100,70)
            self.assertFalse((await self.invoke()).success)

    async def test_all_passed_teaching_schema_only_allows_collecting_more_evidence(self):
        self.teaching(True)
        for skill in self.raw['teaching_context']['assessment']['skills']:skill['correct']=True
        self.draft.update(status='insufficient_evidence',hypotheses=[],skill_gaps=[],next_action='collect_evidence')
        self.transport.complete.return_value=Completion(json.dumps(self.draft,ensure_ascii=False),100,70)
        self.assertTrue((await self.invoke()).success)
        payload=json.loads(self.transport.complete.call_args.args[0][1]['content'])
        self.assertEqual(payload['eligible_skill_gap_ids'],[])
        self.assertEqual(payload['output_schema']['properties']['skill_gaps']['maxItems'],0)
        self.assertEqual(payload['output_schema']['properties']['status']['enum'],['insufficient_evidence'])

    async def test_bfs_diagnosis_accepts_saved_checks_and_rejects_a_passed_step(self):
        self.teaching(True)
        self.raw['scope'] = 'node:section-6-3'
        context = self.raw['teaching_context']
        context.update(schema_version='bfs-traversal-teaching.v1', observation='原题的访问次序有一处差异。')
        for index, key in enumerate(('bfs_queue', 'bfs_discovery')):
            context['skills'][index]['skill_id'] = key
            context['assessment']['skills'][index]['skill_id'] = key
        missing = deepcopy(self.raw)
        missing['teaching_context']['assessment'] = None
        with self.assertRaises(ValidationError):
            DiagnosisModelInput.model_validate(missing)
        for key, success in (('bfs_discovery', True), ('bfs_queue', False)):
            self.draft['skill_gaps'][0]['skill_id'] = key
            self.transport.complete.return_value = Completion(json.dumps(self.draft, ensure_ascii=False), 100, 70)
            result = await self.invoke()
            self.assertEqual(result.success, success, result)
            payload = json.loads(self.transport.complete.call_args.args[0][1]['content'])
            self.assertEqual(payload['eligible_skill_gap_ids'], ['bfs_discovery'])
            self.assertNotIn('observation', payload['teaching_context'])
            self.assertEqual(payload['evidence'], [{'evidence_id': '证据1', 'correct': False}])

    async def test_teaching_rejects_unknown_duplicate_passed_or_hard_claim_gap_once(self):
        self.teaching(True)
        valid=deepcopy(self.draft)
        changes=[{'skill_id':'unknown'},{'skill_id':'stack_top'},{'supporting_evidence_ids':['future']},
            {'statement':'你不会识别栈顶'}]
        for change in changes:
            draft=deepcopy(valid);draft['skill_gaps'][0].update(change)
            self.transport.complete.reset_mock()
            self.transport.complete.return_value=Completion(json.dumps(draft,ensure_ascii=False),100,70)
            result=await self.invoke()
            self.assertFalse(result.success,result)
            self.assertEqual(result.call_record.usage.model_requests,1)
            self.transport.complete.assert_awaited_once()
        draft=deepcopy(valid);draft['skill_gaps']*=2
        self.transport.complete.return_value=Completion(json.dumps(draft,ensure_ascii=False),100,70)
        self.assertFalse((await self.invoke()).success)

    def test_teaching_context_cannot_cross_scope_or_forge_result_skill(self):
        self.teaching(True)
        for change in ('scope','order','duplicate'):
            raw=deepcopy(self.raw)
            if change=='scope':raw['scope']='binary_tree.inorder'
            elif change=='order':raw['teaching_context']['assessment']['skills'].reverse()
            else:raw['teaching_context']['skills'][1]['skill_id']='stack_top'
            with self.assertRaises(ValidationError):DiagnosisModelInput.model_validate(raw)
        self.transport.complete.assert_not_awaited()

    async def test_real_projection_one_request_and_token_record(self):
        result = await self.invoke()
        self.assertTrue(result.success, result)
        self.assertEqual(result.call_record.role,'diagnosis')
        self.assertEqual(result.call_record.usage.model_requests,1)
        self.assertEqual(result.call_record.prompt_tokens,100)
        messages = self.transport.complete.call_args.args[0]
        payload = json.loads(messages[1]['content'])
        self.assertNotIn('based_on',payload)
        self.assertNotIn('student_id',messages[1]['content'])
        self.assertEqual(len(payload['evidence']),1)
        self.assertEqual(payload['eligible_failure_evidence_ids'], ['证据1'])
        self.assertEqual(result.proposal.hypotheses[0].supporting_evidence_ids, ['fixture:attempt'])
        self.assertNotIn('fixture:attempt', messages[1]['content'])

    def choices(self):
        self.raw['scope']='binary_tree.inorder'
        review=deepcopy(self.draft)
        review['hypotheses'][0]['supporting_evidence_ids']=['fixture:attempt']
        review['summary']='所选序列M K H F D；根节点K在所选序列第2位，在参考序列第4位。'
        collect={**review,'status':'insufficient_evidence','hypotheses':[],'next_action':'collect_evidence'}
        self.raw['diagnosis_choices']=[dict(choice_id='review',**review),dict(choice_id='collect',**collect)]

    async def test_direction_expands_exact_trusted_content_without_raw_question(self):
        self.choices()
        for choice in self.raw['diagnosis_choices']:
            self.transport.complete.return_value=Completion(json.dumps(dict(choice_id=choice['choice_id'])),12,4)
            result=await self.invoke()
            self.assertTrue(result.success,result)
            self.assertEqual(result.proposal.summary,choice['summary'])
            self.assertEqual(result.proposal.next_action,choice['next_action'])
            self.assertEqual(result.call_record.usage.model_requests,1)
            payload=json.loads(self.transport.complete.call_args.args[0][1]['content'])
            self.assertEqual(set(payload),{'diagnosis_choices','output_schema'})
            self.assertNotIn('合成栈题',str(payload))
            self.assertNotIn('fixture:attempt',str(payload))
            self.assertEqual(payload['diagnosis_choices'][0]['hypotheses'][0]['supporting_evidence_ids'],['证据1'])

    async def test_unknown_extra_duplicate_or_nonstrict_choice_rejected_once(self):
        self.choices()
        outputs=['{"choice_id":"unknown"}','{"choice_id":"review","summary":"伪造根位置"}',
                 '{"choice_id":"review","choice_id":"collect"}','{"choice_id":[]}','null','[]']
        for output in outputs:
            self.transport.complete.reset_mock()
            self.transport.complete.return_value=Completion(output,12,4)
            result=await self.invoke()
            self.assertFalse(result.success,result)
            self.assertEqual(result.call_record.usage.model_requests,1)
            self.transport.complete.assert_awaited_once()

    def support(self):
        self.choices()
        self.raw['evidence'].insert(0,{**self.raw['evidence'][0],'evidence_id':'fixture:previous','assisted':False})
        self.raw['remediation_context']=dict(rule_version='repeated-errors-after-help.v1',
            evidence_ids=['fixture:previous','fixture:attempt'],assisted_evidence_ids=['fixture:attempt'])

    async def test_support_uses_aliases_and_still_allows_collect(self):
        self.support()
        self.transport.complete.return_value=Completion('{"choice_id":"collect"}',10,5)
        result=await self.invoke()
        self.assertTrue(result.success)
        self.assertEqual(result.proposal.next_action,'collect_evidence')
        payload=json.loads(self.transport.complete.call_args.args[0][1]['content'])
        self.assertEqual(payload['remediation_context']['evidence_ids'],['证据1','证据2'])
        self.assertEqual(payload['remediation_context']['assisted_evidence_ids'],['证据2'])
        self.assertNotIn('fixture:',str(payload))

    def test_forged_support_or_help_fails_before_network(self):
        self.support()
        for issue in ('future','correct','help','order','version','no_choices'):
            raw=deepcopy(self.raw)
            if issue=='future':raw['remediation_context']['evidence_ids'][0]='future'
            elif issue=='correct':raw['evidence'][0].update(answer='B',correct=True)
            elif issue=='help':raw['remediation_context']['assisted_evidence_ids']=['fixture:previous']
            elif issue=='order':raw['remediation_context']['evidence_ids'].reverse()
            elif issue=='version':raw['remediation_context']['rule_version']='unreviewed'
            else:raw['diagnosis_choices']=[]
            with self.subTest(issue=issue),self.assertRaises(ValidationError):DiagnosisModelInput.model_validate(raw)
        self.transport.complete.assert_not_called()

    def test_choice_scope_duplicate_and_wrong_evidence_rejected_before_network(self):
        self.choices()
        for issue in ('scope','duplicate','evidence','correct'):
            raw=deepcopy(self.raw)
            if issue=='scope':raw['scope']='stack.lifo'
            elif issue=='duplicate':raw['diagnosis_choices'].append(raw['diagnosis_choices'][0])
            elif issue=='evidence':raw['diagnosis_choices'][0]['hypotheses'][0]['supporting_evidence_ids']=['future']
            else:raw['evidence'][0].update(answer='B',correct=True)
            with self.subTest(issue=issue),self.assertRaises(ValidationError):DiagnosisModelInput.model_validate(raw)
        self.transport.complete.assert_not_called()

    async def test_non_teaching_schema_does_not_request_skill_gaps(self):
        result = await self.invoke()
        self.assertTrue(result.success, result)
        payload = json.loads(self.transport.complete.call_args.args[0][1]['content'])
        self.assertEqual(payload['output_schema']['properties']['skill_gaps']['maxItems'], 0)
        self.assertIn('不要输出 skill_gaps', self.transport.complete.call_args.args[0][0]['content'])

    async def test_correct_reference_excluded_from_dynamic_schema(self):
        self.raw['evidence'].insert(0,{**self.raw['evidence'][0], 'evidence_id':'fixture:correct', 'answer':'B', 'correct':True})
        self.draft['hypotheses'][0]['supporting_evidence_ids']=['证据2']
        self.transport.complete.return_value=Completion(json.dumps(self.draft),1,1)
        result=await self.invoke()
        self.assertTrue(result.success,result)
        payload=json.loads(self.transport.complete.call_args.args[0][1]['content'])
        self.assertEqual(payload['eligible_failure_evidence_ids'],['证据2'])
        self.assertEqual(payload['output_schema']['$defs']['DiagnosticHypothesis']['properties']['supporting_evidence_ids']['items']['enum'],['证据2'])

    async def test_cross_identity_context_rejected_before_network(self):
        self.context = self.context.model_copy(update={'student_id':'102'})
        self.assertFalse((await self.invoke()).success)
        self.transport.complete.assert_not_called()

    async def test_digest_mismatch_rejected_before_network(self):
        self.context = self.context.model_copy(update={'evidence_digest':'fixture:other'})
        self.assertFalse((await self.invoke()).success)
        self.transport.complete.assert_not_called()

    async def test_no_key_no_network(self):
        self.agent = LlmDiagnosisAgent(ModelSettings(),self.transport)
        self.assertFalse((await self.invoke()).success)
        self.transport.complete.assert_not_called()

    async def test_unknown_evidence_rejected_without_retry(self):
        self.draft['hypotheses'][0]['supporting_evidence_ids']=['fixture:future']
        self.transport.complete.return_value=Completion(json.dumps(self.draft),1,1)
        result=await self.invoke()
        self.assertFalse(result.success)
        self.assertEqual(self.transport.complete.call_count,1)

    async def test_correct_answer_cannot_support_difficulty(self):
        self.raw['evidence'][0].update(answer='B',correct=True,score=10.0)
        self.assertFalse((await self.invoke()).success)

    async def test_correct_answer_insufficient_is_valid(self):
        self.raw['evidence'][0].update(answer='B',correct=True,score=10.0)
        self.draft.update(status='insufficient_evidence',hypotheses=[])
        self.transport.complete.return_value=Completion(json.dumps(self.draft),1,1)
        self.assertTrue((await self.invoke()).success)

    async def test_duplicate_json_and_forbidden_writes_rejected(self):
        for output in ('{"status":"hypotheses","status":"insufficient_evidence"}',json.dumps({**self.draft,'mastery':1})):
            self.transport.complete.return_value=Completion(output,1,1)
            self.assertFalse((await self.invoke()).success)

    async def test_budget_cannot_enable_tools_or_extra_model_calls(self):
        self.context=self.context.model_copy(update={'budget':self.context.budget.model_copy(update={'model_requests':2})})
        self.assertFalse((await self.invoke()).success)
        self.transport.complete.assert_not_called()

    def test_window_focus_capability_and_grade_are_strict(self):
        for key,value in (('focus_evidence_id','fixture:future'),('capability_id','fixture:other')):
            with self.assertRaises(ValidationError):
                DiagnosisModelInput.model_validate({**self.raw,key:value})
        self.raw['evidence'][0]['correct']=True
        with self.assertRaises(ValidationError):
            DiagnosisModelInput.model_validate(self.raw)

    async def test_http_requires_service_token_and_matching_actor(self):
        app=create_app(self.settings,SecretStr('fixture-service-token'),diagnosis_agent=self.agent)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            payload=dict(model_input=self.raw,context=self.context.model_dump())
            self.assertEqual((await client.post('/diagnose',json=payload)).status_code,401)
            headers={'X-Service-Token':'fixture-service-token','X-Student-ID':'102'}
            self.assertEqual((await client.post('/diagnose',json=payload,headers=headers)).status_code,403)
            headers['X-Student-ID']='101'
            response=await client.post('/diagnose',json=payload,headers=headers)
            self.assertEqual(response.status_code,200,response.text)
            self.assertTrue(response.json()['success'])
