"""小节完整辅导后端：契约映射、父链前文与上下文变化边界。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app.services.learning_section_ask_service import LearningSectionAskService


BASIS = dict(student_id='101', course_id='1', command_request_id='req-tutor',
             learning_run_id=None, task_version=1, goal_version=1,
             snapshot_version=0, evidence_version=0, catalog_version=0)


def _payload():
    return dict(
        model_input=dict(
            section_uid='u-6.1', based_on=BASIS,
            sources=[dict(source_id='textbook:140', title='6.1 教材', kind='textbook',
                          excerpt='有向图每对顶点可有两条方向相反的弧。')],
            recent_errors=[dict(question='有向完全图有几条弧？', student_answer='A',
                                correct_answer='C', explanation='每对顶点两条弧。')],
        ),
        context=dict(evidence_digest='digest', trace_id='trace', based_on=BASIS),
    )


def _response(**changes):
    record = dict(role='section_tutoring', usage=dict(model_requests=1, tool_calls=0),
                  based_on=BASIS, trace_id='trace', decision_id='d1', model='deepseek-flash')
    proposal = dict(answer='先区分每对顶点算一条还是两条弧。', focus='方向',
                    check_question='n=3 时有向完全图有几条弧？',
                    error_analysis='你可能套用了无向图公式，这是待核对假设。',
                    error_refs=[1], uncertainty='', followup='可以再用 n=3 验证。',
                    citation_source_ids=['textbook:140'], section_uid='u-6.1',
                    evidence_digest='digest', based_on=BASIS, trace_id='trace',
                    decision_id='d1', model='deepseek-flash', usage=dict(model_requests=1, tool_calls=0))
    proposal.update(changes)
    return dict(success=True, proposal=proposal, call_record=record)


class SectionTutoringValidationTests(unittest.TestCase):
    def setUp(self):
        self.service = LearningSectionAskService()

    def test_maps_citations_and_error_refs(self):
        result, record = self.service._validate_tutor(_response(), _payload(), ['attempt-1'])
        self.assertEqual(result['citations'][0]['source_id'], 'textbook:140')
        self.assertEqual(result['error_refs'], [dict(
            index=1, attempt_id='attempt-1', question='有向完全图有几条弧？',
            student_answer='A', correct_answer='C')])
        self.assertEqual(record['role'], 'section_tutoring')

    def test_rejects_out_of_scope_citation_or_error_ref(self):
        for changes in (
            dict(citation_source_ids=['textbook:999']),
            dict(error_refs=[2]),
            dict(error_analysis='', error_refs=[1]),
            dict(answer='你已经掌握了这一节。'),
            dict(answer='你肯定是由于没有看清方向。'),
            dict(answer='参考 https://invented.invalid/ 的解释。'),
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.service._validate_tutor(_response(**changes), _payload(), ['attempt-1'])


class SectionTutoringRowTests(unittest.TestCase):
    def setUp(self):
        self.service = LearningSectionAskService()

    def test_turn_and_failed_public_payload(self):
        result = dict(answer='回答', focus='重点', check_question='自检',
                      error_analysis='待核对', error_refs=[dict(
                          index=1, attempt_id='a1', question='q', student_answer='A', correct_answer='C')],
                      uncertainty='不确定', followup='继续',
                      citations=[dict(source_id='textbook:140', title='教材', kind='textbook', excerpt='片段')])
        row = SimpleNamespace(id='t1', question='问题', intent='errors', result=result, created_at=None)
        turn = self.service._turn(row)
        self.assertEqual(turn.error_refs[0].attempt_id, 'a1')
        failed = SimpleNamespace(id='t2', question='问题', intent='question', result=None, created_at=None,
                                 status='failed', error_code='SECTION_TUTORING_UNAVAILABLE',
                                 section_uid='u-6.1', reply_to_id=None,
                                 model_input={'model_input': {'section_name': '6.1 图的定义与基本术语'}})
        public = self.service._public_tutor(failed, 3)
        self.assertEqual((public.status, public.answer, public.remaining), ('failed', '', 3))
        self.assertEqual(public.section_name, '6.1 图的定义与基本术语')


class SectionTutoringPreparationTests(unittest.IsolatedAsyncioTestCase):
    def _diagnosis(self):
        return SimpleNamespace(
            status='resolved', section_uid='u-6.1', section_name='6.1 图的定义与基本术语',
            capability_id='section.6.1',
            tutoring=SimpleNamespace(
                sources=[SimpleNamespace(kind='textbook_chunk', id='140', title='6.1 教材', excerpt='教材片段')],
                method='方法', summary='摘要', next_action='review_rule'),
            recent_errors=[SimpleNamespace(attempt_id='attempt-1', question_description='题目',
                                           student_answer='A', correct_answer='C', explanation='说明')],
            prerequisites=[SimpleNamespace(node_name='树', status='unseen', relation='前置')],
        )

    async def test_prepare_keeps_visible_sources_and_error_ids(self):
        course = SimpleNamespace(course_id=1)
        with patch('app.services.learning_section_ask_service.LearningRunService._course',
                   new=AsyncMock(return_value=course)), \
             patch('app.services.learning_section_ask_service.LearningSectionService.diagnose',
                   new=AsyncMock(return_value=self._diagnosis())):
            prepared = await LearningSectionAskService()._prepare(None, 101, 1, 'u-6.1')
        course, diagnosis, sources, errors, error_ids, context_digest = prepared
        self.assertEqual(sources[0]['source_id'], '140')
        self.assertEqual(errors[0]['correct_answer'], 'C')
        self.assertEqual(error_ids, ['attempt-1'])
        self.assertIsInstance(context_digest, str)

    async def test_recent_checkpoint_feedback_is_read_for_the_same_section(self):
        run = SimpleNamespace(planning_input={"checkpoint_feedback": {
            "label": "第 2 趟写回位置", "hint": "下一趟范围是前 4 个元素。",
            "submitted_at": "2026-12-01T00:00:00",
        }})
        result = SimpleNamespace(all=lambda: [run])
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(scalars=lambda: result)))
        feedback = await LearningSectionAskService()._recent_checkpoint_feedback(db, 101, 1, "u-6.1")
        self.assertEqual(feedback["label"], "第 2 趟写回位置")
        self.assertIn("下一趟", feedback["hint"])
        self.assertEqual(feedback["submitted_at"], "2026-12-01T00:00:00")

    async def test_conversation_walks_parent_chain_and_rejects_changed_context(self):
        service = LearningSectionAskService()
        body = SimpleNamespace(course_id=1, section_uid='u-6.1')
        first = SimpleNamespace(
            id='t1', stu_id=101, course_id=1, section_uid='u-6.1', mode='tutor', status='completed',
            question='第一问', reply_to_id=None, model_input={'context_digest': 'ctx'},
            result=dict(answer='第一答', focus='重点1', check_question='自检1'))
        parent = SimpleNamespace(
            id='t2', stu_id=101, course_id=1, section_uid='u-6.1', mode='tutor', status='completed',
            question='第二问', reply_to_id='t1', model_input={'context_digest': 'ctx'},
            result=dict(answer='第二答', focus='重点2', check_question='自检2'))
        db = SimpleNamespace(get=AsyncMock(side_effect=[first, None]))
        conversation = await service._conversation(db, 101, body, parent, 'ctx')
        self.assertEqual([turn['student_question'] for turn in conversation], ['第一问', '第二问'])
        first.model_input = {'context_digest': 'changed'}
        db = SimpleNamespace(get=AsyncMock(side_effect=[first, None]))
        with self.assertRaises(HTTPException):
            await service._conversation(db, 101, body, parent, 'ctx')


if __name__ == '__main__':
    unittest.main()
