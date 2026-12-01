"""小节自由问答 Agent 契约：硬过滤来源、引用与内容边界。"""
import json
import unittest
from unittest.mock import AsyncMock

from pydantic import SecretStr

from learning_agent.llm_planning import Completion
from learning_agent.section_qa import LlmSectionQaAgent, SectionQaContext, SectionQaInput
from learning_agent.settings import ModelSettings


class SectionQaAgentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        basis = dict(student_id='101', course_id='1', command_request_id='fixture:req',
                     learning_run_id=None, task_version=1, goal_version=1,
                     snapshot_version=0, evidence_version=0, catalog_version=0)
        self.raw = dict(
            based_on=basis, section_uid='u-6.1', section_name='6.1 图的定义与基本术语',
            capability_id='section.6.1', action='计算图的度数', method='无向图度数和为边数两倍',
            question='为什么有向完全图有 n(n-1) 条弧？',
            sources=[
                dict(source_id='textbook:140', title='6.1 教材', kind='textbook',
                     excerpt='有向图每对顶点可有两条方向相反的弧。'),
                dict(source_id='rule:6.1', title='本节规则', kind='rule',
                     excerpt='有向完全图弧数为 n(n-1)。'),
            ],
            recent_errors=[],
        )
        self.context = SectionQaContext(
            **basis, trace_id='fixture:trace', section_uid='u-6.1',
            evidence_digest='fixture:digest', budget=dict(model_requests=1, tool_calls=0),
        )
        self.settings = ModelSettings(api_key=SecretStr('fixture:key'))
        self.transport = AsyncMock()
        self.agent = LlmSectionQaAgent(self.settings, self.transport)

    async def invoke(self, changes=None):
        draft = dict(
            answer='有向完全图每对不同顶点之间可有两方向的弧，因此总数为 n(n-1)。',
            citation_source_ids=['资料1'], uncertainty='', followup='可以再用 n=3 验证。',
        )
        draft.update(changes or {})
        self.transport.complete.return_value = Completion(json.dumps(draft, ensure_ascii=False), 100, 40)
        return await self.agent.ask(SectionQaInput.model_validate(self.raw), self.context)

    async def test_sources_are_aliased_and_citation_maps_back(self):
        result = await self.invoke()
        self.assertTrue(result.success, result)
        self.assertEqual(result.proposal.citation_source_ids, ['textbook:140'])
        self.assertEqual(result.call_record.role, 'section_qa')
        payload = json.loads(self.transport.complete.call_args.args[0][1]['content'])
        self.assertEqual(payload['sources'][0]['content_id'], '资料1')
        self.assertNotIn('textbook:140', self.transport.complete.call_args.args[0][1]['content'])
        self.assertIn('资料1', payload['output_schema']['properties']['citation_source_ids']['items']['enum'])

    async def test_checkpoint_feedback_is_passed_as_untrusted_context(self):
        self.raw['checkpoint_feedback'] = dict(
            label='第 2 趟写回位置', hint='下一趟范围是前 4 个元素。', submitted_at='2026-12-01T00:00:00')
        result = await self.invoke()
        self.assertTrue(result.success, result)
        payload = json.loads(self.transport.complete.call_args.args[0][1]['content'])
        self.assertEqual(payload['checkpoint_feedback']['label'], '第 2 趟写回位置')
        self.assertIn('checkpoint_feedback', self.transport.complete.call_args.args[0][0]['content'])

    async def test_unknown_citation_and_overclaim_fail_without_retry(self):
        for changes, stage, rule in (
            ({'citation_source_ids': ['资料9']}, 'citations', 'invalid_citations'),
            ({'answer': '你已经掌握了这个知识点。'}, 'content', 'overclaim'),
            ({'answer': '参考 https://invented.invalid/ 的解释。'}, 'content', 'untrusted_link'),
        ):
            with self.subTest(stage=stage, rule=rule):
                self.transport.complete.reset_mock()
                result = await self.invoke(changes)
                self.assertFalse(result.success, result)
                self.assertIsNone(result.proposal)
                self.assertEqual(result.error.code, 'MODEL_SECTION_QA_INVALID')
                self.assertEqual((result.call_record.validation_failure.stage,
                                  result.call_record.validation_failure.rule), (stage, rule))
                self.transport.complete.assert_awaited_once()


if __name__ == '__main__':
    unittest.main()
