"""栈讲解复算与提示内容边界；覆盖审核池全部变式及已观察状态错误。"""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from app.services.learning_tutoring_guidance import guidance_choices, stack_explanation
from app.services.stack_resources import reviewed_stack_pack
from app.schemas.learning_tutoring import check_hint


BODY = '设元素 1、2、3、4、5 依次进栈（进栈与出栈可交替进行），下列出栈序列中不可能得到的是？'
OPTIONS = ['A. 4，3，5，2，1', 'B. 3，1，4，2，5', 'C. 2，3，4，5，1', 'D. 1，2，3，4，5']


class GuidanceTests(unittest.TestCase):
    def test_local_reason_cannot_call_practice_an_independent_check(self):
        from app.schemas.learning_adjustment import LocalDraft
        from pydantic import ValidationError
        for reason in ('选择1项practice做独立验证。','补习练习充当独立验证。'):
            with self.assertRaises(ValidationError):LocalDraft(status='no_change',activities=[],reason=reason)
        LocalDraft(status='no_change',activities=[],reason='补习练习不计独立通过，之后另做独立验证。')

    def setUp(self):
        self.source = dict(resource_id='fixture:q', body=BODY, options=OPTIONS)
        self.receipt = dict(answer='A', reference_answer='B', correct=False)

    def test_observed_push_three_and_pop_three_have_separate_states(self):
        text = stack_explanation(self.source, self.receipt)
        self.assertIn('操作前：［1，2］（栈底到栈顶）；执行入栈 3；操作后：［1，2，3］', text)
        self.assertIn('操作前：［1，2，3］（栈底到栈顶）；执行出栈 3；操作后：［1，2］', text)
        self.assertIn('下一目标为 1，当前栈顶为 2', text)
        self.assertNotIn('执行入栈 4', text)
        self.assertIn('B 不一致', text)

    def test_entire_reviewed_stack_pool_recomputed_against_reference(self):
        question = SimpleNamespace(question_id=1, question_type='single_choice', question_description=BODY,
            question_options={s[0]: s[3:] for s in OPTIONS}, question_answer='B', question_explanation='合成参考',
            kg_id=1, kg_node_uid='fixture:node', question_difficulty=3)
        pack = reviewed_stack_pack('合成教材：后进先出，逐步进行栈模拟。', question)
        for resource in pack[1:]:
            with self.subTest(resource=resource['code']):
                content = resource['content']
                source = dict(resource_id='fixture:q', body=content['question_description'], options=content['question_options'])
                reference = content['question_answer']
                choices = guidance_choices('stack.lifo', 'reference_allowed', source, [], dict(answer=reference, reference_answer=reference, correct=True))
                self.assertEqual(len(choices), 2)
                self.assertIn('本次选择 ' + reference + '，与参考答案一致', choices[0]['text'])
                self.assertIn('操作前：', choices[0]['text'])
                self.assertIn('操作后：', choices[1]['text'])

    def test_wrong_reference_unknown_grammar_and_duplicate_options_fail_closed(self):
        for change in ('reference', 'grammar', 'options'):
            source, receipt = deepcopy(self.source), deepcopy(self.receipt)
            if change == 'reference':
                receipt.update(reference_answer='C')
            elif change == 'grammar':
                source['body'] = '请任意模拟一个栈。'
            else:
                source['options'] = [f'{k}. 1 2 3 4 5' for k in 'ABCD']
            with self.subTest(change=change), self.assertRaises(ValueError):
                stack_explanation(source, receipt)

    def test_explicit_operations_verify_underflow_and_computed_output(self):
        source = dict(self.source, body='初始栈为空，依次执行：入栈 1；入栈 2；出栈；入栈 3；出栈；出栈。请选择实际出栈顺序。',
            options=['A. 1 3 2', 'B. 3 1 2', 'C. 1 2 3', 'D. 2 3 1'])
        text = stack_explanation(source, dict(answer='D', reference_answer='D', correct=True))
        self.assertIn('实际出栈顺序为 2、3、1，对应 D', text)
        with self.assertRaises(ValueError):
            stack_explanation(source, dict(answer='A', reference_answer='A', correct=True))
        source['body'] = '初始栈为空，依次执行：出栈。请选择实际出栈顺序。'
        with self.assertRaises(ValueError):
            stack_explanation(source, self.receipt)

    def test_hints_are_safe_for_both_topics_and_cite_only_available_content(self):
        for scope in ('binary_tree.inorder', 'stack.lifo'):
            for materials in ([], [dict(resource_id='fixture:earlier')]):
                choices = guidance_choices(scope, 'hints_only', self.source, materials, None)
                self.assertEqual(len(choices), 3)
                for choice in choices:
                    check_hint(choice['text'], OPTIONS)
                    self.assertEqual(choice['citation_resource_ids'], ['fixture:earlier' if materials else 'fixture:q'])
