"""局部规划契约与服务权限；外部模型为显式替身。"""
import json
import unittest
from unittest.mock import AsyncMock
import httpx
from pydantic import SecretStr
from learning_agent.local_replanning import LocalReplanInput, LocalReplanContext, LlmLocalReplanner
from learning_agent.llm_planning import Completion
from learning_agent.settings import ModelSettings
from learning_agent.service import create_app


class LocalReplanTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.request = LocalReplanInput(schema_version='learning-local-replan.v0.1', decision_id='fixture:decision',
            scope='stack.lifo', goal='学习栈', evidence_ids=['fixture:a', 'fixture:b'], diagnosis='两次错答，原因需核验',
            completion_policy={'require_unassisted': True}, return_activity_id='fixture:return', remaining_minutes=8,
            basis_digest='fixture:digest', candidates=[dict(candidate_id='fixture:rule', resource_version='fixture:v1',
                title='后进先出规则', modes=['learn'], minutes=3)])
        self.context = LocalReplanContext(student_id='101', learning_run_id='fixture:run', decision_id='fixture:decision',
            basis_digest='fixture:digest', budget=dict(model_requests=1, tool_calls=0))
        self.draft = dict(status='proposed', reason='先回顾规则再返回原活动', activities=[dict(
            candidate_id='fixture:rule', resource_version='fixture:v1', mode='learn')])
        self.transport = AsyncMock()
        self.settings = ModelSettings(api_key=SecretStr('fixture-test-key'))

    async def invoke(self):
        self.transport.complete.return_value = Completion(json.dumps(self.draft, ensure_ascii=False), 100, 50)
        return await LlmLocalReplanner(self.settings, self.transport).plan(self.request, self.context)

    async def test_one_call_and_known_tokens(self):
        result = await self.invoke()
        self.assertTrue(result.success)
        self.assertEqual(result.proposal.context, self.context)
        self.assertEqual(result.call_record.prompt_tokens, 100)
        self.assertEqual(self.transport.complete.await_count, 1)

    async def test_practice_action_cannot_be_replaced_by_reading(self):
        self.request=self.request.model_copy(update={'diagnosis_next_action':'practice_with_help'})
        result=await self.invoke()
        self.assertFalse(result.success)
        self.assertEqual(result.error.code,'LOCAL_ACTION_MISMATCH')
        self.assertEqual(result.call_record.usage['model_requests'],1)
        for status in ('no_change','needs_resources'):
            self.draft.update(status=status,activities=[])
            self.assertTrue((await self.invoke()).success)

    async def test_practice_action_accepts_practice_and_reaches_payload(self):
        raw=self.request.model_dump()
        raw['diagnosis_next_action']='practice_with_help'
        raw['candidates'][0]['modes']=['practice']
        self.request=LocalReplanInput.model_validate(raw)
        self.draft['activities'][0]['mode']='practice'
        self.assertTrue((await self.invoke()).success)
        payload=json.loads(self.transport.complete.call_args.args[0][1]['content'])
        self.assertEqual(payload['input']['diagnosis_next_action'],'practice_with_help')

    async def test_candidate_injection_rejected_without_repair_call(self):
        self.draft['activities'][0]['candidate_id'] = 'other:account'
        result = await self.invoke()
        self.assertFalse(result.success)
        self.assertEqual(self.transport.complete.await_count, 1)

    async def test_may_not_insert_independent_check(self):
        self.draft['activities'][0]['mode'] = 'independent_check'
        self.assertFalse((await self.invoke()).success)

    async def test_remediation_must_not_be_described_as_independent_verification(self):
        for reason in ('选择1项learn补规则、1项practice做独立验证。','补习练习充当独立验证。'):
            self.draft['reason']=reason
            result=await self.invoke()
            self.assertFalse(result.success)
            self.assertEqual(result.call_record.usage['model_requests'],1)
        self.draft['reason']='补习练习不计独立通过，之后回到原活动另做独立验证。'
        self.assertTrue((await self.invoke()).success)

    async def test_context_change_stops_before_model(self):
        self.context = self.context.model_copy(update={'basis_digest': 'fixture:changed'})
        result = await self.invoke()
        self.assertFalse(result.success)
        self.assertEqual(self.transport.complete.await_count, 0)

    async def test_time_exceeded_is_not_silently_relaxed(self):
        self.request = self.request.model_copy(update={'remaining_minutes': 1})
        self.assertFalse((await self.invoke()).success)

    async def test_missing_key_is_zero_actual_calls(self):
        result = await LlmLocalReplanner(ModelSettings(), self.transport).plan(self.request, self.context)
        self.assertFalse(result.success)
        self.assertEqual(result.call_record.usage['model_requests'], 0)

    async def test_service_requires_token_and_same_student(self):
        app = create_app(self.settings, SecretStr('fixture-token'))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://fixture') as client:
            payload = dict(model_input=self.request.model_dump(), context=self.context.model_dump())
            self.assertEqual((await client.post('/replan-local', json=payload)).status_code, 401)
            self.assertEqual((await client.post('/replan-local', json=payload, headers={
                'X-Service-Token': 'fixture-token', 'X-Student-ID': '102'})).status_code, 403)
