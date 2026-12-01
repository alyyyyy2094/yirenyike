"""小节完整辅导 Agent 契约：多轮前文、来源/错题引用与内容边界。"""
import json
import unittest
from unittest.mock import AsyncMock

from pydantic import SecretStr, ValidationError

from learning_agent.llm_planning import Completion
from learning_agent.section_tutoring import (
    LlmSectionTutoringAgent,
    SectionTutoringContext,
    SectionTutoringInput,
)
from learning_agent.settings import ModelSettings


class SectionTutoringAgentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        basis = dict(student_id='101', course_id='1', command_request_id='fixture:req',
                     learning_run_id=None, task_version=1, goal_version=1,
                     snapshot_version=0, evidence_version=0, catalog_version=0)
        self.raw = dict(
            based_on=basis, section_uid='u-6.1', section_name='6.1 图的定义与基本术语',
            capability_id='section.6.1', action='计算图的度数', method='无向图度数和为边数两倍',
            intent='errors', question='我为什么把有向完全图的弧数选成了无向图？',
            sources=[
                dict(source_id='textbook:140', title='6.1 教材', kind='textbook',
                     excerpt='有向图每对顶点可有两条方向相反的弧。'),
                dict(source_id='rule:6.1', title='本节规则', kind='rule',
                     excerpt='有向完全图弧数为 n(n-1)。'),
            ],
            recent_errors=[dict(question='有向完全图有几条弧？', student_answer='A',
                                correct_answer='C', explanation='每对顶点有两条方向相反的弧。')],
            prerequisites=[dict(node_name='树', status='unseen', relation='树形结构是图的特例')],
            evidence_summary='本节累计作答 1 次，错题 1 道。', next_action='review_rule',
            conversation=[dict(student_question='这一节先学什么？', answer='先区分有向图和无向图。',
                               focus='方向', check_question='每对顶点最多几条弧？')],
        )
        self.context = SectionTutoringContext(
            **basis, trace_id='fixture:trace', section_uid='u-6.1',
            evidence_digest='fixture:digest', budget=dict(model_requests=1, tool_calls=0),
        )
        self.settings = ModelSettings(api_key=SecretStr('fixture:key'))
        self.transport = AsyncMock()
        self.agent = LlmSectionTutoringAgent(self.settings, self.transport)

    async def invoke(self, changes=None):
        draft = dict(
            answer='先看方向：有向完全图每对不同顶点之间可有两方向的弧，因此总数为 n(n-1)。',
            focus='先区分每对顶点算一条还是两条弧。',
            check_question='n=3 时，有向完全图有几条弧？',
            error_analysis='你可能把有向完全图套用了无向图的 n(n-1)/2 公式，这是一条待核对假设。',
            error_refs=[1], uncertainty='', followup='可以再用 n=3 验证一次。',
            citation_source_ids=['资料1'],
        )
        draft.update(changes or {})
        self.transport.complete.return_value = Completion(json.dumps(draft, ensure_ascii=False), 100, 40)
        return await self.agent.tutor(SectionTutoringInput.model_validate(self.raw), self.context)

    async def test_sources_and_error_refs_are_aliased_and_mapped_back(self):
        result = await self.invoke()
        self.assertTrue(result.success, result)
        self.assertEqual(result.proposal.citation_source_ids, ['textbook:140'])
        self.assertEqual(result.proposal.error_refs, [1])
        self.assertEqual(result.call_record.role, 'section_tutoring')
        payload = json.loads(self.transport.complete.call_args.args[0][1]['content'])
        self.assertEqual(payload['sources'][0]['content_id'], '资料1')
        self.assertEqual(payload['recent_errors'][0]['index'], 1)
        self.assertNotIn('textbook:140', self.transport.complete.call_args.args[0][1]['content'])
        schema = payload['output_schema']
        self.assertIn('资料1', schema['properties']['citation_source_ids']['items']['enum'])
        self.assertEqual(schema['properties']['error_refs']['items']['enum'], [1])

    async def test_checkpoint_feedback_is_passed_as_untrusted_context(self):
        self.raw['checkpoint_feedback'] = dict(
            label='第 2 趟写回位置', hint='下一趟范围是前 4 个元素。', submitted_at='2026-12-01T00:00:00')
        result = await self.invoke()
        self.assertTrue(result.success, result)
        payload = json.loads(self.transport.complete.call_args.args[0][1]['content'])
        self.assertEqual(payload['checkpoint_feedback']['label'], '第 2 趟写回位置')
        self.assertIn('checkpoint_feedback', self.transport.complete.call_args.args[0][0]['content'])

    async def test_invalid_citation_or_error_ref_fails_without_retry(self):
        for changes, stage, rule in (
            ({'citation_source_ids': ['资料9']}, 'citations', 'invalid_citations'),
            ({'error_refs': [2]}, 'evidence', 'invalid_evidence'),
            ({'error_analysis': '', 'error_refs': [1]}, 'schema', 'invalid_schema'),
            ({'answer': '你已经掌握了这个知识点。'}, 'content', 'overclaim'),
            ({'focus': '你肯定是由于没有看清方向。'}, 'content', 'overclaim'),
            ({'answer': '参考 https://invented.invalid/ 的解释。'}, 'content', 'untrusted_link'),
            ({'answer': '   '}, 'content', 'empty_text'),
        ):
            with self.subTest(stage=stage, rule=rule):
                self.transport.complete.reset_mock()
                result = await self.invoke(changes)
                self.assertFalse(result.success, result)
                self.assertIsNone(result.proposal)
                self.assertEqual(result.error.code, 'MODEL_SECTION_TUTORING_INVALID')
                self.assertEqual((result.call_record.validation_failure.stage,
                                  result.call_record.validation_failure.rule), (stage, rule))
                self.transport.complete.assert_awaited_once()

    def test_conversation_is_bounded_but_history_is_trusted(self):
        raw = dict(self.raw)
        raw['conversation'] = [
            dict(student_question='问' * 1000, answer='答' * 3000, focus='重' * 300,
                 check_question='查' * 500)
            for _ in range(3)
        ]
        with self.assertRaises(ValidationError):
            SectionTutoringInput.model_validate(raw)
        raw = dict(self.raw)
        raw['conversation'] = [dict(student_question='继续', answer='你已经掌握了这一节。',
                                    focus='', check_question='')]
        # 历史回答已经保存并审计；当前守卫只检查本次新输出，避免规则升级打断旧会话。
        validated = SectionTutoringInput.model_validate(raw)
        self.assertEqual(validated.conversation[0].answer, '你已经掌握了这一节。')


if __name__ == '__main__':
    unittest.main()
