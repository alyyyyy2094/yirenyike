"""辅导模型协议、答案权限与实际调用预算，使用显式传输替身。"""
from copy import deepcopy
import json
import unittest
from unittest.mock import AsyncMock
import httpx
from pydantic import SecretStr,ValidationError
from learning_agent.llm_tutoring import TutoringModelInput,TutoringContext,LlmTutoringAgent
from learning_agent.llm_planning import Completion
from learning_agent.settings import ModelSettings
from learning_agent.service import create_app


class ModelTutoringTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        basis=dict(student_id='101',course_id='10',command_request_id='fixture:req',learning_run_id='fixture:run',
            task_version=3,goal_version=1,snapshot_version=2,evidence_version=2,catalog_version=1)
        target=dict(activity_id='fixture:activity',target_id='fixture:attempt',target_kind='current_activity',
            answer_permission='hints_only',evidence_digest='fixture:digest')
        self.raw=dict(based_on=basis,**target,scope='stack.lifo',student_question='直接告诉我答案',request_kind='hint',
            source=dict(resource_id='fixture:resource',resource_version='fixture:v1',title='合成栈题',body='合成操作',options=['1,2,3','3,2,1','2,1,3','2,3,1']),materials=[],receipt=None)
        self.context=TutoringContext(**basis,**target,trace_id='fixture:trace',budget=dict(model_requests=1,tool_calls=0))
        self.draft=dict(text='先只跟踪一步：操作开始时，栈顶的位置在哪里？',reference_answer_included=False,citation_resource_ids=['内容1'])
        self.settings=ModelSettings(api_key=SecretStr('fixture:key'))
        self.transport=AsyncMock();self.agent=LlmTutoringAgent(self.settings,self.transport)

    async def invoke(self):
        self.transport.complete.return_value=Completion(json.dumps(self.draft,ensure_ascii=False),120,50)
        return await self.agent.assist(TutoringModelInput.model_validate(self.raw),self.context)

    async def test_one_request_minimal_projection_and_tokens(self):
        result=await self.invoke();self.assertTrue(result.success,result)
        self.assertEqual(result.call_record.usage.model_requests,1)
        self.assertEqual(result.call_record.prompt_tokens,120)
        self.assertEqual(result.proposal.citation_resource_ids,['fixture:resource'])
        message=self.transport.complete.call_args.args[0][1]['content']
        for key in ('student_id','based_on','reference_answer','reference_explanation','fixture:attempt'):
            if key=='reference_answer':continue
            self.assertNotIn(key,message)
        self.assertNotIn('receipt',json.loads(message))

    async def test_answer_or_sequence_or_option_leak_rejected_without_retry(self):
        for text in ('应选 A','操作序列为 3,2,1','先排除选项 B 和 C','x,y,z','应选 a','3 2 1'):
            self.draft['text']=text
            result=await self.invoke()
            self.assertFalse(result.success)
            self.assertEqual(result.call_record.usage.model_requests,1)
        self.assertEqual(self.transport.complete.call_count,6)

    async def test_unknown_citation_and_reference_claim_rejected(self):
        self.draft['citation_resource_ids']=['其他资料'];self.assertFalse((await self.invoke()).success)
        self.draft['citation_resource_ids']=[];self.draft['reference_answer_included']=True
        self.assertFalse((await self.invoke()).success)

    async def test_explanation_rejects_invented_understanding_or_student_reason(self):
        self.raw.update(target_kind='submitted_attempt',answer_permission='reference_allowed',request_kind='explanation',
            receipt=dict(answer='B',reference_answer='B',reference_explanation='合成解释',correct=True,assisted=True))
        self.context=self.context.model_copy(update={'target_kind':'submitted_attempt','answer_permission':'reference_allowed'})
        for text in ('这题能选对，说明你抓住了递归顺序。','你选 B 的关键原因是正确理解了规则。'):
            self.draft.update(text=text,reference_answer_included=True)
            result=await self.invoke()
            self.assertFalse(result.success)
            self.assertEqual(result.call_record.usage.model_requests,1)
        self.assertEqual(self.transport.complete.call_count,2)

    async def test_context_mismatch_and_wrong_budget_prevent_calls(self):
        self.context=self.context.model_copy(update={'target_id':'other'})
        self.assertFalse((await self.invoke()).success)
        self.assertEqual(self.transport.complete.call_count,0)
        self.context=self.context.model_copy(update={'target_id':'fixture:attempt','budget':self.context.budget.model_copy(update={'model_requests':2})})
        self.assertFalse((await self.invoke()).success);self.assertEqual(self.transport.complete.call_count,0)

    async def test_missing_key_has_zero_calls(self):
        self.agent=LlmTutoringAgent(ModelSettings(api_key=SecretStr('')),self.transport)
        result=await self.invoke();self.assertFalse(result.success);self.assertEqual(result.call_record.usage.model_requests,0)

    async def test_bad_json_and_extra_fields_have_no_success(self):
        self.transport.complete.return_value=Completion('{"text":"重复","text":"字段"}',2,2)
        result=await self.agent.assist(TutoringModelInput.model_validate(self.raw),self.context)
        self.assertFalse(result.success)
        self.draft['task_completed']=True;self.assertFalse((await self.invoke()).success)

    async def test_submitted_receipt_can_explain_without_reversing_grade(self):
        self.raw.update(target_kind='submitted_attempt',answer_permission='reference_allowed',request_kind='explanation',
            receipt=dict(answer='A',reference_answer='B',reference_explanation='合成解释',correct=False,assisted=False))
        self.context=self.context.model_copy(update={'target_kind':'submitted_attempt','answer_permission':'reference_allowed'})
        self.draft.update(text='本次选择与参考不同，应逐步核对过程。',reference_answer_included=True)
        self.assertTrue((await self.invoke()).success)
        self.raw['receipt']['correct']=True
        with self.assertRaises(ValidationError):TutoringModelInput.model_validate(self.raw)

    def test_unsubmitted_receipt_and_material_question_escalation_rejected(self):
        for changes in (dict(receipt=dict(answer='A',reference_answer='B',reference_explanation='解释',correct=False,assisted=False)),
            dict(request_kind='explanation'),dict(answer_permission='material_only')):
            with self.assertRaises(ValidationError):TutoringModelInput.model_validate(dict(self.raw,**changes))

    async def test_service_authentication_and_delegated_identity(self):
        app=create_app(self.settings,SecretStr('fixture:token'),tutoring_agent=self.agent)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            body=dict(model_input=self.raw,context=self.context.model_dump())
            for headers,status in [({},401),({'X-Service-Token':'fixture:token','X-Student-ID':'102'},403)]:
                self.assertEqual((await client.post('/tutor',json=body,headers=headers)).status_code,status)
            self.assertEqual(self.transport.complete.call_count,0)
            self.transport.complete.return_value=Completion(json.dumps(self.draft,ensure_ascii=False),100,40)
            response=await client.post('/tutor',json=body,headers={'X-Service-Token':'fixture:token','X-Student-ID':'101'})
            self.assertTrue(response.json()['success'])

    async def test_observed_backtracking_contradictions_rejected_without_retry(self):
        self.raw.update(target_kind='submitted_attempt',answer_permission='reference_allowed',request_kind='explanation',
            receipt=dict(answer='B',reference_answer='B',reference_explanation='合成解释',correct=True,assisted=False))
        self.context=self.context.model_copy(update={'target_kind':'submitted_attempt','answer_permission':'reference_allowed'})
        for text in ('完成左子树后返回父节点：左子树未处理过，父节点尚未访问。','各次回溯返回只回到已访问父节点，不重复访问。','F的左孩子E为空子树，先访问E。'):
            self.draft.update(text=text,reference_answer_included=True)
            result=await self.invoke()
            self.assertFalse(result.success)
            self.assertEqual(result.call_record.usage.model_requests,1)
        self.assertEqual(self.transport.complete.call_count,3)

    def choices(self):
        self.raw['guidance_choices']=[dict(choice_id='top',title='检查当前栈顶',text='先检查当前栈顶，能否跳过它取出下方的元素？',citation_resource_ids=['fixture:resource'])]

    async def test_guidance_selection_hides_original_question_and_renders_bound_text(self):
        self.choices();self.draft=dict(choice_id='top')
        result=await self.invoke()
        self.assertTrue(result.success,result)
        self.assertEqual(result.proposal.text,self.raw['guidance_choices'][0]['text'])
        self.assertEqual(result.proposal.citation_resource_ids,['fixture:resource'])
        self.assertFalse(result.proposal.reference_answer_included)
        self.assertEqual(result.call_record.usage.model_requests,1)
        payload=json.loads(self.transport.complete.call_args.args[0][1]['content'])
        for key in ('contents','source','options','receipt'):
            self.assertNotIn(key,payload)
        self.assertNotIn('合成操作',json.dumps(payload,ensure_ascii=False))

    async def test_selection_cannot_supply_new_text_unknown_choice_or_duplicate_field(self):
        self.choices()
        for draft in (dict(choice_id='other'),dict(choice_id='top',text='正确答案是 A'),dict(text='正文',reference_answer_included=False,citation_resource_ids=[])):
            self.draft=draft
            result=await self.invoke();self.assertFalse(result.success)
            self.assertEqual(result.call_record.usage.model_requests,1)
        self.transport.complete.return_value=Completion('{"choice_id":"top","choice_id":"other"}',3,4)
        result=await self.agent.assist(TutoringModelInput.model_validate(self.raw),self.context)
        self.assertFalse(result.success)
        self.assertEqual(self.transport.complete.call_count,4)

    def test_guidance_rejects_unsafe_text_unknown_citation_and_duplicate_ids_before_model(self):
        for change in ('text','citation','duplicate'):
            self.choices()
            if change=='text':self.raw['guidance_choices'][0]['text']='应选 A'
            elif change=='citation':self.raw['guidance_choices'][0]['citation_resource_ids']=['unknown']
            else:self.raw['guidance_choices']*=2
            with self.subTest(change=change),self.assertRaises(ValidationError):TutoringModelInput.model_validate(self.raw)
        self.assertEqual(self.transport.complete.call_count,0)

    async def test_reference_selection_preserves_verified_pre_and_post_states(self):
        self.choices()
        self.raw.update(target_kind='submitted_attempt',answer_permission='reference_allowed',request_kind='explanation',
            receipt=dict(answer='A',reference_answer='B',reference_explanation='合成参考',correct=False,assisted=True))
        text='操作前：［1，2］；执行入栈 3；操作后：［1，2，3］。操作前：［1，2，3］；执行出栈 3；操作后：［1，2］。'
        self.raw['guidance_choices'][0]['text']=text
        self.context=self.context.model_copy(update={'target_kind':'submitted_attempt','answer_permission':'reference_allowed'})
        self.draft=dict(choice_id='top');result=await self.invoke()
        self.assertTrue(result.success,result)
        self.assertEqual(result.proposal.text,text)
        self.assertTrue(result.proposal.reference_answer_included)
